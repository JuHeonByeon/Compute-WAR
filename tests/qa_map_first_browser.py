"""Real Android-marker Chromium map-first responsive and UI regression (isolated DB)."""
import re
import qa_cities_browser as b
import qa_play_browser as play
import qa_landscape_browser as land
from playwright.sync_api import expect

def zoom(pg):
    return float(re.search(r'ZOOM\s+([0-9.]+)',pg.locator('.cw-map-coordinates').text_content()).group(1))

def dims(pg,label,closed=True):
    d=pg.evaluate("""() => {
      const info=s=>{const e=document.querySelector(s),r=e?.getBoundingClientRect();return e?{x:r.x,y:r.y,w:r.width,h:r.height,display:getComputedStyle(e).display,visible:!!(r.width&&r.height&&getComputedStyle(e).visibility!=='hidden'&&getComputedStyle(e).display!=='none')}:null};
      const map=info('.map-stage'), canvas=info('.maplibregl-canvas');
      let hits=0,total=0;
      if(canvas&&canvas.visible){for(let i=1;i<=9;i++)for(let j=1;j<=9;j++){let x=canvas.x+canvas.w*i/10,y=canvas.y+canvas.h*j/10;total++;if(document.elementFromPoint(x,y)?.classList.contains('maplibregl-canvas'))hits++}}
      return {w:innerWidth,h:innerHeight,sw:document.documentElement.scrollWidth,sh:document.documentElement.scrollHeight,map,canvas,panel:info('.detail-panel'),hits,total};
    }""")
    assert d['sw']<=d['w']+2 and d['sh']<=d['h']+2,(label,d)
    assert d['map']['w']/d['w']>=.90,(label,d)
    assert d['map']['h']/d['h']>=.60,(label,d)
    if closed:
        assert not d['panel'] or not d['panel']['visible'] or d['panel']['w']==0 or d['panel']['h']==0,(label,d)
        assert d['hits']/d['total']>=.55,(label,d)
    d['map_pct']=round(d['map']['w']*d['map']['h']/(d['w']*d['h'])*100,1)
    d['touch_pct']=round(d['hits']/max(1,d['total'])*100,1)
    print("MAP_FIRST",label,d,flush=True)
    return d

def ctx_visible(pg,name):
    # Compact contextual preview (not full command drawer) must identify the tapped tile.
    expect(pg.locator('.territory-context')).to_be_visible()
    expect(pg.locator('.territory-context')).to_contain_text(name)

def show_detail(pg):
    land.tap(pg,pg.locator('.territory-context').get_by_role('button',name='영토 상세 보기',exact=True))
    expect(pg.locator('.detail-panel')).to_be_visible()

def hide_detail(pg):
    land.tap(pg,pg.get_by_role('button',name='명령 패널 닫기',exact=True))
    expect(pg.locator('.detail-panel')).to_be_hidden()

def pick_neighbor(pg,s):
    fs=b.geo(pg);cap=s['capital_id'];owners={r['id']:r['owner_id'] for r in s['regions']}
    b.wait_zoom(pg,16)
    pg.wait_for_timeout(500)
    canvas=pg.locator('.cw-map-frame .maplibregl-canvas')
    box=canvas.bounding_box()
    for n in fs[cap]['properties']['neighbors']:
        if owners[n] is not None:continue
        x,y=b.xy(fs[n]['properties']['center'],fs[cap]['properties']['center'],box,16)
        hit=pg.evaluate("(p)=>document.elementFromPoint(p[0],p[1])?.classList.contains('maplibregl-canvas')",[x,y])
        if not hit:continue
        pg.touchscreen.tap(x,y);pg.wait_for_timeout(300)
        name=fs[n]['properties']['name']
        if pg.locator('.territory-context').is_visible() and name in pg.locator('.territory-context').inner_text():return n,name
    raise AssertionError('No neighboring neutral tile selected through real touch')

def pan(pg,ctx):
    canvas=pg.locator('.maplibregl-canvas');box=canvas.bounding_box()
    before=pg.locator('.cw-map-coordinates').text_content()
    # Real touch swipe via Chrome DevTools protocol, never a fabricated app state.
    x=box['x']+box['width']*.48;y=box['y']+box['height']*.5
    assert pg.evaluate("(p)=>document.elementFromPoint(...p)?.classList.contains('maplibregl-canvas')",[x,y])
    c=ctx.new_cdp_session(pg)
    c.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x,'y':y}]})
    for i in range(1,9):
        c.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x+95*i/8,'y':y-20*i/8}]})
        pg.wait_for_timeout(30)
    c.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
    pg.wait_for_timeout(750)
    assert pg.locator('.cw-map-coordinates').text_content()!=before,'Touch pan did not move map'
    c.detach()

def run(browser,clockfile):
    ctx,pg,errors,external,requests,workers=land.new_android(browser,844,390)
    s=play.enter_android(pg)
    expect(pg.locator('.detail-panel')).to_be_hidden()
    dims(pg,'844x390 default')
    pg.screenshot(path=str(b.ART/'map_first_android_default_844.png'))
    token=pg.evaluate("sessionStorage.getItem('compute-war-v4-android-session')")
    pan(pg,ctx)
    land.tap(pg,pg.get_by_title('내 영토 중심으로 카메라 복귀'))
    b.wait_zoom(pg,16)
    tile,name=pick_neighbor(pg,s)
    ctx_visible(pg,name)
    expect(pg.locator('.territory-context').get_by_role('button',name='육각형 영토 확보',exact=True)).to_be_enabled()
    expect(pg.locator('.detail-panel')).to_be_hidden()
    dims(pg,'844x390 selected')
    pg.screenshot(path=str(b.ART/'map_first_android_selected_844.png'))
    land.rotate(pg,390,844)
    ctx_visible(pg,name);dims(pg,'390x844 selected')
    pg.screenshot(path=str(b.ART/'map_first_android_selected_390.png'))
    show_detail(pg)
    expect(pg.locator('.detail-panel')).to_contain_text(name)
    expect(pg.locator('.detail-panel').get_by_role('button',name='육각형 영토 확보',exact=True)).to_be_enabled()
    pg.screenshot(path=str(b.ART/'map_first_android_detail_390.png'))
    land.tap(pg,pg.locator('.detail-panel').get_by_role('button',name='육각형 영토 확보',exact=True))
    dialog=pg.get_by_role('dialog');expect(dialog).to_be_visible()
    land.rotate(pg,640,360)
    expect(dialog).to_be_visible()
    land.tap(pg,dialog.get_by_role('button',name='확인',exact=True))
    b.sync_until(pg,lambda st:any(r['id']==tile and r['owner_id']==s['me']['id'] for r in st['regions']))
    expect(pg.locator('.map-footer')).to_contain_text('2 개인 블록')
    assert token==pg.evaluate("sessionStorage.getItem('compute-war-v4-android-session')")
    if pg.locator('.detail-panel').is_visible():hide_detail(pg)
    if pg.locator('.territory-context').is_visible():land.tap(pg,pg.get_by_role('button',name='선택 영토 닫기',exact=True))
    dims(pg,'640x360 after claim')
    pg.screenshot(path=str(b.ART/'map_first_android_claim_640.png'))
    land.tap(pg,pg.get_by_title('세계 전체 보기'));pg.wait_for_timeout(1200)
    assert zoom(pg)<2.2
    pg.screenshot(path=str(b.ART/'map_first_android_world_640.png'))
    land.tap(pg,pg.get_by_title('내 영토 중심으로 카메라 복귀'));pg.wait_for_timeout(1200)
    assert zoom(pg)>12
    land.tap(pg,pg.get_by_role('button',name='축소',exact=True))
    pg.wait_for_timeout(800)
    land.tap(pg,pg.get_by_role('button',name='확대',exact=True))
    pg.wait_for_timeout(800)
    land.rotate(pg,390,844);dims(pg,'390x844 map closed')
    pg.screenshot(path=str(b.ART/'map_first_android_default_390.png'))
    # Menu functionality preserves Android policy boundaries.
    land.tap(pg,pg.locator('.mobile-nav button').filter(has_text='전체'))
    expect(pg.locator('.sidebar.sidebar-open')).to_be_visible()
    for label in ['기술 연구','연맹 & 제안','도시 랭킹','설정','시장·의원 선거','도시 대전','나의 도시','초대 & 영토 한도']:
        if not pg.locator('.sidebar.sidebar-open').is_visible():land.tap(pg,pg.locator('.mobile-nav button').filter(has_text='전체'))
        menu=pg.locator('.sidebar.sidebar-open .nav-item').filter(has_text=label)
        land.tap(pg,menu)
        expect(pg.locator('.detail-panel')).to_be_visible()
        expect(pg.locator('.sidebar.sidebar-open')).to_have_count(0)
        hide_detail(pg)
    land.tap(pg,pg.locator('.mobile-nav button').filter(has_text='초대'))
    expect(pg.locator('.detail-panel')).to_contain_text('게임 코인')
    expect(b.button(pg,'모의 슬롯 확장')).to_have_count(0)
    old=play.token_state(pg)['me']['coins']
    land.tap(pg,b.button(pg,'코인 5 → 재료 10'))
    land.tap(pg,pg.get_by_role('dialog').get_by_role('button',name='확인',exact=True))
    b.sync_until(pg,lambda st:st['me']['coins']==old-5)
    hide_detail(pg)
    dims(pg,'390x844 restored after menu')
    assert token==pg.evaluate("sessionStorage.getItem('compute-war-v4-android-session')")
    play.assert_no_android_compute(pg,errors,external,requests,workers)
    ctx.close()
    # Ordinary web desktop behavior remains available and unmodified.
    c,w,we,wx=b.launch_page(browser,1280,720)
    expect(w.locator('.profile-options .profile-option')).to_have_count(2)
    st=b.enter(w,'춘천','데스크톱')
    assert st['me']['client_scope']=='web' and st['me']['platform']=='desktop'
    b.no_overflow(w,'desktop 1280x720')
    expect(w.locator('.detail-panel')).to_be_visible()
    expect(w.locator('.nav-item').filter(has_text='연산 네트워크')).to_have_count(1)
    b.view(w,'초대 & 영토 한도')
    expect(b.button(w,'모의 슬롯 확장')).to_be_visible()
    b.finish_checks(we,wx);c.close()
    print('MAP_FIRST_ANDROID_PASS real map coverage and touch pan/claim, detail and rotation, menus and coin, no compute or mock, desktop unchanged',flush=True)

if __name__=='__main__':
    b.run=run
    b.main()
