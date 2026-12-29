# fast-computer-use 설계 (확정, 2026-12-28)

fast-computer-use는 **다른 폰·태블릿·컴퓨터를 빠르게 대신 조작하는 도구**입니다. 사람은 데스크톱 앱이나 브라우저에서 기기 화면을 보며 누르고, AI 에이전트는 MCP로 같은 기능을 씁니다. 빠른 이유는 화면이 바뀔 때만 바뀐 것을 주고받기 때문입니다.

YAML 시나리오 화면 검수는 부가 기능입니다.

## 1. 구조

```mermaid
flowchart LR
  subgraph 쓰는쪽
    APP[Tauri 데스크톱 앱]
    WEB[브라우저]
    AI[AI 에이전트<br/>Claude Code 등]
    CODE[다른 프로그램]
  end
  subgraph 엔진["엔진 (Python 패키지 fast-computer-use)"]
    HTTP[로컬 HTTP<br/>web.py]
    MCP[MCP 서버<br/>server.py]
    API[공개 API<br/>engine.py]
    OBS[관찰·조작<br/>observe.py, actions.py]
    DRV[드라이버<br/>driver.py, android.py]
  end
  subgraph 기기
    MAC[Mac 창]
    IOS[iPhone 미러링 창]
    AND[Android 기기<br/>adb]
  end
  APP --> HTTP
  WEB --> HTTP
  AI --> MCP
  CODE --> API
  HTTP --> API
  MCP --> OBS
  API --> DRV
  OBS --> DRV
  DRV --> MAC
  DRV --> IOS
  DRV --> AND
```

| 층 | 파일 | 하는 일 |
|---|---|---|
| 스트림 | `native/fast_computer_use_stream.swift` | ScreenCaptureKit으로 창 하나를 받아 바뀐 프레임만 JPEG으로 내보냅니다. |
| 드라이버 | `src/fast_computer_use/driver_mac.py`, `driver_pc.py`(`_win32.py`, `_x11.py`), `android.py` | 창 목록, 캡처, 접근성 트리(macOS), 클릭·입력. `driver.py`가 플랫폼에 맞는 것을 고릅니다. |
| 엔진 API | `src/fast_computer_use/engine.py` | `devices`, `frames`, `tap`, `type_text`, `key`, `scroll` |
| 서버 | `src/fast_computer_use/web.py`, `server.py` | 사람용 로컬 HTTP, 에이전트용 MCP |
| 앱 | `app/` | Tauri 2. 엔진을 자식 프로세스로 띄우고 엔진이 주는 화면을 창에 엽니다. |

앱은 조작 화면을 따로 갖지 않습니다. 엔진이 주는 한 페이지(`viewer.html`)를 앱과 브라우저가 함께 씁니다.

## 2. 지원 범위

| 대상 | 화면 보기 | 조작 | 이번 확인 |
|---|---|---|---|
| 이 Mac의 창(브라우저 포함) | 스트림 | 클릭, 입력, 키, 스크롤 | 시험 창과 Chrome에서 실기 확인 |
| Android 기기·에뮬레이터(adb) | 폴링(`screencap`) | 탭, 스와이프, 영문 입력, 키 | **단위 시험만. 실제 기기로는 확인하지 못했습니다.** |
| iPhone(macOS iPhone 미러링 창) | Mac 창과 같은 경로 | 같은 경로 | **확인하지 못했습니다.** 미러링 창이 합성 입력을 받는지 모릅니다. |
| 다른 Mac | 그 Mac에서 `fast-computer-use-mcp`를 SSH로 실행 | 같음 | **확인하지 못했습니다.** sshd에서 띄운 프로세스에 화면 기록 권한을 줘야 합니다. |
| Windows의 창 | `PrintWindow` 폴링 | `SendInput`(pynput) | GitHub Actions(windows-latest)에서 시험 창 캡처·클릭·한글 입력 확인. 실제 PC는 미확인 |
| Linux X11의 창 | `GetImage` 폴링 | XTest | GitHub Actions(ubuntu-22.04, Xvfb+Openbox)에서 확인. 실제 데스크톱은 미확인 |
| iPhone·Android 앱 자체, Linux Wayland | 없음 | 없음 | 지원하지 않습니다. |

HTTP 서버는 `127.0.0.1`에만 열립니다. 다른 기기의 브라우저에서 접속하는 기능은 만들지 않았습니다.

## 3. 화면 변화 감지

- **Mac 창**: `SCStream`이 프레임을 보내면 4픽셀 간격 화소를 직전에 보낸 프레임과 비교해, 0.1% 이상 다를 때만 내보냅니다. 조사에서는 `SCFrameStatus.idle`과 `dirtyRects`에 기대려 했으나, macOS 26의 창 캡처는 내용이 같아도 `complete` 프레임과 창 전체 `dirtyRects`를 보냈습니다(71초에 2,017장). 화소 비교를 더하자 40장으로 줄었습니다.
- **Android·Windows·Linux**: 화면을 반복해 받고 같은 방식으로 비교합니다.
- **에이전트 관찰(`observe`)**: 직전에 보고한 화면과 비교해 바뀐 영역만 잘라 보냅니다. 바뀐 것이 없으면 이미지를 보내지 않습니다.

## 4. 안전

| 장치 | 동작 |
|---|---|
| 서버 접근 | 실행마다 새 토큰. `Host`가 `127.0.0.1`·`localhost`가 아니면 거절합니다. 요청 로그를 남기지 않습니다. |
| 가려진 창 | 누를 자리에 다른 앱 창이나 시스템 권한 창이 있으면 누르지 않습니다. |
| 입력 직전 확인 | 에이전트 입력(MCP `act`)은 창 제목을 다시 읽고, 메신저·메일 창에는 `confirm_target`을 요구합니다. |
| 비밀값 | 에이전트는 비밀번호·토큰처럼 보이는 글자를 입력하지 않습니다. |
| 즉시 중지 | Esc 길게 누르기, 음성 "정지", `stop` 도구. 중지 상태면 엔진 입력도 거부합니다. |

HTTP 입력(`/api/input`)은 화면을 보는 사람이 직접 누르는 경로라 메신저 확인과 비밀값 검사를 하지 않습니다. 토큰을 에이전트에게 넘기면 그 두 장치를 건너뛰므로, 에이전트에게는 MCP를 쓰게 하십시오.

## 5. 원 보고서(12/24)의 한계와 처리

| 보고서 항목 | 처리 |
|---|---|
| 외부 드라이버가 있어야 동작 | 제거. macOS 기본 API로 다시 만들었습니다. |
| 화면을 찍어 비교하는 방식이라 짧은 변화에 늦음 | 스트림 추가(3절). |
| 가려진 창을 누를 수 있음 | 누르기 전에 맨 앞 창을 확인합니다. |
| 눈(감시기)에 상시 감시 루프가 없음, 기억 재생은 시험 코드에만 있음 | **미완.** 시험용 몸 서버와 눈+기억 코드는 격리 VM 전용이라 옮기지 않았습니다. 3방식 비교(3,174 → 954ms)는 다시 재지 않았습니다. |
| 눈의 입력란 초점 확인이 언제나 통과, 되돌리기 어려운 동작 검사가 눈에만 있음 | 해당 코드를 옮기지 않아 제품에는 없습니다. `act`에도 그 검사는 없습니다. |
| 화면 상태 모델이 정상 화면을 알림으로 오판 | 제거했습니다. |
| 모델 직접 호출(`agent_task`) 미검증 | 그대로 미검증입니다(API 키 없음). |
| 음성은 합성 음성으로만 시험 | 그대로입니다. |
| 서명 없는 설치 파일 | 배포 파일을 저장소에 넣지 않습니다. 앱은 소스에서 빌드합니다. |

## 6. 남은 일

1. Android 실기 확인과 `screenrecord` H.264 스트림 적용.
2. iPhone 미러링 창 조작 확인. Windows·Linux 실제 장비 확인. 성능 개선 순서는 [PERFORMANCE.md](PERFORMANCE.md)를 봅니다.
3. 앱에 엔진 넣기(지금은 저장소의 `.venv`가 필요합니다), 서명·공증.
4. 눈+기억(성공한 조작을 모델 없이 재생)을 제품 코드로 만들기.
5. 다른 기기에서 접속하는 원격 릴레이. 만들 때는 인증과 암호화를 먼저 설계합니다(WebTransport, MoQ는 `RESEARCH.md` 참고).
