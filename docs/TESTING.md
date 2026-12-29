# 시험 결과

2026-12-30에 확인한 결과입니다. macOS는 Apple M1, Windows와 Linux는 GitHub Actions 러너입니다.

## 단위 시험

`uv run coverage run -m unittest discover -s tests` 결과 86개가 모두 통과했습니다(v0.1.1). 줄 커버리지는 전체 67%, 화면이 있어야만 도는 세 모듈(`overlay.py`, `_win32.py`, `_x11.py`)을 빼면 80%입니다.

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

## 아직 확인하지 않은 것

- 공개 저장소에서 `releases/latest/download` 주소와 `brew install`로 받는 설치. 저장소가 비공개라 확인할 수 없습니다.
- Android 실기기와 iPhone 미러링.
