# Fictional game-unit independent QA

Private clone only. Abstract game influence calculations; no real equipment specifications, purchases, exchanges, commercial workloads or deployment.

## Reproduction

```sh
PYTHONPATH=.pydeps:. python -m unittest discover -s backend/tests -p 'test_*.py'
PYTHONPATH=.pydeps:. python tests/qa_play_android.py
PYTHONPATH=.pydeps:. python tests/qa_units.py
PYTHONPATH=.pydeps:. CW_CHROMIUM_PATH=/tmp/chromium python tests/qa_units_browser.py
```

- Backend discovery **61/61 PASS**, 4.181s.
- Android legacy API/native static/Java origin regression **9/9 PASS**, 1.971s.
- Independent game-unit API **5/5 PASS**, 2.034s.
- Real Chromium Android-marker UI **PASS** on frozen web bundle `index-RtMB7NV3.js` / `index-X3Qey_Li.css`.

All API/browser exercises use fresh local temporary SQLite; never a real game user account. Browser fixture advances the supported server clock.

## API verification

1. Catalog and server-owned durations/cost, exact food/material/energy deductions, no game coin/CP debit, production not ready at 29 seconds and ready at 30 seconds.
2. Extra authority fields, invalid payloads including wrong types, foreign repair, repair in invalid status, insufficient resources rejected; exact replay of same action yields original response, no extra resource charge; Android compute/mock denied even with marker stripped.
3. Five unit cap enforced; five 40-point game units contribute at most 150; production deadline and roster preserve through process restart.
4. Actual election and city contest, support snapshots lock 4 capped units for challenger and 4 defending units. Duplicate support rejected; producing unit created after support remains untouched; only locked participating units can be damaged/cool down. No seed exposed in API. A local deterministic fixture ensures nonzero damage sample by selecting an expected SHA-256 hash result from the server-persisted seed or replacing it *only within isolated test SQLite* if needed; observed 2 damaged units in final run. Independent expected set matches outcome. Replayed identical finalization returns original result; new finalization action rejected; result/status persists after restart. Damaged unit cannot repair before cooldown; after cooldown exact resource debit and timed repairing state checked until final second and after restart, then ready.
5. Actual prior map-first checkout creates old-schema DB (confirmed unit table absent). New app opens it, preserves session/player/territory/resource/coin fields, creates empty unit inventory, produces a new unit and retains it across restart. Test skips explicitly if previous checkout is unavailable, but passed in this environment.

## Browser verification

Android 844×390 to 390×844 to 844×390, real touch drawer and unit panel. Production confirmation survives rotation; actual server action, countdown row, 29s producing and 30s ready +25 game power verified. Session unchanged. Closing panel restores entirely full-width canvas, 844×298 = 76.4% of viewport; initial 77/81 map hit samples = 95.1% (later 65/81 with temporary toast), no document overflow. No Android compute API, worker/module, external HTTP or JS errors. Browser test validates production countdown, not actual device performance. Repair and contest lifecycle validated through API, not full browser UI.

Screenshots:
- `artifacts/units_android_catalog_844.png`
- `artifacts/units_android_confirm_844.png`
- `artifacts/units_android_producing_390.png`
- `artifacts/units_android_ready_390.png`
- `artifacts/units_android_ready_844.png`

## Remaining caveats

No physical Android/emulator test performed. Native APK wrapper and release artifacts handled by parent; no production AAB, store upload/signing, public endpoint or payments. Prior code remains unchanged; QA only writes these new test and handover files.
