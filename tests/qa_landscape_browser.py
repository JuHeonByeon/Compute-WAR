"""Live Chromium Android landscape layout and rotation regression (isolated DB)."""
import qa_cities_browser as b
import qa_play_browser as play
from playwright.sync_api import expect

def layout(pg,label,landscape=True):
    result=pg.evaluate("""() => {
      let info=s=>{let e=document.querySelector(s),r=e?.getBoundingClientRect();return e?{x:r.x,y:r.y,w:r.width,h:r.height,client:e.clientHeight,scroll:e.scrollHeight,display:getComputedStyle(e).display}:null};
      return {w:innerWidth,h:innerHeight,sw:document.documentElement.scrollWidth,sh:document.documentElement.scrollHeight,
       map:info('.map-stage'),panel:info('.detail-panel'),body:info('.detail-content'),nav:info('.mobile-nav'),head:info('.topbar')};
    }""")
    assert result['sw']<=result['w']+2,(label,result)
    if landscape:
        assert result['sh']<=result['h']+2,(label,result)
        m,p,n=result['map'],result['panel'],result['nav']
        assert m['w']>p['w'] and m['h']>=130,(label,result)
        assert m['x']+m['w']<=p['x']+2,(label,result)
        assert n['y']+n['h']<=result['h']+2 and n['h']>=42,(label,result)
        assert p['y']+p['h']<=n['y']+2,(label,result)
        assert result['body']['client']>90 and result['body']['scroll']>=result['body']['client'],(label,result)
    print("LANDSCAPE_LAYOUT",label,result,flush=True)
    return result

def new_android(browser,width,height):
    ctx=browser.new_context(viewport={'width':width,'height':height},device_scale_factor=1,is_mobile=True,has_touch=True,user_agent=play.UA)
    pg=ctx.new_page();errors=[];external=[];req=[];workers=[]
    pg.on('pageerror',lambda e:errors.append(str(e)))
    pg.on('request',lambda r:req.append(r.url))
    pg.on('request',lambda r:external.append(r.url) if r.url.startswith(('http://','https://')) and not r.url.startswith(b.URL+'/') else None)
    pg.on('worker',lambda w:workers.append(w.url))
    pg.goto(b.URL)
    expect(b.button(pg,'시민으로 입장')).to_be_enabled(timeout=30000)
    expect(pg.locator('.android-profile')).to_contain_text('Android 모바일 전용')
    expect(pg.locator('.profile-options .profile-option')).to_have_count(0)
    pg.screenshot(path=str(b.ART/'landscape_android_lobby_844.png'))
    return ctx,pg,errors,external,req,workers

def select_neighbor(pg,s):
    fs=b.geo(pg);cap=s['capital_id'];owners={r['id']:r['owner_id'] for r in s['regions']}
    candidates=[n for n in fs[cap]['properties']['neighbors'] if owners[n] is None]
    b.wait_zoom(pg,16)
    pg.wait_for_timeout(600)
    canvas=pg.locator('.cw-map-frame .maplibregl-canvas')
    expect(canvas).to_be_visible()
    box=canvas.bounding_box()
    for candidate in candidates:
        x,y=b.xy(fs[candidate]['properties']['center'],fs[cap]['properties']['center'],box,16)
        reachable=pg.evaluate("(p)=>document.elementFromPoint(p[0],p[1])?.classList.contains('maplibregl-canvas')",[x,y])
        if not reachable:continue
        pg.touchscreen.tap(x,y)
        pg.wait_for_timeout(250)
        if fs[candidate]['properties']['name'] in pg.locator('.detail-panel').inner_text():
            return candidate, fs[candidate]['properties']['name']
    raise AssertionError('No actionable neighboring hex selected by actual touch')

def rotate(pg,w,h):
    pg.set_viewport_size({'width':w,'height':h})
    pg.wait_for_function("(d)=>innerWidth===d[0]&&innerHeight===d[1]",arg=[w,h])
    pg.wait_for_timeout(800)

def tap(pg,selector):
    expect(selector).to_be_visible(); selector.tap()

def run(browser,clockfile):
    ctx,pg,err,ext,req,workers=new_android(browser,844,390)
    s=play.enter_android(pg)
    layout(pg,'844x390')
    pg.screenshot(path=str(b.ART/'landscape_android_game_844.png'))
    identity=pg.evaluate("sessionStorage.getItem('compute-war-v4-android-session')")
    tile,name=select_neighbor(pg,s)
    expect(pg.locator('.detail-panel')).to_contain_text(name)
    expect(b.button(pg,'육각형 영토 확보')).to_be_enabled()
    rotate(pg,390,844);layout(pg,'390x844',False)
    expect(pg.locator('.detail-panel')).to_contain_text(name)
    pg.screenshot(path=str(b.ART/'landscape_android_portrait_390.png'))
    rotate(pg,640,360);layout(pg,'640x360')
    assert identity==pg.evaluate("sessionStorage.getItem('compute-war-v4-android-session')")
    expect(pg.locator('.detail-panel')).to_contain_text(name)
    expect(b.button(pg,'육각형 영토 확보')).to_be_enabled()
    tap(pg,b.button(pg,'육각형 영토 확보'))
    modal=pg.get_by_role('dialog')
    expect(modal).to_be_visible()
    pg.screenshot(path=str(b.ART/'landscape_android_modal_640.png'))
    # Rotate while confirmation is open: must retain pending action and selection.
    rotate(pg,844,390)
    expect(modal).to_be_visible()
    tap(pg,modal.get_by_role('button',name='확인',exact=True))
    b.sync_until(pg,lambda st:any(r['id']==tile and r['owner_id']==s['me']['id'] for r in st['regions']))
    expect(pg.locator('.map-footer')).to_contain_text('2 개인 블록')
    pg.screenshot(path=str(b.ART/'landscape_android_claim_844.png'))
    tap(pg,pg.get_by_title('세계 전체 보기'))
    pg.wait_for_timeout(1200)
    assert b.zoom(pg)<2.2
    pg.screenshot(path=str(b.ART/'landscape_android_world_844.png'))
    tap(pg,pg.get_by_title('내 영토 중심으로 카메라 복귀'))
    pg.wait_for_timeout(1200)
    assert b.zoom(pg)>12
    # At compact landscape size, touch drawer and navigation must remain usable.
    rotate(pg,640,360)
    tap(pg,pg.locator('.mobile-nav button').filter(has_text='전체'))
    expect(pg.locator('.sidebar.sidebar-open')).to_be_visible()
    expect(pg.locator('.sidebar.sidebar-open').get_by_role('button',name='기술 연구',exact=False)).to_be_visible()
    pg.screenshot(path=str(b.ART/'landscape_android_drawer_640.png'))
    tap(pg,pg.locator('.sidebar.sidebar-open .nav-item').filter(has_text='기술 연구'))
    expect(pg.locator('.detail-panel')).to_contain_text('기술 연구')
    expect(pg.locator('.sidebar.sidebar-open')).to_have_count(0)
    tap(pg,pg.locator('.mobile-nav button').filter(has_text='초대'))
    expect(pg.locator('.detail-panel')).to_contain_text('게임 코인')
    expect(b.button(pg,'모의 슬롯 확장')).to_have_count(0)
    old=play.token_state(pg)['me']['coins']
    tap(pg,b.button(pg,'코인 5 → 재료 10'))
    tap(pg,pg.get_by_role('dialog').get_by_role('button',name='확인',exact=True))
    b.sync_until(pg,lambda st:st['me']['coins']==old-5)
    layout(pg,'640x360 invite')
    pg.screenshot(path=str(b.ART/'landscape_android_invite_640.png'))
    assert identity==pg.evaluate("sessionStorage.getItem('compute-war-v4-android-session')")
    play.assert_no_android_compute(pg,err,ext,req,workers)
    ctx.close()
    # Non-Android desktop still has two profiles and original features.
    c,w,we,wx=b.launch_page(browser,1280,720)
    expect(w.locator('.profile-options .profile-option')).to_have_count(2)
    st=b.enter(w,'춘천','데스크톱')
    assert st['me']['client_scope']=='web' and st['me']['platform']=='desktop'
    b.no_overflow(w,'desktop 1280x720')
    expect(w.locator('.nav-item').filter(has_text='연산 네트워크')).to_have_count(1)
    b.view(w,'초대 & 영토 한도')
    expect(b.button(w,'모의 슬롯 확장')).to_be_visible()
    b.finish_checks(we,wx)
    c.close()
    print('LANDSCAPE_ANDROID_PASS: touch claim, selection/session preserved across portrait and landscape, rotated confirmation, drawer, coin, no Android compute/mock, desktop unchanged',flush=True)

if __name__=='__main__':
    b.run=run
    b.main()
