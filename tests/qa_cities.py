"""Independent V4 API/SQLite integration QA; no production data or networking."""
import collections
import os
import sqlite3
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
import h3
from fastapi.testclient import TestClient
from backend.city_main import app, store

PREFIX="/api/v4"

def lcg(seed,n):
    # independent modular affine exponentiation; server's answer is never imported
    a,b,ma,mb,mod=1664525,1013904223,1,0,2**32
    while n:
        if n&1:ma,mb=(a*ma)%mod,(a*mb+b)%mod
        a,b=a*a%mod,(a*b+b)%mod
        n//=2
    return (ma*seed+mb)%mod

class CitiesQA(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="cw-cities-qa-")
        self.db=str(Path(self.tmp.name)/"test.sqlite3")
        self.env=patch.dict(os.environ,{"CW_V4_DATABASE":self.db})
        self.env.start()
        self.client=TestClient(app);self.client.__enter__()
        self.t=[store().now()]
        if hasattr(store(),"clock"): store().clock=lambda:self.t[0]
    def tearDown(self):
        self.client.__exit__(None,None,None);self.env.stop();self.tmp.cleanup()
    def advance(self,seconds):
        self.t[0]+=seconds
    def get(self,path,tok=None,**kw):
        return self.client.get(PREFIX+path,headers={"Authorization":"Bearer "+tok} if tok else {},**kw)
    def post(self,path,body,tok=None):
        return self.client.post(PREFIX+path,json=body,headers={"Authorization":"Bearer "+tok} if tok else {})
    def ok(self,r):
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def reject(self,r):
        self.assertGreaterEqual(r.status_code,400,r.text)
        self.assertLess(r.status_code,500,r.text)
        return r.json()
    def join(self,city="wonju",profile="desktop",code=None):
        body={"city_id":city,"platform":profile}
        if code is not None:body["invite_code"]=code
        return self.ok(self.post("/session",body))
    def state(self,tok): return self.ok(self.get("/state",tok))
    def payload(self,tok,typ,p):
        return {"action_id":uuid.uuid4().hex,"expected_version":self.state(tok)["version"],"type":typ,"payload":p}
    def act(self,tok,typ,p=None):
        return self.post("/actions",self.payload(tok,typ,p or {}),tok)
    def action(self,tok,typ,p=None):
        x=self.ok(self.act(tok,typ,p))
        self.assertTrue(x["ok"],x);return x["data"]
    def city(self,tok,cid):
        return next(x for x in self.state(tok)["cities"] if x["id"]==cid)
    def region(self,tok,rid):
        return next(x for x in self.state(tok)["regions"] if x["id"]==rid)
    def map(self):
        return {f["id"]:f for f in self.ok(self.get("/map"))["features"]}
    def candidates(self,tok):
        s=self.state(tok);pid=s["me"]["id"];cid=s["me"]["city_id"]
        fs=self.map();r={x["id"]:x for x in s["regions"]}
        return [(rid,n) for rid,x in r.items() if x["owner_id"]==pid and x["city_id"]==cid for n in fs[rid]["properties"]["neighbors"] if r[n]["owner_id"] is None and r[n]["city_id"]==cid and fs[n]["properties"]["claimable"]]
    def claim(self,tok):
        choices=self.candidates(tok);self.assertTrue(choices,"no legal neighboring neutral cell")
        fr,to=choices[0];self.action(tok,"CLAIM",{"from_id":fr,"to_id":to});return to
    def current_gov(self,tok,collection,id):
        return next(x for x in self.state(tok)["governance"][collection] if x["id"]==id)
    def election(self,opener,scope="city"):
        return self.action(opener,"ELECTION_OPEN",{"scope":scope})["election_id"]
    def elect_single(self,tok,scope="city"):
        eid=self.election(tok,scope)
        self.action(tok,"ELECTION_NOMINATE",{"election_id":eid})
        self.action(tok,"ELECTION_VOTE",{"election_id":eid,"candidate_id":self.state(tok)["me"]["id"]})
        self.action(tok,"ELECTION_FINALIZE",{"election_id":eid})
        return eid
    def proposal(self,tok,typ,target):
        return self.action(tok,"PROPOSAL_OPEN",{"type":typ,"target_id":target})["proposal_id"]
    def vote_proposal(self,tok,pid):
        self.action(tok,"PROPOSAL_VOTE",{"proposal_id":pid,"approve":True})
    def compute_lease(self,tok):
        c=self.ok(self.post("/compute/consent",{"accepted":True,"policy_version":"synthetic-v1"},tok))
        return self.ok(self.post("/compute/lease",{"epoch":c["epoch"]},tok))
    def compute_submit(self,tok,l,elapsed=1,result_delta=0):
        return self.post("/compute/submit",{"lease_id":l["lease_id"],"epoch":l["epoch"],"iterations":l["iterations"],"result_uint32":(lcg(l["seed"],l["iterations"])+result_delta)%2**32,"elapsed_ms":elapsed},tok)

    def test_01_map_three_real_h3_cities(self):
        self.ok(self.get("/health"))
        fs=self.map()
        groups=collections.Counter(f["properties"]["city_id"] for f in fs.values())
        self.assertEqual(groups,{"wonju":91,"chuncheon":91,"gangneung":91})
        for cid,f in fs.items():
            p=f["properties"];self.assertEqual(p["id"],cid)
            self.assertTrue(h3.is_valid_cell(cid));self.assertEqual(h3.get_resolution(cid),10)
            ring=f["geometry"]["coordinates"][0];self.assertEqual(ring[0],ring[-1])
            self.assertTrue(all(-180<=x<=180 and -90<=y<=90 for x,y in ring))
            expected={n for n in h3.grid_disk(cid,1) if n in fs and n!=cid and fs[n]["properties"]["city_id"]==p["city_id"]}
            self.assertEqual(set(p["neighbors"]),expected)
            self.assertTrue(all(cid in fs[n]["properties"]["neighbors"] for n in p["neighbors"]))
    def test_02_two_city_residents_personal_not_faction_owned(self):
        a,b=self.join(),self.join()
        sa,sb=self.state(a["token"]),self.state(b["token"])
        self.assertNotEqual(sa["me"]["id"],sb["me"]["id"])
        self.assertNotEqual(sa["capital_id"],sb["capital_id"])
        self.assertEqual(sa["me"]["owned_count"],1);self.assertEqual(sb["me"]["owned_count"],1)
        self.assertEqual(self.region(a["token"],sa["capital_id"])["owner_id"],a["player_id"])
        self.assertEqual(self.region(a["token"],sb["capital_id"])["owner_id"],b["player_id"])
        self.assertEqual(self.city(a["token"],"wonju")["population"],2)
        self.reject(self.act(a["token"],"BUILD",{"region_id":sb["capital_id"]}))
        self.reject(self.act(a["token"],"CLAIM",{"from_id":sa["capital_id"],"to_id":sb["capital_id"]}))
        self.reject(self.act(a["token"],"COMPETE",{"from_id":sa["capital_id"],"to_id":sb["capital_id"]}))
        self.assertEqual(self.get("/state").status_code,401)
        self.assertEqual(self.get("/state","bogus").status_code,401)
        self.assertEqual(self.client.get(PREFIX+"/health",headers={"host":"evil.invalid"}).status_code,403)
    def test_03_cap_seven_adjacent_and_mock_slot(self):
        a=self.join()["token"];s=self.state(a);cap=s["capital_id"]
        self.assertEqual(s["me"]["slot_limit"],7)
        fs=self.map()
        other=next(k for k,f in fs.items() if f["properties"]["city_id"]=="gangneung")
        self.reject(self.act(a,"CLAIM",{"from_id":cap,"to_id":other}))
        for _ in range(6):self.claim(a);self.advance(10)
        self.assertEqual(self.state(a)["me"]["owned_count"],7)
        fr,to=self.candidates(a)[0]
        self.reject(self.act(a,"CLAIM",{"from_id":fr,"to_id":to}))
        self.assertEqual(self.state(a)["me"]["owned_count"],7)
        body=self.payload(a,"MOCK_SLOT",{})
        m=self.ok(self.post("/actions",body,a))
        again=self.ok(self.post("/actions",body,a));self.assertEqual(m,again)
        self.assertEqual(self.state(a)["me"]["slot_limit"],8)
        self.claim(a)
        self.assertEqual(self.state(a)["me"]["owned_count"],8)
    def test_04_invite_must_qualify_and_nonduplicate(self):
        a=self.join()["token"];code=self.state(a)["me"]["invite_code"]
        b=self.join(code=code)["token"]
        # New player joined but not yet qualified; cannot get a slot now.
        self.act(a,"INVITE_CLAIM");self.assertEqual(self.state(a)["me"]["slot_limit"],7)
        self.claim(b);self.advance(10)
        self.action(b,"BUILD",{"region_id":self.state(b)["capital_id"]})
        self.act(a,"INVITE_CLAIM");self.assertEqual(self.state(a)["me"]["slot_limit"],7)
        self.advance(65)
        s=self.state(a)
        self.assertGreaterEqual(s["me"]["invite_qualified_count"],1)
        self.action(a,"INVITE_CLAIM")
        self.assertEqual(self.state(a)["me"]["slot_limit"],8)
        self.act(a,"INVITE_CLAIM")
        self.assertEqual(self.state(a)["me"]["slot_limit"],8)
    def test_05_one_citizen_one_vote_snapshot(self):
        a,b=self.join()["token"],self.join()["token"]
        self.reject(self.act(a,"PROPOSAL_OPEN",{"type":"JOIN_ALLIANCE","target_id":"novaris"}))
        e=self.election(a)
        late=self.join()["token"]
        self.action(a,"ELECTION_NOMINATE",{"election_id":e})
        self.action(b,"ELECTION_NOMINATE",{"election_id":e})
        aid=self.state(a)["me"]["id"]
        self.action(a,"ELECTION_VOTE",{"election_id":e,"candidate_id":aid})
        self.reject(self.act(a,"ELECTION_VOTE",{"election_id":e,"candidate_id":aid}))
        self.reject(self.act(late,"ELECTION_VOTE",{"election_id":e,"candidate_id":aid}))
        self.action(b,"ELECTION_VOTE",{"election_id":e,"candidate_id":aid})
        self.action(a,"ELECTION_FINALIZE",{"election_id":e})
        self.assertEqual(self.city(a,"wonju")["mayor_id"],aid)
        self.assertEqual(self.current_gov(a,"elections",e)["votes_count"],2)
    def test_06_city_join_alliance_and_same_alliance_contest_block(self):
        a,b=self.join()["token"],self.join("chuncheon")["token"]
        self.elect_single(a);self.elect_single(b)
        p=self.proposal(a,"JOIN_ALLIANCE","novaris")
        self.vote_proposal(a,p)
        self.action(a,"PROPOSAL_FINALIZE",{"proposal_id":p})
        # both cities now share alliance, neither can open contest vs other
        self.assertEqual(self.city(a,"wonju")["alliance_id"],"novaris")
        self.reject(self.act(a,"PROPOSAL_OPEN",{"type":"CITY_CONTEST","target_id":"chuncheon"}))
        self.reject(self.act(b,"PROPOSAL_OPEN",{"type":"CITY_CONTEST","target_id":"wonju"}))
        # Alliance representative election: two mayors, each a single vote.
        e=self.election(a,"alliance")
        aid=self.state(a)["me"]["id"]
        self.action(a,"ELECTION_NOMINATE",{"election_id":e})
        self.action(b,"ELECTION_NOMINATE",{"election_id":e})
        self.action(a,"ELECTION_VOTE",{"election_id":e,"candidate_id":aid})
        self.reject(self.act(a,"ELECTION_VOTE",{"election_id":e,"candidate_id":aid}))
        self.action(b,"ELECTION_VOTE",{"election_id":e,"candidate_id":aid})
        self.action(a,"ELECTION_FINALIZE",{"election_id":e})
        alliance=next(x for x in self.state(a)["alliances"] if x["id"]=="novaris")
        self.assertEqual(alliance["representative_id"],aid)
    def test_07_contest_city_affiliation_only(self):
        a,b=self.join("wonju")["token"],self.join("chuncheon","mobile")["token"]
        self.claim(a);self.advance(10)
        bcap=self.state(b)["capital_id"]
        self.action(b,"BUILD",{"region_id":bcap})
        self.elect_single(a)
        self.elect_single(b)
        baseline={r["id"]:(r["owner_id"],r["level"]) for r in self.state(a)["regions"]}
        p=self.proposal(a,"CITY_CONTEST","chuncheon")
        self.vote_proposal(a,p)
        self.action(a,"PROPOSAL_FINALIZE",{"proposal_id":p})
        contests=self.state(a)["governance"]["contests"]
        self.assertTrue(contests,contests)
        cid=contests[-1]["id"]
        self.action(a,"CONTEST_SUPPORT",{"contest_id":cid})
        self.reject(self.act(a,"CONTEST_SUPPORT",{"contest_id":cid}))
        self.action(b,"CONTEST_SUPPORT",{"contest_id":cid})
        self.action(a,"CONTEST_FINALIZE",{"contest_id":cid})
        self.assertEqual(self.city(a,"chuncheon")["alliance_id"],self.city(a,"wonju")["alliance_id"])
        after={r["id"]:(r["owner_id"],r["level"]) for r in self.state(a)["regions"]}
        self.assertEqual(baseline,after)
        self.assertEqual(self.region(b,bcap)["level"],2)
        self.assertEqual(self.region(b,bcap)["owner_id"],self.state(b)["me"]["id"])
        self.reject(self.act(a,"PROPOSAL_OPEN",{"type":"CITY_CONTEST","target_id":"chuncheon"}))
    def test_08_compute_off_optin_desktop_mobile_caps(self):
        a,b=self.join()["token"],self.join("gangneung","mobile")["token"]
        s=self.ok(self.get("/compute/status",a));self.assertFalse(s["consent"]);self.assertEqual(s["cp"],0)
        self.reject(self.post("/compute/lease",{"epoch":s["epoch"]},a))
        l=self.compute_lease(a);self.reject(self.compute_submit(b,l))
        q=self.ok(self.compute_submit(a,l));self.assertEqual(q["cp"],1)
        self.assertEqual(self.state(a)["me"]["compute_bonus"],.5)
        q=self.ok(self.compute_submit(a,l));self.assertTrue(q["duplicate"]);self.assertEqual(q["cp"],1)
        m=self.compute_lease(b);q=self.ok(self.compute_submit(b,m));self.assertEqual(q["cp"],1)
        self.assertEqual(self.state(b)["me"]["compute_bonus"],.1)
        self.assertFalse(self.ok(self.get("/compute/status",b))["consent"])
    def test_09_compute_revoke_logout_and_version_replay(self):
        a=self.join()["token"];l=self.compute_lease(a)
        self.ok(self.post("/compute/consent",{"accepted":False,"policy_version":"synthetic-v1"},a))
        self.reject(self.compute_submit(a,l))
        self.assertEqual(self.ok(self.get("/compute/status",a))["cp"],0)
        cap=self.state(a)["capital_id"]
        body=self.payload(a,"BUILD",{"region_id":cap})
        q=self.ok(self.post("/actions",body,a));self.assertEqual(self.ok(self.post("/actions",body,a)),q)
        self.reject(self.post("/actions",{**body,"action_id":uuid.uuid4().hex},a))
        self.assertEqual(self.region(a,cap)["level"],2)
        self.ok(self.post("/logout",{},a))
        self.assertEqual(self.get("/state",a).status_code,401)
        self.assertEqual(self.get("/compute/status",a).status_code,401)
    def test_10_database_restart(self):
        a=self.join()["token"];r=self.claim(a)
        self.action(a,"MOCK_SLOT")
        self.elect_single(a)
        orig=self.state(a);aid=orig["me"]["id"]
        self.client.__exit__(None,None,None)
        self.client=TestClient(app);self.client.__enter__()
        s=self.state(a)
        self.assertEqual(s["me"]["owned_count"],2)
        self.assertEqual(s["me"]["slot_limit"],8)
        self.assertEqual(self.region(a,r)["owner_id"],aid)
        self.assertEqual(self.city(a,"wonju")["mayor_id"],aid)
    def test_11_city_capacity_growth_reserve(self):
        first=self.join()["token"]
        seen={self.state(first)["capital_id"]}
        for _ in range(72):
            p=self.join()
            self.assertNotIn(self.state(p["token"])["capital_id"],seen)
            seen.add(self.state(p["token"])["capital_id"])
        s=self.state(first)
        w=self.city(first,"wonju")
        self.assertEqual(w["population"],73)
        self.assertGreaterEqual(w["total_cells"],127)
        self.assertGreaterEqual(w["total_cells"]-w["owned_count"],.2*w["total_cells"])
        self.assertEqual(self.city(first,"gangneung")["total_cells"],91)
        self.assertEqual(self.city(first,"chuncheon")["total_cells"],91)
        rs={r["id"]:r for r in s["regions"]}
        self.assertEqual(sum(r["owner_id"] is not None and r["city_id"]=="wonju" for r in rs.values()),73)
        self.assertTrue(seen<=set(rs))
    def test_12_total_slot_ceiling_and_demo_only(self):
        a=self.join()["token"]
        self.reject(self.post("/session",{"city_id":"wonju","platform":"desktop","invite_code":"NOT_A_VALID_CODE"}))
        for _ in range(30):
            r=self.action(a,"MOCK_SLOT")
            self.assertIs(r.get("payment"),False)
        self.assertEqual(self.state(a)["me"]["slot_limit"],37)
        self.reject(self.act(a,"MOCK_SLOT"))
        self.assertEqual(self.state(a)["me"]["slot_limit"],37)
        self.assertEqual(self.state(a)["me"]["owned_count"],1)
    def test_13_private_auth_material_not_shared(self):
        x,y=self.join(),self.join()
        ax,by=x["token"],y["token"]
        sa,sb=self.state(ax),self.state(by)
        self.assertNotEqual(sa["me"]["invite_code"],sb["me"]["invite_code"])
        self.assertNotIn(ax,str(sb));self.assertNotIn(by,str(sa))
        self.assertNotIn(sa["me"]["invite_code"],str(sb))
        self.assertNotIn(sb["me"]["invite_code"],str(sa))
        public=str(self.get("/cities").json())+str(self.get("/map").json())
        self.assertNotIn(ax,public);self.assertNotIn(by,public)
        self.assertNotIn(sa["me"]["invite_code"],public)
    def test_14_civic_coin_local_idempotent_and_redeem(self):
        a=self.join()["token"];s=self.state(a)
        self.assertEqual(s["me"]["coins"],10)
        cap=s["capital_id"]
        body=self.payload(a,"BUILD",{"region_id":cap})
        first=self.ok(self.post("/actions",body,a))
        self.assertEqual(self.ok(self.post("/actions",body,a)),first)
        self.assertEqual(self.state(a)["me"]["coins"],11)
        prev=self.state(a)["me"]
        result=self.action(a,"COIN_REDEEM")
        cur=self.state(a)["me"]
        self.assertEqual(cur["coins"],prev["coins"]-5)
        self.assertEqual(cur["resources"]["materials"],prev["resources"]["materials"]+10)
        self.assertEqual(cur["cp"],prev["cp"])
        self.reject(self.act(a,"COIN_REDEEM",{"amount":999}))
        self.action(a,"COIN_REDEEM")
        self.reject(self.act(a,"COIN_REDEEM"))
        self.assertEqual(self.state(a)["me"]["coins"],1)
    def test_15_seven_day_office_term_and_new_election(self):
        a=self.join()["token"];aid=self.state(a)["me"]["id"]
        self.elect_single(a);self.elect_single(a,"alliance")
        self.assertEqual(self.city(a,"wonju")["mayor_id"],aid)
        self.advance(6*24*60*60)
        b=self.join()["token"]
        self.assertEqual(self.city(b,"wonju")["mayor_id"],aid)
        self.assertEqual(next(x for x in self.state(b)["alliances"] if x["id"]=="aster")["representative_id"],aid)
        self.advance(24*60*60+1)
        c=self.join()["token"]
        self.assertIsNone(self.city(c,"wonju")["mayor_id"])
        self.assertIsNone(next(x for x in self.state(c)["alliances"] if x["id"]=="aster")["representative_id"])
        self.reject(self.act(c,"PROPOSAL_OPEN",{"type":"JOIN_ALLIANCE","target_id":"novaris"}))
        cid=self.state(c)["me"]["id"]
        self.elect_single(c)
        self.assertEqual(self.city(c,"wonju")["mayor_id"],cid)
if __name__=="__main__":unittest.main(verbosity=2)
