"""Private v4 city federation game. Real coordinates, fictional game ownership only."""
from __future__ import annotations
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path
import secrets
import sqlite3
import time
from typing import Callable

from .game import GameError, fail, iso, require_fields
from .city_map import CITY_DEFS, get_city_map
from .city_units import init_units, advance_units, ready_power, unit_state, handle_unit_action

BASE_SLOTS=7
MAX_SLOTS=37
RADII=(5,6,8,10)
TOKEN_SECONDS=8*3600
ALLIANCES={"aster":("Aster","#38B8AD"),"novaris":("Novaris","#D2A25F"),"vesper":("Vesper","#8C81D7")}
CORE_ACTIONS={"CLAIM","BUILD","RESEARCH","MOCK_SLOT","INVITE_CLAIM","COIN_REDEEM"}
STARTER_COINS=10
REDEEM_COIN_COST=5
REDEEM_MATERIALS=10

def digest(geo:dict)->str:
    return hashlib.sha256(json.dumps(geo,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()

class CityStore:
    def __init__(self,path: str|Path,clock:Callable[[],float]=time.time):
        self.clock=clock
        self.db=sqlite3.connect(str(path),isolation_level=None,check_same_thread=False)
        self.db.row_factory=sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self._cache={}
        try:
            self._init_schema()
            from .city_governance import init_governance
            init_governance(self.db)
            init_units(self.db)
        except BaseException:
            self.db.close()
            raise

    @contextmanager
    def transaction(self):
        entered=not self.db.in_transaction
        if entered:self.db.execute("BEGIN IMMEDIATE")
        try:yield
        except BaseException:
            if entered:self.db.rollback()
            raise
        else:
            if entered:self.db.commit()

    def _init_schema(self):
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS alliances(id TEXT PRIMARY KEY,name TEXT NOT NULL,color TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS cities(
            id TEXT PRIMARY KEY,name TEXT NOT NULL,alliance_id TEXT NOT NULL REFERENCES alliances(id),
            radius INTEGER NOT NULL CHECK(radius IN(5,6,8,10)),longitude REAL NOT NULL,latitude REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS players(
            id TEXT PRIMARY KEY,alias TEXT NOT NULL,city_id TEXT NOT NULL REFERENCES cities(id),
            platform TEXT NOT NULL CHECK(platform IN('desktop','mobile')),
            food INTEGER NOT NULL CHECK(food BETWEEN 0 AND 500),materials INTEGER NOT NULL CHECK(materials BETWEEN 0 AND 500),
            energy INTEGER NOT NULL CHECK(energy BETWEEN 0 AND 500),research_level INTEGER NOT NULL DEFAULT 0 CHECK(research_level BETWEEN 0 AND 3),
            slot_limit INTEGER NOT NULL DEFAULT 7 CHECK(slot_limit BETWEEN 7 AND 37),
            coins INTEGER NOT NULL DEFAULT 10 CHECK(coins>=0),
            capacity_tier TEXT NOT NULL DEFAULT 'BASE',compute_bonus REAL NOT NULL DEFAULT 0 CHECK(compute_bonus BETWEEN 0 AND .5),
            invite_code TEXT UNIQUE NOT NULL,inviter_id TEXT REFERENCES players(id),
            joined_at REAL NOT NULL,last_active_at REAL NOT NULL,activity_count INTEGER NOT NULL DEFAULT 0,
            capital_id TEXT NOT NULL REFERENCES regions(id),last_tick REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS regions(
            id TEXT PRIMARY KEY,city_id TEXT NOT NULL REFERENCES cities(id),owner_id TEXT REFERENCES players(id),
            level INTEGER NOT NULL DEFAULT 1 CHECK(level BETWEEN 1 AND 3),protected_until REAL);
        CREATE INDEX IF NOT EXISTS regions_city_owner ON regions(city_id,owner_id);
        CREATE INDEX IF NOT EXISTS players_city ON players(city_id);
        CREATE TABLE IF NOT EXISTS sessions(
            id TEXT PRIMARY KEY,player_id TEXT NOT NULL REFERENCES players(id),token_hash TEXT UNIQUE NOT NULL,
            expires_at REAL NOT NULL,revoked_at REAL,
            client_scope TEXT NOT NULL DEFAULT 'web' CHECK(client_scope IN ('web','android')));
        CREATE TABLE IF NOT EXISTS game_meta(
            id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL DEFAULT 0,last_now REAL NOT NULL,map_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,type TEXT NOT NULL,message TEXT NOT NULL,time REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS actions(
            session_id TEXT NOT NULL REFERENCES sessions(id),action_id TEXT NOT NULL,request_hash TEXT NOT NULL,
            response_json TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(session_id,action_id));
        CREATE TABLE IF NOT EXISTS invite_rewards(
            invitee_id TEXT PRIMARY KEY REFERENCES players(id),inviter_id TEXT NOT NULL REFERENCES players(id),claimed_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS coin_ledger(
            id INTEGER PRIMARY KEY AUTOINCREMENT,player_id TEXT NOT NULL REFERENCES players(id),
            delta INTEGER NOT NULL CHECK(delta<>0),balance INTEGER NOT NULL CHECK(balance>=0),
            reason TEXT NOT NULL,entry_key TEXT NOT NULL,time REAL NOT NULL,UNIQUE(player_id,entry_key));
        CREATE INDEX IF NOT EXISTS coin_ledger_owner ON coin_ledger(player_id,id);
        """)
        with self.transaction():
            # Existing v4 accounts receive the same starter balance once; history
            # before this module is not invented or retroactively rewarded.
            columns={r["name"] for r in self.db.execute("PRAGMA table_info(players)")}
            if "coins" not in columns:
                self.db.execute("ALTER TABLE players ADD COLUMN coins INTEGER NOT NULL DEFAULT 10 CHECK(coins>=0)")
                self.db.execute("INSERT INTO coin_ledger(player_id,delta,balance,reason,entry_key,time) SELECT id,10,10,'STARTER_MIGRATION','starter',? FROM players",(float(self.clock()),))
            session_columns={r["name"] for r in self.db.execute("PRAGMA table_info(sessions)")}
            if "client_scope" not in session_columns:
                # Pre-Play tokens are browser-scoped; marker-bearing app requests
                # cannot reclassify them or reuse them in Android mode.
                self.db.execute("ALTER TABLE sessions ADD COLUMN client_scope TEXT NOT NULL DEFAULT 'web' CHECK(client_scope IN ('web','android'))")
            meta=self.db.execute("SELECT * FROM game_meta WHERE id=1").fetchone()
            if meta:
                geo,features=self._map_for(self.radii)
                if digest(geo)!=meta["map_hash"] or set(features)!={row[0] for row in self.db.execute("SELECT id FROM regions")}:
                    raise RuntimeError("Persisted city map differs from seed. Use a separate database; no automatic deletion.")
                return
            self.db.executemany("INSERT INTO alliances VALUES(?,?,?)",[(k,*v) for k,v in ALLIANCES.items()])
            self.db.executemany("INSERT INTO cities VALUES(?,?,?,5,?,?)",[(c["id"],c["name"],c["alliance_id"],*c["center"]) for c in CITY_DEFS.values()])
            geo,features=self._map_for(self.radii)
            self.db.execute("INSERT INTO game_meta(id,last_now,map_hash) VALUES(1,?,?)",(float(self.clock()),digest(geo)))
            self.db.executemany("INSERT INTO regions(id,city_id) VALUES(?,?)",[(rid,f["city_id"]) for rid,f in features.items()])

    @property
    def radii(self)->dict:
        return {r["id"]:r["radius"] for r in self.db.execute("SELECT id,radius FROM cities ORDER BY id")}

    def _map_for(self,radii:dict):
        if set(radii)!=set(CITY_DEFS) or any(r not in RADII for r in radii.values()):
            raise RuntimeError("Invalid persisted map radii.")
        key=tuple(sorted(radii.items()))
        if key in self._cache:return self._cache[key]
        geo=get_city_map(radii)
        features={f["properties"]["id"]:f["properties"] for f in geo["features"]}
        expected=sum(1+3*r*(r+1) for r in radii.values())
        if len(geo["features"])!=len(features) or len(features)!=expected or expected>993:
            raise RuntimeError("Unexpected city map size.")
        for rid,props in features.items():
            if props["city_id"] not in CITY_DEFS or rid in props["neighbors"] or len(props["neighbors"])>6 or len(set(props["neighbors"]))!=len(props["neighbors"]):
                raise RuntimeError("Invalid city map metadata.")
            for n in props["neighbors"]:
                if n not in features or features[n]["city_id"]!=props["city_id"] or rid not in features[n]["neighbors"]:
                    raise RuntimeError("Invalid city adjacency.")
        self._cache[key]=(geo,features)
        return geo,features

    @property
    def geo(self):return self._map_for(self.radii)[0]
    @property
    def features(self):return self._map_for(self.radii)[1]

    def now(self)->float:
        last=self.db.execute("SELECT last_now FROM game_meta WHERE id=1").fetchone()
        return max(float(self.clock()),float(last[0]) if last else 0.)

    def version(self)->int:
        return int(self.db.execute("SELECT version FROM game_meta WHERE id=1").fetchone()[0])
    def bump(self)->int:
        self.db.execute("UPDATE game_meta SET version=version+1,last_now=? WHERE id=1",(self.now(),))
        return self.version()
    def event(self,typ:str,message:str,now:float):
        self.db.execute("INSERT INTO events(type,message,time) VALUES(?,?,?)",(typ,message,now))

    def tick(self):
        now=self.now()
        with self.transaction():
            changed=False
            for p in self.db.execute("SELECT p.id,p.last_tick,COALESCE(r.level,1) AS level FROM players p LEFT JOIN regions r ON r.id=p.capital_id").fetchall():
                ticks=max(0,int((now-p["last_tick"])/5))
                if not ticks:continue
                self.db.execute("UPDATE players SET food=min(500,food+?),materials=min(500,materials+?),energy=min(500,energy+?),last_tick=last_tick+? WHERE id=?",
                    ((p["level"]+1)*ticks,(p["level"]+1)*ticks,p["level"]*ticks,5*ticks,p["id"]))
                changed=True
            if advance_units(self.db,now):changed=True
            # Persist observed server clock even when no tick; no 5-second rollback allowance.
            self.db.execute("UPDATE game_meta SET last_now=? WHERE id=1",(now,))
            if changed:self.bump()

    def player(self,pid):
        row=self.db.execute("SELECT * FROM players WHERE id=?",(pid,)).fetchone()
        if not row:fail(401,"SESSION_REQUIRED","A valid session is required.")
        return row
    def region(self,rid):
        row=self.db.execute("SELECT * FROM regions WHERE id=?",(rid,)).fetchone()
        if not row:fail(404,"REGION_NOT_FOUND","Unknown local city territory.")
        return row
    def city(self,cid):
        row=self.db.execute("SELECT * FROM cities WHERE id=?",(cid,)).fetchone()
        if not row:fail(404,"CITY_NOT_FOUND","Unknown demo city.")
        return row
    def owned(self,pid)->int:
        return self.db.execute("SELECT COUNT(*) FROM regions WHERE owner_id=?",(pid,)).fetchone()[0]

    def city_counts(self,cid):
        return tuple(self.db.execute("SELECT COUNT(owner_id),COUNT(*) FROM regions WHERE city_id=?",(cid,)).fetchone())

    def expand_city(self,cid,now)->dict|None:
        old_radii=self.radii
        old_radius=old_radii[cid]
        if old_radius==RADII[-1]:return None
        new_radii={**old_radii,cid:RADII[RADII.index(old_radius)+1]}
        old_geo,old_features=self._map_for(old_radii)
        geo,features=self._map_for(new_radii)
        before={f["id"]:f for f in old_geo["features"]}
        after={f["id"]:f for f in geo["features"]}
        if not set(before).issubset(after):raise RuntimeError("Expansion removed cells.")
        for rid,f in before.items():
            updated=after[rid]
            p,q=f["properties"].copy(),updated["properties"].copy()
            old_edges=set(p.pop("neighbors"));new_edges=set(q.pop("neighbors"))
            if f["geometry"]!=updated["geometry"] or p!=q or not old_edges.issubset(new_edges) or (new_edges-old_edges)&set(before):
                raise RuntimeError("Expansion altered existing cell metadata.")
        new=set(features)-set(old_features)
        if any(features[r]["city_id"]!=cid for r in new):raise RuntimeError("Expansion touched an unrelated city.")
        self.db.executemany("INSERT INTO regions(id,city_id) VALUES(?,?)",[(rid,cid) for rid in sorted(new)])
        self.db.execute("UPDATE cities SET radius=? WHERE id=?",(new_radii[cid],cid))
        self.db.execute("UPDATE game_meta SET map_hash=? WHERE id=1",(digest(geo),))
        self.event("MAP_EXPANDED",f"{self.city(cid)['name']} local game area gained {len(new)} neutral cells.",now)
        return {"city_id":cid,"radius":new_radii[cid],"new_cells":len(new)}

    def ensure_resident_space(self,cid,now):
        used,total=self.city_counts(cid)
        if used+1>=math.ceil(.8*total) and self.city(cid)["radius"]<RADII[-1]:
            self.expand_city(cid,now)
        if not self.db.execute("SELECT 1 FROM regions WHERE city_id=? AND owner_id IS NULL",(cid,)).fetchone():
            if not self.expand_city(cid,now):fail(409,"CITY_FULL","This local city has no new resident slots.")

    def create_session(self,city_id,platform,invite_code=None,client_scope="web"):
        if city_id not in CITY_DEFS or platform not in ("desktop","mobile") or client_scope not in ("web","android"):
            fail(400,"INVALID_INPUT","Choose a supported city and device profile.")
        if client_scope=="android" and platform!="mobile":
            fail(400,"ANDROID_MOBILE_REQUIRED","Android game sessions must use the mobile profile.")
        self.tick()
        with self.transaction():
            now=self.now()
            if self.db.execute("SELECT COUNT(*) FROM players").fetchone()[0]>=993:
                fail(429,"DEMO_LIMIT","Local demo resident limit reached.")
            inviter=None
            if invite_code is not None and invite_code.strip():
                inviter=self.db.execute("SELECT id FROM players WHERE invite_code=?",(invite_code.strip().upper(),)).fetchone()
                if not inviter:fail(400,"INVALID_INVITE","Invitation code is invalid.")
            self.ensure_resident_space(city_id,now)
            available={r[0] for r in self.db.execute("SELECT id FROM regions WHERE city_id=? AND owner_id IS NULL",(city_id,))}
            # Stable map order: public city center first, then nearest available cell.
            cap=next((rid for rid,p in self.features.items() if rid in available and p["claimable"]),None)
            if cap is None:fail(409,"CITY_FULL","No claimable resident cell is left in this city.")
            pid="p_"+secrets.token_hex(10)
            sid="s_"+secrets.token_hex(10)
            token=secrets.token_urlsafe(32)
            code=secrets.token_hex(5).upper()
            alias=f"Resident {self.db.execute('SELECT COUNT(*)+1 FROM players').fetchone()[0]:03}"
            self.db.execute("""INSERT INTO players(id,alias,city_id,platform,food,materials,energy,invite_code,inviter_id,joined_at,last_active_at,capital_id,last_tick)
                VALUES(?,?,?,?,120,100,80,?,?,?,?,?,?)""",(pid,alias,city_id,platform,code,None if inviter is None else inviter["id"],now,now,cap,now))
            self.db.execute("UPDATE regions SET owner_id=? WHERE id=? AND owner_id IS NULL",(pid,cap))
            self.db.execute("INSERT INTO coin_ledger(player_id,delta,balance,reason,entry_key,time) VALUES(?,?,?,?,?,?)",(pid,STARTER_COINS,STARTER_COINS,"STARTER","starter",now))
            self.db.execute("INSERT INTO sessions(id,player_id,token_hash,expires_at,client_scope) VALUES(?,?,?,?,?)",(sid,pid,hashlib.sha256(token.encode()).hexdigest(),now+TOKEN_SECONDS,client_scope))
            self.event("JOIN",f"{alias} joined {self.city(city_id)['name']} and gained one personal hex.",now)
            self.bump()
            return {"token":token,"player_id":pid,"alias":alias,"city_id":city_id,"expires_at":iso(now+TOKEN_SECONDS),"client_scope":client_scope}

    def session(self,bearer):
        if not bearer or not bearer.startswith("Bearer ") or len(bearer)>256:fail(401,"SESSION_REQUIRED","A valid session is required.")
        row=self.db.execute("""SELECT s.id,s.player_id,p.platform,s.client_scope FROM sessions s JOIN players p ON p.id=s.player_id
            WHERE token_hash=? AND revoked_at IS NULL AND expires_at>?""",(hashlib.sha256(bearer[7:].encode()).hexdigest(),self.now())).fetchone()
        if not row:fail(401,"SESSION_REQUIRED","A valid session is required.")
        return dict(row)

    def logout(self,session):
        with self.transaction():
            self.db.execute("UPDATE sessions SET revoked_at=? WHERE id=?",(self.now(),session["id"]))
            self.bump()

    def update_capacity(self,player_id,tier,bonus,connection=None):
        if connection is not None and connection is not self.db:raise RuntimeError("Capacity update must share game transaction.")
        if not isinstance(tier,str) or not 1<=len(tier)<=40 or not all(c.isalnum() or c in "_-" for c in tier):fail(400,"INVALID_INPUT","Invalid capacity tier.")
        if not isinstance(bonus,(float,int)) or isinstance(bonus,bool) or not math.isfinite(bonus):fail(400,"INVALID_INPUT","Invalid capacity bonus.")
        with self.transaction():
            p=self.player(player_id)
            if self.db.execute("SELECT 1 FROM sessions WHERE player_id=? AND client_scope='android'",(player_id,)).fetchone():
                fail(403,"ANDROID_COMPUTE_DISABLED","Compute tests are disabled for Android sessions.")
            bonus=max(0.,min(.1 if p["platform"]=="mobile" else .5,float(bonus)))
            if (p["capacity_tier"],p["compute_bonus"])==(tier,bonus):return
            self.db.execute("UPDATE players SET capacity_tier=?,compute_bonus=? WHERE id=?",(tier,bonus,player_id))
            self.bump()

    def player_power(self,pid)->int:
        p=self.player(pid)
        bonus=max(0.,min(.1 if p["platform"]=="mobile" else .5,p["compute_bonus"]))
        return math.floor((100+25*math.log(max(1,self.owned(pid))))*(1+.03*p["research_level"])*(1+bonus))+ready_power(self.db,pid)

    def city_power(self,cid)->int:
        return sum(self.player_power(row[0]) for row in self.db.execute("SELECT id FROM players WHERE city_id=?",(cid,)).fetchall())

    def qualified_invites(self,pid,now,unclaimed=True):
        clause="AND NOT EXISTS(SELECT 1 FROM invite_rewards r WHERE r.invitee_id=p.id)" if unclaimed else ""
        # Qualifying observed gameplay actions are tracked, not device fingerprint.
        return self.db.execute(f"SELECT p.id FROM players p WHERE p.inviter_id=? AND p.id<>? AND p.activity_count>=2 AND p.joined_at<=? {clause} ORDER BY p.joined_at,p.id",(pid,pid,now-60)).fetchall()

    def _coin_change(self,pid,delta,reason,entry_key,now):
        balance=self.player(pid)["coins"]+delta
        if balance<0:fail(409,"INSUFFICIENT_COINS","Not enough noncash game coins.")
        self.db.execute("UPDATE players SET coins=? WHERE id=?",(balance,pid))
        self.db.execute("INSERT INTO coin_ledger(player_id,delta,balance,reason,entry_key,time) VALUES(?,?,?,?,?,?)",
                        (pid,delta,balance,reason,entry_key,now))
        return balance

    def _coins_recent(self,pid):
        return [{**dict(r),"time":iso(r["time"])} for r in self.db.execute(
            "SELECT id,delta,balance,reason,time FROM coin_ledger WHERE player_id=? ORDER BY id DESC LIMIT 20",(pid,))]

    def _cp(self,pid):
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='demo_compute_cp_ledger'").fetchone():return 0
        return int(self.db.execute("SELECT COALESCE(SUM(delta),0) FROM demo_compute_cp_ledger WHERE player_id=?",(pid,)).fetchone()[0])

    def _governance(self,pid,now):
        from .city_governance import governance_state
        return governance_state(self,pid,now)

    def public_cities(self):
        # Public geography/resident counts only, not personal ownership/credentials.
        # Same seven-day term boundary as governance permission checks.
        from .city_governance import TERM_SECONDS
        term_cutoff=self.now()-TERM_SECONDS
        result=[]
        for c in self.db.execute("SELECT * FROM cities ORDER BY id").fetchall():
            used,total=self.city_counts(c["id"])
            mayor=self.db.execute("SELECT o.mayor_id,p.alias FROM gov_city_offices o JOIN players p ON p.id=o.mayor_id WHERE o.city_id=? AND o.elected_at>?",(c["id"],term_cutoff)).fetchone()
            result.append({"id":c["id"],"name":c["name"],"center":[c["longitude"],c["latitude"]],
                           "alliance_id":c["alliance_id"],"population":self.db.execute("SELECT COUNT(*) FROM players WHERE city_id=?",(c["id"],)).fetchone()[0],
                           "owned_count":used,"total_cells":total,"radius":c["radius"],"power":self.city_power(c["id"]),
                           "mayor_id":mayor["mayor_id"] if mayor else None,"mayor_alias":mayor["alias"] if mayor else None})
        return result

    def state(self,session):
        self.tick()
        now=self.now();p=self.player(session["player_id"]);current_city=self.city(p["city_id"])
        gov=self._governance(p["id"],now)
        cities=self.public_cities()
        # Governance provides current office-holder dictionaries. Keep this tolerant of empty arrays.
        mayors=gov.get("city_mayors",[])
        if isinstance(mayors,dict):
            mayors=[{"city_id":k,**(v if isinstance(v,dict) else {"mayor_id":v})} for k,v in mayors.items()]
        for city in cities:
            mayor=next((m for m in mayors if m.get("city_id")==city["id"]),None)
            if mayor:
                city["mayor_id"]=mayor.get("mayor_id") or mayor.get("player_id") or mayor.get("id")
                if city["mayor_id"]:
                    city["mayor_alias"]=mayor.get("mayor_alias") or mayor.get("alias") or self.player(city["mayor_id"])["alias"]
        reps=gov.get("alliance_representatives",[])
        if isinstance(reps,dict):reps=[{"alliance_id":k,**(v if isinstance(v,dict) else {"representative_id":v})} for k,v in reps.items()]
        alliances=[]
        for a in self.db.execute("SELECT * FROM alliances ORDER BY id").fetchall():
            own=[c for c in cities if c["alliance_id"]==a["id"]]
            rep=next((r for r in reps if r.get("alliance_id")==a["id"]),{})
            alliances.append({**dict(a),"city_count":len(own),"population":sum(c["population"] for c in own),
                              "power":sum(c["power"] for c in own),"representative_id":rep.get("representative_id") or rep.get("player_id") or rep.get("id")})
        return {
            "version":self.version(),"server_time":iso(now),
            "me":{"id":p["id"],"alias":p["alias"],"city_id":p["city_id"],"alliance_id":current_city["alliance_id"],"platform":p["platform"],"client_scope":session.get("client_scope","web"),
                  "resources":{k:p[k] for k in ("food","materials","energy")},
                  "owned_count":self.owned(p["id"]),"slot_limit":p["slot_limit"],"research_level":p["research_level"],
                  "capacity_tier":p["capacity_tier"],"compute_bonus":p["compute_bonus"],"power":self.player_power(p["id"]),
                  "units":unit_state(self.db,p["id"]),
                  "cp":self._cp(p["id"]),"coins":p["coins"],"coin_ledger":self._coins_recent(p["id"]),"invite_code":p["invite_code"],"invite_qualified_count":len(self.qualified_invites(p["id"],now)),
                  "total_invite_qualified_count":len(self.qualified_invites(p["id"],now,unclaimed=False))},
            "cities":cities,"alliances":alliances,"capital_id":p["capital_id"],
            "regions":[{**dict(r),"protected_until":iso(r["protected_until"]),"faction_id":r["alliance_id"]} for r in self.db.execute("""
                SELECT r.id,r.city_id,r.owner_id,r.level,r.protected_until,p.alias AS owner_alias,
                CASE WHEN owner_id IS NULL THEN NULL ELSE c.alliance_id END AS alliance_id FROM regions r
                JOIN cities c ON c.id=r.city_id LEFT JOIN players p ON p.id=r.owner_id ORDER BY r.id
                """)],
            "governance":gov,
            "events":[{**dict(row),"time":iso(row["time"])} for row in self.db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 50")],
        }

    def own_region(self,p,rid):
        r=self.region(rid)
        if r["owner_id"]!=p["id"]:fail(403,"FORBIDDEN","Choose your own personal hex.")
        return r
    def charge(self,p,m=0,e=0):
        if p["materials"]<m or p["energy"]<e:fail(409,"INSUFFICIENT_RESOURCES","Not enough resources.")
        self.db.execute("UPDATE players SET materials=materials-?,energy=energy-? WHERE id=?",(m,e,p["id"]))

    def action(self,session,action_id,expected_version,typ,payload):
        # App-token restriction remains in the authority layer and cannot be
        # bypassed by omitting its identifying request header.
        if typ=="MOCK_SLOT":
            row=self.db.execute("SELECT client_scope FROM sessions WHERE id=? AND player_id=?",(session["id"],session["player_id"])).fetchone()
            if row and row["client_scope"]=="android":
                fail(403,"ANDROID_MOCK_SLOT_DISABLED","Mock slot purchases are disabled for Android sessions.")
        try:request_hash=hashlib.sha256(json.dumps([expected_version,typ,payload],sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        except (TypeError,ValueError):fail(400,"INVALID_INPUT","Invalid action payload.")
        self.tick()
        with self.transaction():
            replay=self.db.execute("SELECT request_hash,response_json FROM actions WHERE session_id=? AND action_id=?",(session["id"],action_id)).fetchone()
            if replay:
                if replay["request_hash"]!=request_hash:fail(409,"IDEMPOTENCY_CONFLICT","Action identifier already used with different data.")
                return json.loads(replay["response_json"])
            if expected_version!=self.version():fail(409,"STALE_VERSION","State changed. Refresh before retrying.")
            p=self.player(session["player_id"]);now=self.now()
            if self.db.execute("SELECT COUNT(*) FROM actions WHERE session_id=? AND created>?",(session["id"],now-60)).fetchone()[0]>=60:
                fail(429,"RATE_LIMIT","Too many actions. Try again shortly.")
            if typ=="COIN_REDEEM":
                require_fields(payload,set())
                if p["coins"]<REDEEM_COIN_COST:fail(409,"INSUFFICIENT_COINS","Not enough noncash game coins.")
                if p["materials"]>500-REDEEM_MATERIALS:fail(409,"RESOURCE_CAP","Not enough room for 10 materials.")
                balance=self._coin_change(p["id"],-REDEEM_COIN_COST,"REDEEM_MATERIALS","act:"+action_id,now)
                self.db.execute("UPDATE players SET materials=materials+? WHERE id=?",(REDEEM_MATERIALS,p["id"]))
                result={"result":"redeemed_materials","coins":balance,"materials_added":REDEEM_MATERIALS,"payment":False}
            elif typ in ("UNIT_PRODUCE","UNIT_REPAIR"):
                result=handle_unit_action(self,p["id"],typ,payload,now)
            elif typ in CORE_ACTIONS:
                result=self._core_action(p,typ,payload,now)
            else:
                from .city_governance import handle_governance_action
                result=handle_governance_action(self,p["id"],typ,payload,now)
            self.db.execute("UPDATE players SET last_active_at=? WHERE id=?",(now,p["id"]))
            if typ in ("CLAIM","BUILD","RESEARCH"):
                self.db.execute("UPDATE players SET activity_count=activity_count+1 WHERE id=?",(p["id"],))
                result["coins"]=self._coin_change(p["id"],1,"REWARD_"+typ,"act:"+action_id,now)
            version=self.bump()
            res={"ok":True,"version":version,"data":{"action_type":typ,**result}}
            self.db.execute("INSERT INTO actions VALUES(?,?,?,?,?)",(session["id"],action_id,request_hash,json.dumps(res,separators=(",",":")),now))
            return res

    def _core_action(self,p,typ,params,now):
        if typ=="CLAIM":
            require_fields(params,{"from_id","to_id"})
            source=self.own_region(p,params["from_id"]);target=self.region(params["to_id"])
            if target["city_id"]!=p["city_id"] or source["city_id"]!=p["city_id"]:fail(403,"SAME_CITY_REQUIRED","Only neutral cells in your city can be claimed.")
            if target["owner_id"] is not None:fail(409,"TILE_OWNED","Another personal owner controls this cell. No personal attacks.")
            if target["id"] not in self.features[source["id"]]["neighbors"]:fail(409,"NOT_ADJACENT","Cells must share a hex border.")
            if not self.features[target["id"]]["claimable"]:fail(403,"FORBIDDEN","Cell is not claimable.")
            if self.owned(p["id"])>=p["slot_limit"]:fail(409,"SLOT_LIMIT","Personal slot limit reached.")
            used,total=self.city_counts(p["city_id"])
            if self.city(p["city_id"])["radius"]==RADII[-1] and used+1>math.floor(.8*total):
                fail(409,"NEW_RESIDENT_RESERVE","Remaining neutral cells are reserved for new residents.")
            self.charge(p,m=10,e=10)
            self.db.execute("UPDATE regions SET owner_id=? WHERE id=? AND owner_id IS NULL",(p["id"],target["id"]))
            self.event(typ,f"{p['alias']} claimed a neutral personal hex.",now)
            expansion=None
            if used+1>=math.ceil(.8*total):expansion=self.expand_city(p["city_id"],now)
            result={"result":"claimed","region_id":target["id"],"owned_count":self.owned(p["id"]),"slot_limit":p["slot_limit"]}
            if expansion:result["expansion"]=expansion
            return result
        if typ=="BUILD":
            require_fields(params,{"region_id"});r=self.own_region(p,params["region_id"])
            if r["level"]>=3:fail(409,"LEVEL_LIMIT","Maximum building level reached.")
            self.charge(p,m=30)
            self.db.execute("UPDATE regions SET level=level+1 WHERE id=?",(r["id"],))
            self.event(typ,f"{p['alias']} built a personal facility.",now)
            return {"result":"built","region_id":r["id"],"level":r["level"]+1}
        if typ=="RESEARCH":
            require_fields(params,{"region_id"});self.own_region(p,params["region_id"])
            if p["research_level"]>=3:fail(409,"LEVEL_LIMIT","Maximum research level reached.")
            self.charge(p,m=20,e=20)
            self.db.execute("UPDATE players SET research_level=research_level+1 WHERE id=?",(p["id"],))
            self.event(typ,f"{p['alias']} completed city-game research.",now)
            return {"result":"researched","research_level":p["research_level"]+1}
        if typ=="MOCK_SLOT":
            require_fields(params,set())
            if p["slot_limit"]>=MAX_SLOTS:fail(409,"SLOT_LIMIT","Maximum personal limit is 37.")
            self.db.execute("UPDATE players SET slot_limit=slot_limit+1 WHERE id=?",(p["id"],))
            self.event(typ,f"{p['alias']} unlocked one demo slot (no payment).",now)
            return {"result":"mock_slot_added","slot_limit":p["slot_limit"]+1,"payment":False}
        if typ=="INVITE_CLAIM":
            require_fields(params,set())
            available=MAX_SLOTS-p["slot_limit"]
            if available<=0:fail(409,"SLOT_LIMIT","Maximum personal limit is 37.")
            refs=self.qualified_invites(p["id"],now)[:available]
            if not refs:fail(409,"NO_QUALIFIED_INVITES","No unclaimed qualified invitation (60 seconds and 2 meaningful actions required).")
            self.db.executemany("INSERT INTO invite_rewards VALUES(?,?,?)",[(r["id"],p["id"],now) for r in refs])
            self.db.execute("UPDATE players SET slot_limit=slot_limit+? WHERE id=?",(len(refs),p["id"]))
            self.event(typ,f"{p['alias']} unlocked {len(refs)} qualified invitation slot(s).",now)
            return {"result":"invite_slots_added","granted":len(refs),"slot_limit":p["slot_limit"]+len(refs)}
        fail(400,"INVALID_INPUT","Unsupported personal action.")
