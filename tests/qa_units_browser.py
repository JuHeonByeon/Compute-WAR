"""Actual Android-marker UI production timer test and rotation, temporary DB only."""
import qa_cities_browser as b
import qa_play_browser as play
import qa_landscape_browser as land
from qa_map_first_browser import dims
from playwright.sync_api import expect

def open_units(pg):
    land.tap(pg,pg.locator('.mobile-nav button').filter(has_text='전체'))
    land.tap(pg,pg.locator('.sidebar.sidebar-open .nav-item').filter(has_text='전력 생산·정비'))
    expect(pg.locator('.detail-panel')).to_be_visible()
    expect(b.button(pg,'전차 생산')).to_be_enabled(timeout=10000)

def run(browser,clockfile):
    ctx,pg,e,x,r,w=land.new_android(browser,844,390)
    s=play.enter_android(pg)
    dims(pg,'844x390 default before units')
    token=pg.evaluate("sessionStorage.getItem('compute-war-v4-android-session')")
    open_units(pg)
    pg.screenshot(path=str(b.ART/'units_android_catalog_844.png'))
    land.tap(pg,b.button(pg,'전차 생산'))
    dialog=pg.get_by_role('dialog')
    expect(dialog).to_contain_text('전차 생산 확인')
    pg.screenshot(path=str(b.ART/'units_android_confirm_844.png'))
    land.rotate(pg,390,844)
    expect(dialog).to_be_visible()
    land.tap(pg,dialog.get_by_role('button',name='확인',exact=True))
    producing=pg.locator('[data-unit-status=producing]')
    expect(producing).to_be_attached(timeout=10000)
    expect(producing.locator('.unit-countdown')).to_be_attached()
    producing.scroll_into_view_if_needed()
    pg.screenshot(path=str(b.ART/'units_android_producing_390.png'))
    st=play.token_state(pg)['me']
    assert st['units']['ready_power']==0 and st['units']['occupied']==1
    assert st['resources']=={k:s['me']['resources'][k]-v for k,v in {'food':30,'materials':45,'energy':20}.items()}
    clockfile.write_text('29')
    b.refresh_ui(pg)
    expect(producing).to_be_attached()
    assert play.token_state(pg)['me']['units']['ready_power']==0
    clockfile.write_text('30')
    b.refresh_ui(pg)
    ready=pg.locator('[data-unit-status=ready]')
    expect(ready).to_be_attached(timeout=10000)
    assert play.token_state(pg)['me']['units']['ready_power']==25
    ready.scroll_into_view_if_needed()
    pg.screenshot(path=str(b.ART/'units_android_ready_390.png'))
    land.rotate(pg,844,390)
    expect(ready).to_be_attached()
    ready.scroll_into_view_if_needed()
    pg.screenshot(path=str(b.ART/'units_android_ready_844.png'))
    land.tap(pg,pg.get_by_role('button',name='명령 패널 닫기',exact=True))
    expect(pg.locator('.detail-panel')).to_be_hidden()
    dims(pg,'844x390 after units panel')
    assert token==pg.evaluate("sessionStorage.getItem('compute-war-v4-android-session')")
    play.assert_no_android_compute(pg,e,x,r,w)
    ctx.close()
    print('UNITS_BROWSER_PASS actual resource confirmation, rotate, producing countdown, controlled 29/30s ready transition, map restored',flush=True)
if __name__=='__main__':
    b.run=run;b.main()
