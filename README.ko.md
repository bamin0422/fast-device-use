<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><a href="README.md">English</a> | <b>한국어</b> | <a href="README.ja.md">日本語</a> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-device-use

fast-device-use는 다른 폰, 태블릿, 컴퓨터를 대신 빠르게 눌러 주는 원격 조작 도구입니다. 브라우저에서 기기 화면을 보면서 직접 조작할 수 있습니다. AI 에이전트도 MCP로 같은 엔진을 씁니다. 화면이 바뀌었을 때 바뀐 부분만 주고받기 때문에 빠릅니다.

플랫폼마다 어디까지 확인했는지가 다르니 먼저 [지원 범위](#지원-범위)를 읽어 보십시오.

![fast-device-use](docs/media/ko/architecture.gif)

## 0.2.0에서 바뀐 점

> **주의: `observe`의 `include_ax` 기본값이 `true`에서 `false`로 바뀌었습니다.** 접근성 트리가 필요하면 `observe(include_ax=true)`로 부르십시오. 이름이나 글자로 대상을 찾는 `click`(`element`·`text`), `wait_for`, 입력 확인은 지금도 필요할 때 접근성 트리를 읽습니다.

- MCP의 `observe`, `act(observe=true)`, `wait_for`, 시나리오가 대상마다 relay 하나를 함께 쓰고, 화면이 바뀔 때만 프레임을 받습니다. macOS에서 Android 기기는 `screenrecord` H.264 연속 화면을 씁니다.
- Homebrew 설치가 bottle을 받으므로 Xcode가 필요 없습니다. 설치 스크립트는 받기 전에 지원 버전을 확인합니다. Homebrew 설치도 macOS 15.0 이상이 필요합니다.
- 실제 Android 15에서 잰 값과 조건은 [AI 에이전트에 붙이기 (MCP)](#ai-에이전트에-붙이기-mcp) 절 끝에 있습니다. 연속 화면을 쓸 수 없는 Android 기기의 폴링 경로는 0.1.2보다 느렸습니다.

## 얼마나 빨라졌나

아래는 2026-12-28에 Apple M1 macOS에서 잰 값입니다. 모델 응답 시간은 넣지 않았습니다.

| 항목 | 이전 | 이후 |
|---|---|---|
| 토스트 읽기 (10회 중앙값) | 986ms | 127ms |
| 자동완성 고르기 | 1,878ms | 598ms |
| 제한 시간 버튼 누르기 | 1,371ms | 406ms |
| 제한 시간 버튼 놓침 (10회 중) | 5번 | 0번 |
| 모델에 보내는 이미지 토큰 (추정) | 35,154 | 2,852 |
| 모델 호출 수 | 5회 | 2회 |
| 화면 변화 감지 (스크린샷 반복 → 스트림) | 280ms | 28ms |

2026-12-29에는 부하가 높은 macOS에서 잰 탭 왕복 시간이 791ms에서 172ms로 줄었습니다. 병목이 어디였는지, 어떻게 쟀는지, 더 고칠 것이 무엇인지는 [docs/PERFORMANCE.md](docs/PERFORMANCE.md)에 적어 두었습니다.

![얼마나 빨라졌나](docs/media/ko/before-after.gif)

2차 개선에서는 창 캡처 시간이 512ms에서 102ms로 줄었습니다. 화면에서 영문 글자를 찾는 시간도 850ms에서 162ms가 되었습니다. 두 값은 번갈아 5쌍을 재서 낸 중앙값입니다.

3차 개선에서는 2026-12-30에 부하 평균이 200을 넘는 상태에서 번갈아 5쌍씩 재고 중앙값을 냈습니다. 같은 한글 대상을 다시 찾는 시간은 6,679ms에서 442ms로 줄었습니다. 창 캡처는 20쌍을 쟀는데 1,571ms에서 1,057ms가 되었습니다. 조작하고 결과를 확인할 때는 도구를 2번 불러 2,866ms가 걸렸지만 지금은 1번 부르고 1,563ms가 걸립니다.

0.3.0에서는 Android 한 단계(누르고 멈춘 결과 화면 받기, 실기 0.97초)에 드는 시간을 구간별로 나눴습니다. 화면이 멈췄다고 판단하기까지 기다리는 시간이 약 3분의 1이었습니다. 그래서 그 대기가 끝나는 시각에 바로 화면을 다시 보도록 고쳤고, 합성 장면에서 단계당 11~27ms가 줄었습니다. 입력은 기기마다 열어 둔 `adb shell` 하나로 보냅니다. `FAST_DEVICE_USE_ADB_PERSIST=0`이면 예전처럼 명령마다 새로 띄웁니다. 프레임 간격에 맞춰 대기를 줄이는 판정(`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`)도 넣었지만 기본으로는 켜지 않았습니다. 로딩 표시가 이어지면 고정 대기로 돌아가는 안전장치를 넣은 뒤에도 합성 장면 11개 중 2개와, 조정에 쓰지 않은 새 장면 6개 중 2개에서 덜 그려진 화면을 돌려주었기 때문입니다. Android에서 글자로 대상을 찾을 때(`click`의 text, `wait_for`, 입력 확인)는 연속 화면의 최신 프레임을 Vision OCR로 먼저 읽습니다. 합성 화면에서 전체 읽기는 약 80ms였습니다. `uiautomator dump`(실기 2.30초)는 글자가 없거나, 두 곳 이상에 있거나, 신뢰도가 낮거나, 어두운 막 뒤에 있거나, 획과 바탕의 대비가 3:1보다 낮을 때만 씁니다. 규칙을 정한 뒤 새로 만든 합성 화면 14질의에서는 43% 흰 막 뒤 글자를 1회 잘못 눌렀습니다. `FAST_DEVICE_USE_ANDROID_OCR=0`이면 0.2.0처럼 uiautomator만 씁니다. 이 문단의 ms 단위 개선값과 OCR 결과는 모두 합성 화면 값이며, 폰에서 잰 전후 값은 아직 없습니다. 시간 분해, 조사, 수치는 [docs/PERFORMANCE_RESEARCH.md](docs/PERFORMANCE_RESEARCH.md)에, 근거 자료는 [참고 문헌](#참고-문헌)에 있습니다.

## 빠른 이유

| 바뀐 화면만 전송 | 모델 호출 줄이기 |
|---|---|
| ![바뀐 화면만 전송](docs/media/ko/change-detection.gif) | ![모델 호출 줄이기](docs/media/ko/model-calls.gif) |

![relay](docs/media/ko/relay.gif)

영상 원본 mp4 파일은 `docs/media/<언어>/`에 있습니다. 영상을 만드는 Remotion 코드는 `video/`에 있습니다.

## 지원 범위

표에서 확인됨은 실제 장비에서 실행해 봤다는 뜻입니다. CI는 GitHub Actions 러너에서만 통과했고 실제 데스크톱에서는 아직 확인하지 못했다는 뜻입니다. 미확인은 코드는 있지만 실행해 보지 않았다는 뜻입니다. —는 기능이 없다는 표시입니다.

| 기능 | macOS | Windows | Linux (X11) |
|---|---|---|---|
| 창 목록·캡처 | 확인됨 | CI | CI |
| 바뀐 화면만 전송 | 확인됨 (스트림) | CI (폴링) | CI (폴링) |
| 클릭·글자 입력(한글 포함) | 확인됨 | CI | CI |
| 특수 키 | 확인됨 | 미확인 | CI (Enter) |
| 스크롤 | 미확인 | 미확인 | 미확인 |
| MCP 서버 | 확인됨 | CI (불러오기만) | CI (불러오기만) |
| 접근성·OCR로 대상 찾기 | 확인됨 | — | — |
| 조작 표시창·Esc 중지·음성 | 미확인 | — | — |
| YAML 시나리오 | 확인됨 | — | — |
| Android (adb) | 확인됨 (Android 15, USB) | 미확인 | 미확인 |
| iPhone 미러링 | 미확인 | — | — |

## 설치와 실행

### 지원 버전

| 대상 | 지원 | 실제 기기에서 확인함 | CI만 | 확인 안 함 |
|---|---|---|---|---|
| macOS, Apple Silicon | 15.0 이상 | 27.2 (install.sh, Homebrew bottle) | 15 (릴리스 빌드) | 실제 기기의 15, 26 |
| macOS, Intel | 15.0 이상 | — | 15 (릴리스 빌드) | 실제 Intel Mac |
| Windows | 10, 11 (x64) | — | Windows Server 2025, x64 | Windows 10·11 데스크톱. Arm64용 빌드는 없고, Arm64의 x64 에뮬레이션도 확인하지 않았습니다 |
| Linux | x86_64, glibc 2.35 이상, X11 세션 | — | Ubuntu 22.04(glibc 2.35), Xvfb | 실제 데스크톱. Wayland는 지원하지 않습니다. arm64용 빌드는 없습니다 |
| Android 기기 | 5.0(API 21) 이상 | 15 (USB, adb) | — | 14 이하. 연속 화면을 180초마다 이어 붙이는 동작(13 이하의 `screenrecord` 최대 길이)은 가짜 도우미로만 시험했습니다 |
| iPhone | Mac의 iPhone 미러링을 거치므로 Apple의 조건을 따릅니다(macOS 15 이상, iOS 18 이상, Apple Silicon 또는 T2 칩 Mac, 일부 지역 미제공) | — | — | 전체 |
| Python (소스 설치) | 3.12 이상 | 3.13 (macOS 단위 시험) | 3.12 | 3.14 |

최소 버전의 근거는 다음과 같습니다. macOS용 도우미(`fast_device_use_stream`, `fast_device_use_h264`, `scu_fx`)는 macOS 15.0용으로 빌드됩니다(`vtool -show-build`). Linux 묶음의 `libgcc_s`는 `GLIBC_2.35`가 필요합니다. Android는 5.0부터 생긴 `adb exec-out`을 씁니다. Android 연속 화면은 기기에 들어 있는 `screenrecord`의 H.264 출력을 쓰며 macOS에서만 켜집니다. 쓸 수 없는 기기는 폴링 캡처로 돌아갑니다. 시스템이 이보다 오래되면 설치 스크립트는 아무것도 받지 않고 멈춥니다.

Python이나 uv를 미리 설치할 필요는 없습니다. 설치 스크립트는 sudo나 관리자 권한을 쓰지 않으며 사용자 폴더 안에만 설치합니다. 받은 파일은 SHA-256이 맞아야 설치합니다. 설치가 끝나면 터미널을 새로 여십시오.

### macOS

macOS 15.0 이상이 필요합니다(위 표 참고). 처음 실행할 때는 시스템 설정의 개인정보 보호 및 보안에서 터미널에 화면 기록과 손쉬운 사용 권한을 허용하십시오. 설치는 Homebrew와 curl 가운데 하나를 쓰면 됩니다.

```bash
brew install bamin0422/tap/fast-device-use
```

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

### Windows

Windows 10이나 11의 x64 환경이 필요하고 PowerShell에서 실행합니다. 일반 권한으로 실행하면 관리자 권한으로 띄운 창에는 입력할 수 없습니다.

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### Linux

x64에서 **X11 세션**을 써야 하고 GNOME, KDE, Xfce, Openbox처럼 EWMH를 지원하는 창 관리자가 필요합니다. Wayland 세션은 지원하지 않습니다. 합성(compositing)을 꺼 둔 상태에서 가려진 창을 캡처하면 위에 덮인 창까지 찍힙니다. 설치는 curl과 Homebrew 가운데 하나를 쓰면 됩니다.

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

```bash
brew install bamin0422/tap/fast-device-use
```

설치한 다음:

```bash
fast-device-use devices          # 조작할 수 있는 창과 기기 목록
fast-device-use serve            # 출력된 주소를 브라우저로 열기
```

제거:

```bash
brew uninstall fast-device-use                                     # Homebrew
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh -s -- --uninstall    # curl
```

```powershell
$env:FAST_DEVICE_USE_UNINSTALL=1; irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### 자동 업데이트

`install.sh`나 `install.ps1`로 설치하면 스스로 새 버전으로 바뀝니다. 기본으로 켜져 있습니다.

- `serve`나 `mcp`가 시작되고 5초쯤 지나면 백그라운드에서 하루 한 번 이 저장소의 최신 릴리스를 확인합니다. 접속하는 곳은 `https://api.github.com/repos/bamin0422/fast-device-use/releases/latest`와 `https://github.com/bamin0422/fast-device-use/releases/download/` 아래 릴리스 파일뿐이며, 요청에 기기 정보나 사용자 정보를 싣지 않습니다.
- 새 버전은 초안이나 시험판이 아닌 더 높은 정식 릴리스이고, 압축 파일이 같은 릴리스의 `.sha256`과 맞고, 새 프로그램이 시작되어 그 버전을 말할 때만 씁니다. 바뀐 버전은 다음 실행부터 적용됩니다. 어느 단계든 실패하면 설치된 버전이 그대로 남습니다.
- 버전마다 폴더(`versions/<버전>`)가 따로 있고 `current`가 지금 버전을 가리킵니다. 그래서 이미 켜져 있는 서버의 파일은 그대로 남고, 아무도 쓰지 않는 옛 버전은 나중에 지웁니다.
- Windows는 실행 중인 프로그램의 파일을 바꿀 수 없어서, 새 버전을 받아 두었다가 켜져 있는 fast-device-use가 없을 때 바꿉니다. 실제 Windows PC에서는 확인하지 않았습니다.
- Homebrew, pip, uv, 소스 실행은 바꾸지 않습니다. 올리는 명령(예: `brew upgrade fast-device-use`)만 stderr와 `~/.fast-device-use/update.log`에 남기며, MCP가 쓰는 stdout에는 아무것도 쓰지 않습니다.
- 0.2.0 이하 설치에는 업데이트 기능이 없습니다. 설치 명령을 한 번 더 실행하십시오. 켜져 있던 서버는 계속 동작합니다.
- 바로 갱신: `fast-device-use update`. 확인만: `fast-device-use update --check`.
- 자동 확인을 끄려면 `FAST_DEVICE_USE_AUTO_UPDATE=0`을 설정하십시오(MCP는 서버 설정의 `env`에 넣습니다).
- 한계: 체크섬이 압축 파일과 같은 릴리스에서 옵니다. 깨지거나 끊긴 다운로드는 걸러 내지만, 저장소 계정을 빼앗은 사람이 릴리스를 바꾸면 막지 못합니다.

### 설치 오류

| 메시지 | 해결 |
|---|---|
| `brew install`이 "Xcode … is below the minimum supported version" 또는 "Your Command Line Tools are below the minimum supported version"으로 멈춤 | 0.1.2에는 bottle이 없어 Homebrew가 소스 빌드로 보고 Xcode를 검사합니다. bottle이 들어간 릴리스가 나오기 전까지는 curl로 설치하십시오. Xcode를 올릴 필요는 없습니다. |
| `needs macOS 15.0 or later`, `needs glibc 2.35 or later`, `needs Windows 10 or later (x64)`, `needs an x64 (AMD64) PC` | 위 표보다 오래된 시스템입니다. 아무것도 받거나 바꾸지 않았습니다. |
| `Checksum mismatch` | 받은 파일이 손상되었거나 덜 받았습니다. 설치 스크립트를 다시 실행하십시오. |
| `The downloaded program did not start` | 기존 설치는 그대로입니다. 출력된 메시지를 이슈로 알려 주십시오. |
| `Unsupported system` | 이 OS나 CPU용 빌드가 없습니다. |

### 개발자용 (소스에서 실행)

[uv](https://docs.astral.sh/uv/)와 GitHub CLI가 필요합니다. macOS에서는 Xcode 명령줄 도구도 있어야 합니다. Linux에서는 `evdev`를 빌드할 C 컴파일러와 Linux 헤더가 더 필요합니다.

```bash
gh repo clone bamin0422/fast-device-use
cd fast-device-use
uv sync
uv run fast-device-use devices
uv run fast-device-use serve
```

macOS에서는 Swift 도우미도 빌드합니다.

```bash
sh scripts/build.sh
```

## 엔진 API

```python
from fast_device_use import engine

dev = engine.devices()[0]                 # id, name, kind(mac|windows|linux|iphone|android), width, height
for jpeg in engine.frames(dev.id):        # 화면이 바뀔 때만 JPEG 한 장
    break
engine.tap(dev.id, 0.5, 0.5)              # 좌표는 0..1 비율
engine.type_text(dev.id, "hello")
engine.key(dev.id, "return")
engine.scroll(dev.id, "down")
```

| HTTP (127.0.0.1, 실행마다 새 토큰) | 하는 일 |
|---|---|
| `GET /` | 보고 조작하는 화면 |
| `GET /api/devices` | 기기 목록 |
| `GET /api/stream?device=…&token=…` | MJPEG 스트림 |
| `POST /api/input` | 입력 |

## AI 에이전트에 붙이기 (MCP)

```bash
claude mcp add fast-device-use -- fast-device-use mcp
```

모델이 직접 판단하는 `agent_task`와 음성 입력을 쓰려면 소스로 설치하거나 도구를 더 갖춰야 합니다. 나머지 기능은 설치한 프로그램만으로 동작합니다.

도구로는 `status`, `list_targets`, `observe`, `act`, `stop`, `resume`, `run_scenario`와 음성 도구가 있습니다. Windows와 Linux에는 아직 접근성 트리와 OCR이 없어서 에이전트가 좌표를 지정해 눌러야 합니다. 이 두 플랫폼에서는 키 조합의 `cmd`가 `ctrl`로 바뀝니다.

`observe`와 `act`가 화면을 보는 방식(0.2.0부터)은 다음과 같습니다.

- 대상마다 relay 하나가 계속 돌며 화면이 바뀔 때만 프레임을 넘깁니다. Mac 창은 ScreenCaptureKit 스트림입니다. Android는 macOS에서 연속 화면을 씁니다. 기기의 `screenrecord` H.264 출력을 VideoToolbox로 풀며 기기에 앱을 설치하지 않고 화면을 파일로 남기지 않습니다. 연속 화면을 쓸 수 없는 기기와 Windows·Linux는 폴링 캡처입니다(`FAST_DEVICE_USE_ANDROID_STREAM=0`이면 Android도 폴링). `observe`, `act(observe=true)`, `wait_for`, 시나리오, `agent_task`가 이것을 함께 쓰고 최신 프레임과 바뀐 영역을 돌려줍니다.
- `act(observe=true)`는 조작이 끝난 뒤에 받은 프레임만 씁니다. 화면이 바뀌면 멈출 때까지 기다리고 `settle_timeout`초(기본 2초) 안에 바뀌지 않으면 `changed_after_action: false`로 답합니다.
- 접근성 트리와 OCR은 요청할 때(`observe(include_ax=true)`, 0.1.2까지는 기본값이 `true`, 0.2.0부터 `false`)나 이름·글자로 대상을 찾을 때(`click`의 `element`·`text`, `wait_for`, 입력 확인)만 읽습니다.
- relay가 실패하거나 끊기면 단발 캡처로 돌아가고 `relay: {"used": false, "reason": ...}`로 알립니다. 쓰지 않는 relay는 60초 뒤 멈춥니다(`FAST_DEVICE_USE_RELAY_IDLE_S`). `FAST_DEVICE_USE_RELAY=0`이면 쓰지 않습니다.
- 실제 Android 15(USB)에서 번갈아 5회 잰 `act(observe=true)` 4단계 시간 중앙값은 0.1.2가 4.34초, 0.2.0의 연속 화면이 3.75초였습니다. 돌려준 프레임이 전환 중이었던 횟수는 2회와 0회였습니다. **연속 화면을 끈 폴링은 5.05초로 0.1.2보다 느렸고** 전환 중 화면을 3회 돌려주었습니다. 연속 화면을 쓸 수 없는 Android 기기가 이 경로를 씁니다. 개발 중 폴링 relay만 넣은 판은 6.47초까지 느려졌고(같은 회차의 0.1.2는 4.88초), 그 원인은 조작 전에 시작한 캡처를 기다리고 화면이 멈췄는지 한 번 더 찍는 것이었습니다.
- observe 기본 호출은 바뀐 화면에서 3.16~3.30초가 0.04~0.05초로, 그대로인 화면에서 0.79초가 0.03초로 줄었습니다. **다만 0.1.2는 기본으로 접근성 트리를 읽었고 0.2.0은 읽지 않으므로 같은 일을 비교한 값이 아닙니다.** 0.2.0에서 `include_ax=true`를 켜면 2.30초가 걸립니다. 연속 화면과 screencap의 색 차이는 픽셀 평균 2.17/255였습니다. Android 14 이하는 확인하지 않았습니다. 잰 방법과 구간별 값은 [docs/TESTING.md](docs/TESTING.md)에 있습니다.

## 보안

- HTTP 서버는 `127.0.0.1`에서만 열리며 `0.0.0.0` 같은 다른 주소로 여는 옵션은 없습니다. MCP 서버는 stdio로 통신해서 포트를 열지 않습니다.
- `serve`를 실행할 때마다 토큰을 새로 만듭니다. 토큰이 없거나 `Host`가 `127.0.0.1`/`localhost`가 아닌 요청은 403으로 거절합니다. 따로 설정할 것은 없습니다.
- 터널, 리버스 프록시, 포트 포워딩으로 포트를 외부에 공개하지 마십시오. TLS와 요청 제한이 없어서 토큰이 든 주소를 아는 사람은 누구나 화면을 보고 입력할 수 있습니다. 원격에서 써야 한다면 본인만 접속할 수 있는 SSH 포트 전달(`ssh -L`)을 쓰고 양쪽 포트 번호를 같게 맞추십시오.
- 누르려는 자리를 다른 창이 가리고 있으면 누르지 않습니다.
- `stop` 도구를 부르면 모든 입력이 멈춥니다. Esc를 길게 누르거나 음성으로 "정지"라고 말해 멈추는 방법은 macOS에서만 됩니다.
- MCP 에이전트는 비밀번호나 토큰처럼 보이는 글자를 입력하지 않으며 메신저와 메일 창에서는 받는 사람을 확인하도록 요구합니다. HTTP 입력에는 이 두 가지 검사가 없으니 에이전트에게 토큰을 주지 마십시오.

## 시험

```bash
uv run python -m unittest discover -s tests     # 단위 시험
uv run python scripts/smoke.py                  # 시험 창으로 엔진 전체 흐름 (실제 포인터가 움직임)
uv run python scripts/latency_bench.py          # 구간별 지연 (macOS)
uv run python scripts/settle_bench.py           # Android 멈춤 판정, 합성 장면 (기기 없이 약 25초)
uv run python scripts/ocr_bench.py              # Android 글자 찾기(OCR), 합성 화면 (기기 없이 약 5초)
```

설계 문서는 [docs/DESIGN.md](docs/DESIGN.md)입니다. 모델과 스트리밍을 조사한 내용은 [docs/RESEARCH.md](docs/RESEARCH.md)에 있습니다.

## 어떤 기술로 빠른가

```mermaid
flowchart LR
    A["에이전트(MCP) 또는 브라우저"] -->|"act: 여러 단계를 한 번에"| B["actions"]
    B -->|"누르기, 입력, 키"| D["기기 또는 창"]
    D --> R["relay(대상마다 하나)"]
    R -->|"화소가 바뀔 때만 프레임"| S["멈춤 판정: 0.3초 동안 새 프레임 없음"]
    S -->|"바뀐 영역만 잘라서"| A
    B -.->|"이름으로 찾기"| X["접근성 트리 / uiautomator"]
    B -.->|"글자로 찾기"| V["Vision OCR"]
```

| 기술 | 하는 일 | 줄이는 시간 | 위치 |
|---|---|---|---|
| 대상마다 relay 하나 | `observe`, `act(observe=true)`, `wait_for`, 시나리오가 부를 때마다 캡처하지 않고, 대상마다 계속 도는 화면 흐름 하나를 함께 씁니다 | 부를 때마다 드는 시작·캡처 시간 | `src/fast_device_use/relay.py` |
| macOS 창 스트림 | ScreenCaptureKit `SCStream`이 창 프레임을 보내면, 도우미가 4픽셀 간격으로 화소를 뽑아 마지막으로 보낸 프레임과 0.1% 이상 다를 때만 넘깁니다 | 화면 변화를 알아채는 시간 | `native/fast_device_use_stream.swift` |
| Android 연속 화면 | `adb exec-out screenrecord --output-format=h264 -`를 Mac에서 VideoToolbox로 풉니다. screenrecord는 화면이 바뀔 때만 프레임을 보냅니다. 폰에 아무것도 설치하지 않고, 프레임은 메모리에만 둡니다 | 조작마다 스크린샷을 찍는 시간 | `native/fast_device_use_h264.swift`, `relay.py` |
| 멈춤 판정 | 새 프레임이 0.3초 동안 오지 않으면 화면이 멈췄다고 봅니다(Android는 인코딩과 USB 지연으로 0.25초를 더합니다). 2초가 지나면 더 기다리지 않습니다 | 덜 그려진 화면을 돌려주거나 필요보다 오래 기다리는 일 | `relay.py` |
| 바뀐 영역만 보내기 | 1/4 크기 흑백으로 프레임을 비교합니다. 바뀐 화소가 0.4% 미만이면 이미지 없이 "변화 없음"만 돌려주고, 아니면 긴 변 1280픽셀 캡처에서 바뀐 상자(여백 24픽셀)만 잘라 보냅니다 | 모델에 보내는 이미지 토큰 | `src/fast_device_use/observe.py`, `engine.py` |
| 한 번에 여러 단계 | `act`는 단계 목록을 중간 관찰 없이 실행하고, `act(observe=true)`는 같은 호출에서 결과 화면을 돌려줍니다 | 모델 호출 수 | `src/fast_device_use/actions.py`, `server.py` |
| 이미지 없이 대상 찾기 | 이름은 macOS 접근성 트리(`AXUIElement`)나 Android `uiautomator dump`에서, 글자는 Vision OCR로 찾습니다. 영문·숫자 대상은 빠른 OCR을 먼저 쓰고, 전에 찾은 대상은 지난 자리부터 다시 읽습니다 | 버튼을 찾으려고 스크린샷을 보내는 일 | `src/fast_device_use/driver_mac.py`, `android.py`, `ocr.py`, `actions.py` |
| 정확한 시각에 멈춤 다시 보기 (0.3.0) | 0.05초마다 깨어나 보지 않고, 0.3초 대기가 끝나는 시각에 바로 다시 판정합니다 | 단계당 11~27ms(합성 장면) | `relay.py` |
| 상주 adb 셸 (0.3.0) | 누르기와 입력을 기기마다 열어 둔 `adb shell` 하나로 보내고, 명령 뒤 표지로 끝과 종료 코드를 읽습니다. 셸이 끊기면 그 명령만 새 adb 프로세스로 보냅니다 | 명령마다 adb 프로세스와 셸 세션을 여는 시간 | `android.py` |
| Android 글자 찾기를 OCR로 먼저 (0.3.0) | 최신 프레임을 Vision으로 읽고 단어 상자를 씁니다. 같은 프레임은 다시 읽지 않고, 바뀐 띠만 읽습니다. 확실하지 않으면 `uiautomator dump`로 넘깁니다 | 글자 찾기 한 번 2.30초(실기) → 약 0.08초(합성 화면, 찾은 경우) | `src/fast_device_use/screen_text.py`, `actions.py` |

잰 값은 아래와 같습니다. 모델 응답 시간은 넣지 않았으며 자세한 조건은 연결한 문서에 있습니다.

| 항목 | 전 | 후 | 조건 |
|---|---|---|---|
| 화면 변화 감지 (macOS) | 280ms (스크린샷 반복) | 28ms (스트림) | Apple M1, 변화 20번, 2026-12-28 ([RESEARCH.md](docs/RESEARCH.md) 4절) |
| 작업 하나의 이미지 토큰 / 모델 호출 | 35,154 / 5회 | 2,852 / 2회 | Apple M1, 2026-12-28 ([얼마나 빨라졌나](#얼마나-빨라졌나)) |
| 탭 왕복 (macOS) | 791ms | 172ms | 부하가 높은 Mac, 번갈아 3회의 중앙값, 2026-12-29 ([PERFORMANCE.md](docs/PERFORMANCE.md)) |
| `act(observe=true)` 4단계 (Android 15, USB) | 4.34초 (0.1.2) | 3.75초 (0.2.0 연속 화면) | 번갈아 5회의 중앙값, 전환 중 화면 2회 → 0회 ([TESTING.md](docs/TESTING.md)) |

## 참고 문헌

위 기술의 근거입니다. 문서와 논문은 2026-12-30에 직접 열었습니다. 논문의 제목, 저자, 연도, arXiv 번호는 arXiv 페이지에서 확인했습니다. 논문 내용은 초록으로 확인했습니다. 다만 AdaT와 WaitLens(20, 21번)는 공개 PDF 본문을 읽고, 인용한 수치를 해당 표와 절에서 찾아 맞췄습니다.

**그대로 구현한 것**

1. Apple. "SCStream". ScreenCaptureKit 문서. <https://developer.apple.com/documentation/screencapturekit/scstream> (macOS 창 스트림)
2. Apple. "VTDecompressionSession". VideoToolbox 문서. <https://developer.apple.com/documentation/videotoolbox/vtdecompressionsession> (Android H.264 풀기)
3. Android Open Source Project. `screenrecord.cpp`. frameworks/av, main 브랜치. <https://android.googlesource.com/platform/frameworks/av/+/refs/heads/main/cmds/screenrecord/screenrecord.cpp> (`--output-format=h264`, 한 번에 최대 180초)
4. Android Developers. "Android Debug Bridge (adb)". <https://developer.android.com/tools/adb> (기기 연결과 셸 명령)
5. Android Open Source Project. uiautomator `DumpCommand.java`. frameworks/base, main 브랜치. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/uiautomator/cmds/uiautomator/src/com/android/commands/uiautomator/DumpCommand.java> (Android 접근성 트리)
6. Apple. "AXUIElement.h". Application Services 문서. <https://developer.apple.com/documentation/applicationservices/axuielement_h> (macOS 접근성 트리)
7. Apple. "VNRecognizeTextRequest". Vision 문서. <https://developer.apple.com/documentation/vision/vnrecognizetextrequest> (글자로 대상 찾기)
8. Model Context Protocol. "Specification" (2025-11-25). <https://modelcontextprotocol.io/specification/2025-11-25> (MCP 서버)
9. Anthropic. "Vision". Claude 개발자 문서. <https://platform.claude.com/docs/en/build-with-claude/vision> (표의 이미지 토큰 추정)

**생각을 빌린 것**

10. T. Ding, J. Zhou, L. Liang. "Clicking the Past: When Screen History Misdirects Computer-Use Agents". arXiv:2612.33907, 2026. <https://arxiv.org/abs/2612.33907> (지난 화면을 쌓아 보내지 않고 지금 화면만 돌려주기)

**비교만 한 것**

11. B. Li, N. Shi. "Agent-Computer Observation Interfaces Enable Dynamic Computer Use". arXiv:2606.29472, 2026. <https://arxiv.org/abs/2606.29472> (조작과 분리된 관찰 층. relay와 가장 가까운 구조)
12. Z. Zhu, J. Jiang, Y. Xia. "GUI-Geass: Reducing the Cost of GUI Agents via Region-of-Interest Observation". arXiv:2612.08556, 2026. <https://arxiv.org/abs/2612.08556> (저해상도 전체 화면과 고해상도 관심 영역을 함께 보내기)

**0.3.0에서 그대로 구현한 것**

13. Android Open Source Project. `input.sh`. frameworks/base, main 브랜치. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/input/input.sh> (`input`은 `cmd input`을 부를 뿐이라 명령마다 드는 비용은 adb 프로세스와 셸 세션에 있음. 상주 셸)
14. Android Open Source Project. "services.md". packages/modules/adb, main 브랜치. <https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/docs/dev/services.md> (`shell:` 세션 하나에 명령을 이어 보내기)
15. Android Open Source Project. `InputShellCommand.java`. frameworks/base, main 브랜치. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/services/core/java/com/android/server/input/InputShellCommand.java> (누르기 시간에 앱 처리 완료 대기가 들어 있다는 근거)
16. Apple. "boundingBox(for:)". Vision 문서, `VNRecognizedText`. <https://developer.apple.com/documentation/vision/vnrecognizedtext/boundingbox(for:)> (OCR 줄 안에서 단어 상자 얻기)
17. Material Components for Android. dialog `tokens.xml`. master 브랜치. <https://github.com/material-components/material-components-android/blob/master/lib/java/com/google/android/material/dialog/res/values/tokens.xml> (`m3_comp_scrim_container_opacity` 0.32. 막 뒤 글자를 가르는 기준)

**0.3.0에서 비교한 것**

18. Android Developers. "UiAutomation". <https://developer.android.com/reference/android/app/UiAutomation> (`waitForIdle`: 조용한 시간으로 idle을 판정. 멈춤 판정과 같은 원리)
19. mobile.dev. Maestro `ScreenshotUtils.kt`. <https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/utils/ScreenshotUtils.kt> (스크린샷 차이 0.5% 이하를 정지로 보는 기준. 적응형 판정과 비교)
20. S. Feng, M. Xie, C. Chen. "Efficiency Matters: Speeding Up Automated Testing with GUI Rendering Inference". ICSE 2023. arXiv:2212.05203. <https://arxiv.org/abs/2212.05203> (렌더링 상태를 학습 모델로 판정. 추론이 43.02ms라 프레임 판정 대신 쓰지 않음)
21. S. Ikeura 외 8명. "WaitLens: Temporal VLM-Based Adaptive Waiting for Industrial GUI Testing Agents". arXiv:2610.32482, 2026. <https://arxiv.org/abs/2610.32482> (산업 표본에서 고정 대기가 측정 시간의 42.3%. VLM으로 대기를 줄이자 조기 반환율이 0.13%에서 15.64%로 늘어남. 적응형을 기본으로 켜지 않은 근거 가운데 하나)

**0.3.0에서 판정 기준으로 쓴 것**

22. W3C. "Web Content Accessibility Guidelines (WCAG) 2.2". 성공 기준 1.4.3, 1.4.11. <https://www.w3.org/TR/WCAG22/#contrast-minimum> (큰 글자와 UI 부품의 최소 대비 3:1. 획과 바탕의 대비가 이보다 낮은 글자는 막 뒤로 보고 넘김)

## 라이선스

[MIT](LICENSE)
