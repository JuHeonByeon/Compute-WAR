"""Independent Chromium smoke test. Runs isolated production-build local backend in same sandbox."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os, sys, time, subprocess, math, urllib.request, json, signal
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
ART=ROOT/"artifacts"
ART.mkdir(exist_ok=True)
API="/api/v1"
URL="http://127.0.0.1:8000"
CHROMIUM=os.environ.get("CW_CHROMIUM_PATH") or os.environ.get("CW_QA_CHROMIUM")
ARGS=["--no-sandbox","--disable-dev-shm-usage","--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"]

def wait_url(url, timeout=30):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        try:
            with urllib.request.urlopen(url,timeout=1) as r:
                if r.status==200:return
        except Exception:time.sleep(.25)
    raise RuntimeError("local endpoint unavailable: "+url)

def browser_state(page,path="/state"):
    return page.evaluate("""async (path) => {
      const token=sessionStorage.getItem('compute-war-v3-session');
      const r=await fetch('/api/v1'+path,{headers:{Authorization:'Bearer '+token}});
      if(!r.ok)throw Error('API '+r.status);
      return r.json();
    }""",path)

def zoom(page):
    return float(page.locator(".cw-map-coordinates").inner_text().split("ZOOM ",1)[1].split()[0])

def wait_zoom(page,z,delta=.16):
    page.wait_for_function("""([z,d])=> {
      let t=document.querySelector('.cw-map-coordinates')?.textContent||'';
      let m=t.match(/ZOOM\\s+([0-9.]+)/); return m&&Math.abs(Number(m[1])-z)<d
    }""",arg=[z,delta],timeout=10000)

def xy(c,cap,box,z):
    # MapLibre Mercator worldSize=512*2**zoom; pitch and bearing zero.
    def merc(lat):
        return math.log(math.tan(math.pi/4+lat*math.pi/360))
    world=512*2**z
    return (box["x"]+box["width"]/2+(c[0]-cap[0])*world/360,
            box["y"]+box["height"]/2-(merc(c[1])-merc(cap[1]))*world/(2*math.pi))

def no_overflow(page, size):
    dims=page.evaluate("() => ({w:innerWidth,h:innerHeight,scrollWidth:document.documentElement.scrollWidth,scrollHeight:document.documentElement.scrollHeight})")
    assert dims["scrollWidth"]<=dims["w"]+2, (size,dims)
    print("LAYOUT",size,dims,flush=True)

def view(page, text):
    page.locator(".nav-list .nav-item").filter(has_text=text).click()

def run(page, browser):
    errs=[]; external=[]; workers=[]
    page.on("pageerror",lambda error:errs.append(str(error)))
    page.on("request",lambda r: external.append(r.url) if r.url.startswith(("http://","https://")) and not r.url.startswith(URL+"/") else None)
    page.on("worker",lambda worker:workers.append(worker.url))
    page.goto(URL)
    expect(page.get_by_role("button",name="게임 시작")).to_be_enabled(timeout=20000)
    page.screenshot(path=str(ART/"qa_lobby_1440.png"))
    page.get_by_role("button",name="게임 시작").click()
    expect(page.locator(".map-footer")).to_be_visible(timeout=20000)
    expect(page.locator(".map-footer")).to_contain_text("1 내 국가 블록",timeout=10000)
    s=browser_state(page)
    assert s["me"]["compute_bonus"]==0 and s["me"]["platform"]=="desktop"
    geo=page.evaluate("async()=> (await fetch('/api/v1/map')).json()")
    features={f["id"]:f for f in geo["features"]}
    cap=s["capital_id"]
    expect(page.locator(".cw-map-loading")).to_have_count(0,timeout=30000)
    wait_zoom(page,16)
    page.wait_for_timeout(850)
    no_overflow(page,"1440x900")
    page.screenshot(path=str(ART/"qa_game_1440.png"))
    print("INITIAL",s["me"]["power"],len(features),zoom(page),flush=True)
    n=next(x for x in features[cap]["properties"]["neighbors"] if features[x]["properties"]["spawn_faction"] is None)
    # Actual geographic click at center of adjacent H3 cell. UI must then expose contest.
    canvas=page.locator(".cw-map-frame .maplibregl-canvas")
    if canvas.is_visible():
        box=canvas.bounding_box()
        x,y=xy(features[n]["properties"]["center"],features[cap]["properties"]["center"],box,16)
        page.mouse.click(x,y)
    else:
        page.get_by_role("button",name=features[n]["properties"]["name"],exact=True).click()
    expect(page.locator(".detail-panel")).to_contain_text(features[n]["properties"]["name"],timeout=10000)
    attack=page.get_by_role("button",name="영향력 경쟁 시작")
    expect(attack).to_be_enabled(timeout=10000)
    # Stale-state conflicts can occur naturally at a production tick, so refresh and retry once.
    for i in range(2):
        attack.click();page.get_by_role("dialog").get_by_role("button",name="확인",exact=True).click()
        page.wait_for_timeout(1800)
        claimed=next(r for r in browser_state(page)["regions"] if r["id"]==n)["faction_id"]=="aster"
        if claimed:break
    assert claimed,"geographic click/action failed to claim"
    expect(page.locator(".map-footer")).to_contain_text("2 내 국가 블록")
    page.wait_for_timeout(1200)
    assert zoom(page)<16,f"auto camera did not expand: {zoom(page)}"
    print("CLAIM",n,zoom(page),flush=True)
    page.screenshot(path=str(ART/"qa_expanded_1440.png"))
    page.get_by_title("세계 전체 보기").click()
    page.wait_for_function("Number(document.querySelector('.cw-map-coordinates').textContent.split('ZOOM ')[1].split(' ')[0])<1.5",timeout=10000)
    page.wait_for_timeout(1000)
    page.screenshot(path=str(ART/"qa_world_1440.png"))
    page.get_by_title("내 영토 중심으로 카메라 복귀").click()
    page.wait_for_timeout(1300)
    assert zoom(page)>14
    page.set_viewport_size({"width":1280,"height":720})
    page.wait_for_timeout(800)
    no_overflow(page,"1280x720")
    page.screenshot(path=str(ART/"qa_game_1280.png"))
    # Confirm compute off; perform one actual browser-worker test.
    view(page,"연산 네트워크")
    panel=page.locator(".cw-compute-panel")
    expect(panel).to_be_visible()
    expect(panel.locator(".cw-compute-badge")).to_have_text("OFF")
    checkbox=panel.get_by_role("checkbox")
    expect(checkbox).to_be_enabled(timeout=10000)
    start=panel.get_by_role("button",name="1회 테스트 시작")
    expect(start).to_be_disabled()
    checkbox.check();start.click()
    expect(panel.locator(".cw-compute-status")).to_contain_text("결과 검증 완료",timeout=30000)
    assert browser_state(page,"/compute/status")["cp"]==1
    assert 0<browser_state(page)["me"]["compute_bonus"]<=.5
    assert any("computeWorker" in u for u in workers),workers
    page.screenshot(path=str(ART/"qa_compute_1280.png"))
    print("DESKTOP_WORKER",browser_state(page)["me"]["capacity_tier"],flush=True)
    # Hold a real lease request before dispatch so cancellation is deterministically tested.
    # This does not fake a verified result or worker completion.
    page.wait_for_timeout(2300)
    held=[]
    page.route("**/api/v1/compute/lease",lambda route:held.append(route))
    checkbox.check();start.click()
    page.wait_for_function("document.querySelector('.cw-compute-status')?.textContent.includes('요청 중')",timeout=10000)
    stop=panel.get_by_role("button",name="즉시 중단")
    expect(stop).to_be_enabled(timeout=10000)
    stop.click()
    for route in held:
        try:route.abort()
        except Exception:pass
    page.unroute("**/api/v1/compute/lease")
    expect(panel.locator(".cw-compute-badge")).to_have_text("OFF",timeout=15000)
    off=browser_state(page,"/compute/status")
    assert not off["consent"] and off["cp"]==1,off
    print("STOP_PENDING",off["cp"],flush=True)
    # Navigate away during a pending lease, requiring unmount and revocation.
    held=[]
    page.route("**/api/v1/compute/lease",lambda route:held.append(route))
    checkbox.check();start.click()
    page.wait_for_function("document.querySelector('.cw-compute-status')?.textContent.includes('요청 중')",timeout=10000)
    view(page,"세계 지도")
    expect(panel).to_have_count(0,timeout=5000)
    for route in held:
        try:route.abort()
        except Exception:pass
    page.unroute("**/api/v1/compute/lease")
    page.wait_for_timeout(1000)
    assert not browser_state(page,"/compute/status")["consent"]
    print("NAV_STOP",flush=True)
    assert not errs,errs
    assert not external,external
    m=browser.new_context(viewport={"width":390,"height":844},device_scale_factor=1,is_mobile=True,has_touch=True)
    mp=m.new_page();mp.goto(URL);expect(mp.get_by_role("button",name="게임 시작")).to_be_enabled(timeout=20000)
    mp.get_by_role("button",name="노바리스 공화국",exact=False).click()
    # On mobile viewport profile should auto-select mobile; verify actual backend state.
    mp.get_by_role("button",name="게임 시작").click()
    expect(mp.locator(".map-footer")).to_be_attached(timeout=20000)
    ms=browser_state(mp);assert ms["me"]["platform"]=="mobile";assert ms["me"]["id"]!=s["me"]["id"];assert next(r for r in ms["regions"] if r["id"]==n)["faction_id"]=="aster"
    mp.wait_for_timeout(1000);no_overflow(mp,"390x844")
    mp.screenshot(path=str(ART/"qa_mobile_390.png"),full_page=True)
    print("MOBILE_PROFILE",ms["me"]["power"],ms["me"]["compute_bonus"],flush=True)
    mp.locator(".mobile-nav button").filter(has_text="연산").click()
    mpanel=mp.locator(".cw-compute-panel")
    expect(mpanel).to_be_visible(timeout=10000)
    expect(mpanel.locator(".cw-compute-badge")).to_have_text("OFF")
    mcheck=mpanel.get_by_role("checkbox")
    expect(mcheck).to_be_enabled(timeout=10000)
    mcheck.check();mpanel.get_by_role("button",name="1회 테스트 시작").click()
    expect(mpanel.locator(".cw-compute-status")).to_contain_text("결과 검증 완료",timeout=30000)
    mstate=browser_state(mp)
    assert mstate["me"]["compute_bonus"]==.1, mstate["me"]
    assert browser_state(mp,"/compute/status")["cp"]==1
    assert not browser_state(mp,"/compute/status")["consent"]
    mp.screenshot(path=str(ART/"qa_mobile_compute_390.png"),full_page=True)
    print("MOBILE_WORKER",mstate["me"]["capacity_tier"],mstate["me"]["compute_bonus"],flush=True)
    m.close()

def main():
    with TemporaryDirectory(prefix="cw-ui-qa-") as td:
        env=os.environ.copy();env["PYTHONPATH"]=str(ROOT/".pydeps")+os.pathsep+str(ROOT);env["CW_DATABASE"]=str(Path(td)/"qa.sqlite3")
        procs=[]
        logs=[]
        try:
            for args,cwd,filename in [([sys.executable,"-m","uvicorn","backend.main:app","--host","127.0.0.1","--port","8000"],ROOT,"backend.log")]:
                log=open(Path(td)/filename,"w+");logs.append(log)
                procs.append(subprocess.Popen(args,cwd=cwd,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True))
            wait_url("http://127.0.0.1:8000/api/v1/health")
            wait_url(URL)
            with sync_playwright() as p:
                b=p.chromium.launch(**({"executable_path":CHROMIUM} if CHROMIUM else {}),args=ARGS)
                c=b.new_context(viewport={"width":1440,"height":900},device_scale_factor=1)
                try:run(c.new_page(),b)
                finally:b.close()
            print("BROWSER_SMOKE_PASS",flush=True)
        except Exception:
            for log in logs:
                log.seek(0);print("SERVER LOG:",log.read()[-3000:],flush=True)
            raise
        finally:
            for proc in procs:
                try:os.killpg(proc.pid,signal.SIGTERM);proc.wait(timeout=4)
                except ProcessLookupError:pass
                except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGKILL)
            for log in logs:log.close()

if __name__=="__main__":main()
