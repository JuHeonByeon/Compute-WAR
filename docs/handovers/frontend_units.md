# Units frontend handover

Scope: Compute War units clone only, Android-first map shell unchanged. No backend, native Android, payment, worker, deployment or repo changes.

## Files
- frontend/src/CityApp.tsx: adds UnitKind, UnitStatus and server unit fields, action types UNIT_PRODUCE/UNIT_REPAIR, Units menu (all menu plus direct city/contest panel CTA). Uses existing server /api/v4/actions, action id, expected version, confirmation modal, error handling, polling. Server catalog is sole cost/time/power source. Six states producing/ready/engaged/damaged/repairing/cooldown; counts, contribution cap, ready power, live countdown, resource/capacity/eligibility disables. Repair available only in damaged state past server deadline; confirmation details required game resources and delay. No fabricated production/repair countdown state; status remains server-authoritative.
- frontend/src/city.css: layout of game-only unit catalog/status cards; existing map viewport / portrait / landscape overlay persistence unchanged. Original abstract icons, no real weapon specifications/tactics.
- Dist generated from source, no APK built or server deployed.

## Validation
- Command: cd frontend && npm run build
- PASS exit 0: TypeScript strict noEmit; Vite 7.3.8, 39 modules. Existing normal large-chunk warning. Output assets index-RtMB7NV3.js, index-X3Qey_Li.css.
- Independent live browser test delegated to QA, results pending at handover. Physical Android device test not performed here.
- Backend catalog agreement: me.units {items,catalog,limit,ready_power,contribution_cap,occupied}. Items have id/kind/status/power/available_at/repair_cost/repair_seconds. Catalog has kind/power/production_seconds/production_cost/repair_seconds/repair_cost/cooldown_seconds. UI does not hard-code numeric game values.
- Selectors/data: sidebar 전력 생산·정비 (in 전체 on Android); city/contest CTA same label; 전차 생산 / 항공기 생산; confirmation '전차 생산 확인' etc + '확인'; 정비 버튼 only damaged; fleet cards data-unit-status, data-unit-id, .unit-countdown.
- Known gaps: no real Android device verification; QA integration pending. All actions are fictional economy only; no real cash, purchase links, coin/CP conversion, or additional computation permissions. No deploy/push/APK.
