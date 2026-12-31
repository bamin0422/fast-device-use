# fast-device-use 설계 (확정, 2026-12-28)

fast-device-use는 **다른 폰·태블릿·컴퓨터를 빠르게 대신 조작하는 도구**입니다. 사람은 브라우저에서 기기 화면을 보며 누르고, AI 에이전트는 MCP로 같은 기능을 씁니다. 빠른 이유는 화면이 바뀔 때만 바뀐 것을 주고받기 때문입니다.

YAML 시나리오 화면 검수는 부가 기능입니다.

## 1. 구조

```mermaid
flowchart LR
  subgraph 쓰는쪽
    WEB[브라우저]
    AI[AI 에이전트<br/>Claude Code 등]
    CODE[다른 프로그램]
  end
  subgraph 엔진["엔진 (Python 패키지 fast-device-use)"]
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
| 스트림 | `native/fast_device_use_stream.swift` | ScreenCaptureKit으로 창 하나를 받아 바뀐 프레임만 JPEG으로 내보냅니다. |
| Android 연속 화면 | `native/fast_device_use_h264.swift` | `adb exec-out screenrecord --output-format=h264 -`의 출력을 VideoToolbox로 풀어 BGRA 원시 프레임으로 내보냅니다(macOS). |
| 드라이버 | `src/fast_device_use/driver_mac.py`, `driver_pc.py`(`_win32.py`, `_x11.py`), `android.py` | 창 목록, 캡처, 접근성 트리(macOS), 클릭·입력. `driver.py`가 플랫폼에 맞는 것을 고릅니다. |
| 엔진 API | `src/fast_device_use/engine.py` | `devices`, `frames`, `tap`, `type_text`, `key`, `scroll` |
| 서버 | `src/fast_device_use/web.py`, `server.py` | 사람용 로컬 HTTP, 에이전트용 MCP |

사람용 조작 화면은 엔진이 HTTP로 주는 한 페이지(`viewer.html`)입니다.

## 2. 지원 범위

| 대상 | 화면 보기 | 조작 | 이번 확인 |
|---|---|---|---|
| 이 Mac의 창(브라우저 포함) | 스트림 | 클릭, 입력, 키, 스크롤 | 시험 창과 Chrome에서 실기 확인 |
| Android 기기·에뮬레이터(adb) | 폴링(`screencap`) | 탭, 스와이프, 영문 입력, 키 | **단위 시험만. 실제 기기로는 확인하지 못했습니다.** |
| iPhone(macOS iPhone 미러링 창) | Mac 창과 같은 경로 | 같은 경로 | **확인하지 못했습니다.** 미러링 창이 합성 입력을 받는지 모릅니다. |
| 다른 Mac | 그 Mac에서 `fast-device-use-mcp`를 SSH로 실행 | 같음 | **확인하지 못했습니다.** sshd에서 띄운 프로세스에 화면 기록 권한을 줘야 합니다. |
| Windows의 창 | `PrintWindow` 폴링 | `SendInput`(pynput) | GitHub Actions(windows-latest)에서 시험 창 캡처·클릭·한글 입력 확인. 실제 PC는 미확인 |
| Linux X11의 창 | `GetImage` 폴링 | XTest | GitHub Actions(ubuntu-22.04, Xvfb+Openbox)에서 확인. 실제 데스크톱은 미확인 |
| iPhone·Android 앱 자체, Linux Wayland | 없음 | 없음 | 지원하지 않습니다. |

HTTP 서버는 `127.0.0.1`에만 열립니다. 다른 기기의 브라우저에서 접속하는 기능은 만들지 않았습니다.

## 3. 화면 변화 감지

- **Mac 창**: `SCStream`이 프레임을 보내면 4픽셀 간격 화소를 직전에 보낸 프레임과 비교해, 0.1% 이상 다를 때만 내보냅니다. 조사에서는 `SCFrameStatus.idle`과 `dirtyRects`에 기대려 했으나, macOS 26의 창 캡처는 내용이 같아도 `complete` 프레임과 창 전체 `dirtyRects`를 보냈습니다(71초에 2,017장). 화소 비교를 더하자 40장으로 줄었습니다.
- **Android(macOS)**: 기기의 `screenrecord`가 H.264로 인코딩한 화면을 `adb exec-out`으로 받아 `fast_device_use_h264`가 풉니다. 인코더는 화면이 조금이라도 바뀔 때만 프레임을 내므로, 프레임이 오지 않으면 화면이 그대로인 것입니다(`complete`). 프레임 끝을 알리는 표지가 없어, 입력이 8ms 멈추면 마지막 NAL을 끝난 것으로 보고 풀되 그 화면은 붙잡아 둡니다. 다음 입력이 새 프레임(시작 부호와 첫 슬라이스, 또는 매개변수 집합)으로 시작하거나 8ms가 한 번 더 지나면 내보냅니다. 같은 NAL이나 같은 프레임의 다음 슬라이스로 이어지면 붙잡은 화면을 버리고 도우미가 끝나며, relay는 끊긴 흐름의 마지막 프레임을 쓰지 않고 단발 캡처와 폴링으로 돌아갑니다. 프레임 시각은 도착 시각에서 지연 여유(0.25초)를 뺀 값으로 적어, 조작 직전에 찍혀 조작 뒤에 도착한 프레임을 조작 결과로 쓰지 않습니다. 변화는 도착 시각으로 셉니다. 띄운 뒤 5초 안에 첫 화면이 오지 않으면(화면이 꺼진 기기 등) 폴링으로 바꿉니다. 기기에 앱을 설치하지 않으며 화면은 파일로 남지 않습니다. adb 연결을 끊어도 기기의 `screenrecord`는 다음 화면 변화까지 남으므로, 시작할 때 `echo $$`로 받은 PID에 `kill -INT`를 보내 끝냅니다. 한 번의 길이는 180초(Android 13 이하의 최대값)이고, 끝나면 새로 띄워 이어 붙입니다. 띄우는 데 0.5초쯤 걸리며 그동안은 첫 프레임을 기다립니다. MCP가 SIGKILL로 끝나면 기기의 `screenrecord`가 다음 화면 변화나 180초까지 남을 수 있습니다. 연속 화면이 실패한 기기는 60초 동안 폴링합니다.
- **Android(연속 화면을 못 쓸 때)·Windows·Linux**: 화면을 반복해 받고 같은 방식으로 비교합니다. Android 폴링은 조작이 끝났는데 도는 캡처가 조작 전에 시작했으면, 그 캡처를 기다리지 않고 캡처 하나를 따로 시작합니다.
- **에이전트 관찰(`observe`, `act(observe=true)`)**: 대상마다 relay(`relay.py`) 하나가 위 두 방식으로 계속 돌며, 관찰·조작·`wait_for`·시나리오·`agent_task`가 그 최신 프레임을 함께 씁니다. 직전에 보고한 화면과 비교해 바뀐 영역만 잘라 보내고, 바뀐 것이 없으면 이미지를 보내지 않습니다.
- **조작 결과**: 조작 묶음이 시작된 뒤에 바뀐 것을 변화로 세고(버튼처럼 조작이 끝나기 전에 바뀌는 화면), 결과 이미지는 조작이 끝난 뒤에 시작한 캡처만 씁니다. 스트림이 조작 뒤 새 프레임을 보내지 않으면 바뀐 양이 문턱(0.1%) 아래일 수 있어 한 번 새로 찍습니다. 이때 `changed_after_action`은 스트림의 판단을 따르므로, 문턱 아래 변화는 `false`로 나올 수 있습니다. 여러 단계를 한 번에 넘기면 단계마다 끝난 시각을 남겨, 다음 단계의 글자 찾기와 `wait_for`가 앞 단계 뒤의 화면만 봅니다. relay를 막 띄워 조작 전 프레임이 없으면 `state: no_baseline`이고, 이전에 보고한 화면과 비교한 값으로 답합니다. 바뀌면 멈출 때까지(폴링은 다음 캡처가 같을 때까지, 스트림은 0.3초(Android 연속 화면은 0.35초) 동안 새 프레임이 없을 때까지. Android 연속 화면은 새 프레임이 없으면 그대로인 것이라 다시 찍지 않습니다. 대기가 끝나는 그 시각에 다시 보며, `FAST_DEVICE_USE_SETTLE_POLICY=adaptive`로 프레임 간격에 맞춘 대기와 좁은 움직임 무시를 켤 수 있습니다. [PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md)), 바뀌지 않으면 `settle_timeout`(기본 2초)까지 기다리고 `changed_after_action: false`로 답합니다.
- **접근성 트리·OCR**: 요청할 때와 이름·글자로 대상을 찾을 때만 읽습니다. `wait_for`는 relay 프레임이 바뀌면 바로, 아니면 1초마다 다시 확인합니다.
- **끊김과 정리**: relay가 실패하면 그 호출은 단발 캡처로 돌아가고 결과의 `relay.used`가 `false`입니다. 실패한 대상은 5초 동안 단발 캡처를 쓴 뒤 relay를 다시 띄웁니다. 60초 동안 쓰지 않거나, `stop`·Esc 중지, 창 닫힘, 기기 분리, MCP 종료 때 relay를 멈추고 스트림 도우미를 끝냅니다. 도우미는 표준 입력이 닫히면 스스로 끝나므로, MCP가 SIGKILL로 끝나도 남지 않습니다.
- **Android 조작**: 접근성 트리 읽기, 이름으로 찾아 누르기, tap·swipe·키, 글자 입력을 기기 에이전트 하나가 맡습니다. 에이전트(`native/android-agent`, 약 12KB dex)는 `/data/local/tmp`에 복사해 `app_process`로 띄우며 앱으로 설치하지 않습니다. UiAutomation 연결을 계속 들고 있어 트리 읽기 한 번이 약 10ms이고, 찾기와 누르기를 기기 안에서 한 번에 해 0.1초 안팎입니다. 글자는 `ACTION_SET_TEXT`로 입력란 전체를 바꾼 뒤 입력란이 넣은 글자와 정확히 같은지 확인합니다(한글 포함, 자판 상태와 무관). `app_package`를 준 누르기는 그 앱이 앞에 있을 때만 누릅니다. 소켓은 띄울 때마다 무작위 이름의 abstract 소켓이고, 접속한 쪽의 UID가 shell(2000)이나 root(0)가 아니면 끊습니다. 에이전트가 떠 있는 동안에는 같은 기기에서 uiautomator를 쓰는 다른 도구가 동작하지 않으며, fast-device-use가 끝날 때 에이전트도 끝냅니다. 측정은 [ANDROID_BENCHMARK.md](ANDROID_BENCHMARK.md)에 있습니다.
- **Android 기기 목록**: `adb devices`와 `wm size` 결과를 2초 동안 담아 둡니다(`FAST_DEVICE_USE_ADB_CACHE_S`). adb가 실패하면 바로 버립니다. 기기 번호(`window_id`)는 일련번호마다 한 번 정해지고 다른 기기에 다시 주지 않으며, 조작은 언제나 일련번호로 보내므로 목록이 바뀌어도 다른 기기를 누르지 않습니다.

- **조작 효과(macOS·Windows·Linux(X11) 기본 켬, `FAST_DEVICE_USE_FX=0`으로 세 OS 모두 끔)**: 누를 자리로 움직이는 AI 커서를 그리고, 조작 중인 창 둘레에 색을 흘리며, 커서 둘레만 밝게 두고 그 창을 옅게 어둡게 합니다. 누를 때는 조금 더 어두워지고 커서 둘레에 색 고리가 나타납니다. 기본 색은 민트(`#08a7bf,#4fe3cf,#a5f0e2,#3aa8f0`, 어두워지는 색 `6,40,50`)이며 세 OS가 같은 값을 씁니다(`FAST_DEVICE_USE_FX_COLORS`, `FAST_DEVICE_USE_FX_SHADE`). 입력란 테두리와 단계 말풍선은 macOS에만 있습니다. macOS는 `native/bin/scu_fx`가, Windows·Linux는 같은 실행 파일의 `fast-device-use fx` 도우미 프로세스(`fx_host.py`, 그림은 `fx_paint.py`)가 그립니다. 효과 창은 마우스를 통과시키고 포커스를 받지 않으며, 창 번호로 0.1초마다 위치를 읽어 창을 따라갑니다. act가 끝나면 1초 뒤, 실패·중지면 바로 테두리와 조명을 끄며, 끄라는 말 없이 30초가 지나도 끕니다. Android는 폰에 그리지 않고, 조작 화면(`viewer.html`)의 폰 틀에 같은 빛과 누른 자리 커서를 보여 줍니다(상태 폴더의 `fx-android-*.json`을 `/api/fx`로 읽음).
  - AI가 받는 화면에 섞이지 않게 하는 방법: observe는 대상 창 하나만 찍습니다(macOS 창 캡처, Windows `PrintWindow`, X11 창 `get_image`). Windows 효과 창은 `WS_EX_LAYERED | TRANSPARENT | TOOLWINDOW | TOPMOST | NOACTIVATE`이고, 빌드 19041 이상에서 `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`로 화면 캡처에서도 빠집니다(이전 판에서는 검은 상자가 생기므로 부르지 않습니다). X11 효과 창은 32비트 ARGB override-redirect 창이고 SHAPE 입력 영역이 비어 있어, 가림 판정(`_x11.is_top`)이 건너뜁니다. 합성기(`_NET_WM_CM_S*` 주인)가 없거나 Wayland면 도우미가 창을 만들지 않고 종료 코드 3으로 끝나며, 그 프로세스에서는 다시 띄우지 않습니다. `scripts/fx_smoke.py`가 CI에서 캡처·가림 판정·포커스가 그대로인지 확인합니다.
  - 늘어나는 시간: 없습니다. 조작은 효과 명령 한 줄을 대기열에 넣고 곧바로 돌아가며, 별도 스레드가 도우미에 씁니다. 대기열이 차면 효과 명령을 버립니다. 전에는 클릭마다 커서가 닿기를 0.22초 기다렸으나, 이제는 도우미가 커서가 닿는 순간 누름 효과를 시작합니다. 클릭 경로에서 효과에 쓰는 시간은 중앙값 0.009ms(끔 0.0002ms, 이전 방식 224ms)입니다. 도우미가 죽으면 세 번까지 다시 띄우고, 그 뒤에는 효과 없이 조작합니다. 누르는 자리와 멈춤 판정은 효과를 켜도 같습니다(`tests/test_units.py` `FxEffects`, `tests/test_fx.py`).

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
| 서명 없는 설치 파일 | 배포 파일을 저장소에 넣지 않습니다. 소스에서 설치합니다. |

## 6. 자동 업데이트

`src/fast_device_use/update.py`가 맡습니다. 설치 스크립트로 설치한 단독 실행 파일만 스스로 바꾸고, Homebrew·pip·uv·소스 실행은 올리는 명령만 stderr와 로그에 남깁니다.

| 항목 | 방식 |
|---|---|
| 설치 구조 | 설치 폴더 아래 `versions/<버전>/`을 버전마다 두고, `current` 링크(Windows는 디렉터리 정션)가 지금 버전을 가리킵니다. `~/.local/bin/fast-device-use`와 Windows PATH는 `current`를 거칩니다. |
| 실행 중인 프로세스 보호 | 단독 실행 파일은 시작할 때 자기 버전 폴더의 `.leases/<pid>.lock`을 잠급니다. 잠긴 폴더는 지우지 않고, 죽은 프로세스의 잠금은 OS가 풀어 줍니다. PyInstaller 부트로더가 실행 파일 경로의 링크를 풀어 `versions/<버전>`으로 시작하므로, `current`가 바뀌어도 켜져 있던 프로세스는 자기 파일을 계속 읽습니다(macOS에서 확인). |
| 0.2.0 이하 구조 | 설치 폴더 바로 아래의 실행 파일과 `_internal`은 그 실행 파일로 도는 프로세스가 없을 때 지웁니다. macOS는 libproc, Linux는 `/proc/<pid>/exe`로 확인하며, 확인할 수 없으면 지우지 않습니다. 지운 자리에는 `current`를 가리키는 링크를 두어 예전 절대 경로도 동작하게 합니다. |
| 확인 시점 | `serve`·`mcp` 시작 5초 뒤 데몬 스레드에서 하루 한 번(`~/.fast-device-use/update-check.json`). 실패해도 그날은 다시 묻지 않습니다. |
| 받는 곳 | `api.github.com/repos/bamin0422/fast-device-use/releases/latest`와 `github.com/bamin0422/fast-device-use/releases/download/`으로 고정합니다. https가 아닌 곳으로 가는 리디렉션은 거절합니다. 요청 헤더는 `User-Agent: fast-device-use-updater`뿐입니다. |
| 시험용 주소 | `FAST_DEVICE_USE_UPDATE_URL`은 루프백(127.0.0.1·localhost·::1)의 http만 받습니다. 환경 변수만으로 원격 서버를 가리킬 수 없습니다. |
| 바꾸는 조건 | 지금보다 높은 정식 릴리스(초안·시험판 제외, 태그 `vX.Y.Z`), 같은 릴리스 `.sha256`과 일치, 안전한 압축 해제(tar는 `filter="data"`), 새 실행 파일의 `--version`이 그 버전. 하나라도 어긋나면 받은 것을 지우고 지금 버전을 그대로 둡니다. |
| 동시 실행 | `.update.lock`을 잠근 프로세스 하나만 갱신합니다. |
| Windows | 실행 중인 파일을 바꿀 수 없으므로, 다른 프로세스가 지금 버전을 쓰고 있으면 받아 둔 버전을 `pending`에 적고, 다음 시작에서 아무도 쓰지 않을 때 정션을 바꾼 뒤 새 버전으로 다시 실행합니다. 실제 Windows에서는 확인하지 않았습니다. |

한계와 제안: 체크섬이 압축 파일과 같은 릴리스에서 오므로, 저장소 계정을 빼앗은 사람이 바꾼 릴리스는 막지 못합니다. `release.yml`에 `actions/attest-build-provenance`를 더하면 사용자가 `gh attestation verify <파일> --repo bamin0422/fast-device-use`로 GitHub Actions에서 빌드된 파일인지 확인할 수 있습니다. 갱신기 안에서 같은 검증을 하려면 Sigstore 검증 라이브러리를 실어야 해서 이번에는 넣지 않았습니다.

## 7. 남은 일

1. Android 실기 확인과 `screenrecord` H.264 스트림 적용.
2. iPhone 미러링 창 조작 확인. Windows·Linux 실제 장비 확인. 성능 개선 순서는 [PERFORMANCE.md](PERFORMANCE.md)를 봅니다.
3. 눈+기억(성공한 조작을 모델 없이 재생)을 제품 코드로 만들기.
4. 다른 기기에서 접속하는 원격 릴레이. 만들 때는 인증과 암호화를 먼저 설계합니다(WebTransport, MoQ는 `RESEARCH.md` 참고).
