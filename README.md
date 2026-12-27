# Compute WAR / Compute War

지도 기반 도시연합 전략 게임. **개발 중인 프로토타입**으로, 현재 운영 서비스 또는 Play Store 배포본이 아닙니다.

- 실제 공개 지리 데이터를 바탕으로 한 가상의 도시와 H3 육각형 블록. 현실 정치·행정 영역이나 개인의 실제 토지 권리를 표현하지 않습니다.
- 개인 영토, 도시 입주, 시민 선거, 연맹 제안 및 도시 간 게임 경쟁.
- Android: 세로·가로 회전, 지도 중심 게임 조작. 모바일 모드는 장치 연산 및 모의 결제를 차단합니다.
- Windows/일반 웹: 로컬 테스트. 선택형 합성 벤치마크만 제공하며 실제 상업용 작업·채굴·결제·암호화폐는 없습니다.

## 실행 (Windows 개발 환경)
Python 3.12, Node.js 및 npm이 필요합니다. GitHub에는 소스만 있으므로 처음에 프론트엔드를 빌드하세요.

```powershell
.\scripts\install-demo.ps1 -BuildFromSource
.\scripts\start-demo.ps1
```

브라우저에서 `http://127.0.0.1:8000/` 또는 Android 모의 화면 `http://127.0.0.1:8000/?client=android`를 확인합니다. 종료 Ctrl+C. 방화벽을 열지 마세요. 서버 데이터는 로컬 SQLite에 저장됩니다.

## Linux/macOS 개발 실행
```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
(cd frontend && npm ci && npm run build)
.venv/bin/python -m uvicorn backend.city_main:app --host 127.0.0.1 --port 8000
```
Android Studio는 `android/`를 열고 SDK 36을 준비합니다. Debug 앱은 소유한 테스트폰에 승인된 USB 디버깅과 `adb reverse tcp:8000 tcp:8000`을 이용해야 합니다. 운영 HTTPS 주소와 서버·계정 보안·정식 서명·정책 검토를 준비할 때까지 출시 빌드/스토어 공개는 하지 않습니다.

## 개발 인계 및 테스트
- `AGENTS.md`, `CONTRACT_V4.md`, `PLAY_CONTRACT.md`, `NEXT_PLAY.md`, `docs/01_DEVELOPMENT_V4_KO.md`.
- `python -m unittest discover -s backend/tests -v` (requirements-dev.txt 설치 후).
- `tests/`에 브라우저/API 독립 검증 도구 포함. 실제 Android 기기와 운영 서버 검증은 별도입니다.
- 지도: `frontend/public/data/SOURCES.md`, `licenses/MAP_DATA.md`. Natural Earth 퍼블릭 도메인; OSM 유래 도로 데이터는 ODbL, 명시된 별도 라이선스 적용. 제3자 구성요소 고지 `licenses/npm/`. 프로젝트 자체의 일반 재사용 라이선스는 별도 지정 전까지 부여하지 않습니다.

개인 정보, 인증 키, 실제 DB, 테스트 서명키, 배포 설정, 바이너리 및 빌드 캐시는 GitHub에 포함하지 않습니다.

## 전력 생산·수리 개발판
모바일 무료 게임을 먼저 검증하는 단계입니다. 게임 안의 가상 전력 유닛(탱크/비행기)은 자원 비용과 생산 시간을 소비하며 추상 게임 점수로만 도시 경쟁에 영향을 줍니다. 교전 후 일부 가상 유닛은 손상되어 수리 자원과 대기시간이 필요합니다. 개인 영토 소유권은 도시 경쟁으로 변경되지 않습니다. 실제 장치 연산을 이용한 토큰 발행, 현금 결제, 출금, 암호화폐는 구현하지 않았습니다. 다음 구현 및 테스트 계약은 `docs/UNIT_REPAIR_KO.md`를 참조하세요.
