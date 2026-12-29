# 시험 결과

2026-12-30에 확인한 결과입니다. macOS는 Apple M1, Windows와 Linux는 GitHub Actions 러너입니다.

## 단위 시험

`uv run coverage run -m unittest discover -s tests` 결과 70개가 모두 통과했습니다. 줄 커버리지는 전체 65%, 화면이 있어야만 도는 세 모듈(`overlay.py`, `_win32.py`, `_x11.py`)을 빼면 80%입니다.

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

## 아직 확인하지 않은 것

- 공개 저장소에서 `releases/latest/download` 주소와 `brew install`로 받는 설치. 저장소가 비공개라 확인할 수 없습니다.
- Android 실기기와 iPhone 미러링.
