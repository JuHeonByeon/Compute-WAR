# Android Play prep checkpoint
Original v4 preserved; new isolated clone. Read PLAY_CONTRACT.md, docs/PLAY_RELEASE_PLAN_KO.md. Android native wrapper, Android-only web UI, scoped backend denial, independent QA. Debug loopback via ADB reverse; release HTTPS origin must be approved and provided. No actual location collection, compute, mining, payment, external server or store upload. 

Completed private debug APK via official SDK tools; Android browser/API rules tested. Full Gradle dependency resolution failed in this environment, release AAB intentionally absent. Next: user-owned Android USB / emulator install and runtime validation; approved production game HTTPS origin & server auth/deletion/privacy and consent gates; Play Console signed AAB/test track only after those gates and explicit owner approval.

Landscape v4.0.1-local: see docs/PLAY_LANDSCAPE_KO.md and landscape handovers. Orientation is presentation-only; no new API, payments, compute, or release approvals. Real Android rotation, cutouts, keyboard input, lock/unlock and background resume remain on the device test checklist.

Map-first UI checkpoint: docs/MAP_FIRST_UI_KO.md. New Android map-first layout is served by the frontend; existing 4.0.1-local native wrapper remains compatible. Latest live Chromium regression in tests/qa_map_first_browser.py. No real-device certification or release publication yet. Build frontend from source before running backend when pulling GitHub. No credentials/runtime DB/binaries in repository.

Next resource-only unit/repair checkpoint: `docs/UNIT_REPAIR_KO.md`. Keep mobile as game client only; future PC compute economic credit and actual paid entitlements require explicit separate design, policy review, attestation, measured paid work and owner authorization. No conversion of existing synthetic CP or game coins into USD or redeemable assets. Do not activate payments/compute via this change, or rebuild APK absent request.
