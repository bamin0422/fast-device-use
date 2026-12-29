<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><a href="README.md">English</a> | <b>한국어</b> | <a href="README.ja.md">日本語</a> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-device-use

**fast-device-use는 다른 폰, 태블릿, 컴퓨터를 빠르게 대신 눌러 주는 원격 조작 도구입니다.** 브라우저에서 기기 화면을 보며 조작하고, AI 에이전트는 MCP로 같은 엔진을 씁니다. 화면이 바뀔 때만 바뀐 것을 주고받아서 빠릅니다.

플랫폼마다 확인한 수준이 다릅니다. 먼저 [지원 범위](#지원-범위)를 보십시오.

![fast-device-use](docs/media/ko/architecture.gif)

## 얼마나 빨라졌나

2026-12-28에 Apple M1(macOS)에서 잰 값입니다. 모델 응답 시간은 뺐습니다.

| 항목 | 이전 | 이후 |
|---|---|---|
| 토스트 읽기 (10회 중앙값) | 986ms | 127ms |
| 자동완성 고르기 | 1,878ms | 598ms |
| 제한 시간 버튼 누르기 | 1,371ms | 406ms |
| 제한 시간 버튼 놓침 (10회 중) | 5번 | 0번 |
| 모델에 보내는 이미지 토큰 (추정) | 35,154 | 2,852 |
| 모델 호출 수 | 5회 | 2회 |
| 화면 변화 감지 (스크린샷 반복 → 스트림) | 280ms | 28ms |

2026-12-29에는 macOS의 탭 왕복이 791ms에서 172ms로 줄었습니다(부하가 높은 상태에서 잰 값). 병목, 측정 방법, 남은 개선안은 [docs/PERFORMANCE.md](docs/PERFORMANCE.md)에 있습니다.

![얼마나 빨라졌나](docs/media/ko/before-after.gif)

2차 개선에서는 창 캡처가 512ms에서 102ms로, 화면에서 영문 글자를 찾는 시간이 850ms에서 162ms로 줄었습니다(번갈아 5쌍 잰 중앙값).

3차 개선(2026-12-30, 부하 평균 200 이상, 번갈아 5쌍의 중앙값)에서는 같은 한글 대상을 다시 찾는 시간이 6,679ms에서 442ms로, 창 캡처가 1,571ms에서 1,057ms로(20쌍), 조작하고 결과를 확인하는 도구 호출이 2번(2,866ms)에서 1번(1,563ms)으로 줄었습니다.

## 빠른 이유

| 바뀐 화면만 전송 | 모델 호출 줄이기 |
|---|---|
| ![바뀐 화면만 전송](docs/media/ko/change-detection.gif) | ![모델 호출 줄이기](docs/media/ko/model-calls.gif) |

![relay](docs/media/ko/relay.gif)

영상 원본(mp4)은 `docs/media/<언어>/`, 만드는 코드는 `video/`(Remotion)에 있습니다.

## 지원 범위

**확인됨**은 실제 장비에서 실행했다는 뜻입니다. **CI**는 GitHub Actions 러너에서만 통과했고 실제 데스크톱에서는 확인하지 못했다는 뜻입니다. **미확인**은 코드는 있으나 실행해 보지 않은 것, —는 기능이 없는 것입니다.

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
| Android (adb) | 미확인 | 미확인 | 미확인 |
| iPhone 미러링 | 미확인 | — | — |

## 설치와 실행

Python이나 uv가 없어도 됩니다. 설치 스크립트는 sudo나 관리자 권한 없이 사용자 폴더에만 설치하고, 받은 파일의 SHA-256이 맞을 때만 설치합니다. 설치한 뒤에는 터미널을 새로 여십시오.

### macOS

Apple Silicon의 macOS 15 이상에서 확인했습니다. 처음 실행할 때 터미널에 **화면 기록**과 **손쉬운 사용** 권한을 허용하십시오(시스템 설정 > 개인정보 보호 및 보안). Homebrew와 curl 중 하나를 쓰면 됩니다.

```bash
brew install bamin0422/tap/fast-device-use
```

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

### Windows

Windows 10 또는 11(x64)이며 PowerShell에서 실행합니다. 일반 권한으로 실행하면 관리자 권한 창에는 입력할 수 없습니다.

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### Linux

x64에서 EWMH를 지원하는 창 관리자(GNOME, KDE, Xfce, Openbox 등)를 쓰는 **X11 세션**이 필요합니다. Wayland 세션은 지원하지 않습니다. 합성(compositing)이 꺼져 있으면 가려진 창을 캡처할 때 위의 창이 함께 찍힙니다. curl과 Homebrew 중 하나를 쓰면 됩니다.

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

### 개발자용 (소스에서 실행)

[uv](https://docs.astral.sh/uv/)와 GitHub CLI가 필요합니다. macOS는 Xcode 명령줄 도구, Linux는 C 컴파일러와 Linux 헤더(`evdev` 빌드)도 필요합니다.

```bash
gh repo clone bamin0422/fast-device-use
cd fast-device-use
uv sync
uv run fast-device-use devices
uv run fast-device-use serve
```

macOS만: Swift 도우미 빌드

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

모델이 직접 판단하는 `agent_task`와 음성 입력은 소스 설치나 추가 도구가 필요합니다. 나머지는 설치한 프로그램으로 됩니다.

도구는 `status`, `list_targets`, `observe`, `act`, `stop`, `resume`, `run_scenario`와 음성 도구입니다. Windows와 Linux에는 아직 접근성 트리와 OCR이 없어 에이전트가 좌표로 눌러야 하며, 키 조합의 `cmd`는 `ctrl`로 바뀝니다.

## 보안

- HTTP 서버는 `127.0.0.1`에만 열립니다. `0.0.0.0`이나 다른 주소로 여는 옵션은 없습니다. MCP 서버는 stdio를 쓰며 포트를 열지 않습니다.
- `serve`를 실행할 때마다 토큰을 새로 만듭니다. 토큰이 없거나 `Host`가 `127.0.0.1`/`localhost`가 아닌 요청은 403으로 거절합니다. 따로 설정할 것은 없습니다.
- 터널, 리버스 프록시, 포트 포워딩으로 포트를 외부에 공개하지 마십시오. 토큰이 들어 있는 주소를 가진 사람은 화면을 보고 입력할 수 있고, TLS와 요청 제한이 없습니다. 원격에서 써야 하면 본인만 접속할 수 있는 SSH 포트 전달(`ssh -L`)을 쓰고 양쪽 포트 번호를 같게 두십시오.
- 누를 자리를 다른 창이 가리고 있으면 누르지 않습니다.
- `stop` 도구는 모든 입력을 멈춥니다. Esc 길게 누르기와 음성 "정지"는 macOS에서만 됩니다.
- MCP 에이전트는 비밀번호·토큰처럼 보이는 글자를 입력하지 않고, 메신저·메일 창에는 받는 사람 확인을 요구합니다. HTTP 입력에는 두 검사가 없으므로 에이전트에게 토큰을 주지 마십시오.

## 시험

```bash
uv run python -m unittest discover -s tests     # 단위 시험
uv run python scripts/smoke.py                  # 시험 창으로 엔진 전체 흐름 (실제 포인터가 움직임)
uv run python scripts/latency_bench.py          # 구간별 지연 (macOS)
```

설계는 [docs/DESIGN.md](docs/DESIGN.md), 모델·스트리밍 조사는 [docs/RESEARCH.md](docs/RESEARCH.md)에 있습니다.

## 라이선스

[MIT](LICENSE)
