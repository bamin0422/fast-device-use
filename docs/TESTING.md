# 시험 결과

2026-12-30에 확인한 결과입니다. macOS는 Apple M1, Windows와 Linux는 GitHub Actions 러너입니다.

## 단위 시험

`uv run coverage run -m unittest discover -s tests` 결과 91개가 모두 통과했습니다(v0.1.2). 줄 커버리지는 전체 68%, 화면이 있어야만 도는 세 모듈(`overlay.py`, `_win32.py`, `_x11.py`)을 빼면 81%입니다.

## 시나리오

| 시나리오 | 환경 | 결과 |
|---|---|---|
| 설치 스크립트로 설치, `devices`, `serve`(토큰 없으면 403), MCP 초기화 | macOS 로컬 | 통과 |
| 받은 파일이 손상되면 설치하지 않음, 제거 | macOS 로컬 | 통과 |
| Homebrew 로컬 탭으로 설치, `brew test`, `devices`, `serve`, 첫 화면 수신 | macOS 로컬 | 통과 |
| 브라우저를 띄워 관찰, 접근성 트리, 한글 OCR, 화면 스트림 | macOS 로컬 (Chrome, DuckDuckGo) | 통과 |
| 가려진 자리 클릭 거부 | macOS 로컬 | 통과 |
| 창 조작 전체 흐름 `scripts/smoke.py`(누르기, 입력) | macOS 로컬 | 이번에는 확인 못 함. macOS 화면 캡처 도구의 전체 화면 창이 떠 있어 클릭이 거부되었습니다. |
| 웹 검색 시나리오 `scenarios/demo-ddg-search.yaml` | macOS 로컬 | 1단계 통과, 2단계 클릭은 위와 같은 이유로 거부 |
| 단위 시험 (화면이 필요 없는 70개) | Windows·Linux CI | 통과 (macOS 전용 시험은 건너뜀) |
| 실제 창 누르기·입력 `scripts/smoke.py` | Windows·Linux CI (Linux는 Xvfb, GTK 한글 입력 포함) | 통과 |
| 실행 파일 빌드, 설치 스크립트, `devices`, `serve`, MCP 초기화 | CI: macOS arm64·x64, Linux x64, Windows x64 | 통과 |
| README 개발자용 절차를 새로 받은 클론에서 실행 (`uv sync`, `devices`, `serve`, 빌드, 단위 시험) | macOS 로컬 | 통과 |

## v0.1.1에서 고친 문제의 확인

각 문제의 재현 시험은 `tests/test_regressions.py`에 있습니다. 아래는 Android 에뮬레이터와 실행 파일로 따로 확인한 결과입니다.

| 시나리오 | 결과 |
|---|---|
| MCP `act`에 `window_id=-1`을 주면 Android가 대상이 되고, 없는 id나 대상 없는 호출은 실패 | 통과 |
| 한글 자판에서 `test`를 입력하면 `ok:false`와 안내 | 통과 (`ㅅㄷㄴㅅ`로 들어간 것을 감지) |
| `adb screencap`이 멈추면 스트림이 끝나고 `/api/stats`에 오류 | 통과 |
| 스트림 클라이언트가 끊긴 뒤 `screencap` 호출 없음 | 통과 |
| MCP 종료 뒤 overlay 프로세스와 캡처 폴더가 남지 않고 트레이스백 없음 | 통과 |

Android 글자 입력은 입력 전후에 화면 구조를 읽어 확인하므로 몇 초가 더 걸립니다. 비밀번호란처럼 읽을 수 없는 곳은 `verified:false`로 표시합니다.

## v0.1.2에서 고친 문제

| 문제 | 바꾼 것 | 재현 시험 |
|---|---|---|
| `fast-device-use mcp --help`가 도움말 없이 MCP 서버로 떠서 입력을 기다림 | 모든 하위 명령의 `--help`가 도움말을 출력하고 끝납니다. `serve --help`에 전체 명령이 보입니다. | `CommandLine` |
| MCP를 SIGKILL·SIGHUP으로 끝내면 캡처 PNG가 임시 폴더에 남음 | 캡처를 메모리에만 둡니다. SIGHUP은 SIGTERM처럼 정리하고 끝냅니다. 시작할 때 이전 버전이 남긴 죽은 프로세스의 폴더를 지웁니다. | `FrameFiles`, `CommandLine` |

macOS의 `CGWindowListCreateImage`를 쓸 수 없어 `screencapture`로 넘어가는 경우와, 시나리오 실행의 `runs/` 기록은 파일을 씁니다. 앞의 것은 캡처 직후 지우며, 그 사이에 SIGKILL을 받으면 파일이 남을 수 있습니다.

## 설치 경로 수정 (v0.1.2 다음)

| 시나리오 | 환경 | 결과 |
|---|---|---|
| v0.1.2 formula(bottle 없음)를 로컬 시험 tap으로 설치 | macOS 27.2.1 arm64, Xcode 16.2 | 재현: Command Line Tools가 낡았다며 멈춤 |
| `scripts/make_bottles.py`로 v0.1.2 릴리스 파일에서 만든 bottle formula를 같은 방법으로 설치 | 같은 Mac | 통과. `arm64_sequoia` bottle을 macOS 27에 부었고(`poured_from_bottle: true`), `--version`과 `devices`가 동작. 시험 뒤 설치·tap·캐시를 지움 |
| 같은 입력으로 bottle을 두 번 만들어 체크섬 비교 | 같은 Mac | 같음 |
| install.sh: 정상 설치, 재설치, 제거 | 같은 Mac, 임시 HOME | 통과 |
| install.sh: macOS 14.6, glibc 2.31, glibc 없음(musl)으로 꾸민 환경 | 같은 Mac, 가짜 `sw_vers`·`uname`·`getconf` | 받기 전에 필요한 버전과 현재 버전을 알리고 멈춤 |
| install.sh: 실행되지 않는 파일이 든 압축(체크섬은 맞음) | 같은 Mac | 기존 설치를 그대로 두고 멈춤 |
| install.ps1의 버전 검사와 교체 순서 | — | 확인 못 함. 이 Mac에 PowerShell이 없습니다. 릴리스 워크플로의 Windows 단계에서 돕니다 |

bottle 쪽 근거는 이 Mac의 Homebrew 7.0.24 소스입니다. bottle이 없으면 `FormulaInstaller#install`이 `perform_build_from_source_checks`(Xcode·CLT 최소 버전 검사)를 부르고, macOS에서는 같은 아키텍처의 더 오래된 macOS용 bottle을 새 macOS에도 씁니다(`find_older_compatible_tag`). bottle 내려받기 주소의 파일 이름은 대시 하나(`fast-device-use-0.1.2.arm64_sequoia.bottle.tar.gz`)입니다. `bamin0422/tap`에는 `attestations.json`이 없고 bottle이 GitHub Packages에 있지 않으므로, Homebrew는 이 tap의 bottle을 출처 증명 없이 설치합니다(`UnsupportedTapError`). `brew tap-new`가 만든 시험 tap에는 이 파일이 기본으로 들어 있어, 시험 때 실제 tap과 같게 지웠습니다.

## relay 기본값 (v0.1.2 다음)

| 시나리오 | 환경 | 결과 |
|---|---|---|
| 기존 단위 시험 91개와 새 시험 23개(`tests/test_relay.py`: 낡은 프레임, 조작 도중의 변화, 문턱 아래 작은 변화, 단계마다 새 프레임, 기준 프레임 없음, 변화 없음, 상한보다 늦은 변화, 끊김 뒤 단발 캡처, 다시 띄우기, 유휴 종료, 대상 여럿, 중지, 창 이동·크기 변경, 가짜 스트림 도우미 정리, 창 닫힘, Android 목록 캐시와 기기 번호) | macOS 27.2.1, Python 3.13 | 114개 통과. 새 시험은 5회 반복해 모두 통과 |
| MCP 서버를 띄워 Mac 창을 `observe`만 하고(클릭·키 입력 없음) SIGTERM, SIGKILL로 끝냄 | 같은 Mac, 실제 스트림 도우미 | relay가 스트림으로 돌았고, 두 경우 모두 도우미 프로세스가 남지 않음 |
| 같은 방법으로 유휴 시간 2초를 주고 기다림 | 같은 Mac | 4초 뒤 도우미가 끝났고, 다시 `observe`하면 새 relay가 뜸 |
| 실제 Android에서 고치기 전·후 MCP 경로 시간 | — | 아직 재지 않음. 기기가 adb에 연결되지 않았습니다 |
| Mac 창 클릭 흐름(cua Space) | — | 하지 않음. 해당 Space를 다른 측정이 쓰고 있었습니다 |

adb가 응답하지 않는 중에 MCP가 끝나면, 진행 중이던 `adb` 호출 하나가 adb 자체 제한 시간(20초)까지 남을 수 있습니다.

## 아직 확인하지 않은 것

- 공개 저장소에서 `releases/latest/download` 주소와 `brew install`로 받는 설치. 저장소가 비공개라 확인할 수 없습니다.
- Android 실기기와 iPhone 미러링.
