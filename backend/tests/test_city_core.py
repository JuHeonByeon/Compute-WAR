"""v4 local game tests, actual H3 city seed and SQLite, controlled time."""
from __future__ import annotations
import os
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from backend.city_game import CityStore
from backend.game import GameError
from backend.city_map import CITY_DEFS

class MockClock:
    def __init__(self,t=1766832000.):self.t=t
    def __call__(self):return self.t
    def advance(self,seconds):self.t+=seconds

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.clock=MockClock()
        self.store=CityStore(":memory:",self.clock)
        self.token,self.session=self.login()
    def tearDown(self):self.store.db.close()
    def login(self,city="wonju",platform="desktop",invite=None):
        r=self.store.create_session(city,platform,invite)
        return r["token"],self.store.session("Bearer "+r["token"])
    def state(self,s=None):return self.store.state(s or self.session)
    def action(self,typ,payload,s=None,aid=None,version=None):
        s=s or self.session
        return self.store.action(s,aid or uuid4().hex,self.state(s)["version"] if version is None else version,typ,payload)
    def edge(self,s=None):
        s=s or self.session
        own={r["id"] for r in self.state(s)["regions"] if r["owner_id"]==s["player_id"]}
        return next((a,b) for a in sorted(own) for b in self.store.features[a]["neighbors"] if self.store.region(b)["owner_id"] is None)
    def claim(self,s=None,aid=None,version=None):
        a,b=self.edge(s)
        return self.action("CLAIM",{"from_id":a,"to_id":b},s,aid,version)
    def test_unique_personal_tiles_and_no_attacks(self):
        _,neighbor=self.login()
        a=self.state();b=self.state(neighbor)
        self.assertEqual(len(a["regions"]),273)
        self.assertNotEqual(a["capital_id"],b["capital_id"])
        self.assertEqual(a["me"]["owned_count"],1)
        self.assertEqual(b["me"]["owned_count"],1)
        self.assertEqual(a["me"]["slot_limit"],7)
        self.assertEqual(a["me"]["power"],100)
        with self.assertRaises(GameError) as e:self.action("CLAIM",{"from_id":a["capital_id"],"to_id":b["capital_id"]})
        self.assertEqual(e.exception.code,"TILE_OWNED")
        with self.assertRaises(GameError) as e:self.action("BUILD",{"region_id":b["capital_id"]})
        self.assertEqual(e.exception.code,"FORBIDDEN")
        self.assertEqual(self.state()["me"]["resources"]["materials"],100)
    def test_adjacent_same_city_and_slot_cap(self):
        _,other=self.login("chuncheon")
        a=self.state();b=self.state(other)
        neutral=next(n for n in self.store.features[b["capital_id"]]["neighbors"] if self.store.region(n)["owner_id"] is None)
        with self.assertRaises(GameError) as e:self.action("CLAIM",{"from_id":a["capital_id"],"to_id":neutral})
        self.assertEqual(e.exception.code,"SAME_CITY_REQUIRED")
        far=next(r["id"] for r in a["regions"] if r["city_id"]=="wonju" and r["owner_id"] is None and r["id"] not in self.store.features[a["capital_id"]]["neighbors"])
        with self.assertRaises(GameError) as e:self.action("CLAIM",{"from_id":a["capital_id"],"to_id":far})
        self.assertEqual(e.exception.code,"NOT_ADJACENT")
        for _ in range(6):self.claim()
        self.assertEqual(self.state()["me"]["owned_count"],7)
        with self.assertRaises(GameError) as e:self.claim()
        self.assertEqual(e.exception.code,"SLOT_LIMIT")
        self.action("MOCK_SLOT",{})
        self.claim()
        self.assertEqual(self.state()["me"]["owned_count"],8)
        self.assertEqual(self.state()["me"]["slot_limit"],8)
    def test_invite_qualifies_distinct_two_actions_and_sixty_seconds(self):
        code=self.state()["me"]["invite_code"]
        with self.assertRaises(GameError) as e:self.login(invite="INVALID")
        self.assertEqual(e.exception.code,"INVALID_INVITE")
        _,invitee=self.login("gangneung",invite=code)
        cap=self.state(invitee)["capital_id"]
        self.action("BUILD",{"region_id":cap},invitee);self.action("BUILD",{"region_id":cap},invitee)
        with self.assertRaises(GameError) as e:self.action("INVITE_CLAIM",{})
        self.assertEqual(e.exception.code,"NO_QUALIFIED_INVITES")
        self.clock.advance(60)
        self.assertEqual(self.state()["me"]["invite_qualified_count"],1)
        self.assertEqual(self.action("INVITE_CLAIM",{})["data"]["granted"],1)
        self.assertEqual(self.state()["me"]["slot_limit"],8)
        with self.assertRaises(GameError) as e:self.action("INVITE_CLAIM",{})
        self.assertEqual(e.exception.code,"NO_QUALIFIED_INVITES")
        self.assertEqual(self.state()["me"]["invite_qualified_count"],0)
    def test_version_replay_and_tick(self):
        a,b=self.edge()
        version=self.state()["version"]; aid=uuid4().hex
        req={"from_id":a,"to_id":b}
        response=self.action("CLAIM",req,aid=aid,version=version)
        replay=self.action("CLAIM",req,aid=aid,version=version)
        self.assertEqual(response,replay)
        self.assertEqual(self.state()["me"]["owned_count"],2)
        self.assertEqual(self.state()["me"]["resources"]["energy"],70)
        self.clock.advance(5)
        self.assertEqual(self.state()["me"]["resources"]["energy"],71)
        with self.assertRaises(GameError) as e:self.action("MOCK_SLOT",{},aid=aid)
        self.assertEqual(e.exception.code,"IDEMPOTENCY_CONFLICT")
        with self.assertRaises(GameError) as e:self.action("MOCK_SLOT",{},version=version)
        self.assertEqual(e.exception.code,"STALE_VERSION")
    def test_capacity_caps_and_slot_limit_max(self):
        _,mobile=self.login("chuncheon","mobile")
        self.store.update_capacity(self.session["player_id"],"DEMO-high",10)
        self.store.update_capacity(mobile["player_id"],"DEMO-high",10)
        self.assertEqual(self.state()["me"]["power"],150)
        self.assertEqual(self.state(mobile)["me"]["power"],110)
        for _ in range(30):self.action("MOCK_SLOT",{})
        self.assertEqual(self.state()["me"]["slot_limit"],37)
        with self.assertRaises(GameError) as e:self.action("MOCK_SLOT",{})
        self.assertEqual(e.exception.code,"SLOT_LIMIT")
    def test_city_only_expansion_at_eighty_percent(self):
        start=self.store.radii.copy(); before=set(self.store.features)
        for _ in range(71):self.login("wonju")
        self.assertEqual(self.store.radii,start)
        self.login("wonju")
        self.assertEqual(self.store.radii,{"chuncheon":5,"gangneung":5,"wonju":6})
        self.assertEqual(len(self.store.features),309)
        self.assertTrue(before.issubset(self.store.features))
        self.assertTrue(all(self.store.region(r)["city_id"]=="wonju" for r in set(self.store.features)-before))
        self.assertEqual(sum(r["owner_id"] is not None for r in self.state()["regions"]),73)
    def test_max_radius_reserve_protects_new_residents(self):
        # Real session allocations, no SQL owner mutation: 264/331 occupied.
        latest=None
        for _ in range(263):
            _,latest=self.login("wonju")
        self.assertEqual(self.store.radii["wonju"],10)
        self.assertEqual(self.store.city_counts("wonju"),(264,331))
        source,dest=self.edge(latest)
        before=self.state(latest)["me"]["resources"]
        with self.assertRaises(GameError) as e:
            self.action("CLAIM",{"from_id":source,"to_id":dest},latest)
        self.assertEqual(e.exception.code,"NEW_RESIDENT_RESERVE")
        self.assertEqual(self.state(latest)["me"]["resources"],before)
        _,new_resident=self.login("wonju")
        self.assertEqual(self.store.city_counts("wonju"),(265,331))
        self.assertEqual(self.state(new_resident)["me"]["owned_count"],1)
    def test_coin_ledger_redeem_idempotency_separation_and_owner_privacy(self):
        self.assertEqual(self.state()["me"]["coins"],10)
        self.assertEqual(self.state()["me"]["coin_ledger"][0]["reason"],"STARTER")
        source,dest=self.edge()
        version=self.state()["version"];aid=uuid4().hex
        req={"from_id":source,"to_id":dest}
        first=self.action("CLAIM",req,aid=aid,version=version)
        self.assertEqual(self.action("CLAIM",req,aid=aid,version=version),first)
        self.assertEqual(self.state()["me"]["coins"],11)
        _,other=self.login("chuncheon")
        mine=self.state()["me"];theirs=self.state(other)["me"]
        self.assertEqual(theirs["coins"],10)
        self.assertEqual(len(theirs["coin_ledger"]),1)
        self.assertNotEqual(theirs["coin_ledger"][0]["id"],mine["coin_ledger"][-1]["id"])
        # No coin change from mock slots; no CP or real payment.
        self.action("MOCK_SLOT",{})
        self.assertEqual(self.state()["me"]["coins"],11)
        version=self.state()["version"];aid=uuid4().hex
        before=self.state()["me"]["resources"]["materials"]
        result=self.action("COIN_REDEEM",{},aid=aid,version=version)
        self.assertEqual(self.action("COIN_REDEEM",{},aid=aid,version=version),result)
        self.assertEqual(self.state()["me"]["coins"],6)
        self.assertEqual(self.state()["me"]["resources"]["materials"],before+10)
        self.action("COIN_REDEEM",{})
        self.assertEqual(self.state()["me"]["coins"],1)
        with self.assertRaises(GameError) as e:self.action("COIN_REDEEM",{})
        self.assertEqual(e.exception.code,"INSUFFICIENT_COINS")
        me=self.state()["me"]
        self.assertEqual(me["cp"],0)
        self.assertEqual(me["slot_limit"],8)
        self.assertEqual(sum(row["delta"] for row in me["coin_ledger"]),1)
    def test_coin_redeem_material_cap_no_debit(self):
        self.clock.advance(1000)
        self.assertEqual(self.state()["me"]["resources"]["materials"],500)
        with self.assertRaises(GameError) as e:self.action("COIN_REDEEM",{})
        self.assertEqual(e.exception.code,"RESOURCE_CAP")
        self.assertEqual(self.state()["me"]["coins"],10)
    def test_public_mayor_term_boundary(self):
        from backend.city_governance import TERM_SECONDS
        eid=self.action("ELECTION_OPEN",{"scope":"city"})["data"]["election_id"]
        self.action("ELECTION_NOMINATE",{"election_id":eid})
        self.action("ELECTION_VOTE",{"election_id":eid,"candidate_id":self.session["player_id"]})
        self.action("ELECTION_FINALIZE",{"election_id":eid})
        def public_mayor():
            return next(c["mayor_id"] for c in self.store.public_cities() if c["id"]=="wonju")
        self.assertEqual(public_mayor(),self.session["player_id"])
        self.clock.advance(TERM_SECONDS-1)
        self.assertEqual(public_mayor(),self.session["player_id"])
        self.clock.advance(1)
        self.assertIsNone(public_mayor())
        self.assertIsNone(next(c["mayor_id"] for c in self.state()["cities"] if c["id"]=="wonju"))
    def test_logout(self):
        self.store.logout(self.session)
        with self.assertRaises(GameError) as e:self.store.session("Bearer "+self.token)
        self.assertEqual(e.exception.code,"SESSION_REQUIRED")

class PersistenceTests(unittest.TestCase):
    def test_restore_expanded_map_personal_ownership_and_invite(self):
        clock=MockClock()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"test-v4.sqlite3"
            g=CityStore(path,clock)
            r=g.create_session("wonju","desktop");token=r["token"];pid=r["player_id"]
            s=g.session("Bearer "+token)
            # Claim one tile and verify owner persists, then reach actual expansion occupancy.
            cap=g.state(s)["capital_id"]
            dest=g.features[cap]["neighbors"][0]
            action_id=uuid4().hex;version=g.state(s)["version"];payload={"from_id":cap,"to_id":dest}
            result=g.action(s,action_id,version,"CLAIM",payload)
            for _ in range(71):g.create_session("wonju","mobile")
            self.assertEqual(g.radii["wonju"],6)
            g.db.close()
            g=CityStore(path,clock)
            try:
                s=g.session("Bearer "+token)
                self.assertEqual(g.radii["wonju"],6)
                self.assertEqual(g.region(dest)["owner_id"],pid)
                self.assertEqual(g.action(s,action_id,version,"CLAIM",payload),result)
                self.assertEqual(g.state(s)["me"]["owned_count"],2)
                self.assertEqual(g.state(s)["me"]["coins"],11)
                self.assertEqual(sum(r["delta"] for r in g.state(s)["me"]["coin_ledger"]),11)
            finally:g.db.close()

class APITests(unittest.TestCase):
    def test_http_entrypoint_and_compute(self):
        from fastapi.testclient import TestClient
        from backend.city_main import app
        from backend.compute import lcg_answer
        old=os.environ.get("CW_V4_DATABASE")
        os.environ["CW_V4_DATABASE"]=":memory:"
        try:
            with TestClient(app,base_url="http://localhost") as c:
                self.assertEqual(c.get("/api/v4/health").status_code,200)
                self.assertEqual(len(c.get("/api/v4/map").json()["features"]),273)
                self.assertEqual(len(c.get("/api/v4/cities").json()["cities"]),3)
                self.assertEqual(c.get("/api/v4/state").status_code,401)
                r=c.post("/api/v4/session",json={"city_id":"wonju","platform":"mobile"})
                self.assertEqual(r.status_code,200)
                headers={"Authorization":"Bearer "+r.json()["token"]}
                self.assertEqual(c.get("/api/v4/state",headers=headers).json()["me"]["power"],100)
                consent=c.post("/api/v4/compute/consent",headers=headers,json={"accepted":True,"policy_version":"synthetic-v1"}).json()
                lease=c.post("/api/v4/compute/lease",headers=headers,json={"epoch":consent["epoch"]}).json()
                body={"lease_id":lease["lease_id"],"epoch":lease["epoch"],"iterations":lease["iterations"],"result_uint32":lcg_answer(lease["seed"],lease["iterations"]),"elapsed_ms":5}
                result=c.post("/api/v4/compute/submit",headers=headers,json=body)
                self.assertEqual(result.status_code,200,result.text)
                state=c.get("/api/v4/state",headers=headers).json()
                self.assertEqual(state["me"]["power"],110)
                self.assertEqual(state["me"]["cp"],1)
                self.assertEqual(state["me"]["coins"],10)
                self.assertEqual(c.post("/api/v4/actions",headers=headers,json={"action_id":uuid4().hex,"expected_version":state["version"],"type":"COIN_REDEEM","payload":{}}).status_code,200)
                me=c.get("/api/v4/state",headers=headers).json()["me"]
                self.assertEqual((me["cp"],me["coins"]),(1,5))
                self.assertEqual(c.post("/api/v4/logout",headers=headers).status_code,200)
                self.assertEqual(c.get("/api/v4/compute/status",headers=headers).status_code,401)
        finally:
            if old is None:os.environ.pop("CW_V4_DATABASE",None)
            else:os.environ["CW_V4_DATABASE"]=old
if __name__=="__main__":unittest.main()
