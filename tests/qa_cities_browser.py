"""V4 real Chromium smoke — local production build, isolated DB, optional controlled game clock."""
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import asynccontextmanager
import os, sys, time, subprocess, math, urllib.request, json, signal
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
ART=ROOT/"artifacts";ART.mkdir(exist_ok=True)
URL="http://127.0.0.1:8000"
API="/api/v4"
CHROMIUM=os.environ.get("CW_CHROMIUM_PATH")
ARGS=["--no-sandbox","--disable-dev-shm-usage","--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"]

def wait_url(url,timeout=30):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        try:
            with urllib.request.urlopen(url,timeout=1) as r:
                if r.status==200:return
        except Exception:time.sleep(.25)
    raise RuntimeError("local endpoint unavailable: "+url)

def serve(clockfile):
    # Test harness changes only the isolated store clock via its supported hook.
    # No production route or fixture ownership changes are added to game code.
    from backend.city_main import app,store
    import uvicorn
    original=app.router.lifespan_context
    @asynccontextmanager
    async def lifespan(app):
        async with original(app):
            base=store().now()
            store().clock=lambda:base+float(Path(clockfile).read_text())
            yield
    app.router.lifespan_context=lifespan
    uvicorn.run(app,host="127.0.0.1",port=8000,log_level="warning")

def token_of(page):
    # Browser's actual stored generated session token, not hardcoded injection.
    token=page.evaluate("""() => {
      for (let i=0;i<sessionStorage.length;i++){
        const k=sessionStorage.key(i); if(k&&k.toLowerCase().includes('compute')&&k.toLowerCase().includes('session')){
          const v=sessionStorage.getItem(k);if(v)return v
        }
      }
      return null
    }""")
    assert token,"browser session token not found"
    return token

def state(page,path="/state"):
    return page.evaluate("""async ([path,token]) => {
      const r=await fetch('/api/v4'+path,{headers:{Authorization:'Bearer '+token}});
      if(!r.ok)throw Error('API '+r.status);
      return r.json()
    }""",[path,token_of(page)])

def action(page,typ,payload):
    out=page.evaluate("""async ([type,payload,token])=>{
      const headers={Authorization:'Bearer '+token,'Content-Type':'application/json'};
      const st=await (await fetch('/api/v4/state',{headers})).json();
      const r=await fetch('/api/v4/actions',{method:'POST',headers,body:JSON.stringify({action_id:crypto.randomUUID(),expected_version:st.version,type,payload})});
      return {code:r.status,body:await r.json()}
    }""",[typ,payload,token_of(page)])
    assert out["code"]==200,out
    return out["body"]["data"]

def geo(page):
    return {f["id"]:f for f in page.evaluate("async()=> (await fetch('/api/v4/map')).json()")["features"]}

def zoom(page):
    return float(page.locator(".cw-map-coordinates").inner_text().split("ZOOM ",1)[1].split()[0])

def wait_zoom(page,z,delta=.16):
    page.wait_for_function("""([z,d])=>{let t=document.querySelector('.cw-map-coordinates')?.textContent||'';let m=t.match(/ZOOM\\s+([0-9.]+)/);return m&&Math.abs(Number(m[1])-z)<d}""",arg=[z,delta],timeout=15000)

def xy(c,cap,box,z):
    world=512*2**z
    def merc(lat):return math.log(math.tan(math.pi/4+lat*math.pi/360))
    return box["x"]+box["width"]/2+(c[0]-cap[0])*world/360,box["y"]+box["height"]/2-(merc(c[1])-merc(cap[1]))*world/(2*math.pi)

def no_overflow(page,label):
    dims=page.evaluate("() => ({w:innerWidth,h:innerHeight,scrollWidth:document.documentElement.scrollWidth,scrollHeight:document.documentElement.scrollHeight})")
    assert dims["scrollWidth"]<=dims["w"]+2,(label,dims)
    print("LAYOUT",label,dims,flush=True)

def launch_page(browser,width=1440,height=900,mobile=False):
    ctx=browser.new_context(viewport={"width":width,"height":height},device_scale_factor=1,is_mobile=mobile,has_touch=mobile)
    pg=ctx.new_page()
    errs=[];external=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.on("request",lambda req:external.append(req.url) if req.url.startswith(("http://","https://")) and not req.url.startswith(URL+"/") else None)
    pg.goto(URL)
    return ctx,pg,errs,external

def finish_checks(errs,external):
    assert not errs,errs
    assert not external,external

def button(pg,name):
    return pg.get_by_role("button",name=name,exact=True)

def refresh_ui(pg):
    # Browser tabs intentionally suspend hidden polling. Bring each page to
    # foreground and refresh server version before a cross-session mutation.
    pg.bring_to_front()
    v=state(pg)["version"]
    pg.get_by_role("button",name="세계 상태 새로고침",exact=True).click()
    expect(pg.locator(".map-footer .version-tag")).to_have_text(f"REV {v}",timeout=10000)

def view(pg,name,mobile=False):
    if mobile:
        labels={"세계 지도":"세계","나의 도시":"나의","시장·의원 선거":"선거","도시 대전":"대전","연산 네트워크":"연산"}
        pg.locator(".mobile-nav button").filter(has_text=labels[name]).click()
    else:
        pg.locator(".nav-list .nav-item").filter(has_text=name).click()
    pg.wait_for_timeout(200)
    refresh_ui(pg)

def confirm(pg,name):
    refresh_ui(pg)
    button(pg,name).click()
    pg.get_by_role("dialog").get_by_role("button",name="확인",exact=True).click()

def sync_until(pg,predicate,timeout=12000):
    end=time.monotonic()+timeout/1000
    while time.monotonic()<end:
        s=state(pg)
        if predicate(s):return s
        pg.wait_for_timeout(350)
    raise AssertionError("state predicate failed at world version "+str(s["version"]))

def enter(pg,city,profile,invite=None):
    expect(button(pg,"시민으로 입장")).to_be_enabled(timeout=30000)
    pg.locator(".city-options .faction-option").filter(has_text=city).click()
    pg.locator(".profile-options .profile-option").filter(has_text=profile).click()
    if invite:pg.get_by_placeholder("지인에게 받은 코드").fill(invite)
    button(pg,"시민으로 입장").click()
    expect(pg.locator(".map-footer")).to_be_visible(timeout=30000)
    pg.wait_for_function("!document.querySelector('.cw-map-loading')",timeout=30000)
    return state(pg)

def click_adjacent(pg):
    s=state(pg);fs=geo(pg);cap=s["capital_id"]
    owners={r["id"]:r["owner_id"] for r in s["regions"]}
    n=next(i for i in fs[cap]["properties"]["neighbors"] if owners[i] is None)
    # Initial residence camera is centered at exact public-cell centroid.
    wait_zoom(pg,16)
    pg.wait_for_timeout(600)
    canvas=pg.locator(".cw-map-frame .maplibregl-canvas")
    if canvas.is_visible():
        x,y=xy(fs[n]["properties"]["center"],fs[cap]["properties"]["center"],canvas.bounding_box(),16)
        pg.mouse.click(x,y)
    else:
        pg.get_by_role("button",name=fs[n]["properties"]["name"],exact=True).click()
    expect(pg.locator(".detail-panel")).to_contain_text(fs[n]["properties"]["name"],timeout=10000)
    expect(button(pg,"육각형 영토 확보")).to_be_enabled(timeout=10000)
    confirm(pg,"육각형 영토 확보")
    pid=s["me"]["id"]
    sync_until(pg,lambda st:any(r["id"]==n and r["owner_id"]==pid for r in st["regions"]))
    return n

def elect_ui(pg,mobile=False):
    view(pg,"시장·의원 선거",mobile)
    expect(button(pg,"시장·의원 선거 개설")).to_be_enabled(timeout=10000)
    button(pg,"시장·의원 선거 개설").click()
    expect(button(pg,"내 후보 등록")).to_be_enabled(timeout=10000)
    button(pg,"내 후보 등록").click()
    expect(button(pg,"투표")).to_be_enabled(timeout=10000)
    confirm(pg,"투표")
    expect(button(pg,"선거 결과 확정")).to_be_enabled(timeout=10000)
    button(pg,"선거 결과 확정").click()
    pid=state(pg)["me"]["id"];cid=state(pg)["me"]["city_id"]
    sync_until(pg,lambda st:next(c for c in st["cities"] if c["id"]==cid)["mayor_id"]==pid)

def run(browser,clockfile):
    ca,a,ae,ax=launch_page(browser)
    expect(button(a,"시민으로 입장")).to_be_enabled(timeout=30000)
    a.screenshot(path=str(ART/"v4_lobby_1440.png"))
    sa=enter(a,"원주","데스크톱")
    assert sa["me"]["owned_count"]==1 and sa["me"]["slot_limit"]==7
    assert sa["me"]["city_id"]=="wonju"
    expect(a.locator(".map-footer")).to_contain_text("1 개인 블록")
    wait_zoom(a,16);no_overflow(a,"1440x900")
    a.screenshot(path=str(ART/"v4_wonju_1440.png"))
    tile=click_adjacent(a)
    expect(a.locator(".map-footer")).to_contain_text("2 개인 블록")
    a.wait_for_timeout(1100)
    assert zoom(a)<16
    a.screenshot(path=str(ART/"v4_claim_1440.png"))
    # Single eligible initial citizen can elect own mayor, before later joins.
    elect_ui(a)
    a.wait_for_timeout(600)
    a.screenshot(path=str(ART/"v4_election_1440.png"))
    view(a,"초대 & 영토 한도")
    code=a.get_by_label("나의 초대 코드").input_value()
    assert code and code==state(a)["me"]["invite_code"]
    confirm(a,"모의 슬롯 확장")
    sync_until(a,lambda s:s["me"]["slot_limit"]==8)
    # A second separate browser enters via the actual invitation input.
    cb,b,be,bx=launch_page(browser,1280,720)
    sb=enter(b,"원주","데스크톱",code)
    assert sa["me"]["id"]!=sb["me"]["id"] and sa["capital_id"]!=sb["capital_id"]
    assert state(b)["me"]["owned_count"]==1 and state(b)["me"]["slot_limit"]==7
    no_overflow(b,"1280x720")
    # Actual two valid gameplay actions by referral; no fake ownership fixtures.
    click_adjacent(b)
    expect(button(b,"발전 · 재료 30")).to_be_enabled(timeout=10000)
    button(b,"발전 · 재료 30").click()
    sync_until(b,lambda s:any(r["owner_id"]==s["me"]["id"] and r["level"]==2 for r in s["regions"]))
    assert state(a)["me"]["invite_qualified_count"]==0
    clockfile.write_text("65")  # isolated game clock, 60s residence criterion
    a.bring_to_front()
    expect(button(a,"초대 한도 보상 받기")).to_be_enabled(timeout=12000)
    button(a,"초대 한도 보상 받기").click()
    sync_until(a,lambda s:s["me"]["slot_limit"]==9)
    assert state(a)["me"]["invite_qualified_count"]==0
    # Third separate browser selects another real city, mobile profile.
    cc,c,ce,cx=launch_page(browser,390,844,True)
    sc=enter(c,"춘천","모바일")
    assert sc["me"]["city_id"]=="chuncheon" and sc["me"]["platform"]=="mobile"
    assert sc["me"]["owned_count"]==1 and sc["me"]["compute_bonus"]==0
    no_overflow(c,"390x844")
    c.screenshot(path=str(ART/"v4_mobile_chuncheon_390.png"))
    # Build defender's personal building using real server action; contest must not erase it.
    action(c,"BUILD",{"region_id":sc["capital_id"]})
    before={r["id"]:(r["owner_id"],r["level"]) for r in state(a)["regions"]}
    a.bring_to_front();view(a,"도시 대전")
    a.get_by_label("경쟁 도시").select_option("chuncheon")
    confirm(a,"대전 제안 개설")
    expect(button(a,"찬성")).to_be_enabled(timeout=10000);confirm(a,"찬성")
    b.bring_to_front();view(b,"도시 대전")
    expect(button(b,"찬성")).to_be_enabled(timeout=12000);confirm(b,"찬성")
    a.bring_to_front();refresh_ui(a)
    expect(button(a,"제안 결과 확정")).to_be_enabled(timeout=12000)
    button(a,"제안 결과 확정").click()
    for pg,mobile in [(a,False),(b,False),(c,True)]:
        pg.bring_to_front();view(pg,"도시 대전",mobile)
        expect(button(pg,"도시 대전 참여")).to_be_enabled(timeout=12000)
        button(pg,"도시 대전 참여").click()
        # Ensure server observed participation before switching tabs.
        sync_until(pg,lambda s:any(x.get("my_vote") for x in s["governance"]["contests"]))
    a.bring_to_front();refresh_ui(a)
    expect(button(a,"대전 결과 확정")).to_be_enabled(timeout=12000)
    button(a,"대전 결과 확정").click()
    result=sync_until(a,lambda s:next(c for c in s["cities"] if c["id"]=="chuncheon")["alliance_id"]==next(c for c in s["cities"] if c["id"]=="wonju")["alliance_id"])
    after={r["id"]:(r["owner_id"],r["level"]) for r in result["regions"]}
    assert before==after,"city affiliation change must not alter personal ownership/building"
    a.wait_for_timeout(700);a.screenshot(path=str(ART/"v4_city_contest_1440.png"))
    print("CITY_AFFILIATION_PASS personal tiles/buildings preserved",flush=True)
    # City atlas + world map; verify actual controls and geographic alternate-city coverage.
    view(a,"세계 지도")
    a.get_by_title("세계 전체 보기").click()
    a.wait_for_function("Number(document.querySelector('.cw-map-coordinates').textContent.split('ZOOM ')[1].split(' ')[0])<1.5",timeout=12000)
    a.wait_for_timeout(700);a.screenshot(path=str(ART/"v4_world_1440.png"))
    a.get_by_title("춘천 도시로 이동").click()
    expect(a.locator(".cw-map-status")).to_contain_text("상세 도로 미포함",timeout=12000)
    a.wait_for_timeout(600);a.screenshot(path=str(ART/"v4_chuncheon_1440.png"))
    a.get_by_title("내 영토 중심으로 카메라 복귀").click();a.wait_for_timeout(1000)
    a.set_viewport_size({"width":1280,"height":720});no_overflow(a,"1280x720")
    a.screenshot(path=str(ART/"v4_dashboard_1280.png"))
    # Real V4 compute worker, explicit consent. Verify mobile cap on mobile-sized Chromium.
    for pg,mobile in [(a,False),(c,True)]:
        pg.bring_to_front();view(pg,"연산 네트워크",mobile)
        panel=pg.locator(".cw-compute-panel")
        expect(panel.locator(".cw-compute-badge")).to_have_text("OFF")
        cbx=panel.get_by_role("checkbox")
        expect(cbx).to_be_enabled(timeout=10000)
        start=panel.get_by_role("button",name="1회 테스트 시작")
        expect(start).to_be_disabled()
        cbx.check();start.click()
        expect(panel.locator(".cw-compute-status")).to_contain_text("결과 검증 완료",timeout=30000)
        ms=state(pg);cs=state(pg,"/compute/status")
        assert cs["cp"]==1 and not cs["consent"]
        assert (ms["me"]["compute_bonus"]==.1 if mobile else 0<ms["me"]["compute_bonus"]<=.5)
        pg.screenshot(path=str(ART/("v4_mobile_compute_390.png" if mobile else "v4_compute_1280.png")))
        print("COMPUTE_PASS",ms["me"]["platform"],ms["me"]["compute_bonus"],flush=True)
    for e,x in [(ae,ax),(be,bx),(ce,cx)]:finish_checks(e,x)
    for ctx in [ca,cb,cc]:ctx.close()

def main():
    with TemporaryDirectory(prefix="cw-v4-browser-qa-") as td:
        db=str(Path(td)/"qa.sqlite3");clockfile=Path(td)/"clock.txt";clockfile.write_text("0")
        env=os.environ.copy();env["PYTHONPATH"]=str(ROOT/".pydeps")+os.pathsep+str(ROOT);env["CW_V4_DATABASE"]=db
        log=open(Path(td)/"server.log","w+")
        proc=subprocess.Popen([sys.executable,__file__,"--serve",str(clockfile)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            wait_url(URL+API+"/health");wait_url(URL)
            with sync_playwright() as p:
                b=p.chromium.launch(**({"executable_path":CHROMIUM} if CHROMIUM else {}),args=ARGS)
                try:run(b,clockfile)
                finally:b.close()
            print("V4_BROWSER_PASS",flush=True)
        except Exception:
            log.seek(0);print("SERVER LOG:",log.read()[-2500:],flush=True)
            raise
        finally:
            try:os.killpg(proc.pid,signal.SIGTERM);proc.wait(timeout=4)
            except ProcessLookupError:pass
            except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGKILL)
            log.close()

if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--serve":serve(sys.argv[2])
    else:main()
