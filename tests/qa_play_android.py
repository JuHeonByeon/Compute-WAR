"""Independent Play-prep API QA; temporary SQLite, local-only, no payment/store operation."""
import os
import tempfile
import unittest
import subprocess
import shutil
import xml.etree.ElementTree as ET
import uuid
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.city_main import app,store

API="/api/v4"
UA="Mozilla/5.0 (Linux; Android 14; QA) ComputeWarAndroid/4.0"
HEADER={"X-Compute-War-Client":"android"}

def lcg(seed,n):
    a,b,ma,mb,mod=1664525,1013904223,1,0,2**32
    while n:
        if n&1:ma,mb=(a*ma)%mod,(a*mb+b)%mod
        a,b=a*a%mod,(a*b+b)%mod
        n//=2
    return (ma*seed+mb)%mod

class PlayAndroidQA(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="cw-play-qa-")
        self.db=str(Path(self.tmp.name)/"test.sqlite3")
        self.env=patch.dict(os.environ,{"CW_V4_DATABASE":self.db});self.env.start()
        self.client=TestClient(app);self.client.__enter__()
        self.t=[store().now()];store().clock=lambda:self.t[0]
    def tearDown(self):
        self.client.__exit__(None,None,None);self.env.stop();self.tmp.cleanup()
    def headers(self,tok=None,android=True,extra=None):
        d={"User-Agent":UA} if android else {"User-Agent":"QA-Web-Test"}
        if tok:d["Authorization"]="Bearer "+tok
        if extra:d.update(extra)
        return d
    def get(self,path,tok=None,android=True,extra=None):
        return self.client.get(API+path,headers=self.headers(tok,android,extra))
    def post(self,path,body,tok=None,android=True,extra=None):
        return self.client.post(API+path,json=body,headers=self.headers(tok,android,extra))
    def ok(self,r):
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def forbidden(self,r,code):
        self.assertEqual(r.status_code,403,r.text)
        self.assertEqual(r.json()["error"]["code"],code,r.text)
    def join(self,city="wonju",platform="mobile",android=True,invite=None,extra=None):
        payload={"city_id":city,"platform":platform}
        if invite:payload["invite_code"]=invite
        return self.ok(self.post("/session",payload,android=android,extra=extra))
    def state(self,tok,android=True):
        return self.ok(self.get("/state",tok,android))
    def action_body(self,tok,typ,payload=None,android=True):
        return {"action_id":uuid.uuid4().hex,"expected_version":self.state(tok,android)["version"],"type":typ,"payload":payload or {}}
    def action(self,tok,typ,payload=None,android=True):
        return self.ok(self.post("/actions",self.action_body(tok,typ,payload,android),tok,android))["data"]
    def claim(self,tok,android=True):
        s=self.state(tok,android);rs={r["id"]:r for r in s["regions"]};me=s["me"]
        features={f["id"]:f for f in self.ok(self.get("/map",android=android))["features"]}
        fr,to=next((rid,n) for rid,r in rs.items() if r["owner_id"]==me["id"] for n in features[rid]["properties"]["neighbors"] if rs[n]["owner_id"] is None and rs[n]["city_id"]==me["city_id"])
        self.action(tok,"CLAIM",{"from_id":fr,"to_id":to},android);return to
    def assert_android_denials(self,tok,android):
        # Markerless requests still hit Android-scoped authorization.
        for route,body in [("/compute/status",None),("/compute/consent",{"accepted":True,"policy_version":"synthetic-v1"}),("/compute/lease",{"epoch":1}),("/compute/submit",{"lease_id":"invalid_fake_lease_0000","epoch":1,"iterations":1000000,"result_uint32":0,"elapsed_ms":1}),("/compute/cancel",{"lease_id":"invalid_fake_lease_0000","epoch":1})]:
            rr=self.get(route,tok,android) if body is None else self.post(route,body,tok,android)
            self.forbidden(rr,"ANDROID_COMPUTE_DISABLED")
        # Use known version from same authorized Android resident before testing markerless action.
        b=self.action_body(tok,"MOCK_SLOT")
        self.forbidden(self.post("/actions",b,tok,android),"ANDROID_MOCK_SLOT_DISABLED")

    def test_01_android_scope_mobile_only_from_ua_or_header(self):
        bad=self.post("/session",{"city_id":"wonju","platform":"desktop"},android=True)
        self.assertEqual(bad.status_code,400,bad.text)
        self.assertEqual(bad.json()["error"]["code"],"ANDROID_MOBILE_REQUIRED")
        a=self.join()
        s=self.state(a["token"])
        self.assertEqual(s["me"]["client_scope"],"android")
        self.assertEqual(s["me"]["platform"],"mobile")
        b=self.join(android=False,extra=HEADER)
        sb=self.state(b["token"])
        self.assertEqual(sb["me"]["client_scope"],"android")
        self.assertEqual(sb["me"]["platform"],"mobile")
        bad=self.post("/session",{"city_id":"wonju","platform":"mobile","client_scope":"web"},android=True)
        self.assertGreaterEqual(bad.status_code,400)
    def test_02_android_scope_denials_persist_without_marker(self):
        a=self.join()["token"]
        self.assert_android_denials(a,True)
        self.assert_android_denials(a,False)
        self.assertEqual(self.state(a)["me"]["compute_bonus"],0)
        self.assertEqual(self.state(a)["me"]["cp"],0)
        self.assertEqual(self.state(a)["me"]["slot_limit"],7)
        self.client.__exit__(None,None,None)
        self.client=TestClient(app);self.client.__enter__()
        self.assertEqual(self.state(a)["me"]["client_scope"],"android")
        self.assert_android_denials(a,False)
    def test_03_web_scope_not_reusable_by_android_marker(self):
        w=self.join(platform="desktop",android=False)["token"]
        self.assertEqual(self.state(w,False)["me"]["client_scope"],"web")
        r=self.get("/state",w,True)
        self.forbidden(r,"CLIENT_SCOPE_MISMATCH")
        self.forbidden(self.get("/compute/status",w,True),"CLIENT_SCOPE_MISMATCH")
        self.forbidden(self.post("/actions",self.action_body(w,"MOCK_SLOT",android=False),w,True),"CLIENT_SCOPE_MISMATCH")
        self.forbidden(self.get("/state",w,False,HEADER),"CLIENT_SCOPE_MISMATCH")
    def test_04_android_claim_build_coin_vote_and_map(self):
        a=self.join()["token"];s=self.state(a)
        self.assertEqual(len(self.ok(self.get("/map"))["features"]),273)
        self.assertEqual(s["me"]["owned_count"],1);self.assertEqual(s["me"]["slot_limit"],7)
        r=self.claim(a);self.action(a,"BUILD",{"region_id":r})
        self.action(a,"RESEARCH",{"region_id":r})
        st=self.state(a)
        self.assertEqual(st["me"]["owned_count"],2);self.assertEqual(st["me"]["coins"],13)
        old=st["me"]["resources"]["materials"]
        self.action(a,"COIN_REDEEM")
        st=self.state(a)
        self.assertEqual(st["me"]["coins"],8);self.assertEqual(st["me"]["resources"]["materials"],old+10)
        self.assertEqual(st["me"]["cp"],0)
        eid=self.action(a,"ELECTION_OPEN",{"scope":"city"})["election_id"]
        self.action(a,"ELECTION_NOMINATE",{"election_id":eid})
        self.action(a,"ELECTION_VOTE",{"election_id":eid,"candidate_id":st["me"]["id"]})
        self.action(a,"ELECTION_FINALIZE",{"election_id":eid})
        self.assertEqual(next(c for c in self.state(a)["cities"] if c["id"]=="wonju")["mayor_id"],st["me"]["id"])
    def test_05_android_qualified_invites_only(self):
        a=self.join()["token"];code=self.state(a)["me"]["invite_code"]
        b=self.join(invite=code)["token"]
        self.claim(b);self.action(b,"BUILD",{"region_id":self.state(b)["capital_id"]})
        r=self.post("/actions",self.action_body(a,"INVITE_CLAIM"),a)
        self.assertEqual(r.status_code,409,r.text)
        self.t[0]+=65
        self.action(a,"INVITE_CLAIM")
        self.assertEqual(self.state(a)["me"]["slot_limit"],8)
        self.assertEqual(self.state(a)["me"]["invite_qualified_count"],0)
    def test_06_web_desktop_mobile_v4_unchanged(self):
        for platform,cap in [("desktop",.5),("mobile",.1)]:
            w=self.join(platform=platform,android=False)["token"]
            s=self.state(w,False)
            self.assertEqual(s["me"]["platform"],platform);self.assertEqual(s["me"]["client_scope"],"web")
            self.action(w,"MOCK_SLOT",android=False)
            self.assertEqual(self.state(w,False)["me"]["slot_limit"],8)
            status=self.ok(self.get("/compute/status",w,False));self.assertFalse(status["consent"])
            c=self.ok(self.post("/compute/consent",{"accepted":True,"policy_version":"synthetic-v1"},w,False))
            l=self.ok(self.post("/compute/lease",{"epoch":c["epoch"]},w,False))
            data={"lease_id":l["lease_id"],"epoch":l["epoch"],"iterations":l["iterations"],"result_uint32":lcg(l["seed"],l["iterations"]),"elapsed_ms":1}
            q=self.ok(self.post("/compute/submit",data,w,False));self.assertEqual(q["cp"],1)
            self.assertEqual(self.state(w,False)["me"]["compute_bonus"],cap)
    def test_07_local_host_origin_guard(self):
        self.ok(self.get("/health",extra={"Host":"127.0.0.1:8000","Origin":"http://127.0.0.1:8000"}))
        self.assertEqual(self.get("/health",extra={"Host":"evil.invalid"}).status_code,403)
        self.assertEqual(self.get("/health",extra={"Origin":"https://evil.invalid"}).status_code,403)
        self.assertEqual(self.get("/health",extra={"Origin":"https://127.0.0.1.evil.invalid"}).status_code,403)
        self.assertEqual(self.get("/health",extra={"Origin":"http://localhost:8000.evil.invalid"}).status_code,403)
    def test_08_native_manifest_and_origin_static(self):
        root=Path(__file__).resolve().parents[1]/"android"/"app"
        ns="{http://schemas.android.com/apk/res/android}"
        manifest=ET.parse(root/"src/main/AndroidManifest.xml").getroot()
        self.assertEqual({x.attrib[ns+"name"] for x in manifest.findall("uses-permission")},{"android.permission.INTERNET"})
        appnode=manifest.find("application")
        self.assertEqual(appnode.attrib[ns+"usesCleartextTraffic"],"false")
        self.assertEqual(appnode.attrib[ns+"allowBackup"],"false")
        self.assertEqual(appnode.attrib[ns+"networkSecurityConfig"],"@xml/network_security_config")
        for tag in ("service","receiver","provider"):self.assertEqual(appnode.findall(tag),[])
        main=ET.parse(root/"src/main/res/xml/network_security_config.xml").getroot()
        debug=ET.parse(root/"src/debug/res/xml/network_security_config.xml").getroot()
        self.assertEqual(main.find("base-config").attrib["cleartextTrafficPermitted"],"false")
        self.assertIsNone(main.find("domain-config"))
        self.assertEqual(debug.find("base-config").attrib["cleartextTrafficPermitted"],"false")
        self.assertEqual([x.text.strip() for x in debug.findall(".//domain")],["127.0.0.1"])
        self.assertEqual(debug.find(".//domain").attrib["includeSubdomains"],"false")
        self.assertEqual(debug.find("domain-config").attrib["cleartextTrafficPermitted"],"true")
        gradle=(root/"build.gradle").read_text()
        for x in ("compileSdk 36","targetSdk 36","minSdk 26","applicationIdSuffix '.debug'","debuggable false","gameHttpsOrigin","variantBuilder.enable = false"):
            self.assertIn(x,gradle)
        source=(root/"src/main/java/kr/rockmed/computewar/MainActivity.java").read_text()
        for x in ("setAllowFileAccess(false)","setAllowContentAccess(false)","MIXED_CONTENT_NEVER_ALLOW","setGeolocationEnabled(false)","request.deny()","ssl.cancel()","setWebContentsDebuggingEnabled(false)","setBlockNetworkLoads(true)","setSafeBrowsingEnabled(true)","ComputeWarAndroid/4.0"):
            self.assertIn(x,source)
        self.assertNotIn("addJavascriptInterface(",source)
        self.assertNotIn("ssl.proceed(",source)
    def test_09_java_exact_origin(self):
        java=shutil.which("java")
        if not java:self.skipTest("local JVM unavailable")
        root=Path(__file__).resolve().parents[1]/"android"/"app"/"src/main/java/kr/rockmed/computewar/GameOrigin.java"
        with tempfile.TemporaryDirectory(prefix="cw-origin-qa-") as td:
            d=Path(td);test=d/"OriginQA.java"
            test.write_text("""package kr.rockmed.computewar;
public class OriginQA {
 static void check(boolean ok,String label){if(!ok)throw new AssertionError(label);}
 static void denyParse(String value, boolean debug){
   try {GameOrigin.parse(value,debug);throw new AssertionError("accepted invalid origin");}
   catch(IllegalArgumentException good){}
 }
 public static void main(String[] args){
   GameOrigin d=GameOrigin.parse("http://127.0.0.1:8000",true);
   check(d.launchUrl().equals("http://127.0.0.1:8000/?client=android"),"debug launch");
   check(d.allows("http://127.0.0.1:8000/api/v4/state"),"local debug request");
   for(String u:new String[]{"http://127.0.0.1:8001","http://localhost:8000","http://192.168.1.1:8000","https://127.0.0.1:8000","http://127.0.0.1.evil.invalid:8000","http://127.0.0.1:8000@evil.invalid","file:///tmp/demo.html","content://app/file","blob:http://127.0.0.1:8000/id","//127.0.0.1:8000/path"})check(!d.allows(u),"debug false allow: "+u);
   for(String u:new String[]{"http://127.0.0.1:8001","http://localhost:8000","http://example.test:8000","http://127.0.0.1:8000/path","http://127.0.0.1:8000/?client=android"})denyParse(u,true);
   GameOrigin r=GameOrigin.parse("https://owned.example",false);
   check(r.launchUrl().equals("https://owned.example/?client=android"),"release launch");
   check(r.allows("https://owned.example:443/api/v4/state?x=1"),"release exact port");
   for(String u:new String[]{"http://owned.example","https://owned.example:444","https://sub.owned.example","https://owned.example.evil.invalid","https://owned.example@evil.invalid","file:///x","http://127.0.0.1:8000","https://user@owned.example"})check(!r.allows(u),"release false allow: "+u);
   for(String u:new String[]{"","http://owned.example","https://127.0.0.1","https://localhost","https://x.local","https://owned.example/path","https://owned.example?key=x","https://u@owned.example","https://owned.example:99999"})denyParse(u,false);
   System.out.println("ORIGIN_QA_PASS");
 }
}
""",encoding="utf-8")
            compiler=shutil.which("javac")
            cmd=([compiler] if compiler else [java,"-m","jdk.compiler/com.sun.tools.javac.Main"])+["-d",str(d),str(root),str(test)]
            q=subprocess.run(cmd,capture_output=True,text=True,timeout=25)
            self.assertEqual(q.returncode,0,q.stderr)
            q=subprocess.run([java,"-cp",str(d),"kr.rockmed.computewar.OriginQA"],capture_output=True,text=True,timeout=10)
            self.assertEqual(q.returncode,0,q.stderr)
            self.assertIn("ORIGIN_QA_PASS",q.stdout)
if __name__=="__main__":unittest.main(verbosity=2)
