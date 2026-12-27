# Compute War v4 Android — private debug wrapper / Play preparation

This is an independent Android client source project. It displays the actual v4 Android-mode web game on its approved origin. It does **not** package a public server, execute device benchmark jobs, process payments, authenticate Play accounts or upload a store listing. SDK36 target/compile, API26 minimum, Java17 source, AGP8.13.2 and Gradle8.13. Official Android Gradle plugin compatibility: https://developer.android.com/build/releases/gradle-plugin . Do not substitute random downloaded build tools.

## Debug local test

1. Build/run the repository's Android-mode frontend and backend instructions in the root README. Backend and built frontend should be served by the local server on PC port 8000; API and game page must share the same origin.
2. Install official Android SDK Build Tools 36.0.0, platform android-36, platform-tools; configure SDK path using Android Studio or ANDROID_HOME. Use JDK17+ and Gradle 8.13.
3. From this directory, run `gradle :app:assembleDebug` (or generate the official Gradle wrapper pinned to 8.13 with installed Gradle). The debug identifier is `kr.rockmed.computewar.debug`, debug-key signed only.
4. Connect a developer-enabled Android test device through your own ADB session. Run `adb reverse tcp:8000 tcp:8000`, then `adb install -r app/build/outputs/apk/debug/app-debug.apk` (or the separately validated manual debug artifact). Launch Compute War.
5. Debug origin is restricted to **http://127.0.0.1:8000**. ADB reverse forwards device loopback to the owner's PC. Do not expose the local server publicly or use LAN HTTP. Remove reverse after test with `adb reverse --remove tcp:8000`. Disable developer USB/debug access after use if desired.
6. Confirm the actual city game appears, the native loading/error retry and keyboard/system bar insets fit, Android UI hides benchmark and mock paid slots, no external links open, Back works. Android browser-only screenshots are not physical-device verification.

## Release gate

Default configuration disables the release variant. Explicit release tasks without `-PgameHttpsOrigin` stop with a message. After owner approval and actual production backend readiness, pass `-PgameHttpsOrigin=<approved owned https origin>` (scheme+DNS host+optional port only, no path/query/fragment/credentials). The code validates format and exact origin, **not ownership**; the owner must verify ownership/approval. No release signing config is stored. Do not build/publish a release bundle using a dummy host. No production signing key, App Signing enrollment or upload is part of this work.

Production requires durable authorized account recovery and deletion, privacy disclosures, full release review, secure owned HTTPS backend (local backend deliberately rejects public hosts), correct Play listing and testing policy, abuse/fraud controls, real approved Play Billing and verifiable server receipts if future monetization is introduced, and legal review. Current app is free private testing with no payment or commercial compute.

## Native network/privacy controls

- Debug scoped XML cleartext only to 127.0.0.1; JVM GameOrigin also checks port 8000; release base denies HTTP, trusts system certificates, exact configured HTTPS scheme/host/effective port. WebView navigation and intercepted requests reject other URLs, popup/file chooser/camera/geolocation denied, no native JS bridge, file/content access disabled, mixed content denied, Safe Browsing enabled, TLS error cancelled. Service-worker networking blocked; only actual same-origin JavaScript/DOM storage needed for game. No input permission beyond INTERNET. No background service, wake lock or notification permission. Session storage belongs to WebView; orientation config avoids unnecessary recreation, process death may lose a local session. WebView pauses timers and rendering when activity pauses; Android web/server mode must prohibit native or JS compute jobs.
- Important boundary: WebView callbacks are not a general-purpose network sandbox and do not guarantee interception of every redirect chain/WS/embedded response; WebView internal behavior varies by OS/version. Approved backend must serve self-hosted resources, deny cross-origin redirects, and enforce a narrowly scoped CSP (including connect-src self; Android gameplay forbids compute-worker/background workload; see MapLibre worker requirement when setting policy). Backend CORS/auth/client scope must be independently verified for public use.
- Release variant logic not proof of Play approval. Device testing, environment-specific WebGL support, ADB reverse networking, session continuity/edge-to-edge and actual package signing verification are required before distribution.

## Source checks

`python verify_source.py` is static source validation, not device QA. `GameOriginCheck.java` is pure Java main-based test with 43 assertions; compile with javac into scratch then java class. Standard Gradle build is preferred. If Google Maven repository access is blocked, official SDK AAPT2+javac+D8 can create a separate local debug APK with explicit debug manifest/resource overlay; never present it as a Gradle release or upload-ready AAB.

## 4.0.1 landscape (native)
Normal Android auto-rotation is supported in portrait and landscape (both landscape directions), respecting the user's rotation lock via `screenOrientation=fullUser`. Manifest handles orientation/size configuration changes and Activity only re-measures the existing WebView, re-applies system-bar/cutout/IME insets; no document reload or session replacement on normal rotation. Native loading and retry overlays are scrollable in short-height landscape. Rotation contract per official Android docs https://developer.android.com/guide/topics/manifest/activity-element.html and https://developer.android.com/guide/topics/resources/runtime-changes . Process death or unrelated Activity recreation is still not guaranteed to preserve sessions.

Manual debug build is `../artifacts/Compute_War_Play_Android_Debug_4.0.1_Landscape.apk` (versionCode 40002, 4.0.1-local). Previous temporary debug signing key was not available, so this debug-only APK has a distinct certificate. If the previous debug app is installed, Android may refuse an in-place update; uninstalling the prior debug app first is required and clears local app state. Do not uninstall without the user's approval/understanding. No production key included. Native physical rotation/device verification is still pending despite source/manifest checks and successful APK compile.
