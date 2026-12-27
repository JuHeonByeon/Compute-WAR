"""Contract tests use the actual H3 demo map, with isolated database/controlled clock."""
from __future__ import annotations
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4

from backend.map_service import get_map
from backend.game import GameStore,GameError

class MockClock:
    def __init__(self):self.t=1766832000.
    def __call__(self):return self.t
    def advance(self,t):self.t+=t

class GameTests(unittest.TestCase):
    def setUp(self):
        self.clock=MockClock()
        self.game=GameStore(":memory:",get_map(),self.clock)
        self.auth=self.login("aster","desktop")
    def tearDown(self):self.game.db.close()
    def login(self,faction,platform):
        token=self.game.create_session(faction,platform)["token"]
        return self.game.session("Bearer "+token)
    def action(self,typ,payload,session=None,action_id=None,version=None):
        session=session or self.auth
        state=self.game.state(session)
        return self.game.action(session,action_id or uuid4().hex,
            state["version"] if version is None else version,typ,payload)
    def state(self,session=None):return self.game.state(session or self.auth)
    def neutral_neighbor(self):
        cap=self.state()["capital_id"]
        return next(n for n in self.game.features[cap]["neighbors"] if self.game.region(n)["faction_id"] is None)
    def test_actual_map_unique(self):
        state=self.state()
        self.assertEqual(len(state["regions"]),91)
        self.assertEqual(sum(r["faction_id"] is not None for r in state["regions"]),3)
    def test_production_tick_boundary_and_backward_clock(self):
        self.clock.advance(4);self.assertEqual(self.state()["me"]["resources"]["materials"],100)
        self.clock.advance(1);self.assertEqual(self.state()["me"]["resources"]["materials"],102)
        version=self.state()["version"]
        self.clock.advance(-5);self.assertEqual(self.state()["me"]["resources"]["materials"],102)
        self.assertEqual(self.state()["version"],version)
        self.clock.advance(10);self.assertEqual(self.state()["me"]["resources"]["materials"],104)
    def test_compete_adjacent_cooldown_and_idempotency(self):
        target=self.neutral_neighbor();cap=self.state()["capital_id"]
        old=self.state();aid=uuid4().hex
        a=self.action("COMPETE",{"from_id":cap,"to_id":target},action_id=aid,version=old["version"])
        self.assertTrue(a["data"]["won"])
        self.assertEqual(self.game.region(target)["faction_id"],"aster")
        self.assertEqual(self.state()["me"]["resources"]["materials"],90)
        replay=self.action("COMPETE",{"from_id":cap,"to_id":target},action_id=aid,version=old["version"])
        self.assertEqual(a,replay)
        self.assertEqual(self.state()["me"]["resources"]["materials"],90)
        with self.assertRaises(GameError) as e:self.action("BUILD",{"region_id":target},action_id=aid)
        self.assertEqual(e.exception.code,"IDEMPOTENCY_CONFLICT")
        other=next(n for n in self.game.features[cap]["neighbors"] if n!=target and self.game.region(n)["faction_id"] is None)
        with self.assertRaises(GameError) as e:self.action("COMPETE",{"from_id":cap,"to_id":other})
        self.assertEqual(e.exception.code,"COOLDOWN")
    def test_nonadjacent_and_other_faction_build_no_charge(self):
        cap=self.state()["capital_id"];others=self.game.spawns["novaris"]
        with self.assertRaises(GameError) as e:self.action("COMPETE",{"from_id":cap,"to_id":others})
        self.assertEqual(e.exception.code,"NOT_ADJACENT")
        with self.assertRaises(GameError) as e:self.action("BUILD",{"region_id":others})
        self.assertEqual(e.exception.code,"FORBIDDEN")
        self.assertEqual(self.state()["me"]["resources"]["materials"],100)
    def test_build_research_free_mock_and_capacity_caps(self):
        cap=self.state()["capital_id"]
        self.action("BUILD",{"region_id":cap});self.action("RESEARCH",{"region_id":cap})
        self.assertEqual(self.state()["me"]["research_level"],0)
        self.clock.advance(10)
        self.assertEqual(self.state()["me"]["research_level"],1)
        self.action("FREE_BOOST",{})
        boosted=self.state()["me"]["power"]
        self.action("MOCK_BOOST",{})
        self.assertEqual(self.state()["me"]["power"],boosted)
        self.game.update_capacity(self.auth["player_id"],"TEST",10)
        self.assertEqual(self.state()["me"]["compute_bonus"],0.5)
        mobile=self.login("vesper","mobile")
        self.game.update_capacity(mobile["player_id"],"TEST",10)
        self.assertEqual(self.state(mobile)["me"]["compute_bonus"],0.1)
        self.assertGreater(self.state()["me"]["power"],self.state(mobile)["me"]["power"])
        self.clock.advance(121)
        self.assertEqual(self.state()["me"]["paid_bonus"],0)
        self.assertEqual(self.state()["me"]["free_bonus"],0)
    def test_independence_support_and_protection(self):
        target=self.neutral_neighbor()
        self.action("INDEPENDENCE_PROPOSE",{"region_id":target})
        petition=self.state()["petition"]["id"]
        self.assertEqual(self.state()["petition"]["supports"],2)
        self.action("INDEPENDENCE_SUPPORT",{"petition_id":petition})
        with self.assertRaises(GameError) as e:self.action("INDEPENDENCE_SUPPORT",{"petition_id":petition})
        self.assertEqual(e.exception.code,"DUPLICATE_SUPPORT")
        ally=self.login("aster","desktop")
        with self.assertRaises(GameError) as e:self.action("INDEPENDENCE_FINALIZE",{"petition_id":petition},session=ally)
        self.assertEqual(e.exception.code,"FORBIDDEN")
        self.action("INDEPENDENCE_FINALIZE",{"petition_id":petition})
        self.assertEqual(self.state()["me"]["faction_id"],"aurora")
        self.assertEqual(self.state()["capital_id"],target)
        origin=self.state(ally)["capital_id"]
        with self.assertRaises(GameError) as e:self.action("COMPETE",{"from_id":origin,"to_id":target},session=ally)
        self.assertEqual(e.exception.code,"PROTECTED_REGION")
    def test_stale_two_sessions(self):
        a=self.state()["version"]; b=self.login("novaris","mobile")
        with self.assertRaises(GameError) as e:self.action("BUILD",{"region_id":self.state()["capital_id"]},version=a)
        self.assertEqual(e.exception.code,"STALE_VERSION")
        self.assertEqual(self.state(b)["me"]["faction_id"],"novaris")
    def test_finished_and_logout(self):
        self.clock.advance(901)
        self.assertEqual(self.state()["season"]["status"],"finished")
        with self.assertRaises(GameError) as e:self.action("BUILD",{"region_id":self.state()["capital_id"]})
        self.assertEqual(e.exception.code,"GAME_FINISHED")
        self.game.logout(self.auth)
        self.assertIsNotNone(self.game.db.execute("SELECT revoked_at FROM sessions WHERE id=?",(self.auth["id"],)).fetchone()[0])

class RestartTests(unittest.TestCase):
    def test_restart_same_owner_and_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.sqlite3"
            clock=MockClock()
            game=GameStore(path,get_map(),clock)
            token=game.create_session("aster","desktop")["token"]
            sess=game.session("Bearer "+token)
            old=game.state(sess)
            neighbor=game.features[old["capital_id"]]["neighbors"][0]
            action_id=uuid4().hex
            body={"from_id":old["capital_id"],"to_id":neighbor}
            res=game.action(sess,action_id,old["version"],"COMPETE",body)
            game.db.close()
            clock.advance(5)
            game=GameStore(path,get_map(),clock)
            try:
                sess=game.session("Bearer "+token)
                current=game.state(sess)
                self.assertEqual(game.region(neighbor)["faction_id"],"aster")
                self.assertEqual(current["me"]["resources"]["materials"],92)
                self.assertEqual(game.action(sess,action_id,old["version"],"COMPETE",body),res)
            finally:game.db.close()

class ExpansionTests(unittest.TestCase):
    def test_progressive_map_expansion_restart_and_adjacency(self):
        # Actual gameplay actions, no direct manipulation of owned-count.
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"expansion.sqlite3"
            clock=MockClock()
            game=GameStore(path,get_map(),clock)
            token=game.create_session("aster","desktop")["token"]
            sess=game.session("Bearer "+token)
            def action(typ,payload):
                return game.action(sess,uuid4().hex,game.state(sess)["version"],typ,payload)
            cap=game.state(sess)["capital_id"]
            initial_ids=set(game.features)
            next_ring=set(f["id"] for f in get_map(radius=6)["features"])-initial_ids
            locked=sorted(next_ring)[0]
            with self.assertRaises(GameError) as exc:
                action("COMPETE",{"from_id":cap,"to_id":locked})
            self.assertEqual(exc.exception.code,"REGION_NOT_FOUND")
            action("BUILD",{"region_id":cap});action("BUILD",{"region_id":cap})
            milestones={7:(6,127),19:(8,217),37:(10,331)}
            unlocked=[]
            for _ in range(36):
                while True:
                    state=game.state(sess)
                    resources=state["me"]["resources"]
                    if resources["materials"]>=10 and resources["energy"]>=15:break
                    clock.advance(5)
                owned={r["id"] for r in state["regions"] if r["faction_id"]=="aster"}
                edge=next((a,b) for a in sorted(owned) for b in game.features[a]["neighbors"] if game.region(b)["faction_id"] is None)
                before=set(game.features)
                result=action("COMPETE",{"from_id":edge[0],"to_id":edge[1]})
                self.assertTrue(result["data"]["won"])
                total=len(owned)+1
                if total in milestones:
                    radius,count=milestones[total]
                    state=game.state(sess)
                    self.assertEqual(state["map_radius"],radius)
                    self.assertEqual(len(state["regions"]),count)
                    self.assertEqual(len(game.geo["features"]),count)
                    self.assertEqual(result["data"]["expansion"]["total_cell_count"],count)
                    self.assertTrue(all(game.region(rid)["faction_id"] is None for rid in set(game.features)-before))
                    self.assertTrue(initial_ids.issubset(game.features))
                    unlocked.append(total)
                    # New geometry visible, but distant newly unlocked cell is not attackable from capital.
                    far=next(r for r in sorted(set(game.features)-before) if r not in game.features[cap]["neighbors"])
                    with self.assertRaises(GameError) as exc:
                        action("COMPETE",{"from_id":cap,"to_id":far})
                    self.assertEqual(exc.exception.code,"NOT_ADJACENT")
                else:self.assertFalse("expansion" in result["data"])
                clock.advance(10)
            self.assertEqual(unlocked,[7,19,37])
            self.assertFalse(game.finished())
            game.db.close()
            game=GameStore(path,get_map(),clock)
            try:
                sess=game.session("Bearer "+token)
                state=game.state(sess)
                self.assertEqual(state["expansion_stage"],3)
                self.assertEqual(len(state["regions"]),331)
                self.assertEqual(len(game.geo["features"]),331)
                self.assertEqual(sum(r["faction_id"]=="aster" for r in state["regions"]),37)
                self.assertEqual(state["map_radius"],10)
            finally:game.db.close()

    def test_migrate_old_map_hash_without_area_metadata(self):
        # Simulate prior release fingerprint, confirm exact ID set remains intact.
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"legacy.sqlite3"
            clock=MockClock()
            game=GameStore(path,get_map(),clock)
            token=game.create_session("aster","desktop")["token"]
            game.db.execute("UPDATE game_meta SET map_hash=?, expanded_map_hash=NULL WHERE id=1",(game.legacy_map_hash,))
            game.db.close()
            game=GameStore(path,get_map(),clock)
            try:
                self.assertEqual(game.map_radius,5)
                self.assertEqual(len(game.state(game.session("Bearer "+token))["regions"]),91)
                self.assertEqual(game.db.execute("SELECT map_hash FROM game_meta WHERE id=1").fetchone()[0],game.map_hash)
            finally:game.db.close()

class APIContractTests(unittest.TestCase):
    def test_actual_fastapi_entrypoint(self):
        from fastapi.testclient import TestClient
        from backend.main import app
        old=os.environ.get("CW_DATABASE")
        os.environ["CW_DATABASE"]=":memory:"
        try:
            with TestClient(app,base_url="http://localhost") as c:
                self.assertEqual(c.get("/api/v1/health").status_code,200)
                self.assertEqual(c.get("/api/v1/map").status_code,200)
                self.assertEqual(c.get("/api/v1/state").status_code,401)
                self.assertEqual(c.post("/api/v1/session",json={"faction_id":"aster","platform":"mobile","extra":"x"}).status_code,400)
                self.assertEqual(c.post("/api/v1/session",headers={"Origin":"https://example.com"},json={"faction_id":"aster","platform":"mobile"}).status_code,403)
                first=c.post("/api/v1/session",json={"faction_id":"aster","platform":"mobile"}).json()
                h={"Authorization":"Bearer "+first["token"]}
                self.assertEqual(c.get("/api/v1/state",headers=h).json()["me"]["platform"],"mobile")
                self.assertEqual(c.get("/api/v1/compute/status",headers=h).status_code,200)
                self.assertEqual(c.post("/api/v1/logout",headers=h).status_code,200)
                self.assertEqual(c.get("/api/v1/state",headers=h).status_code,401)
                self.assertEqual(c.get("/api/v1/compute/status",headers=h).status_code,401)
        finally:
            if old is None:os.environ.pop("CW_DATABASE",None)
            else:os.environ["CW_DATABASE"]=old

if __name__=="__main__":unittest.main()
