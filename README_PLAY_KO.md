# Compute War Android Play 준비판
Android 전용 모바일 게임 UI + 서버에서 연산/모의 슬롯 기능 차단. 사용자 소유의 원본 v4는 보존하고 새 clone만 수정하였습니다.
**APK는 kr.rockmed.computewar.debug 테스트 앱입니다. Play 업로드용 배포본이 아닙니다.** 인터넷 공개 서버 없음. Android 앱은 실제 게임 서버와 연결되어야 동작하고, 승인된 로컬 USB 개발 환경으로만 실행합니다. 
## 내 Windows PC + Android 휴대전화 테스트 (현재 구조)
1. 전체 ZIP 풀기. PC에서 기존 v4처럼 Python 가상환경을 설치하고 현재 패키지의 **수정된 Play backend**를 실행.
   - GitHub 소스는 미리 빌드된 dist가 없으므로 PowerShell에서 scripts/install-demo.ps1 -BuildFromSource, scripts/start-demo.ps1 또는 수동 실행 **python -m uvicorn backend.city_main:app --host 127.0.0.1 --port 8000**.
   - Windows 브라우저에서 http://127.0.0.1:8000/?client=android 는 모바일 UI 검증용이다.
2. Android SDK platform-tools가 설치된 PC와 자신이 소유한 Android 테스트 기기를 USB 연결. USB 디버깅을 사용자가 직접 승인. adb devices에서 본인의 테스트 기기만 확인.
3. 아래 명령으로 권한 있는 테스트 기기에만 설치, reverse 포트 연결:
   - adb reverse tcp:8000 tcp:8000
   - adb install -r artifacts/Compute_War_Play_Android_Debug_4.0.1_Landscape.apk
   - 휴대폰에서 Compute War 실행.
4. 게임 내 도시 입주, 영토 개척, 투표·도시연합·초대/시민 코인 확인. 앱 실행/네트워크 오류/재시도 확인.
5. 테스트 종료 adb reverse --remove tcp:8000, PC 서버 Ctrl+C. 방화벽을 열거나 서버를 외부에 공개하지 않는다.
APK는 Cloud build 전용 일회성 debug key로 서명되어 기존 서명과 다를 수 있습니다. 이번 4.0.1 테스트 APK의 서명은 이전 4.0.0 테스트 APK와 다릅니다. 이전 APK 설치 기기에서 업데이트 설치는 거부될 수 있습니다. 삭제하면 앱에 저장된 로그인/세션 등이 사라지므로, 기존 앱을 제거하기 전에 사용자 승인과 데이터 확인이 필요합니다. 새 테스트 기기에서는 바로 설치 가능합니다. 
## Android Studio/정식 Gradle
android/ 프로젝트를 열고 공식 SDK36/Build-tools36, AGP8.13.2, Gradle8.13, JDK17+ 사용. Build debug APK: gradle :app:assembleDebug. SDK만 사용하는 Linux 검증 fallback은 android/scripts/build-debug-sdk.sh (debug only). 
정식 출시용 release는 자체 승인된 HTTPS game origin을 -PgameHttpsOrigin=https://<approved-host>로 제공해야 활성화됩니다. 가짜 주소/임의 공개 서버 사용 금지. Play Console 제출용 AAB는 보안 서버, 계정 삭제·재인증·정책/사용자 정보, 서명 키가 준비되면 bundleRelease 및 서명. 이번에는 출시에 필요한 공개 서버와 계정·실결제는 아직 구현/승인되지 않았으므로 업로드하지 않습니다.
## 검증 자료
docs/PLAY_RELEASE_PLAN_KO.md, PLAY_CONTRACT.md, docs/handovers/android_play.md, docs/handovers/play_backend.md, docs/handovers/frontend_play.md 및 Play QA 기록. 원래 v4 웹 기능은 유지되고 Android 모드만 제한됩니다.

정식 개발 환경에서는 android 폴더의 gradlew.bat :app:assembleDebug 명령 사용 가능하도록 Gradle wrapper를 포함했습니다. 현재 제공 APK는 클라우드 Google Maven 의존성 해석 차단 때문에 공식 SDK 직접 패키징 경로로 만들고 독립 서명·권한 검사를 완료한 것입니다. 실제 안드로이드 기기 실행은 검증되지 않았습니다.

## 가로 화면 지원 (v4.0.1-local)
기본 세로 모드를 유지하면서 기기 회전 시 지도 중심의 가로 화면으로 전환합니다. 가로 모드는 Android 앱 전용으로 적용되고 기존 데스크톱 웹 UI는 유지합니다. 서버와 동일 세션에서 회전하며, 개인 영토 및 기존 게임 데이터는 변경하지 않습니다. 실제 검증 항목과 제한은 `docs/PLAY_LANDSCAPE_KO.md`를 확인하세요. 휴대전화의 자동 회전 설정을 켠 상태에서 세로→가로→세로를 확인합니다.

## 지도 우선 UI
모바일은 지도 전체 너비를 사용합니다. 영토를 터치하면 간단한 확보·발전 정보와 상세 메뉴가 나타납니다. 최신 화면 검증 결과와 참고 자료는 docs/MAP_FIRST_UI_KO.md를 참조하세요. 이번 변경은 웹 서버의 프론트엔드이므로 기존 4.0.1-local 테스트 APK 사용이 가능합니다. APK 다운로드 파일은 GitHub에 올리지 않습니다.
