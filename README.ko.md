<p align="center"><img src="assets/icon.png" width="128" alt="fast-computer-use"></p>

<p align="center"><a href="README.md">English</a> | <b>한국어</b> | <a href="README.ja.md">日本語</a> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-computer-use

**fast-computer-use는 다른 폰, 태블릿, 컴퓨터를 빠르게 대신 눌러 주는 원격 조작 도구입니다.** 데스크톱 앱이나 브라우저에서 기기 화면을 보며 조작하고, AI 에이전트는 MCP로 같은 엔진을 씁니다. 화면이 바뀔 때만 바뀐 것을 주고받아서 빠릅니다.

플랫폼마다 확인한 수준이 다릅니다. 먼저 [지원 범위](#지원-범위)를 보십시오.

![fast-computer-use](docs/media/ko/architecture.gif)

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
| 데스크톱 앱 | 확인됨 | CI (빌드만) | CI (빌드만) |
| 설치 파일 | — | CI (msi) | CI (deb, AppImage) |
| MCP 서버 | 확인됨 | CI (불러오기만) | CI (불러오기만) |
| 접근성·OCR로 대상 찾기 | 확인됨 | — | — |
| 조작 표시창·Esc 중지·음성 | 미확인 | — | — |
| YAML 시나리오 | 확인됨 | — | — |
| Android (adb) | 미확인 | 미확인 | 미확인 |
| iPhone 미러링 | 미확인 | — | — |

## 설치와 실행

### macOS

macOS 15 이상(Apple Silicon에서 확인), Xcode 명령줄 도구, [uv](https://docs.astral.sh/uv/)가 필요합니다. 터미널에 **화면 기록**과 **손쉬운 사용** 권한을 줘야 합니다(시스템 설정 > 개인정보 보호 및 보안).

```bash
uv sync
sh scripts/build.sh            # Swift
uv run fast-computer-use devices          # 조작할 수 있는 창과 기기 목록
uv run fast-computer-use serve            # 출력된 주소를 브라우저로 열기
```

### Windows

Windows 10 또는 11과 [uv](https://docs.astral.sh/uv/)가 필요합니다. 따로 켤 권한은 없습니다. 일반 권한으로 실행하면 관리자 권한 창에는 입력할 수 없습니다.

```bash
uv sync
uv run fast-computer-use devices          # 조작할 수 있는 창과 기기 목록
uv run fast-computer-use serve            # 출력된 주소를 브라우저로 열기
```

### Linux

EWMH를 지원하는 창 관리자(GNOME, KDE, Xfce, Openbox 등)를 쓰는 **X11 세션**이 필요합니다. Wayland 세션은 지원하지 않습니다. 설치할 때 C 컴파일러와 Linux 헤더가 필요합니다(`evdev` 빌드). 합성(compositing)이 꺼져 있으면 가려진 창을 캡처할 때 위의 창이 함께 찍힙니다.

```bash
uv sync
uv run fast-computer-use devices          # 조작할 수 있는 창과 기기 목록
uv run fast-computer-use serve            # 출력된 주소를 브라우저로 열기
```

### 데스크톱 앱 (Tauri 2)

설치 파일(`msi`, `deb`, `AppImage`)은 [cross-platform 워크플로](https://github.com/bamin0422/fast-computer-use/actions/workflows/cross-platform.yml)의 산출물로 받습니다. 서명하지 않았고 창 껍데기만 들어 있어 엔진이 따로 필요합니다. `uv tool install .`로 `fast-computer-use`를 `PATH`에 두거나 `FAST_COMPUTER_USE_BIN`을 지정하십시오. macOS에서는 직접 빌드합니다.

```bash
cd app
npx -y @tauri-apps/cli@2 build
```

## 엔진 API

```python
from fast_computer_use import engine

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
claude mcp add fast-computer-use -- uv run --quiet --directory /path/to/fast-computer-use fast-computer-use-mcp
```

도구는 `status`, `list_targets`, `observe`, `act`, `stop`, `resume`, `run_scenario`와 음성 도구입니다. Windows와 Linux에는 아직 접근성 트리와 OCR이 없어 에이전트가 좌표로 눌러야 하며, 키 조합의 `cmd`는 `ctrl`로 바뀝니다.

## 안전 장치

- 서버는 `127.0.0.1`에만 열리고 토큰과 `Host`를 검사합니다.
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
