"""Browser polls live game state and map after actual seventh claim unlocks 127 H3 cells."""
import os, time, uuid, json, subprocess, signal, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect
from backend.main import app,store
from qa_browser import ROOT, ART, URL, CHROMIUM, ARGS, wait_url, browser_state

def prepare(db):
    # Isolated test DB; seed six holdings using actual legal actions with
    # virtual clock in past, hence no production modifications or waiting.
    t=[time.time()-180]
    with patch.dict(os.environ,{"CW_DATABASE":db}), TestClient(app) as c:
        store().clock=lambda:t[0]
        tok=c.post("/api/v1/session",json={"faction_id":"aster","platform":"desktop"}).json()["token"]
        auth={"Authorization":"Bearer "+tok}
        def state():return c.get("/api/v1/state",headers=auth).json()
        def action(typ,payload):
            r=c.post("/api/v1/actions",headers=auth,json={"action_id":uuid.uuid4().hex,"expected_version":state()["version"],"type":typ,"payload":payload})
            assert r.status_code==200,r.text
            return r.json()
        cap=state()["capital_id"]
        for _ in range(2):action("BUILD",{"region_id":cap})
        geo={f["id"]:f for f in c.get("/api/v1/map").json()["features"]}
        for _ in range(5):
            owners={r["id"]:r["faction_id"] for r in state()["regions"]}
            fr,to=next((rid,n) for rid,owner in owners.items() if owner=="aster" for n in geo[rid]["properties"]["neighbors"] if owners[n] is None)
            assert action("COMPETE",{"from_id":fr,"to_id":to})["data"]["won"]
            t[0]+=25
        owners={r["id"]:r["faction_id"] for r in state()["regions"]}
        assert sum(o=="aster" for o in owners.values())==6
        assert len(owners)==91
        return tok

def run():
    with TemporaryDirectory(prefix="cw-growth-qa-") as td:
        db=str(Path(td)/"game.sqlite3")
        tok=prepare(db)
        env=os.environ.copy();env["PYTHONPATH"]=str(ROOT/".pydeps")+os.pathsep+str(ROOT);env["CW_DATABASE"]=db
        log=open(Path(td)/"server.log","w+")
        proc=subprocess.Popen([sys.executable,"-m","uvicorn","backend.main:app","--host","127.0.0.1","--port","8000"],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            wait_url(URL+"/api/v1/health")
            with sync_playwright() as p:
                b=p.chromium.launch(**({"executable_path":CHROMIUM} if CHROMIUM else {}),args=ARGS)
                try:
                    ctx=b.new_context(viewport={"width":1440,"height":900})
                    pg=ctx.new_page()
                    pg.add_init_script("sessionStorage.setItem('compute-war-v3-session',"+json.dumps(tok)+")")
                    errs=[];pg.on("pageerror",lambda e:errs.append(str(e)))
                    pg.goto(URL)
                    expect(pg.locator(".map-footer")).to_contain_text("6 내 국가 블록",timeout=30000)
                    expect(pg.locator(".map-footer")).to_contain_text("91 데모 블록",timeout=10000)
                    expect(pg.locator(".cw-map-loading")).to_have_count(0,timeout=30000)
                    # A second same-origin API client makes an actual legal game
                    # action; the page must reconcile state and refetch geometry.
                    out=pg.evaluate("""async()=>{
                      const token=sessionStorage.getItem('compute-war-v3-session'), headers={Authorization:'Bearer '+token,'Content-Type':'application/json'};
                      const st=await (await fetch('/api/v1/state',{headers})).json();
                      const mp=await (await fetch('/api/v1/map')).json(), own=new Map(st.regions.map(r=>[r.id,r.faction_id]));
                      let fr=null,to=null;
                      for(const f of mp.features){if(own.get(f.id)!=='aster')continue;const t=f.properties.neighbors.find(n=>own.get(n)===null);if(t){fr=f.id;to=t;break;}}
                      const res=await fetch('/api/v1/actions',{method:'POST',headers,body:JSON.stringify({action_id:crypto.randomUUID(),expected_version:st.version,type:'COMPETE',payload:{from_id:fr,to_id:to}})});
                      const j=await res.json();return {code:res.status,json:j};
                    }""")
                    assert out["code"]==200 and out["json"]["data"]["won"],out
                    expect(pg.locator(".map-footer")).to_contain_text("7 내 국가 블록",timeout=12000)
                    # If source UI changes wording but state count is correct, this
                    # test should be updated deliberately, not bypassed.
                    expect(pg.locator(".map-footer")).to_contain_text("127 데모 블록",timeout=15000)
                    pg.wait_for_timeout(1500)
                    assert len(browser_state(pg)["regions"])==127
                    assert not errs,errs
                    pg.screenshot(path=str(ART/"qa_growth_127_1440.png"))
                    print("DYNAMIC_BROWSER_PASS: six→seven holdings, 91→127 cells",flush=True)
                finally:b.close()
        finally:
            try:os.killpg(proc.pid,signal.SIGTERM);proc.wait(timeout=4)
            except ProcessLookupError:pass
            except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGKILL)
            log.close()
if __name__=="__main__":run()
