"""Play client scope tests using genuine FastAPI endpoints and SQLite."""
from pathlib import Path
import os
import tempfile
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from backend.city_main import app,store
from backend.game import GameError

UA={"User-Agent":"Mozilla/5.0 (Linux; Android 14) ComputeWarAndroid/4.0"}
HEADER={"X-Compute-War-Client":"android"}

class PlayBackendTests(unittest.TestCase):
    def setUp(self):
        self.old=os.environ.get("CW_V4_DATABASE")
        os.environ["CW_V4_DATABASE"]=":memory:"
        self.client=TestClient(app,base_url="http://127.0.0.1")
        self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None)
        if self.old is None:os.environ.pop("CW_V4_DATABASE",None)
        else:os.environ["CW_V4_DATABASE"]=self.old
    def create(self,platform="mobile",headers=None,extra=None):
        return self.client.post("/api/v4/session",headers=headers,json={"city_id":"wonju","platform":platform,**(extra or {})})
    def login(self,platform="mobile",headers=None):
        r=self.create(platform,headers)
        self.assertEqual(r.status_code,200,r.text)
        return r.json(),{"Authorization":"Bearer "+r.json()["token"]}
    def state(self,h):
        r=self.client.get("/api/v4/state",headers=h)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def action(self,h,typ,payload):
        return self.client.post("/api/v4/actions",headers=h,json={"action_id":uuid4().hex,"expected_version":self.state(h)["version"],"type":typ,"payload":payload})
    def test_local_guard_malformed_port(self):
        for headers in ({"Origin":"http://localhost:8000.evil.invalid"},{"Host":"localhost:8000.evil.invalid"},{"Origin":"https://example.invalid"}):
            result=self.create("mobile",headers)
            self.assertEqual(result.status_code,403)
        self.assertEqual(self.create("mobile",{"Origin":"http://localhost:8000"}).status_code,200)

    def test_app_desktop_rejected_and_body_scope_not_accepted(self):
        for h in (UA,HEADER,{"User-Agent":UA["User-Agent"],"X-Compute-War-Client":"web"}):
            r=self.create("desktop",h)
            self.assertEqual(r.status_code,400)
            self.assertEqual(r.json()["error"]["code"],"ANDROID_MOBILE_REQUIRED")
        r=self.create("mobile",UA,{"client_scope":"web"})
        self.assertEqual(r.status_code,400)
        self.assertEqual(r.json()["error"]["code"],"INVALID_INPUT")
    def assert_compute_blocked(self,h):
        routes=[("GET","/status",None),("POST","/consent",{"accepted":True,"policy_version":"synthetic-v1"}),
            ("POST","/consent",{"accepted":False,"policy_version":"synthetic-v1"}),
            ("POST","/lease",{"epoch":0}),("POST","/submit",{"lease_id":"x"*16,"epoch":0,"iterations":1000000,"result_uint32":0,"elapsed_ms":5}),
            ("POST","/cancel",{"lease_id":"x"*16,"epoch":0})]
        for method,route,body in routes:
            request=self.client.request(method,"/api/v4/compute"+route,headers=h,**({} if body is None else {"json":body}))
            self.assertEqual(request.status_code,403,route+":"+request.text)
            self.assertEqual(request.json()["error"]["code"],"ANDROID_COMPUTE_DISABLED")
    def test_android_ua_durable_all_compute_and_mock_denial(self):
        r,h=self.login("mobile",UA)
        self.assertEqual(r["client_scope"],"android")
        # Normal gameplay remains available when the marker is absent later.
        me=self.state(h)["me"]
        self.assertEqual((me["platform"],me["client_scope"],me["cp"],me["compute_bonus"]),("mobile","android",0,0))
        for headers in (h,{**h,**UA},{**h,"X-Compute-War-Client":"web"}):
            self.assert_compute_blocked(headers)
            denied=self.action(headers,"MOCK_SLOT",{})
            self.assertEqual(denied.status_code,403)
            self.assertEqual(denied.json()["error"]["code"],"ANDROID_MOCK_SLOT_DISABLED")
        self.assertEqual(self.state(h)["me"]["slot_limit"],7)
        self.assertEqual(self.action(h,"COIN_REDEEM",{}).status_code,200)
        self.assertEqual(self.state(h)["me"]["coins"],5)
        with self.assertRaises(GameError) as e:store().update_capacity(r["player_id"],"demo",.1)
        self.assertEqual(e.exception.code,"ANDROID_COMPUTE_DISABLED")
        self.assertEqual(self.client.post("/api/v4/logout",headers=h).status_code,200)
        self.assertEqual(self.client.get("/api/v4/state",headers=h).status_code,401)
    def test_header_only_and_browser_web_backwards_compat(self):
        app_session,app_h=self.login("mobile",HEADER)
        self.assertEqual(app_session["client_scope"],"android")
        self.assert_compute_blocked(app_h)
        for profile in ("desktop","mobile"):
            r,h=self.login(profile)
            self.assertEqual(r["client_scope"],"web")
            self.assertEqual(self.state(h)["me"]["platform"],profile)
            for marker in (UA,HEADER):
                resp=self.client.get("/api/v4/state",headers={**h,**marker})
                self.assertEqual(resp.status_code,403)
                self.assertEqual(resp.json()["error"]["code"],"CLIENT_SCOPE_MISMATCH")
            consent=self.client.post("/api/v4/compute/consent",headers=h,json={"accepted":True,"policy_version":"synthetic-v1"})
            self.assertEqual(consent.status_code,200)
            self.assertEqual(self.action(h,"MOCK_SLOT",{}).status_code,200)
            self.assertEqual(self.state(h)["me"]["slot_limit"],8)

class PlayScopePersistence(unittest.TestCase):
    def test_scope_persists_restart_and_legacy_scope_migration(self):
        old=os.environ.get("CW_V4_DATABASE")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                os.environ["CW_V4_DATABASE"]=str(Path(tmp)/"play.sqlite3")
                with TestClient(app,base_url="http://127.0.0.1") as c:
                    r=c.post("/api/v4/session",headers=UA,json={"city_id":"wonju","platform":"mobile"}).json()
                    app_h={"Authorization":"Bearer "+r["token"]}
                with TestClient(app,base_url="http://127.0.0.1") as c:
                    self.assertEqual(c.get("/api/v4/state",headers=app_h).json()["me"]["client_scope"],"android")
                    self.assertEqual(c.get("/api/v4/compute/status",headers=app_h).status_code,403)
                    version=c.get("/api/v4/state",headers=app_h).json()["version"]
                    self.assertEqual(c.post("/api/v4/actions",headers=app_h,json={"action_id":uuid4().hex,"expected_version":version,"type":"MOCK_SLOT","payload":{}}).status_code,403)
                # Generate a pre-scope schema fixture (not user DB).
                os.environ["CW_V4_DATABASE"]=str(Path(tmp)/"legacy.sqlite3")
                with TestClient(app,base_url="http://127.0.0.1") as c:
                    r=c.post("/api/v4/session",json={"city_id":"wonju","platform":"desktop"}).json()
                    web_h={"Authorization":"Bearer "+r["token"]}
                    store().db.execute("ALTER TABLE sessions DROP COLUMN client_scope")
                with TestClient(app,base_url="http://127.0.0.1") as c:
                    self.assertEqual(c.get("/api/v4/state",headers=web_h).json()["me"]["client_scope"],"web")
                    self.assertEqual(c.get("/api/v4/compute/status",headers=web_h).status_code,200)
                    self.assertEqual(c.get("/api/v4/state",headers={**web_h,**UA}).status_code,403)
        finally:
            if old is None:os.environ.pop("CW_V4_DATABASE",None)
            else:os.environ["CW_V4_DATABASE"]=old

if __name__=="__main__":unittest.main()
