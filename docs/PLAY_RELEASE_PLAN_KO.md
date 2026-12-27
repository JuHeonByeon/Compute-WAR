# Compute War — Google Play Android 출시 준비 계획서 (2026-12-27)
**목표:** 기존 v4의 실제 세계지도·개인 영토·도시 연합·선거·초대·DB 게임 코인을 유지한 Android 게임 클라이언트. Android에서 계산 제공 기능 없음. PC 선택형 작업 프로그램과 별개. 이번 결과물은 비공개 테스트/출시 준비 코드이며 Google 심사·실제 출시가 아님.

## 1. 플랫폼 구조
| 플랫폼 | 역할 | 출시 순서 |
|---|---|---|
| 웹/PC | 메인 게임, 계정·국가·영토 | 실제 공개 서버와 보안 검증 후 |
| Android | 모바일 게임 UI·거주·선거·연합·초대·시민 코인 | 테스트 APK → 내부 테스트 → 폐쇄 테스트 → 심사 |
| Windows 선택형 워커 | 별도 명시 동의·부하 상한·실제 컴퓨팅(향후) | 별도 보안/고객 계약 이후 |
| B2B 웹 | 주문·가격·검증 결과 전송(향후) | 첫 비기밀 유료 파일럿 이후 |
모바일 앱은 전경/백그라운드 합성 CPU 벤치도 노출·실행하지 않는다. 채굴/원격 프로그램/GPU 및 실제 상용 작업 금지, 장비 수집 안 함. 모바일의 게임 공격력은 기본 모바일 기준; 기존 PC 웹 데모의 능력치 테스트와 구분. 
현재 v4 웹 게임 서버는 localhost 전용 보안 검증판이다. 따라서 Android debug APK는 USB ADB reverse로 동일 호스트에서 서버 접속. 아직 공개 서버 없음. Release는 승인된 자체 HTTPS origin 지정 없으면 빌드/실행 차단, 도메인을 임의 생성하거나 실제 서버를 노출하지 않는다. Play 앱은 실제 서비스가 동작하도록 공개 서버 보안·지속 계정·콘텐츠/삭제/지원 제공이 필요.
## 2. Android 구현 사양
- 패키지 제안 kr.rockmed.computewar; 디버그 kr.rockmed.computewar.debug (최종 상용 등록 전 이름/상표/패키지 확인). API36 compile/target, min26 이상; Java 17 소스, 개발 JDK21, AGP 8.13.2 / Gradle 8.13. 앱은 Internet permission만, 위치·연락처·카메라·마이크·접근성·외부 저장소·기기 식별 접근 권한 없음.
- WebView는 우리 승인 HTTPS origin 전용; debug 맥락에서만 127.0.0.1:8000, TLS 오류 무시 없음, file/content 접근·mixed content·JS bridge·third-party cookie 금지, 외부 링크 차단 또는 명시적 시스템 브라우저 처리. UA에 ComputeWarAndroid/4.0, URL client=android. 모바일 화면 전용, 세로/가로/태블릿·시스템 인셋/백버튼/오류·재시도. 실제 게임은 웹에서 로드, 안내 화면만 보여주는 앱을 공개 출시하지 않는다.
- 앱 Android UA 및 요청 마커를 서버가 인식, 모바일 프로필만 허용하고, 세션 scope를 저장하여 추후 헤더 삭제로 연산/모의 결제 기능 호출 불가. 마커는 생산용 하드웨어 인증/앱 진위 증명 아님. 모바일 모의 유료 슬롯과 실제 결제 UI 없음, 초대 방식과 게임 코인만 유지.
- 업로드 키와 Play App Signing은 사용자 소유. debug keystore로 서명한 APK는 스토어 제출용 아님. 실 업로드용 AAB, 프로덕션 서명은 사용자 소유 도메인/서버/지원 정책 검증 이후 별도 승인.
## 3. Play 현재 요구 사항과 구현 방향
| 구분 | 공식 정책 기준/출시 게이트 |
|---|---|
| 타겟 SDK | Google Play 새 Android 앱 API36 이상 기준, 제출 전 최신 재확인. https://support.google.com/googleplay/android-developer/answer/11926878 |
| Android App Bundle | 신규 제출용으로 정상 upload key 서명된 AAB, Play App Signing 설정. https://developer.android.com/studio/publish/app-signing |
| 결제 | 슬롯 판매 등 앱 내 디지털 재화는 일반적으로 Play Billing 필요(지원되는 정식 대체 결제 프로그램 예외); 앱에서 우회 결제 유도 금지. https://support.google.com/googleplay/android-developer/answer/9858738 | 
| 결제 라이브러리 | 실제 인앱 결제 적용 시 지원 버전(검토 시점 공식 v8 기준)과 Play Developer API server verification, consume/RTDN/refund/revoke, 구매 완료 전 권리 미지급; https://developer.android.com/google/play/billing/deprecation-faq |
| 정보 공개 | 실제 수집 항목 Data Safety 및 개인정보처리방침, 앱/웹 삭제 요청 경로 및 연관 데이터 삭제. https://support.google.com/googleplay/android-developer/answer/10144311 · https://support.google.com/googleplay/android-developer/answer/13327111 |
| 자원 사용 | 앱이 사용자 기기를 방해하거나 무단 접근 금지. 모바일 연산 제공 일절 없음. https://support.google.com/googleplay/android-developer/answer/16559646 |
| 재화 | 시민 코인은 내부 noncash DB 기록, 현금 교환·상장·NFT·거래형 블록체인 없음. 실제 디지털 자산을 발행/판매하는 별도 기능 없음. https://support.google.com/googleplay/android-developer/answer/13607354 |
| 앱 품질 | 앱 작동, 모바일 UX, 실제 상호작용/안정 연결, 개인 데이터 처리 및 지원/정책/콘텐츠 등급 정확 신고 필요. https://support.google.com/googleplay/android-developer/answer/9898783 |
| 계정 조건 | 2023-11-13 이후 생성 개인 개발자 계정 해당 시 12명의 연속 14일 폐쇄테스트/production access 신청. 기존 계정 적용 여부 Play Console 확인. https://support.google.com/googleplay/android-developer/answer/14151465 |
현행 정책 확인 기록 2026-12-27. 앱 등록/계정 유형, 심사 결과, 국가별 결제/게임 등급은 별도로 확인. 자동 심사 준수 또는 승인 보장 없음. 한국의 게임 결과물 환전 제한도 별도 검토. 이 문서는 기술적 준비 계획이며 법률 자문 아님.
## 4. 출시 전 필수 개발 백로그
1. **공개 서비스 안전한 분리:** v4 loopback 코드는 그대로, production DB Postgres(또는 고가용성 검증된 DB), 권한·계정 재인증·토큰 회전/폐기·계정 삭제, HTTPS 역방향 프록시, 세션/요청 제한, 지역별 실제 데이터 라이선스, 데이터 삭제/백업, 유입 부정검사. 공개 endpoint 동의 전 구축/오픈하지 않음.
2. **몰입도/모바일 UX:** 전체 화면 또는 안전 인셋, 터치 44px, 지도 pan/pinch, 읽기 품질, 뒤로가기, 네트워크 종료·재연결·빈 상태, 기기 회전/성능·접근성. Native Android 물리 기기에서 15분 게임과 선거/대전/초대, 백그라운드 전환 검증. 
3. **게임 경제:** 무료 7슬롯, 초대 조건, 가입 보호 및 선거 신뢰성. 초기 출시 후보는 무료만; 결제 상품은 이후 Play Console 상품과 실제 Google 결제 승인/영수증 확인/서버 권한 지급. 기존 v4 mock 확장 제거, API Android 차단. 
4. **정책/스토어:** 개인정보처리방침·약관·지원 이메일/웹(본인 승인된 도메인), 계정 삭제/연령·콘텐츠 등급, Data Safety 정확 작성, 스토어 스크린샷 2~8장, 512아이콘/1024×500 피처 그래픽 실제 출시 내용 일치, 제3자 지도 저작권 표기 및 앱 안정성.
5. **Release build / QA:** target36 AAB, release no cleartext/debug or dev config, 정확한 HTTPS origin, 업로드 키 서명/버전코드(새 배포마다 증가), 내부 테스트에서 설치 및 device test, 폐쇄테스트 및 심사.
## 5. 출시 승인 체크리스트
- 이번: Android client source · 모바일 모드 격리 · 로컬 테스트 경로 · 실제 build/검증 결과는 별도 handover. 
- 차단: 공개/HTTPS game 서버 없음, 실제 PC/모바일 계정 복구·삭제 및 production 보안 미검증, 실기기 UX·회전·WebView 성능·스토어 메타데이터 없음. 
- 차단: 실결제 상품·계정·출시 등급/Play Console 상태 미확인; 실제 결제는 이번 범위 제외. 
- AAB 서명/업로드 및 공개는 위 차단 해결과 소유자 명시 승인 이후.
