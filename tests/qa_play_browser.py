"""Real Chromium Android-marker web UI test, not an Android WebView/emulator certification.

Uses frozen frontend dist, isolated local FastAPI app and controllable test clock
from v4 QA harness. Optional CW_CHROMIUM_PATH points to a local Chromium binary.
"""
import math
import qa_cities_browser as base
from playwright.sync_api import expect

UA="Mozilla/5.0 (Linux; Android 14; QA Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36 ComputeWarAndroid/4.0"

def token_state(pg,path="/state"):
    # Select the actual Android-mode session key; no fabricated token or UI state.
    return pg.evaluate("""async (path) => {
      const token=sessionStorage.getItem('compute-war-v4-android-session');
      if(!token)throw Error('Android session token missing');
      const r=await fetch('/api/v4'+path,{headers:{Authorization:'Bearer '+token,'X-Compute-War-Client':'android'}});
      if(!r.ok)throw Error('API '+r.status);
      return r.json()
    }""",path)

def android_page(browser,marker=True,query=False):
    opts={"viewport":{"width":390,"height":844},"device_scale_factor":1,"is_mobile":True,"has_touch":True}
    if marker:opts["user_agent"]=UA
    ctx=browser.new_context(**opts)
    pg=ctx.new_page();errors=[];external=[];requests=[];workers=[]
    pg.on("pageerror",lambda e:errors.append(str(e)))
    pg.on("request",lambda req:requests.append(req.url))
    pg.on("request",lambda req:external.append(req.url) if req.url.startswith(("http://","https://")) and not req.url.startswith(base.URL+"/") else None)
    pg.on("worker",lambda worker:workers.append(worker.url))
    pg.goto(base.URL+("?client=android" if query else ""))
    expect(base.button(pg,"시민으로 입장")).to_be_enabled(timeout=30000)
    expect(pg.locator(".android-profile")).to_contain_text("Android 모바일 전용")
    expect(pg.locator(".profile-options .profile-option")).to_have_count(0)
    return ctx,pg,errors,external,requests,workers

def enter_android(pg,city="원주",invite=None):
    pg.locator(".city-options .faction-option").filter(has_text=city).click()
    if invite:pg.get_by_placeholder("지인에게 받은 코드").fill(invite)
    base.button(pg,"시민으로 입장").click()
    expect(pg.locator(".map-footer")).to_be_attached(timeout=30000)
    pg.wait_for_function("!document.querySelector('.cw-map-loading')",timeout=30000)
    st=token_state(pg)
    assert st["me"]["platform"]=="mobile" and st["me"]["client_scope"]=="android"
    assert st["me"]["compute_bonus"]==0 and st["me"]["cp"]==0
    expect(pg.locator(".nav-item").filter(has_text="연산 네트워크")).to_have_count(0)
    expect(pg.locator(".device-footer")).not_to_contain_text("연산 설정")
    expect(pg.locator(".cw-compute-panel")).to_have_count(0)
    return st

def mobile_view(pg,label):
    if label=="초대":
        pg.locator(".mobile-nav button").filter(has_text="초대").click()
        base.refresh_ui(pg)
    else:
        base.view(pg,label,True)

def geographic_claim(pg):
    s=token_state(pg);fs=base.geo(pg);cap=s["capital_id"]
    owners={r["id"]:r["owner_id"] for r in s["regions"]}
    candidates=[n for n in fs[cap]["properties"]["neighbors"] if owners[n] is None]
    assert candidates
    base.wait_zoom(pg,16)
    pg.evaluate("window.scrollTo(0,0)");pg.wait_for_timeout(500)
    canvas=pg.locator(".cw-map-frame .maplibregl-canvas")
    if canvas.is_visible():
        box=canvas.bounding_box();origin=fs[cap]["properties"]["center"]
        # Pick neutral center well away from top overlay and right toolbar.
        positions=[(n,*base.xy(fs[n]["properties"]["center"],origin,box,16)) for n in candidates]
        positions.sort(key=lambda item:abs(item[1]-(box["x"]+box["width"]*.40))+abs(item[2]-(box["y"]+box["height"]*.53)))
        n=None
        for candidate,x,y in positions:
            if 10<x<340 and 220<y<650:
                pg.mouse.click(x,y);pg.wait_for_timeout(250)
                if fs[candidate]["properties"]["name"] in pg.locator(".detail-panel").inner_text():
                    n=candidate;break
        assert n is not None,"mobile canvas could not select neighboring hex"
    else:
        n=candidates[0]
        pg.get_by_role("button",name=fs[n]["properties"]["name"],exact=True).click()
    expect(base.button(pg,"육각형 영토 확보")).to_be_enabled(timeout=10000)
    base.confirm(pg,"육각형 영토 확보")
    base.sync_until(pg,lambda st:any(r["id"]==n and r["owner_id"]==s["me"]["id"] for r in st["regions"]))
    return n

def assert_no_android_compute(pg,errors,external,requests,workers):
    assert not errors,errors
    assert not external,external
    assert not any("/api/v4/compute" in u for u in requests), "Android UI initiated compute API"
    assert not any("computeworker" in u.lower() or "computepanel-" in u.lower() for u in [*requests,*workers]),"Android loaded compute module/worker"
    expect(pg.locator(".cw-compute-panel")).to_have_count(0)

def run(browser,clockfile):
    a,pg,err,ext,req,workers=android_page(browser,marker=True)
    pg.screenshot(path=str(base.ART/"play_android_lobby.png"),full_page=True)
    sa=enter_android(pg)
    base.no_overflow(pg,"Android 390x844")
    pg.evaluate("window.scrollTo(0,0)");pg.wait_for_timeout(300)
    pg.screenshot(path=str(base.ART/"play_android_game.png"))
    r=geographic_claim(pg)
    assert token_state(pg)["me"]["owned_count"]==2
    expect(pg.locator(".map-footer")).to_contain_text("2 개인 블록")
    pg.evaluate("window.scrollTo(0,0)");pg.wait_for_timeout(600)
    pg.screenshot(path=str(base.ART/"play_android_claim.png"))
    # Actual Android UI election action; no compute/profile/mock purchase required.
    base.elect_ui(pg,mobile=True)
    assert next(c for c in token_state(pg)["cities"] if c["id"]=="wonju")["mayor_id"]==sa["me"]["id"]
    pg.locator(".detail-panel").scroll_into_view_if_needed()
    pg.screenshot(path=str(base.ART/"play_android_election.png"))
    mobile_view(pg,"초대")
    expect(base.button(pg,"모의 슬롯 확장")).to_have_count(0)
    code=pg.get_by_label("나의 초대 코드").input_value()
    assert code==token_state(pg)["me"]["invite_code"]
    old=token_state(pg)["me"]
    base.confirm(pg,"코인 5 → 재료 10")
    base.sync_until(pg,lambda st:st["me"]["coins"]==old["coins"]-5)
    assert token_state(pg)["me"]["resources"]["materials"]==old["resources"]["materials"]+10
    # Query-only Android QA mode must also choose mobile and set app scope via header.
    b,q,berr,bext,breq,bworkers=android_page(browser,marker=False,query=True)
    sb=enter_android(q,invite=code)
    assert sb["capital_id"]!=sa["capital_id"]
    geographic_claim(q)
    expect(base.button(q,"발전 · 재료 30")).to_be_enabled(timeout=10000)
    base.button(q,"발전 · 재료 30").click()
    base.sync_until(q,lambda st:any(r["owner_id"]==st["me"]["id"] and r["level"]==2 for r in st["regions"]))
    assert token_state(pg)["me"]["invite_qualified_count"]==0
    clockfile.write_text("65")
    pg.bring_to_front();base.refresh_ui(pg)
    expect(base.button(pg,"초대 한도 보상 받기")).to_be_enabled(timeout=12000)
    base.button(pg,"초대 한도 보상 받기").click()
    base.sync_until(pg,lambda s:s["me"]["slot_limit"]==8)
    assert token_state(pg)["me"]["invite_qualified_count"]==0
    assert_no_android_compute(pg,err,ext,req,workers)
    assert_no_android_compute(q,berr,bext,breq,bworkers)
    # Normal desktop browser stays V4, profile menu/compute/mock remain available.
    c,w,we,wx=base.launch_page(browser,1280,720)
    expect(base.button(w,"시민으로 입장")).to_be_enabled(timeout=30000)
    expect(w.locator(".profile-options .profile-option")).to_have_count(2)
    sw=base.enter(w,"강릉","데스크톱")
    assert sw["me"]["client_scope"]=="web" and sw["me"]["platform"]=="desktop"
    expect(w.locator(".nav-item").filter(has_text="연산 네트워크")).to_have_count(1)
    base.view(w,"초대 & 영토 한도")
    expect(base.button(w,"모의 슬롯 확장")).to_be_visible()
    base.finish_checks(we,wx)
    print("PLAY_ANDROID_BROWSER_PASS: mobile UA + query scope, actual claim/election/invite/coin, web mode unchanged, no compute requests or compute worker/module",flush=True)
    for ctx in [a,b,c]:ctx.close()

if __name__=="__main__":
    base.run=run
    base.main()
