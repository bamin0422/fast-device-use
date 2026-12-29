# fast-computer-use 작업 보고 (2026-12-29): 다국어 README, 성능 개선, Windows·Linux

## 다국어 README

언어는 4개입니다. [영어](../README.md)(기본), [한국어](../README.ko.md), [일본어](../README.ja.md), [중국어 간체](../README.zh-CN.md). 도표와 영상 5종도 언어별로 따로 렌더했습니다(`docs/media/<언어>/`).

참고한 저장소는 다음과 같습니다.

- [farion1231/cc-switch](https://github.com/farion1231/cc-switch): 맨 위 언어 전환 줄, 루트에 언어별 README 파일.
- [lobehub/lobe-chat](https://github.com/lobehub/lobe-chat): `README.zh-CN.md`식 파일 이름.
- [ChatGPTNextWeb/NextChat](https://github.com/ChatGPTNextWeb/NextChat): 영어를 `README.md`로 두고 언어별 파일 분리.

## 성능

자세한 내용은 [PERFORMANCE.md](PERFORMANCE.md)에 있습니다. 부하가 높은 Mac에서 옛 코드와 새 코드를 번갈아 3회씩 잰 중앙값입니다.

| 항목 (macOS) | 전 | 후 |
|---|---|---|
| 탭 왕복 | 791ms | 172ms |
| 가림 확인 `pid_at` | 246ms | 21ms |
| 앱 활성화 | 235ms | 25ms |
| 화면 변화 감지 (스트림) | 31ms | 36ms (변경 없는 경로, 잡음) |
| 이미지 토큰 / 모델 호출 | 2,852 / 2회 | 2,852 / 2회 |

자동완성 놓침은 부하를 낮춰 다시 재니 옛 코드 60번 중 2건, 새 코드 0건이었습니다. 회귀가 아니라고 판단했습니다. 화면 중계 3방식은 코드가 저장소에 없어 미구현으로 남겼습니다.

## 데스크톱 앱 캡처와 중계 화면 수정

2026-12-29에 조작 화면을 새로 디자인하면서 이전 캡처와 영상은 지웠습니다(git 이력에 남아 있습니다). 새 캡처는 `scripts/capture_demo.py`가 가짜 기기와 데모 화면으로 찍습니다. 캡처의 지연·갱신 수치는 데모 값입니다. 설정 화면은 없습니다.

| 화면 | 라이트 | 다크 |
|---|---|---|
| 기기 목록 | [보기](screenshots/v2/light-1-devices.png) | [보기](screenshots/v2/dark-1-devices.png) |
| 연결·조작 중 | [보기](screenshots/v2/light-2-operating.png) | [보기](screenshots/v2/dark-2-operating.png) |
| 연결 중 | [보기](screenshots/v2/light-3-connecting.png) | [보기](screenshots/v2/dark-3-connecting.png) |
| 빈 상태 | [보기](screenshots/v2/light-4-empty.png) | [보기](screenshots/v2/dark-4-empty.png) |

캡처 중에 버그를 하나 찾아 고쳤습니다. 앱 화면이 기기보다 한 프레임 늦어 마지막 변화(주문 완료 문구)가 보이지 않았습니다. WebKit은 다음 파트의 헤더가 와야 앞 프레임을 그리는데, 중계는 화면이 바뀔 때만 프레임을 보내기 때문입니다. `web.py`가 프레임 뒤에 다음 파트의 헤더를 바로 보내도록 바꿨고, 단위 시험을 하나 추가했습니다(총 20개 통과). 아래 2026-12-28 보고의 남은 확인 사항 3번 중 화면을 눌러 탭하기와 글자 입력은 이번에 확인했습니다. Enter와 스크롤 버튼은 확인하지 않았습니다.

## Windows·Linux

CI 결과: https://github.com/bamin0422/fast-computer-use/actions/runs/52462163590 (커밋 `56d46ab`, 두 작업 모두 성공). 산출물은 `fast-computer-use-Windows`(msi), `fast-computer-use-Linux`(deb, AppImage)이며 7일 뒤 지워집니다.

| 확인 수준 | 항목 |
|---|---|
| CI에서 동작 확인 | Windows: 단위 시험, 시험 창의 목록·캡처·클릭·한글 입력. Linux X11(Xvfb+Openbox): 같은 항목과 GTK 창의 한글 입력·Enter |
| CI에서 빌드만 | 데스크톱 앱과 설치 파일(msi, deb, AppImage). 설치하거나 실행하지 않았습니다 |
| CI에서 불러오기만 | MCP 서버 |
| 미확인 | 실제 Windows·Linux PC, GPU로 그리는 창(브라우저 등), 배율 100%가 아닌 화면, 다중 모니터, 스크롤, Windows의 특수 키 |
| 지원하지 않음 | Wayland, 접근성·OCR 대상 찾기, 조작 표시창과 Esc 중지, 음성, YAML 시나리오 |

설치 파일에는 창 껍데기만 들어 있어 엔진(`uv tool install .` 또는 `FAST_COMPUTER_USE_BIN`)이 따로 필요합니다. 서명하지 않았습니다. CI에는 macOS를 넣지 않았습니다(private 저장소의 사용 시간 절약).

macOS는 이 Mac에서 단위 시험 19개, `scripts/smoke.py`, 앱 빌드, MCP `list_targets` 호출을 다시 확인했습니다.

---

# fast-computer-use 완성 보고 (2026-12-28)

## 결과

- 이름을 `fast-computer-use`로 바꿨습니다. 후보 `fast-computer-use`, `farhand`, `handrelay` 중 "멀리서 누른다"가 바로 읽히고, GitHub 검색 결과가 8건(대부분 `fast-computer-usee`)이라 사실상 쓰이지 않아 골랐습니다.
- 구조를 엔진(라이브러리·CLI·HTTP·MCP)과 Tauri 2 앱으로 나눴습니다.
- 소스는 원 설치 파일(dmg)에 전체가 들어 있어 거기서 복원했습니다.
- 아이콘: `assets/icon.png`, `app/src-tauri/icons/icon.icns`.

## 이전과 이후

| 항목 | 원 보고서 | 이번에 다시 잰 값 |
|---|---|---|
| 1.5초 버튼 놓침 | 7 → 0 | 5 → 0 |
| 토스트 반응 | 1,150 → 82ms | 986 → 127ms |
| 이미지 토큰 | 35,154 → 2,852 | 35,154 → 2,852 |
| 모델 호출 | 5 → 2 | 5 → 2 |

반응 시험은 원 보고서와 조건이 다릅니다. 원래는 격리한 macOS VM에서 쟀고, 이번에는 이 Mac에서 시험 브라우저 창 하나만 캡처해 쟀습니다. 3방식 릴레이 비교(눈+기억)는 코드를 옮기지 않아 다시 재지 않았습니다.

## 확인한 것

| 항목 | 방법 | 결과 |
|---|---|---|
| 단위 시험 | `python -m unittest discover -s tests` | 19개 통과 |
| 엔진 전체 흐름 | `scripts/smoke.py` (시험 창) | 목록, 토큰 거절, 첫 프레임, 탭, 한글 입력 통과 |
| 웹 흐름 | `scenarios/demo-ddg-search.yaml` (Chrome) | 4단계 통과 |
| 반응 시험 | `e2e/reactive_run.py --n 10` | 위 표 |
| 앱 | Tauri 빌드 후 실행 | 엔진 기동, 창과 기기 목록 표시 확인. 앱 화면에서 누르는 것은 확인하지 않음 |

## 조사 결론

로컬 모델보다 "언제 무엇을 보낼지"가 먼저라고 판단해 `SCStream` 변화 게이트를 만들었습니다. 스크린샷 반복과 견주어 감지 중앙값이 280ms에서 28ms, CPU 시간이 23.3초에서 2.3초로 줄었습니다. 로컬 모델은 내려받지 않았습니다. 자세한 내용은 [RESEARCH.md](RESEARCH.md)에 있습니다.

## 작업 중 있었던 일

Android 에뮬레이터를 설치하다가 여유 디스크가 119MB까지 내려가 정해진 하한 1.5GB를 넘겼습니다. 그날 생긴 설치 항목 3개만 지워 12GB로 되돌렸고, Android 실기 시험은 건너뛰었습니다.

## 남은 확인 사항

1. Android 기기·에뮬레이터에서 화면 보기와 조작.
2. iPhone 미러링 창이 합성 입력을 받는지.
3. 앱 화면에서 직접 누르고 입력하기.
4. 다른 Mac에서 SSH로 MCP 실행.
5. 음성 "정지"를 사람 목소리로 확인.
