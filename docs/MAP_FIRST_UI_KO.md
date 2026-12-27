# Android 지도 중심 UI 설계

목표: 플레이할 때 지도를 최대한 가리지 않는 모바일 전략 게임 인터페이스. 개인 영토 정보를 상시 고정된 오른쪽 대형 열로 두지 않는다.

참고: [Supercell, Clash of Clans UI 개편](https://supercell.com/en/games/clashofclans/blog/news/weve-revamped-the-clash-of-clans-user-interface/)의 가장자리 HUD, 메뉴 뒤에서도 살아 있는 마을, 주요 조작의 접근성 / [JoySpark Games, Ages of Conflict](https://www.joysparkgames.com/ages-of-conflict) 및 [Google Play 공식 게임 소개](https://play.google.com/store/apps/details?id=com.JoySparkGames.AgesofConflict)의 지도 중심 시뮬레이션 접근. 해당 게임의 이미지, 코드, 로고, 폰트, 고유한 시각 자산은 복제하지 않는다.

Compute WAR 자체의 전략 지도와 개인/도시/연맹 상태를 유지. Android와 웹 권한 분리 유지. 새로운 게임 규칙·결제·서버 배포·연산 기능은 포함하지 않음.

## 구현
- 지도 전체 너비 사용, 초기 개인 영토 정보창 없음. 지도는 실제로 계속 그려지고 이동·줌 가능한 상태 유지.
- 선택한 육각형에 한해 소유자·도시·레벨·영토 확보 또는 발전 버튼을 표시하는 작은 컨텍스트 카드. 닫기 버튼으로 바로 지도 복귀. 상세 정보는 요청 시에만 스크롤형 명령 패널.
- 정부·연맹·대전·연구·초대·코인 등 메뉴는 지도 위의 닫을 수 있는 패널로 제공. Android 모드에서만 새 레이아웃, PC 브라우저 유지.
- 화면 회전 시 기존 세션·선택 영토·확인창 유지. Android APK 자체는 기존 4.0.1 테스트 셸과 호환되는 웹 변경이므로 이 작업에서는 새 APK를 만들지 않았다.

## 검증 (2026-12-28 KST)
| 화면 크기 | 지도 영역 | 화면 면적 비중 | 가로 폭 |
|---|---:|---:|---:|
| 844×390 | 844×298 | 76.4% | 100% |
| 640×360 | 640×268 | 74.4% | 100% |
| 390×844 | 390×704 | 83.4% | 100% |

TypeScript/Vite 빌드 성공. Backend 49/49, 별도 Android API/보안 9/9 통과. 실제 Chromium 모바일 크기 테스트에서 초기 가로/세로 지도 캔버스 81개 표본 지점 중 77개(95.1%)가 포인터 입력 가능했고, 가로↔세로 회전 및 영토 선택과 확인창 연속성, 실제 테스트 영토 1→2 확보, 지도 터치 이동, 줌과 세계지도/내 영토 복귀, 메뉴 열기/닫기·코인 교환, 일반 PC 브라우저 회귀 검증을 통과. Android 연산/모의 결제 UI·요청 없음. 물리 Android 기기/WebView·Play 제출은 미검증.

## 다음 개발
`tests/qa_map_first_browser.py` 및 `tests/qa_map_first_quick_context.py`로 회귀검증. 네이티브 모바일 앱은 4.0.1-local 테스트 APK(로컬 개발 HTTP 서버) 유지, 운영 서버/서명/AAB/실기기/스토어 심사는 별도. 게임 경제·정치 규칙이나 기기 연산 정책은 이번에 수정하지 않음.

추가 독립 테스트에서 상세 패널을 열지 않은 채 작은 카드로 직접 영토 확보 후 Lv.2 발전까지 서버 검증 통과.
