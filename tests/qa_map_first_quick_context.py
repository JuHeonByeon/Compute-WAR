"""Live direct compact Android territory claim and build regression."""
import qa_cities_browser as b
import qa_play_browser as play
import qa_landscape_browser as land
from qa_map_first_browser import pick_neighbor,ctx_visible

def run(browser,clockfile):
    ctx,pg,e,x,r,w=land.new_android(browser,844,390)
    s=play.enter_android(pg)
    tile,name=pick_neighbor(pg,s)
    ctx_visible(pg,name)
    context=pg.locator('.territory-context')
    land.tap(pg,context.get_by_role('button',name='육각형 영토 확보',exact=True))
    land.tap(pg,pg.get_by_role('dialog').get_by_role('button',name='확인',exact=True))
    b.sync_until(pg,lambda st:any(t['id']==tile and t['owner_id']==s['me']['id'] for t in st['regions']))
    if context.is_visible():
        ctx_visible(pg,name)
        land.tap(pg,context.get_by_role('button',name='발전 · 재료 30',exact=True))
    else:
        # If UI closes context on completion, select owned capital by real map touch.
        land.tap(pg,pg.get_by_title('내 영토 중심으로 카메라 복귀'))
        pg.wait_for_timeout(1200)
        box=pg.locator('.maplibregl-canvas').bounding_box()
        pg.touchscreen.tap(box['x']+box['width']/2, box['y']+box['height']/2)
        land.tap(pg,context.get_by_role('button',name='발전 · 재료 30',exact=True))
    b.sync_until(pg,lambda st:any(t['owner_id']==s['me']['id'] and t['level']==2 for t in st['regions']))
    expect_panel=pg.locator('.detail-panel')
    assert not expect_panel.is_visible()
    play.assert_no_android_compute(pg,e,x,r,w)
    pg.screenshot(path=str(b.ART/'map_first_android_direct_build_844.png'))
    ctx.close()
    print('MAP_FIRST_DIRECT_CONTEXT_PASS claim and build without overlay',flush=True)
if __name__=='__main__':
    b.run=run;b.main()
