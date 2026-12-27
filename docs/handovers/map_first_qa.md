# Android map-first private build independent QA

Verified using actual local FastAPI/SQLite and frozen web assets `index-Dd6KZ2bC.js` / `index-ByWhGfrn.css`. Browser is actual Chromium with WebGL2; Android UA and touch emulation, not physical Android OS/WebView. No production records, public deployment, payment or store upload.

## Reproduce

```sh
PYTHONPATH=.pydeps:. python tests/qa_play_android.py
PYTHONPATH=.pydeps:. CW_CHROMIUM_PATH=/tmp/chromium python tests/qa_map_first_browser.py
PYTHONPATH=.pydeps:. CW_CHROMIUM_PATH=/tmp/chromium python tests/qa_map_first_quick_context.py
```

API/native origin regression **9/9 PASS (1.813s)**. Full browser **PASS**, separate direct compact claim and build browser **PASS**. Each harness starts isolated temporary DB, uses actual entrypoint and real session, and closes subprocess.

## Measured map coverage

| Viewport | Actual map canvas | Full viewport map area | Width | Sampled hit points reaching map | Document overflow |
|---|---:|---:|---:|---:|---|
| 844×390 default | 844×298 | 76.4% | 100% | 77/81 (95.1%) | none |
| 844×390 selected | 844×298 | 76.4% | 100% | 58/81 (71.6%) | none |
| 390×844 default | 390×704 | 83.4% | 100% | 77/81 (95.1%) | none |
| 390×844 selected | 390×704 | 83.4% | 100% | 59/81 (72.8%) | none |
| 640×360 after claim, toast displayed | 640×268 | 74.4% | 100% | 60/81 (74.1%) | none |
| 390×844 menu closed, toast displayed | 390×704 | 83.4% | 100% | 68/81 (84.0%) | none |

Sampled hit coverage is elementFromPoint on a 9×9 canvas grid, not precise total unobstructed geometric area. Map stage/canvas occupies full width at all three tested sizes; default large command panel not rendered. Context panel intentionally reduces touch area; user can close it. Hidden overlays did not intercept most points; direct actual touch pan and map controls worked.

## Functional verification

- Real touchscreen swipe pans MapLibre and changes geographic center; real constrained neighbor tap selects neutral H3 tile, compact context displays correct name and eligible claim button.
- Selected tile and session persist across 844×390 → 390×844 rotation; detail overlay opens on demand, confirmation persists in 640×360 rotation, actual server ownership goes 1→2. Tooltip/context/command overlay can close without shrinking map.
- Separate clean 844×390 flow directly claims neutral tile from compact card, confirms, then directly builds level 2 from compact card, without detailed panel.
- World zoom out, personal area return and manual zoom controls work. All eight menu routes (research, alliance proposal, ranking, settings, election, city contest, personal city, invite) open and close detail overlays; no unintended persistent panel. Internal coin exchange consumes 5 and credits materials.
- Android limitations: no compute menu/module/worker/API request, mock purchase absent; no external HTTP or JS exceptions. Ordinary 1280×720 desktop web still two profile choices, compute nav and mock-slot controls.
- Initial harness checked hidden coordinate label with innerText, causing false failure; used textContent DOM coordinate state and full final run passed. No app source changes needed.

## Screenshots

`artifacts/map_first_android_default_844.png`, `map_first_android_selected_844.png`, `map_first_android_default_390.png`, `map_first_android_selected_390.png`, `map_first_android_detail_390.png`, `map_first_android_claim_640.png`, `map_first_android_world_640.png`, `map_first_android_direct_build_844.png`.

## Limitations

Physical install, true Android orientation/lifecycle/keyboard and insets, and varied hardware performance remain unverified. APK wrapper requires live trusted local backend. No production release, store signing/upload, actual payment, real commercial compute, deployment or remote repo changes by QA.
