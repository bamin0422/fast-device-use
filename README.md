<p align="center"><img src="assets/icon.png" width="128" alt="tapfar"></p>

# tapfar

**다른 폰, 태블릿, 컴퓨터를 빠르게 대신 눌러 주는 원격 조작 도구입니다.** 데스크톱 앱이나 브라우저에서 기기 화면을 보며 조작하고, AI 에이전트는 MCP로 같은 기능을 씁니다. 화면이 바뀔 때만 바뀐 것을 주고받아서 빠릅니다.

*tapfar is a tool that quickly operates other phones, tablets and computers for you. [English below](#english).*

지금 실제로 확인한 대상은 **이 Mac에 떠 있는 창**입니다. Android(adb)는 코드와 단위 시험까지만 있고, iPhone 미러링과 다른 컴퓨터 조작은 확인하지 못했습니다. 아래 [지원 범위](#지원-범위)를 먼저 보십시오.

![구조](docs/media/architecture.gif)

## 얼마나 빨라졌나

Apple M1에서 2026-12-28에 잰 값입니다. 모델 응답 시간은 뺐습니다.

| 항목 | 이전 | 이후 |
|---|---|---|
| 토스트 읽기 (10회 중앙값) | 986ms | 127ms |
| 자동완성 고르기 | 1,878ms | 598ms |
| 제한 시간 버튼 누르기 | 1,371ms | 406ms |
| 제한 시간 버튼 놓침 (10회 중) | 5번 | 0번 |
| 모델에 보내는 이미지 토큰 (추정) | 35,154 | 2,852 |
| 모델 호출 수 | 5회 | 2회 |
| 화면 변화 감지 (스크린샷 반복 → 스트림) | 280ms, CPU 23.3초 | 28ms, CPU 2.3초 |

브라우저의 DOM 변화를 직접 받으면(시험용 CDP 감시자) 토스트 5ms, 자동완성 274ms, 버튼 232ms였습니다. 웹 페이지에서만 되는 방법이라 위 표에는 넣지 않았습니다.

![이전과 이후](docs/media/before-after.gif)

## 빠른 이유

| 바뀐 화면만 전송 | 모델 호출 줄이기 |
|---|---|
| ![변화 감지](docs/media/change-detection.gif) | ![모델 호출](docs/media/model-calls.gif) |

![화면 중계](docs/media/relay.gif)

영상 원본(mp4)은 `docs/media/`, 만드는 코드는 `video/`(Remotion)에 있습니다.

## 설치와 실행

macOS 15 이상(Apple Silicon에서 확인), Xcode 명령줄 도구, [uv](https://docs.astral.sh/uv/)가 필요합니다.

```bash
uv sync
sh scripts/build.sh            # Swift 도우미 빌드
uv run tapfar devices          # 조작할 수 있는 창과 기기 목록
uv run tapfar serve            # 출력된 주소를 브라우저로 열기
```

처음 쓸 때 터미널에 **화면 기록**과 **손쉬운 사용** 권한을 줘야 합니다(시스템 설정 > 개인정보 보호 및 보안).

### 데스크톱 앱 (Tauri 2)

```bash
cd app
npx -y @tauri-apps/cli@2 build
./src-tauri/target/release/tapfar-app   # 터미널에서 실행하면 터미널의 권한을 씁니다
```

앱은 엔진(`tapfar serve`)을 띄우고 같은 화면을 창으로 엽니다. 엔진 위치는 저장소의 `.venv/bin/tapfar`이며 `TAPFAR_BIN`으로 바꿀 수 있습니다. 서명·공증한 배포 파일은 없습니다.

## 엔진 API

```python
from tapfar import engine

dev = engine.devices()[0]                 # id, name, kind(mac|iphone|android), width, height
for jpeg in engine.frames(dev.id):        # 화면이 바뀔 때만 JPEG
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
| `POST /api/input` | `{device, type: tap\|text\|key\|scroll, …}` |

## AI 에이전트에 붙이기 (MCP)

```bash
claude mcp add tapfar -- uv run --quiet --directory /절대/경로/tapfar tapfar-mcp
```

Claude Code 플러그인으로는 `/plugin marketplace add /절대/경로/tapfar` 뒤에 `/plugin install tapfar@tapfar-local`을 씁니다. 도구는 `status`, `list_targets`, `observe`, `act`, `stop`, `resume`, `run_scenario`, 음성 도구(`speak`, `listen`, `voice_control`)입니다.

부가 기능으로 YAML 시나리오 화면 검수가 있습니다: `uv run tapfar-run scenarios/demo-ddg-search.yaml`.

## 지원 범위

| 대상 | 상태 |
|---|---|
| 이 Mac의 창(브라우저 포함) | 화면 스트림, 클릭, 입력을 실기 확인 |
| Android 기기·에뮬레이터(adb) | 구현과 단위 시험까지. **실제 기기 미확인.** 입력은 영문만 |
| iPhone (macOS iPhone 미러링 창) | **미확인** |
| 다른 Mac (SSH로 MCP 실행) | **미확인** |
| Windows, Linux | 지원하지 않음 |

## 안전 장치

- 서버는 `127.0.0.1`에만 열리고 토큰과 `Host`를 검사합니다.
- 누를 자리에 다른 앱 창이나 시스템 권한 창이 있으면 누르지 않습니다.
- Esc 길게 누르기, 음성 "정지", `stop` 도구로 즉시 중지합니다.
- 에이전트는 비밀번호·토큰처럼 보이는 글자를 입력하지 않고, 메신저·메일 창에는 받는 사람 확인을 요구합니다. HTTP 입력에는 이 두 검사가 없으므로 에이전트에게 토큰을 주지 마십시오.

## 시험

```bash
uv run python -m unittest discover -s tests     # 단위 시험
uv run python scripts/smoke.py                  # 시험 창으로 엔진 전체 흐름
uv run python scripts/stream_bench.py           # 변화 감지 속도
uv run python scripts/bench.py                  # 이미지 토큰·호출 수 (실제 포인터가 움직임)
swiftc -O -swift-version 5 e2e/scu_native.swift -o native/bin/scu_native
uv run python e2e/reactive_run.py --n 10        # 반응 시험 (실제 포인터가 움직임, Node 필요)
```

설계와 남은 일은 [docs/DESIGN.md](docs/DESIGN.md), 모델·스트리밍 조사는 [docs/RESEARCH.md](docs/RESEARCH.md)에 있습니다.

---

## English

**tapfar quickly operates other phones, tablets and computers for you.** You watch a device screen in a desktop app or a browser and tap on it; AI agents use the same engine over MCP. It is fast because only changed screens travel.

What has been verified so far is **windows on the local Mac**. Android over adb is implemented and unit-tested but not tried on a device. iPhone Mirroring and remote computers are unverified. Windows and Linux are not supported.

| Measured on Apple M1 (model time excluded) | Before | After |
|---|---|---|
| Read a toast (median of 10) | 986 ms | 127 ms |
| Pick an autocomplete item | 1,878 ms | 598 ms |
| Hit a timed button | 1,371 ms, 5 misses | 406 ms, 0 misses |
| Image tokens sent to the model (estimate) | 35,154 | 2,852 |
| Model calls | 5 | 2 |
| Screen change detection | 280 ms (screenshot polling) | 28 ms (stream) |

```bash
uv sync && sh scripts/build.sh
uv run tapfar serve      # open the printed URL
```

Grant Screen Recording and Accessibility to your terminal first. The desktop app is built with `cd app && npx -y @tauri-apps/cli@2 build`. The engine is usable as a Python library (`from tapfar import engine`), a CLI, a local HTTP server and an MCP server.

## License

[MIT](LICENSE)
