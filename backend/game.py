"""Server-authoritative, private game simulation. All contests are abstract scores."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import math
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Any

FACTIONS = {
    "aster": ("Aster", "#38B8AD"),
    "novaris": ("Novaris", "#D2A25F"),
    "vesper": ("Vesper", "#8C81D7"),
    "aurora": ("Aurora", "#60D5F0"),
}
GAME_SECONDS = 15 * 60
TOKEN_SECONDS = 8 * 3600
MAP_RADIUS_STAGES = ((7, 6), (19, 8), (37, 10))
ALLOWED_RADII = (5, 6, 8, 10)

class GameError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message
        super().__init__(message)

def fail(status: int, code: str, message: str):
    raise GameError(status, code, message)

def iso(t: float | None) -> str | None:
    if t is None:
        return None
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

def require_fields(payload: Any, fields: set[str]):
    if not isinstance(payload, dict) or set(payload) != fields:
        fail(400, "INVALID_INPUT", "Unexpected action fields.")
    for value in payload.values():
        if not isinstance(value, str) or not value or len(value) > 100:
            fail(400, "INVALID_INPUT", "Invalid action identifier.")

class GameStore:
    def __init__(self, path: str | Path, geo: dict, clock: Callable[[], float] = time.time):
        self._maps = {5: geo}
        self._feature_maps = {5: self._validate_map(geo,5)}
        self.spawns = {p["spawn_faction"]: rid for rid,p in self._feature_maps[5].items() if p.get("spawn_faction")}
        self.clock = clock
        self.map_hash = self._hash_map(geo)
        # v3.0 did not carry optional cell-area display metadata. Accept only an
        # exact previous fingerprint when adding that non-authoritative field.
        legacy={**geo,"features":[{**f,"properties":{k:v for k,v in f["properties"].items() if k!="cell_area_km2"}} for f in geo["features"]]}
        self.legacy_map_hash=self._hash_map(legacy)
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self._init_schema()

    @staticmethod
    def _hash_map(geo: dict) -> str:
        return hashlib.sha256(json.dumps(geo,sort_keys=True,separators=(",", ":"),ensure_ascii=False).encode()).hexdigest()

    @staticmethod
    def _validate_map(geo: dict, radius: int) -> dict:
        # Deterministic bounded cluster from map_service; no user-submitted geometry.
        try:
            values=geo["features"]
            features={f["properties"]["id"]:f["properties"] for f in values}
            if radius not in ALLOWED_RADII or len(values)!=len(features) or len(values)!=1+3*radius*(radius+1):
                raise ValueError("invalid bounded feature count")
            spawns={p["spawn_faction"]:rid for rid,p in features.items() if p.get("spawn_faction")}
            if set(spawns)!={"aster","novaris","vesper"} or sum(bool(p.get("spawn_faction")) for p in features.values())!=3:
                raise ValueError("invalid spawn set")
            if any(not p.get("claimable") for p in features.values() if p.get("spawn_faction")):
                raise ValueError("invalid spawn")
            for f in values:
                rid=f["properties"]["id"]
                if f["id"]!=rid or f["geometry"]["type"]!="Polygon":
                    raise ValueError("invalid feature")
            for rid,p in features.items():
                neighbors=p["neighbors"]
                if len(neighbors)!=len(set(neighbors)) or rid in neighbors or len(neighbors)>6:
                    raise ValueError("invalid adjacency")
                for other in neighbors:
                    if other not in features or rid not in features[other]["neighbors"]:
                        raise ValueError("asymmetric/out-of-bounds adjacency")
        except (KeyError, ValueError, TypeError) as exc:
            raise RuntimeError("Valid map geometry unavailable; game startup blocked.") from exc
        return features

    def _map_for_radius(self, radius: int) -> tuple[dict,dict]:
        if radius not in ALLOWED_RADII:
            raise RuntimeError("Invalid persisted map expansion stage.")
        cached_geo=self._maps.get(radius)
        if cached_geo is not None:
            return cached_geo,self._feature_maps[radius]
        from .map_service import get_map
        geo=get_map(radius=radius)
        features=self._validate_map(geo,radius)
        # Compare all previously generated smaller maps: no geometry changes, no existing
        # metadata changes except adding edges to genuinely new cells.
        current={f["id"]:f for f in geo["features"]}
        for old_radius,old_geo in self._maps.items():
            if old_radius>=radius: continue
            old={f["id"]:f for f in old_geo["features"]}
            if not set(old).issubset(current):
                raise RuntimeError("Expanded geometry removed existing cells.")
            for rid,before in old.items():
                after=current[rid]
                if before["geometry"]!=after["geometry"]:
                    raise RuntimeError("Expanded geometry changed existing cell boundary.")
                p,q=before["properties"].copy(),after["properties"].copy()
                old_edges=set(p.pop("neighbors"));new_edges=set(q.pop("neighbors"))
                if p!=q or not old_edges.issubset(new_edges) or (new_edges-old_edges)&set(old):
                    raise RuntimeError("Expanded geometry changed existing metadata or adjacency.")
        self._maps[radius]=geo
        self._feature_maps[radius]=features
        return geo,features

    @property
    def map_radius(self) -> int:
        meta=self.db.execute("SELECT map_radius FROM game_meta WHERE id=1").fetchone()
        return int(meta[0]) if meta else 5

    @property
    def geo(self) -> dict:
        return self._map_for_radius(self.map_radius)[0]

    @property
    def features(self) -> dict:
        return self._map_for_radius(self.map_radius)[1]

    def _expand_if_eligible(self, now: float) -> dict | None:
        # World expands globally for every player; once unlocked it cannot shrink.
        # Authority is the persisted max faction count, not camera zoom or client input.
        max_owned=int(self.db.execute(
            "SELECT COALESCE(MAX(n),0) FROM (SELECT COUNT(*) n FROM regions WHERE faction_id IS NOT NULL GROUP BY faction_id)"
        ).fetchone()[0])
        old_radius=self.map_radius
        radius=max([old_radius]+[r for threshold,r in MAP_RADIUS_STAGES if max_owned>=threshold])
        if radius==old_radius:
            return None
        geo,new_features=self._map_for_radius(radius)
        old_features=self.features
        if not set(old_features).issubset(new_features):
            raise RuntimeError("Expansion would remove existing territory.")
        new_ids=set(new_features)-set(old_features)
        if any(new_features[rid].get("spawn_faction") for rid in new_ids):
            raise RuntimeError("Expansion would create an additional capital.")
        # New cells always start neutral; existing ownership is untouched.
        self.db.executemany("INSERT INTO regions(id,faction_id) VALUES(?,NULL)",[(rid,) for rid in sorted(new_ids)])
        self.db.execute("UPDATE game_meta SET map_radius=?,expanded_map_hash=? WHERE id=1",(radius,self._hash_map(geo)))
        self.event("MAP_EXPANDED",f"Map expanded to {len(new_features)} fictional hexes after a faction reached {max_owned} controlled cells.",now)
        return {"map_radius":radius,"new_cell_count":len(new_ids),"total_cell_count":len(new_features)}
        
    @contextmanager
    def transaction(self):
        # Explicit transaction, no awaits during writes; nested callbacks join caller transaction.
        entered=not self.db.in_transaction
        if entered:
            self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            if entered:
                self.db.rollback()
            raise
        else:
            if entered:
                self.db.commit()

    def _init_schema(self):
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS game_meta(
            id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL DEFAULT 0,
            start REAL, ends REAL, last_tick REAL,
            map_hash TEXT NOT NULL, map_radius INTEGER NOT NULL DEFAULT 5 CHECK(map_radius IN (5,6,8,10)),
            expanded_map_hash TEXT);
        CREATE TABLE IF NOT EXISTS factions(id TEXT PRIMARY KEY, name TEXT NOT NULL,color TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS regions(
            id TEXT PRIMARY KEY, faction_id TEXT REFERENCES factions(id), level INTEGER NOT NULL DEFAULT 1 CHECK(level BETWEEN 1 AND 3),
            protected_until REAL);
        CREATE TABLE IF NOT EXISTS players(
            id TEXT PRIMARY KEY, alias TEXT NOT NULL, faction_id TEXT NOT NULL REFERENCES factions(id),
            platform TEXT NOT NULL CHECK(platform IN ('desktop','mobile')),
            capital_id TEXT NOT NULL REFERENCES regions(id),
            food INTEGER NOT NULL CHECK(food BETWEEN 0 AND 500),
            materials INTEGER NOT NULL CHECK(materials BETWEEN 0 AND 500),
            energy INTEGER NOT NULL CHECK(energy BETWEEN 0 AND 500),
            research_level INTEGER NOT NULL DEFAULT 0 CHECK(research_level BETWEEN 0 AND 3),
            research_due_at REAL, has_built INTEGER NOT NULL DEFAULT 0,
            free_claimed INTEGER NOT NULL DEFAULT 0, free_boost_until REAL, mock_boost_until REAL, cooldown_until REAL,
            activity_count INTEGER NOT NULL DEFAULT 0,
            capacity_tier TEXT NOT NULL DEFAULT 'baseline', compute_bonus REAL NOT NULL DEFAULT 0 CHECK(compute_bonus BETWEEN 0 AND .5)
        );
        CREATE TABLE IF NOT EXISTS sessions(
            id TEXT PRIMARY KEY, player_id TEXT NOT NULL REFERENCES players(id),
            token_hash TEXT NOT NULL UNIQUE, expires_at REAL NOT NULL, revoked_at REAL);
        CREATE TABLE IF NOT EXISTS actions(
            session_id TEXT NOT NULL REFERENCES sessions(id), action_id TEXT NOT NULL, request_hash TEXT NOT NULL,
            response_json TEXT NOT NULL, created REAL NOT NULL, PRIMARY KEY(session_id,action_id));
        CREATE TABLE IF NOT EXISTS petitions(
            id TEXT PRIMARY KEY, region_id TEXT NOT NULL REFERENCES regions(id), proposer_id TEXT NOT NULL REFERENCES players(id),
            state TEXT NOT NULL CHECK(state IN ('active','finalized','cancelled')));
        CREATE TABLE IF NOT EXISTS supports(
            petition_id TEXT NOT NULL REFERENCES petitions(id), voter_id TEXT NOT NULL, PRIMARY KEY(petition_id,voter_id));
        CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT NOT NULL, message TEXT NOT NULL, time REAL NOT NULL);
        """)
        with self.transaction():
            columns={r["name"] for r in self.db.execute("PRAGMA table_info(game_meta)")}
            if "map_radius" not in columns:
                self.db.execute("ALTER TABLE game_meta ADD COLUMN map_radius INTEGER NOT NULL DEFAULT 5 CHECK(map_radius IN (5,6,8,10))")
            if "expanded_map_hash" not in columns:
                self.db.execute("ALTER TABLE game_meta ADD COLUMN expanded_map_hash TEXT")
            meta=self.db.execute("SELECT * FROM game_meta WHERE id=1").fetchone()
            migrate_legacy = bool(meta and meta["map_radius"]==5 and meta["map_hash"]==self.legacy_map_hash and meta["expanded_map_hash"] in (None,self.legacy_map_hash))
            if meta and meta["map_hash"] != self.map_hash and not migrate_legacy:
                raise RuntimeError("Database map differs from current seed. Use a distinct demo database; never delete data automatically.")
            if meta:
                geo,features=self._map_for_radius(meta["map_radius"])
                fingerprint=self._hash_map(geo)
                if meta["expanded_map_hash"] is not None and meta["expanded_map_hash"]!=fingerprint and not migrate_legacy:
                    raise RuntimeError("Persisted expanded map differs from current seed.")
                if meta["map_radius"]>5 and not meta["expanded_map_hash"]:
                    raise RuntimeError("Expanded map fingerprint missing.")
                if set(features)!={r[0] for r in self.db.execute("SELECT id FROM regions")}:
                    raise RuntimeError("Persisted region set differs from map geometry.")
                if migrate_legacy or meta["expanded_map_hash"] is None:
                    self.db.execute("UPDATE game_meta SET map_hash=?,expanded_map_hash=? WHERE id=1",(self.map_hash,fingerprint))
                return
            self.db.execute("INSERT INTO game_meta(id,map_hash,expanded_map_hash) VALUES(1,?,?)",(self.map_hash,self.map_hash))
            self.db.executemany("INSERT INTO factions VALUES(?,?,?)", [(fid,*FACTIONS[fid]) for fid in self.spawns])
            self.db.executemany("INSERT INTO regions(id,faction_id) VALUES(?,?)", [(rid,props.get("spawn_faction")) for rid,props in self._feature_maps[5].items()])

    def event(self, typ: str, msg: str, now: float):
        self.db.execute("INSERT INTO events(type,message,time) VALUES(?,?,?)",(typ,msg,now))

    def version(self) -> int:
        return int(self.db.execute("SELECT version FROM game_meta WHERE id=1").fetchone()[0])

    def bump(self) -> int:
        self.db.execute("UPDATE game_meta SET version=version+1 WHERE id=1")
        return self.version()

    def now(self) -> float:
        # UTC wall clock persisted last_tick guards clock reversals. Time is server-controlled.
        row=self.db.execute("SELECT start,last_tick FROM game_meta WHERE id=1").fetchone()
        current=float(self.clock())
        return max(current, float(row["start"] or current), float(row["last_tick"] or current))

    def tick(self):
        with self.transaction():
            self._tick()

    def _tick(self):
        m=self.db.execute("SELECT * FROM game_meta WHERE id=1").fetchone()
        if m["start"] is None: return
        now=min(self.now(),m["ends"])
        ticks=max(0,int((now-m["last_tick"])/5))
        changed=False
        if ticks:
            rows=self.db.execute("SELECT p.*,r.level,r.faction_id AS owner FROM players p JOIN regions r ON p.capital_id=r.id").fetchall()
            for p in rows:
                level=p["level"]
                same=p["owner"] == p["faction_id"]
                boost=level-1 if same else 0
                food,materials,energy=(2+boost,2+boost,1+boost) if same else (1,1,1)
                self.db.execute("UPDATE players SET food=min(500,food+?),materials=min(500,materials+?),energy=min(500,energy+?) WHERE id=?",(food*ticks,materials*ticks,energy*ticks,p["id"]))
            self.db.execute("UPDATE game_meta SET last_tick=last_tick+? WHERE id=1",(ticks*5,))
            changed=True
        due=self.db.execute("SELECT id,alias FROM players WHERE research_due_at IS NOT NULL AND research_due_at<=?",(now,)).fetchall()
        for row in due:
            self.db.execute("UPDATE players SET research_level=research_level+1,research_due_at=NULL,activity_count=activity_count+1 WHERE id=?",(row["id"],))
            self.event("RESEARCH",f"{row['alias']} completed research.",now)
            changed=True
        # Expired boosts and protection timestamps need no destructive reset; version changes on ticks.
        if changed: self.bump()

    def finished(self) -> bool:
        m=self.db.execute("SELECT ends FROM game_meta WHERE id=1").fetchone()
        return m["ends"] is not None and self.now()>=m["ends"]

    def create_session(self, faction_id: str, platform: str) -> dict:
        if faction_id not in self.spawns or platform not in {"desktop","mobile"}:
            fail(400,"INVALID_INPUT","Choose a supported fictional faction and platform.")
        with self.transaction():
            self._tick()
            now=self.now()
            if self.finished():
                fail(409,"GAME_FINISHED","This demo season has ended. Start a fresh demo database manually.")
            if self.db.execute("SELECT COUNT(*) FROM players").fetchone()[0]>=500:
                fail(429,"RATE_LIMIT","This local demo reached its player limit.")
            if self.db.execute("SELECT start FROM game_meta WHERE id=1").fetchone()[0] is None:
                self.db.execute("UPDATE game_meta SET start=?,ends=?,last_tick=? WHERE id=1",(now,now+GAME_SECONDS,now))
            player_id="p_"+secrets.token_hex(8)
            session_id="s_"+secrets.token_hex(8)
            token=secrets.token_urlsafe(32)
            alias=f"Commander {self.db.execute('SELECT COUNT(*)+1 FROM players').fetchone()[0]:02}"
            initial_capital=self.spawns[faction_id]
            self.db.execute("INSERT INTO players(id,alias,faction_id,platform,capital_id,food,materials,energy) VALUES(?,?,?,?,?,120,100,80)",(player_id,alias,faction_id,platform,initial_capital))
            self.db.execute("INSERT INTO sessions(id,player_id,token_hash,expires_at) VALUES(?,?,?,?)",(session_id,player_id,hashlib.sha256(token.encode()).hexdigest(),now+TOKEN_SECONDS))
            self.event("JOIN",f"{alias} joined {FACTIONS[faction_id][0]}.",now)
            self.bump()
            return {"token":token,"player_id":player_id,"alias":alias,"faction_id":faction_id,"expires_at":iso(now+TOKEN_SECONDS)}

    def session(self, bearer: str | None) -> dict:
        if not bearer or not bearer.startswith("Bearer ") or len(bearer)>256:
            fail(401,"SESSION_REQUIRED","A valid session is required.")
        token=bearer[7:]
        row=self.db.execute("""SELECT s.id,s.player_id,p.platform FROM sessions s JOIN players p ON s.player_id=p.id
            WHERE token_hash=? AND revoked_at IS NULL AND expires_at>?""",(hashlib.sha256(token.encode()).hexdigest(),self.now())).fetchone()
        if not row:
            fail(401,"SESSION_REQUIRED","A valid session is required.")
        return dict(row)

    def logout(self, session: dict):
        with self.transaction():
            self.db.execute("UPDATE sessions SET revoked_at=? WHERE id=?",(self.now(),session["id"]))
            self.bump()

    def player(self, player_id: str):
        row=self.db.execute("SELECT * FROM players WHERE id=?",(player_id,)).fetchone()
        if not row: fail(401,"SESSION_REQUIRED","A valid session is required.")
        return row

    def region(self, region_id: str):
        if region_id not in self.features: fail(404,"REGION_NOT_FOUND","Unknown demo territory.")
        return self.db.execute("SELECT * FROM regions WHERE id=?",(region_id,)).fetchone()

    def count_owned(self, faction: str) -> int:
        return self.db.execute("SELECT COUNT(*) FROM regions WHERE faction_id=?",(faction,)).fetchone()[0]

    def base(self, faction: str) -> int:
        if not faction: return 95
        return 100+2*self.count_owned(faction)+5*self.db.execute("SELECT COALESCE(SUM(level-1),0) FROM regions WHERE faction_id=?",(faction,)).fetchone()[0]

    @staticmethod
    def bonus(p, field: str, now: float) -> float:
        return 0.05 if p[field] and p[field]>now else 0.0

    def power(self,p,now: float) -> int:
        # Compute bonus already clamped on update; defense in depth clamps platform again.
        cap=0.1 if p["platform"]=="mobile" else 0.5
        compute=max(0,min(cap,p["compute_bonus"]))
        return math.floor(self.base(p["faction_id"])*(1+0.03*min(3,p["research_level"]))*(1+compute)*(1+max(self.bonus(p,"free_boost_until",now),self.bonus(p,"mock_boost_until",now))))

    def defense(self,faction: str | None,now: float) -> int:
        if not faction:return 95
        players=self.db.execute("SELECT * FROM players WHERE faction_id=?",(faction,)).fetchall()
        return max([self.base(faction)]+[self.power(p,now) for p in players])

    def update_capacity(self,player_id: str,tier: str,bonus: float,connection=None):
        if connection is not None and connection is not self.db:
            raise RuntimeError("Capacity update must use the shared connection.")
        if not isinstance(tier,str) or not 1<=len(tier)<=40 or not all(x.isalnum() or x in "_-" for x in tier):
            fail(400,"INVALID_INPUT","Invalid capacity tier.")
        if not isinstance(bonus,(float,int)) or isinstance(bonus,bool) or not math.isfinite(bonus):
            fail(400,"INVALID_INPUT","Invalid capacity bonus.")
        with self.transaction():
            p=self.player(player_id)
            cap=.1 if p["platform"]=="mobile" else .5
            bonus=max(0.,min(cap,float(bonus)))
            if bonus==p["compute_bonus"] and tier==p["capacity_tier"]:return
            self.db.execute("UPDATE players SET capacity_tier=?,compute_bonus=? WHERE id=?",(tier,bonus,player_id))
            self.bump()

    def state(self,session:dict)->dict:
        self.tick()
        p=self.player(session["player_id"])
        now=self.now()
        m=self.db.execute("SELECT * FROM game_meta WHERE id=1").fetchone()
        petition=self.db.execute("SELECT * FROM petitions WHERE state='active'").fetchone()
        fact=[]
        for f in self.db.execute("SELECT * FROM factions ORDER BY id"):
            research=self.db.execute("SELECT COALESCE(SUM(research_level),0),COALESCE(SUM(activity_count),0) FROM players WHERE faction_id=?",(f["id"],)).fetchone()
            fact.append({**dict(f),"score":self.count_owned(f["id"])*100+10*research[0]+research[1],"power":self.defense(f["id"],now),"territories":self.count_owned(f["id"])})
        fact.sort(key=lambda f:(-f["score"],f["id"]))
        return {
            "version":self.version(),"server_time":iso(now),"map_radius":self.map_radius,
            "expansion_stage":ALLOWED_RADII.index(self.map_radius),
            "season":{"id":"world-demo-001","status":"finished" if self.finished() else "active","started_at":iso(m["start"]),"ends_at":iso(m["ends"])},
            "me":{"id":p["id"],"alias":p["alias"],"faction_id":p["faction_id"],"platform":p["platform"],
                  "resources":{k:p[k] for k in ("food","materials","energy")},"research_level":p["research_level"],
                  "research_due_at":iso(p["research_due_at"]),"cooldown_until":iso(p["cooldown_until"]),
                  "power":self.power(p,now),"capacity_tier":p["capacity_tier"],"compute_bonus":p["compute_bonus"],
                  "paid_bonus":self.bonus(p,"mock_boost_until",now),"free_bonus":self.bonus(p,"free_boost_until",now),
                  "paid_boost_expires_at":iso(p["mock_boost_until"]),"free_boost_expires_at":iso(p["free_boost_until"]),
                  "free_claimed":bool(p["free_claimed"]),"has_built":bool(p["has_built"])},
            "regions":[{**dict(r),"protected_until":iso(r["protected_until"])} for r in self.db.execute("SELECT * FROM regions ORDER BY id")],
            "factions":fact,"capital_id":p["capital_id"],
            "petition":None if petition is None else {"id":petition["id"],"region_id":petition["region_id"],"proposer_id":petition["proposer_id"],"required":3,
                "supports":self.db.execute("SELECT COUNT(*) FROM supports WHERE petition_id=?",(petition["id"],)).fetchone()[0],
                "supported":bool(self.db.execute("SELECT 1 FROM supports WHERE petition_id=? AND voter_id=?",(petition["id"],p["id"])).fetchone()),"npc_supports":2},
            "events":[{**dict(e),"time":iso(e["time"])} for e in self.db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 50")]
        }

    def own_region(self, p, rid):
        r=self.region(rid)
        if r["faction_id"]!=p["faction_id"]:
            fail(403,"FORBIDDEN","Choose a territory controlled by your faction.")
        return r

    def charge(self,p,materials=0,energy=0):
        if p["materials"]<materials or p["energy"]<energy:
            fail(409,"INSUFFICIENT_RESOURCES","Not enough resources.")
        self.db.execute("UPDATE players SET materials=materials-?,energy=energy-? WHERE id=?",(materials,energy,p["id"]))

    def action(self,session:dict,action_id:str,expected_version:int,typ:str,payload:dict)->dict:
        request_hash=hashlib.sha256(json.dumps([expected_version,typ,payload],ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        # settle tick separately so a failed action doesn't roll back production.
        self.tick()
        with self.transaction():
            replay=self.db.execute("SELECT request_hash,response_json FROM actions WHERE session_id=? AND action_id=?",(session["id"],action_id)).fetchone()
            if replay:
                if replay["request_hash"]!=request_hash:fail(409,"IDEMPOTENCY_CONFLICT","Action identifier already used with different data.")
                return json.loads(replay["response_json"])
            if expected_version!=self.version():fail(409,"STALE_VERSION","State changed. Refresh before retrying.")
            if self.finished():fail(409,"GAME_FINISHED","The demo season has ended.")
            p=self.player(session["player_id"])
            now=self.now()
            if self.db.execute("SELECT COUNT(*) FROM actions WHERE session_id=? AND created>?",(session["id"],now-60)).fetchone()[0]>=30:
                fail(429,"RATE_LIMIT","Too many actions. Try again shortly.")
            result=self._action(p,typ,payload,now)
            expansion=self._expand_if_eligible(now)
            if expansion is not None:
                result["expansion"]=expansion
            version=self.bump()
            res={"ok":True,"version":version,"data":{"action_type":typ,**result}}
            self.db.execute("INSERT INTO actions VALUES(?,?,?,?,?)",(session["id"],action_id,request_hash,json.dumps(res,separators=(",",":")),now))
            return res

    def _action(self,p,typ:str,params:dict,now:float)->dict:
        if typ=="BUILD":
            require_fields(params,{"region_id"}); r=self.own_region(p,params["region_id"])
            if r["level"]>=3:fail(409,"STATE_CONFLICT","Territory already has the maximum level.")
            self.charge(p,materials=30)
            self.db.execute("UPDATE regions SET level=level+1 WHERE id=?",(r["id"],))
            self.db.execute("UPDATE players SET has_built=1,activity_count=activity_count+1 WHERE id=?",(p["id"],))
            self.event(typ,f"{p['alias']} built a facility.",now)
            return {"result":"built","region_id":r["id"],"level":r["level"]+1}
        if typ=="RESEARCH":
            require_fields(params,{"region_id"}); self.own_region(p,params["region_id"])
            if p["research_due_at"] is not None or p["research_level"]>=3:fail(409,"STATE_CONFLICT","Research already active or at maximum level.")
            self.charge(p,materials=20,energy=20)
            due=min(now+10,self.db.execute("SELECT ends FROM game_meta WHERE id=1").fetchone()[0])
            self.db.execute("UPDATE players SET research_due_at=? WHERE id=?",(due,p["id"]))
            self.event(typ,f"{p['alias']} started research.",now)
            return {"result":"research_started","due_at":iso(due)}
        if typ=="COMPETE":
            require_fields(params,{"from_id","to_id"}); fr=self.own_region(p,params["from_id"]); to=self.region(params["to_id"])
            if to["id"] not in self.features[fr["id"]]["neighbors"]:fail(409,"NOT_ADJACENT","Territories must share a hex border.")
            if not self.features[to["id"]].get("claimable"):fail(403,"FORBIDDEN","That territory is not claimable.")
            if to["faction_id"]==p["faction_id"]:fail(409,"STATE_CONFLICT","Your faction already controls the territory.")
            if p["cooldown_until"] and p["cooldown_until"]>now:fail(409,"COOLDOWN","Wait before the next contest.")
            if to["protected_until"] and to["protected_until"]>now:fail(409,"PROTECTED_REGION","This new territory is protected.")
            atk=self.power(p,now); dfn=self.defense(to["faction_id"],now)
            self.charge(p,materials=10,energy=15)
            self.db.execute("UPDATE players SET cooldown_until=? WHERE id=?",(now+10,p["id"]))
            won=atk>dfn
            if won:
                self.db.execute("UPDATE regions SET faction_id=?,protected_until=NULL WHERE id=?",(p["faction_id"],to["id"]))
                self.db.execute("UPDATE players SET activity_count=activity_count+1 WHERE id=?",(p["id"],))
                self.db.execute("UPDATE petitions SET state='cancelled' WHERE state='active' AND region_id=?",(to["id"],))
            self.event(typ,f"{p['alias']} {'claimed a hex' if won else 'completed a contest; control unchanged'}.",now)
            return {"result":"won" if won else "held","won":won,"attacker_power":atk,"defender_power":dfn,"region_id":to["id"]}
        if typ=="INDEPENDENCE_PROPOSE":
            require_fields(params,{"region_id"}); r=self.region(params["region_id"])
            if r["faction_id"] is not None or not self.features[r["id"]].get("claimable"):fail(409,"STATE_CONFLICT","Choose a neutral, claimable hex.")
            if not any(n in self.features and self.region(n)["faction_id"]==p["faction_id"] for n in self.features[r["id"]]["neighbors"]):
                fail(409,"NOT_ADJACENT","Choose an adjacent neutral hex.")
            if self.db.execute("SELECT 1 FROM factions WHERE id='aurora'").fetchone() or self.db.execute("SELECT 1 FROM petitions WHERE state='active' OR proposer_id=?",(p["id"],)).fetchone():
                fail(409,"STATE_CONFLICT","No additional petition can be started in this demo.")
            self.charge(p,materials=40,energy=25)
            pid="petition_"+secrets.token_hex(8)
            self.db.execute("INSERT INTO petitions VALUES(?,?,?,'active')",(pid,r["id"],p["id"]))
            self.db.executemany("INSERT INTO supports VALUES(?,?)",[(pid,"simulated-npc-1"),(pid,"simulated-npc-2")])
            self.event(typ,f"{p['alias']} proposed Aurora; two simulated NPC supporters.",now)
            return {"result":"proposed","petition_id":pid}
        if typ in ("INDEPENDENCE_SUPPORT","INDEPENDENCE_FINALIZE"):
            require_fields(params,{"petition_id"})
            petition=self.db.execute("SELECT * FROM petitions WHERE id=? AND state='active'",(params["petition_id"],)).fetchone()
            if not petition:fail(409,"STATE_CONFLICT","No active petition.")
            if typ=="INDEPENDENCE_SUPPORT":
                if self.db.execute("SELECT 1 FROM supports WHERE petition_id=? AND voter_id=?",(petition["id"],p["id"])).fetchone():fail(409,"DUPLICATE_SUPPORT","You already supported this petition.")
                self.db.execute("INSERT INTO supports VALUES(?,?)",(petition["id"],p["id"]))
                self.event(typ,f"{p['alias']} supported the proposal.",now)
                return {"result":"supported"}
            if p["id"]!=petition["proposer_id"]:fail(403,"FORBIDDEN","Only the proposer may finalize.")
            if self.db.execute("SELECT COUNT(*) FROM supports WHERE petition_id=?",(petition["id"],)).fetchone()[0]<3:fail(409,"STATE_CONFLICT","More support is required.")
            if self.region(petition["region_id"])["faction_id"] is not None:fail(409,"STATE_CONFLICT","The petition territory is no longer neutral.")
            self.db.execute("INSERT INTO factions VALUES(?,?,?)",("aurora",*FACTIONS["aurora"]))
            self.db.execute("UPDATE regions SET faction_id='aurora',protected_until=? WHERE id=?",(now+30,petition["region_id"]))
            self.db.execute("UPDATE players SET faction_id='aurora',capital_id=?,activity_count=activity_count+1 WHERE id=?",(petition["region_id"],p["id"]))
            self.db.execute("UPDATE petitions SET state='finalized' WHERE id=?",(petition["id"],))
            self.event(typ,f"Aurora declared game independence! (30-second protection.)",now)
            return {"result":"independent","faction_id":"aurora"}
        if typ in ("MOCK_BOOST","FREE_BOOST"):
            require_fields(params,set())
            expiration=now+120
            if typ=="MOCK_BOOST":
                if self.bonus(p,"mock_boost_until",now):fail(409,"STATE_CONFLICT","Demo boost already active.")
                self.db.execute("UPDATE players SET mock_boost_until=? WHERE id=?",(expiration,p["id"]))
            else:
                if p["free_claimed"] or not p["has_built"] or p["research_level"]<1:fail(409,"STATE_CONFLICT","Complete one build and research to claim the free bonus.")
                self.db.execute("UPDATE players SET free_claimed=1,free_boost_until=? WHERE id=?",(expiration,p["id"]))
            self.event(typ,f"{p['alias']} activated a simulated +5% bonus (no payment).",now)
            return {"result":"bonus_activated","expires_at":iso(expiration),"payment":False}
        fail(400,"INVALID_INPUT","Unsupported action type.")
