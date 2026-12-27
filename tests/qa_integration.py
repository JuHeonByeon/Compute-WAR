"""Independent integration tests against the local FastAPI entry point."""
import tempfile
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import h3
from backend.main import app

PREFIX = "/api/v1"

def lcg(seed, n):
    # Independent exact affine exponentiation mod 2**32; avoids importing server implementation.
    a, b, ma, mb = 1664525, 1013904223, 1, 0
    mod = 2**32
    while n:
        if n & 1:
            ma, mb = (a*ma)%mod, (a*mb+b)%mod
        a,b = a*a%mod, (a*b+b)%mod
        n //= 2
    return (ma*seed + mb)%mod

class QAIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="cw-qa-")
        self.db = str(Path(self.tmp.name)/"test.sqlite3")
        self.env = patch.dict("os.environ", {"CW_DATABASE":self.db})
        self.env.start()
        self.client = TestClient(app)
        self.client.__enter__()
        self.map = self.get("/map").json()
        self.features = {f["id"]: f for f in self.map["features"]}
    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.env.stop()
        self.tmp.cleanup()
    def get(self, endpoint, token=None, **kwargs):
        return self.client.get(PREFIX+endpoint,headers=({"Authorization":"Bearer "+token} if token else {}),**kwargs)
    def post(self, endpoint, body, token=None, **kwargs):
        return self.client.post(PREFIX+endpoint,json=body,headers=({"Authorization":"Bearer "+token} if token else {}),**kwargs)
    def session(self, faction="aster", platform="desktop"):
        r=self.post("/session",{"faction_id":faction,"platform":platform})
        self.assertEqual(r.status_code,200,r.text)
        return r.json()["token"]
    def state(self, token):
        r=self.get("/state",token)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def action_payload(self, token, typ, payload):
        return {"action_id":uuid.uuid4().hex,"expected_version":self.state(token)["version"],"type":typ,"payload":payload}
    def action(self, token, typ, payload):
        return self.post("/actions",self.action_payload(token,typ,payload),token)
    def lease(self, token):
        c=self.post("/compute/consent",{"accepted":True,"policy_version":"synthetic-v1"},token)
        self.assertEqual(c.status_code,200,c.text)
        r=self.post("/compute/lease",{"epoch":c.json()["epoch"]},token)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def submit(self, tok, lease, elapsed=1, increment=0):
        return self.post("/compute/submit",{"lease_id":lease["lease_id"],"epoch":lease["epoch"],"iterations":lease["iterations"],"result_uint32":(lcg(lease["seed"],lease["iterations"])+increment)%2**32,"elapsed_ms":elapsed},tok)

    def test_01_map_actual_h3_geometry(self):
        self.assertEqual(self.map["type"],"FeatureCollection")
        self.assertEqual(len(self.features),91)
        for cid,f in self.features.items():
            p=f["properties"]
            self.assertEqual(cid,p["id"])
            self.assertTrue(h3.is_valid_cell(cid) and h3.get_resolution(cid)==10)
            self.assertEqual(f["geometry"]["type"],"Polygon")
            coords=f["geometry"]["coordinates"][0]
            self.assertEqual(coords[0],coords[-1])
            self.assertTrue(all(-180<=x<=180 and -90<=y<=90 for x,y in coords))
            self.assertEqual(set(p["neighbors"]),set(h3.grid_disk(cid,1)).intersection(self.features)-{cid})
            for n in p["neighbors"]:self.assertIn(cid,self.features[n]["properties"]["neighbors"])
    def test_02_session_and_origin_isolation(self):
        a,b=self.session(),self.session("novaris","mobile")
        self.assertNotEqual(self.state(a)["me"]["id"],self.state(b)["me"]["id"])
        self.assertEqual(self.get("/state").status_code,401)
        self.assertEqual(self.get("/state","fake-token").status_code,401)
        cap=self.state(a)["capital_id"]
        r=self.action(b,"BUILD",{"region_id":cap})
        self.assertEqual(r.status_code,403,r.text)
        self.assertEqual(self.client.get(PREFIX+"/health",headers={"host":"evil.example"}).status_code,403)
        self.assertEqual(self.client.post(PREFIX+"/session",json={"faction_id":"aster","platform":"desktop"},headers={"origin":"https://evil.example"}).status_code,403)
    def test_03_adjacency_and_authority(self):
        a=self.session();s=self.state(a)
        cap=s["capital_id"]; n=set(self.features[cap]["properties"]["neighbors"])
        distant=next(k for k in self.features if k not in n and k!=cap)
        wrong=self.action(a,"COMPETE",{"from_id":cap,"to_id":distant})
        self.assertEqual(wrong.status_code,409,wrong.text)
        self.assertEqual(wrong.json()["error"]["code"],"NOT_ADJACENT")
        neutral=next(k for k in n if self.features[k]["properties"]["spawn_faction"] is None)
        good=self.action(a,"COMPETE",{"from_id":cap,"to_id":neutral})
        self.assertEqual(good.status_code,200,good.text)
        self.assertTrue(good.json()["data"]["won"])
        self.assertEqual(next(r for r in self.state(a)["regions"] if r["id"]==neutral)["faction_id"],"aster")
        self.assertTrue(all(v>=0 for v in self.state(a)["me"]["resources"].values()))
    def test_04_idempotency_stale_and_input(self):
        a=self.session();cap=self.state(a)["capital_id"]; payload=self.action_payload(a,"BUILD",{"region_id":cap})
        r=self.post("/actions",payload,a);self.assertEqual(r.status_code,200,r.text)
        q=self.post("/actions",payload,a);self.assertEqual(q.status_code,200,q.text);self.assertEqual(q.json(),r.json())
        self.assertEqual(next(x for x in self.state(a)["regions"] if x["id"]==cap)["level"],2)
        tamper={**payload,"payload":{"region_id":"invalid"}}
        q=self.post("/actions",tamper,a);self.assertEqual(q.status_code,409,q.text);self.assertEqual(q.json()["error"]["code"],"IDEMPOTENCY_CONFLICT")
        stale={**payload,"action_id":uuid.uuid4().hex}
        q=self.post("/actions",stale,a);self.assertEqual(q.status_code,409,q.text);self.assertEqual(q.json()["error"]["code"],"STALE_VERSION")
        q=self.post("/actions",{**payload,"action_id":uuid.uuid4().hex,"expected_version":True},a);self.assertGreaterEqual(q.status_code,400)
    def test_05_compute_off_foreign_valid_and_repeat(self):
        a,b=self.session(),self.session("novaris","mobile")
        g=self.get("/compute/status",a).json()
        self.assertFalse(g["consent"]);self.assertEqual(g["cp"],0)
        self.assertEqual(self.post("/compute/lease",{"epoch":g["epoch"]},a).status_code,403)
        lease=self.lease(a)
        r=self.submit(b,lease);self.assertIn(r.status_code,(403,404))
        r=self.submit(a,lease);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["cp"],1);self.assertFalse(r.json()["duplicate"])
        self.assertEqual(self.state(a)["me"]["compute_bonus"],.5)
        r=self.submit(a,lease);self.assertEqual(r.status_code,200,r.text);self.assertTrue(r.json()["duplicate"]);self.assertEqual(r.json()["cp"],1)
        self.assertFalse(self.get("/compute/status",a).json()["consent"])
        mlease=self.lease(b);r=self.submit(b,mlease);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["cp"],1)
        self.assertEqual(self.state(b)["me"]["compute_bonus"],.1)
        self.assertEqual(self.get("/compute/status",a).json()["cp"],1)
    def test_06_compute_revoke_invalid_and_cancel(self):
        a=self.session();l=self.lease(a)
        c=self.post("/compute/consent",{"accepted":False,"policy_version":"synthetic-v1"},a)
        self.assertEqual(c.status_code,200,c.text)
        self.assertFalse(c.json()["consent"])
        self.assertGreaterEqual(self.submit(a,l).status_code,400)
        self.assertEqual(self.get("/compute/status",a).json()["cp"],0)
        b=self.session("novaris");l=self.lease(b)
        r=self.submit(b,l,increment=1);self.assertGreaterEqual(r.status_code,400,r.text)
        g=self.get("/compute/status",b).json();self.assertFalse(g["consent"]);self.assertEqual(g["cp"],0)
        c=self.session("vesper");l=self.lease(c)
        r=self.post("/compute/cancel",{"lease_id":l["lease_id"],"epoch":l["epoch"]},c)
        self.assertEqual(r.status_code,200,r.text);self.assertFalse(r.json()["consent"]);self.assertGreaterEqual(self.submit(c,l).status_code,400)
    def test_07_persistence_and_logout(self):
        a=self.session();cap=self.state(a)["capital_id"]
        self.assertEqual(self.action(a,"BUILD",{"region_id":cap}).status_code,200)
        l=self.lease(a);self.assertEqual(self.submit(a,l).status_code,200)
        self.client.__exit__(None,None,None)
        self.client=TestClient(app);self.client.__enter__()
        self.assertEqual(next(x for x in self.state(a)["regions"] if x["id"]==cap)["level"],2)
        self.assertEqual(self.state(a)["me"]["compute_bonus"],.5)
        self.assertEqual(self.get("/compute/status",a).json()["cp"],1)
        r=self.post("/logout",{},a);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.get("/state",a).status_code,401)
        self.assertEqual(self.get("/compute/status",a).status_code,401)
    def test_08_independence_protection(self):
        a=self.session();cap=self.state(a)["capital_id"]
        neutral=next(k for k in self.features[cap]["properties"]["neighbors"] if self.features[k]["properties"]["spawn_faction"] is None)
        r=self.action(a,"INDEPENDENCE_PROPOSE",{"region_id":neutral});self.assertEqual(r.status_code,200,r.text)
        p=r.json()["data"]["petition_id"]
        r=self.action(a,"INDEPENDENCE_SUPPORT",{"petition_id":p});self.assertEqual(r.status_code,200,r.text)
        r=self.action(a,"INDEPENDENCE_SUPPORT",{"petition_id":p});self.assertEqual(r.status_code,409,r.text)
        r=self.action(a,"INDEPENDENCE_FINALIZE",{"petition_id":p});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.state(a)["me"]["faction_id"],"aurora")
        r=next(x for x in self.state(a)["regions"] if x["id"]==neutral)
        self.assertEqual(r["faction_id"],"aurora")
        self.assertIsNotNone(r["protected_until"])

    def test_09_compute_expiry_and_input_boundaries(self):
        a=self.session();l=self.lease(a)
        wrong=self.post("/compute/submit",{"lease_id":l["lease_id"],"epoch":l["epoch"],"iterations":l["iterations"],"result_uint32":lcg(l["seed"],l["iterations"]),"elapsed_ms":0},a)
        self.assertGreaterEqual(wrong.status_code,400,wrong.text)
        repeated=self.post("/compute/lease",{"epoch":l["epoch"]},a)
        self.assertEqual(repeated.status_code,200,repeated.text)
        self.assertEqual(repeated.json()["lease_id"],l["lease_id"])
        # Deterministic expiry on isolated temporary database; not production mutation.
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE demo_compute_leases SET expires_at=0 WHERE lease_id=?",(l["lease_id"],))
        expired=self.submit(a,l)
        self.assertGreaterEqual(expired.status_code,400,expired.text)
        self.assertEqual(self.get("/compute/status",a).json()["cp"],0)
        self.assertEqual(self.state(a)["me"]["compute_bonus"],0)
    def test_10_concurrent_game_version_and_invalid_profile(self):
        bad=self.post("/session",{"faction_id":"aster","platform":"server"})
        self.assertGreaterEqual(bad.status_code,400)
        a=self.session();b=self.session("novaris")
        ca=self.state(a)["capital_id"];cb=self.state(b)["capital_id"]
        version=self.state(b)["version"]
        pa={"action_id":uuid.uuid4().hex,"expected_version":version,"type":"BUILD","payload":{"region_id":ca}}
        pb={"action_id":uuid.uuid4().hex,"expected_version":version,"type":"BUILD","payload":{"region_id":cb}}
        with ThreadPoolExecutor(max_workers=2) as pool:
            ar=pool.submit(self.post,"/actions",pa,a)
            br=pool.submit(self.post,"/actions",pb,b)
            res=[ar.result(),br.result()]
        self.assertEqual(sorted(r.status_code for r in res),[200,409],[r.text for r in res])
        self.assertEqual(next(r for r in res if r.status_code==409).json()["error"]["code"],"STALE_VERSION")

    def test_11_progressive_world_unlock(self):
        # Accelerate only the isolated game clock. Real server actions, resource
        # costs, cooldowns and H3 ownership are still evaluated by backend.
        from backend.main import store
        t=[time.time()]
        store().clock=lambda:t[0]
        a=self.session()
        initial=self.get("/map").json()
        old={f["id"]:f for f in initial["features"]}
        origin=initial["metadata"]["center_h3"]
        cap=self.state(a)["capital_id"]
        for _ in range(2):
            r=self.action(a,"BUILD",{"region_id":cap})
            self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.state(a)["map_radius"],5)
        milestones={7:(6,127),19:(8,217),37:(10,331)}
        used_new_cell=False
        first_ids=set(old)
        for count in range(2,38):
            s=self.state(a)
            owners={r["id"]:r["faction_id"] for r in s["regions"]}
            geo=self.get("/map").json()
            fs={f["id"]:f for f in geo["features"]}
            owned={k for k,v in owners.items() if v=="aster"}
            options=[]
            for fr in owned:
                for target in fs[fr]["properties"]["neighbors"]:
                    if owners.get(target) is None and fs[target]["properties"]["claimable"]:
                        options.append((target,fr))
            self.assertTrue(options)
            # Prefer farthest neutral frontier, so newly unlocked cells really
            # participate rather than only observing a larger GeoJSON response.
            target,fr=max(options,key=lambda pair:(h3.grid_distance(origin,pair[0]),pair[0],pair[1]))
            r=self.action(a,"COMPETE",{"from_id":fr,"to_id":target})
            self.assertEqual(r.status_code,200,(count,r.text))
            self.assertTrue(r.json()["data"]["won"],r.text)
            s=self.state(a)
            self.assertEqual(sum(r["faction_id"]=="aster" for r in s["regions"]),count)
            if target not in first_ids:used_new_cell=True
            if count in milestones:
                radius,expected=milestones[count]
                new={f["id"]:f for f in self.get("/map").json()["features"]}
                self.assertEqual((s["map_radius"],len(new),len(s["regions"])),(radius,expected,expected))
                self.assertEqual(s["expansion_stage"],[6,8,10].index(radius)+1)
                self.assertTrue(set(old)<=set(new))
                for cid,f in old.items():
                    self.assertEqual(new[cid]["geometry"],f["geometry"])
                    self.assertTrue(set(f["properties"]["neighbors"])<=set(new[cid]["properties"]["neighbors"]))
                self.assertTrue(all(set(f["properties"]["neighbors"])==(set(h3.grid_disk(cid,1))&set(new))-{cid} for cid,f in new.items()))
                # New cells must be neutral at exact threshold.
                states={r["id"]:r["faction_id"] for r in s["regions"]}
                self.assertTrue(all(states[x] is None for x in set(new)-set(old)))
                old=new
            if count<37:t[0]+=25
        self.assertTrue(used_new_cell,"newly generated cells never became claimable")
        self.assertEqual(len(self.get("/map").json()["features"]),331)
        # Persistence verified through actual API after local server restart.
        self.client.__exit__(None,None,None)
        self.client=TestClient(app);self.client.__enter__()
        s=self.state(a)
        self.assertEqual(s["map_radius"],10)
        self.assertEqual(sum(r["faction_id"]=="aster" for r in s["regions"]),37)
        self.assertEqual(len(self.get("/map").json()["features"]),331)

if __name__=="__main__": unittest.main(verbosity=2)
