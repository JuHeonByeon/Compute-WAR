"""Actual SQLite and FastAPI tests for abstract fictional units, no purchases."""
from __future__ import annotations
import os
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

from backend.city_game import CityStore
from backend.city_units import CATALOG, COOLDOWN_SECONDS, DAMAGE_PERCENT, damage_roll
from backend.game import GameError
from backend.city_governance import GovError

class Clock:
    def __init__(self):self.t=1766832000.
    def __call__(self):return self.t
    def advance(self,seconds):self.t+=seconds

class GameUnitsTests(unittest.TestCase):
    def setUp(self):
        self.clock=Clock();self.g=CityStore(":memory:",self.clock)
        self.a=self.login("wonju")
    def tearDown(self):self.g.db.close()
    def login(self,city,platform="desktop",scope="web"):
        token=self.g.create_session(city,platform,client_scope=scope)["token"]
        return self.g.session("Bearer "+token)
    def state(self,s=None):return self.g.state(s or self.a)
    def power(self,s=None):return self.state(s)["me"]["power"]
    def units(self,s=None):return self.state(s)["me"]["units"]
    def action(self,typ,payload=None,s=None,aid=None,version=None):
        s=s or self.a
        version=self.state(s)["version"] if version is None else version
        return self.g.action(s,aid or uuid4().hex,version,typ,payload or {})
    def expect(self,code,call,kind=GameError):
        with self.assertRaises(kind) as exc:call()
        self.assertEqual(exc.exception.code,code)
    def produce(self,kind="TANK",s=None):return self.action("UNIT_PRODUCE",{"kind":kind},s)["data"]["unit_id"]
    def elect(self,s):
        eid=self.action("ELECTION_OPEN",{"scope":"city"},s)["data"]["election_id"]
        self.action("ELECTION_NOMINATE",{"election_id":eid},s)
        self.action("ELECTION_VOTE",{"election_id":eid,"candidate_id":s["player_id"]},s)
        self.action("ELECTION_FINALIZE",{"election_id":eid},s)
    def open_contest(self,defender="chuncheon"):
        self.elect(self.a)
        pid=self.action("PROPOSAL_OPEN",{"type":"CITY_CONTEST","target_id":defender})["data"]["proposal_id"]
        self.action("PROPOSAL_VOTE",{"proposal_id":pid,"approve":True})
        return self.action("PROPOSAL_FINALIZE",{"proposal_id":pid})["data"]["contest_id"]

    def test_production_resource_cost_idempotency_timers_and_scope(self):
        self.assertEqual(self.units()["occupied"],0)
        self.assertEqual(self.power(),100)
        before=self.state()["me"]["resources"]
        aid=uuid4().hex;version=self.state()["version"]
        first=self.action("UNIT_PRODUCE",{"kind":"TANK"},aid=aid,version=version)
        self.assertEqual(first,self.action("UNIT_PRODUCE",{"kind":"TANK"},aid=aid,version=version))
        self.assertEqual(self.units()["occupied"],1)
        self.assertEqual(self.units()["items"][0]["status"],"producing")
        self.assertEqual(self.power(),100)
        self.assertEqual(self.state()["me"]["resources"],{k:v-CATALOG["TANK"]["production_cost"][k] for k,v in before.items()})
        self.assertEqual((self.state()["me"]["cp"],self.state()["me"]["coins"]),(0,10))
        self.expect("IDEMPOTENCY_CONFLICT",lambda:self.action("UNIT_PRODUCE",{"kind":"AIRCRAFT"},aid=aid,version=version))
        self.expect("INVALID_UNIT_KIND",lambda:self.action("UNIT_PRODUCE",{"kind":"FREE"}))
        self.expect("INVALID_INPUT",lambda:self.action("UNIT_PRODUCE",{"kind":"TANK","coins":"20"}))
        self.clock.advance(29)
        self.assertEqual(self.units()["items"][0]["status"],"producing")
        self.clock.advance(1)
        self.assertEqual(self.units()["items"][0]["status"],"ready")
        self.assertEqual(self.power(),125)
        self.expect("UNIT_NOT_DAMAGED",lambda:self.action("UNIT_REPAIR",{"unit_id":first["data"]["unit_id"]}))
        # Android can use ordinary resources but still has no compute/cash.
        android=self.login("chuncheon","mobile","android")
        self.produce("AIRCRAFT",android)
        self.clock.advance(60)
        self.assertEqual(self.power(android),140)
        self.assertEqual(self.state(android)["me"]["cp"],0)

    def test_insufficient_resources_and_owner_only(self):
        uid=self.produce("AIRCRAFT")
        funds=self.state()["me"]["resources"].copy()
        self.expect("INSUFFICIENT_RESOURCES",lambda:self.produce("AIRCRAFT"))
        self.assertEqual(self.state()["me"]["resources"],funds)
        self.assertEqual(self.units()["occupied"],1)
        foreign=self.login("chuncheon")
        self.expect("UNIT_NOT_FOUND",lambda:self.action("UNIT_REPAIR",{"unit_id":uid},foreign))
        self.assertEqual(self.units(foreign)["items"],[])

    def test_roster_cap_real_contest_snapshot_damage_cooldown_repair(self):
        self.clock.advance(1200)  # fixture-clock opens ordinary resource cap
        ids=[self.produce("AIRCRAFT") for _ in range(5)]
        self.expect("UNIT_LIMIT",lambda:self.produce("TANK"))
        self.clock.advance(60)
        self.assertEqual(self.units()["ready_power"],150)
        self.assertEqual(self.power(),250)
        b=self.login("chuncheon")
        cid=self.open_contest()
        # Server RNG replacement only for test. Choose a reproducible seed with
        # both damage/no-damage among the four contributing units.
        ready=[r["id"] for r in self.units()["items"]]
        participating=ready[:4]
        seed=next(f"fixture-{n}" for n in range(10_000)
                  if 0<sum(damage_roll(f"fixture-{n}",cid,uid)<DAMAGE_PERCENT for uid in participating)<4)
        before=[tuple(r) for r in self.g.db.execute("SELECT id,owner_id,level FROM regions ORDER BY id")]
        with patch("backend.city_units.secrets.token_hex",return_value=seed):
            snap=self.action("CONTEST_SUPPORT",{"contest_id":cid})["data"]
        self.assertEqual((snap["power"],snap["unit_points"]),(250,150))
        self.assertEqual(self.units()["ready_power"],40)
        self.assertEqual(self.power(),140)
        self.assertEqual(sum(r["status"]=="engaged" for r in self.units()["items"]),4)
        self.expect("DUPLICATE_SUPPORT",lambda:self.action("CONTEST_SUPPORT",{"contest_id":cid}),GovError)
        self.action("CONTEST_SUPPORT",{"contest_id":cid},b)
        version=self.state()["version"];aid=uuid4().hex
        result=self.action("CONTEST_FINALIZE",{"contest_id":cid},aid=aid,version=version)
        self.assertEqual(result,self.action("CONTEST_FINALIZE",{"contest_id":cid},aid=aid,version=version))
        self.assertEqual(result["data"]["winner_city_id"],"wonju")
        self.assertEqual(result["data"]["attacker_power"],250)
        self.assertEqual(result["data"]["defender_power"],100)
        units={u["id"]:u for u in self.units()["items"]}
        damaged=[uid for uid in participating if damage_roll(seed,cid,uid)<DAMAGE_PERCENT]
        self.assertEqual(result["data"]["unit_results"]["damaged_units"],len(damaged))
        self.assertEqual(units[ready[4]]["status"],"ready")
        for uid in participating:
            self.assertEqual(units[uid]["status"],"damaged" if uid in damaged else "cooldown")
        self.assertEqual(before,[tuple(r) for r in self.g.db.execute("SELECT id,owner_id,level FROM regions ORDER BY id")])
        uid=damaged[0]
        self.expect("UNIT_COOLDOWN",lambda:self.action("UNIT_REPAIR",{"unit_id":uid}))
        self.clock.advance(COOLDOWN_SECONDS)
        units={u["id"]:u for u in self.units()["items"]}
        self.assertEqual(units[uid]["status"],"damaged")
        self.assertIsNone(units[uid]["available_at"])
        before_cost=self.state()["me"]["resources"]
        aid=uuid4().hex;version=self.state()["version"]
        work=self.action("UNIT_REPAIR",{"unit_id":uid},aid=aid,version=version)
        self.assertEqual(work,self.action("UNIT_REPAIR",{"unit_id":uid},aid=aid,version=version))
        self.assertEqual(self.state()["me"]["resources"],{k:v-CATALOG["AIRCRAFT"]["repair_cost"][k] for k,v in before_cost.items()})
        self.assertEqual(next(u for u in self.units()["items"] if u["id"]==uid)["status"],"repairing")
        self.clock.advance(CATALOG["AIRCRAFT"]["repair_seconds"]-1)
        self.assertEqual(next(u for u in self.units()["items"] if u["id"]==uid)["status"],"repairing")
        self.clock.advance(1)
        self.assertEqual(next(u for u in self.units()["items"] if u["id"]==uid)["status"],"ready")

    def test_tie_protected_no_damage_and_rejection_release(self):
        b=self.login("chuncheon")
        self.produce("TANK");self.produce("TANK",b)
        self.clock.advance(30)
        cid=self.open_contest()
        self.action("CONTEST_SUPPORT",{"contest_id":cid})
        self.action("CONTEST_SUPPORT",{"contest_id":cid},b)
        result=self.action("CONTEST_FINALIZE",{"contest_id":cid})["data"]
        self.assertEqual(result["winner_city_id"],"chuncheon")
        self.assertEqual(result["unit_results"]["damaged_units"],0)
        self.assertEqual(result["unit_results"]["cooldown_units"],2)
        self.assertEqual(self.units()["items"][0]["status"],"cooldown")
        self.assertEqual(self.units(b)["items"][0]["status"],"cooldown")
        self.clock.advance(COOLDOWN_SECONDS)
        self.assertEqual(self.units()["items"][0]["status"],"ready")
        pid=self.action("PROPOSAL_OPEN",{"type":"CITY_CONTEST","target_id":"chuncheon"})["data"]["proposal_id"]
        self.action("PROPOSAL_VOTE",{"proposal_id":pid,"approve":True})
        cid=self.action("PROPOSAL_FINALIZE",{"proposal_id":pid})["data"]["contest_id"]
        self.action("CONTEST_SUPPORT",{"contest_id":cid})
        # Simulate stale affiliation only in isolated fixture. Ordinary API
        # prohibits affiliation changes during an open contest.
        self.g.db.execute("UPDATE cities SET alliance_id='aster' WHERE id='chuncheon'")
        result=self.action("CONTEST_FINALIZE",{"contest_id":cid})["data"]
        self.assertEqual(result["status"],"rejected")
        self.assertEqual(result["unit_results"]["released_units"],1)
        self.assertEqual(self.units()["items"][0]["status"],"ready")
        self.assertEqual(self.units()["ready_power"],25)

class UnitPersistence(unittest.TestCase):
    def test_reopen_timers_and_legacy_empty_roster(self):
        clock=Clock()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"units.sqlite"
            g=CityStore(path,clock)
            token=g.create_session("wonju","desktop")["token"]
            s=g.session("Bearer "+token)
            # Simulate legacy database schema before this extension.
            for table in ("unit_contest_participation","unit_contest_seeds","game_units"):
                g.db.execute("DROP TABLE "+table)
            g.db.close()
            g=CityStore(path,clock)
            try:
                s=g.session("Bearer "+token)
                self.assertEqual(g.state(s)["me"]["units"]["occupied"],0)
                self.assertEqual(g.state(s)["me"]["coins"],10)
                version=g.state(s)["version"]
                aid=uuid4().hex
                result=g.action(s,aid,version,"UNIT_PRODUCE",{"kind":"TANK"})
                uid=result["data"]["unit_id"]
            finally:g.db.close()
            clock.advance(29)
            g=CityStore(path,clock)
            try:
                s=g.session("Bearer "+token)
                self.assertEqual(g.state(s)["me"]["units"]["items"][0]["status"],"producing")
                clock.advance(1)
                self.assertEqual(g.state(s)["me"]["units"]["items"][0]["status"],"ready")
                self.assertEqual(g.state(s)["me"]["units"]["items"][0]["id"],uid)
                self.assertEqual(g.action(s,aid,version,"UNIT_PRODUCE",{"kind":"TANK"}),result)
                self.assertEqual(g.state(s)["me"]["units"]["occupied"],1)
            finally:g.db.close()

    def test_engaged_contest_reopen_damage_and_repair_deadline(self):
        clock=Clock()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"units-contest.sqlite"
            g=CityStore(path,clock)
            a_token=g.create_session("wonju","desktop")["token"]
            b_token=g.create_session("chuncheon","mobile")["token"]
            def a():return g.session("Bearer "+a_token)
            def b():return g.session("Bearer "+b_token)
            def action(typ,payload,s=None):
                s=s or a()
                return g.action(s,uuid4().hex,g.state(s)["version"],typ,payload)["data"]
            uid=action("UNIT_PRODUCE",{"kind":"TANK"})["unit_id"]
            clock.advance(30)
            eid=action("ELECTION_OPEN",{"scope":"city"})["election_id"]
            action("ELECTION_NOMINATE",{"election_id":eid})
            action("ELECTION_VOTE",{"election_id":eid,"candidate_id":a()["player_id"]})
            action("ELECTION_FINALIZE",{"election_id":eid})
            pid=action("PROPOSAL_OPEN",{"type":"CITY_CONTEST","target_id":"chuncheon"})["proposal_id"]
            action("PROPOSAL_VOTE",{"proposal_id":pid,"approve":True})
            cid=action("PROPOSAL_FINALIZE",{"proposal_id":pid})["contest_id"]
            seed=next(f"fixture-{i}" for i in range(1000) if damage_roll(f"fixture-{i}",cid,uid)<DAMAGE_PERCENT)
            with patch("backend.city_units.secrets.token_hex",return_value=seed):
                self.assertEqual(action("CONTEST_SUPPORT",{"contest_id":cid})["power"],125)
            g.db.close()
            g=CityStore(path,clock)
            try:
                self.assertEqual(g.state(a())["me"]["units"]["items"][0]["status"],"engaged")
                self.assertEqual(g.state(a())["me"]["power"],100)
                self.assertEqual(g.db.execute("SELECT seed FROM unit_contest_seeds WHERE contest_id=?",(cid,)).fetchone()[0],seed)
                action("CONTEST_SUPPORT",{"contest_id":cid},b())
                outcome=action("CONTEST_FINALIZE",{"contest_id":cid})
                self.assertEqual(outcome["attacker_power"],125)
                self.assertEqual(outcome["unit_results"]["damaged_units"],1)
            finally:g.db.close()
            clock.advance(COOLDOWN_SECONDS)
            g=CityStore(path,clock)
            try:
                self.assertEqual(g.state(a())["me"]["units"]["items"][0]["status"],"damaged")
                # Isolated test fixture deliberately reduces funds to exercise
                # the failed repair path; no real player database is edited.
                g.db.execute("UPDATE players SET food=0 WHERE id=?",(a()["player_id"],))
                before=g.state(a())["me"]["resources"]
                with self.assertRaises(GameError) as e:action("UNIT_REPAIR",{"unit_id":uid})
                self.assertEqual(e.exception.code,"INSUFFICIENT_RESOURCES")
                self.assertEqual(g.state(a())["me"]["resources"],before)
                self.assertEqual(g.state(a())["me"]["units"]["items"][0]["status"],"damaged")
                clock.advance(120)
                action("UNIT_REPAIR",{"unit_id":uid})
                self.assertEqual(g.state(a())["me"]["units"]["items"][0]["status"],"repairing")
            finally:g.db.close()
            clock.advance(CATALOG["TANK"]["repair_seconds"])
            g=CityStore(path,clock)
            try:
                me=g.state(a())["me"]
                self.assertEqual(me["units"]["items"][0]["status"],"ready")
                self.assertEqual(me["power"],125)
                self.assertEqual(g.db.execute("SELECT COUNT(*) FROM unit_contest_participation WHERE contest_id=? AND outcome='damaged'",(cid,)).fetchone()[0],1)
            finally:g.db.close()

class UnitAPI(unittest.TestCase):
    def test_actual_v4_android_api_and_no_compute_or_mock(self):
        from fastapi.testclient import TestClient
        from backend.city_main import app
        old=os.environ.get("CW_V4_DATABASE")
        os.environ["CW_V4_DATABASE"]=":memory:"
        try:
            with TestClient(app,base_url="http://127.0.0.1") as client:
                headers={"User-Agent":"ComputeWarAndroid/4.0"}
                created=client.post("/api/v4/session",headers=headers,json={"city_id":"wonju","platform":"mobile"}).json()
                headers["Authorization"]="Bearer "+created["token"]
                state=client.get("/api/v4/state",headers=headers).json()
                self.assertEqual(state["me"]["units"]["limit"],5)
                response=client.post("/api/v4/actions",headers=headers,json={"expected_version":state["version"],"action_id":uuid4().hex,"type":"UNIT_PRODUCE","payload":{"kind":"TANK"}})
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(client.get("/api/v4/compute/status",headers=headers).status_code,403)
                state=client.get("/api/v4/state",headers=headers).json()
                self.assertEqual(state["me"]["units"]["items"][0]["status"],"producing")
                self.assertEqual(client.post("/api/v4/actions",headers=headers,json={"expected_version":state["version"],"action_id":uuid4().hex,"type":"MOCK_SLOT","payload":{}}).status_code,403)
                self.assertEqual(client.post("/api/v4/actions",headers=headers,json={"expected_version":state["version"],"action_id":uuid4().hex,"type":"UNIT_BUY","payload":{}}).status_code,400)
        finally:
            if old is None:os.environ.pop("CW_V4_DATABASE",None)
            else:os.environ["CW_V4_DATABASE"]=old

if __name__=="__main__":unittest.main()
