<p align="center"><img src="assets/icon.png" width="128" alt="fast-computer-use"></p>

<p align="center"><b>English</b> | <a href="README.ko.md">한국어</a> | <a href="README.ja.md">日本語</a> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-computer-use

**fast-computer-use quickly operates other phones, tablets and computers for you.** Watch a device screen in a desktop app or a browser and tap on it; AI agents use the same engine over MCP. It is fast because only changed screens travel.

What has been verified differs by platform. Read [Platform support](#platform-support) first.

![fast-computer-use](docs/media/en/architecture.gif)

## How fast

Measured on an Apple M1 (macOS) on 2026-12-28, model time excluded.

| Item | Before | After |
|---|---|---|
| Read a toast (median of 10) | 986 ms | 127 ms |
| Pick an autocomplete item | 1,878 ms | 598 ms |
| Hit a timed button | 1,371 ms | 406 ms |
| Missed timed buttons (of 10) | 5 | 0 |
| Image tokens sent to the model (estimate) | 35,154 | 2,852 |
| Model calls | 5 | 2 |
| Screen change detection (screenshot loop → stream) | 280 ms | 28 ms |

On 2026-12-29 the tap round trip on macOS went from 791 ms to 172 ms on a busy machine. Bottlenecks, method and the list of remaining improvements are in [docs/PERFORMANCE.md](docs/PERFORMANCE.md) (Korean, with an English summary).

![How fast](docs/media/en/before-after.gif)

## Why it is fast

| Only changed screens | Fewer model calls |
|---|---|
| ![Only changed screens](docs/media/en/change-detection.gif) | ![Fewer model calls](docs/media/en/model-calls.gif) |

![relay](docs/media/en/relay.gif)

Video originals (mp4) are in `docs/media/<language>/`; the Remotion source is in `video/`.

## Platform support

**Verified** = run on real hardware. **CI** = passes on GitHub Actions runners only, not on a real desktop. **Unverified** = code exists, never run. — = not available.

| Feature | macOS | Windows | Linux (X11) |
|---|---|---|---|
| List and capture windows | Verified | CI | CI |
| Send only changed screens | Verified (stream) | CI (polling) | CI (polling) |
| Click and type (incl. Korean) | Verified | CI | CI |
| Special keys | Verified | Unverified | CI (Enter) |
| Scroll | Unverified | Unverified | Unverified |
| Desktop app | Verified | CI (build only) | CI (build only) |
| Installer | — | CI (msi) | CI (deb, AppImage) |
| MCP server | Verified | CI (loads only) | CI (loads only) |
| Find targets by accessibility or OCR | Verified | — | — |
| Indicator and Esc stop, voice | Unverified | — | — |
| YAML scenarios | Verified | — | — |
| Android over adb | Unverified | Unverified | Unverified |
| iPhone Mirroring | Unverified | — | — |

## Install and run

### macOS

macOS 15 or later (checked on Apple Silicon), Xcode command line tools and [uv](https://docs.astral.sh/uv/). Grant **Screen Recording** and **Accessibility** to your terminal (System Settings > Privacy & Security).

```bash
uv sync
sh scripts/build.sh            # Swift
uv run fast-computer-use devices          # windows and devices you can operate
uv run fast-computer-use serve            # open the printed URL in a browser
```

### Windows

Windows 10 or 11 and [uv](https://docs.astral.sh/uv/). No permission prompt. A normal process cannot send input to a window running as administrator.

```bash
uv sync
uv run fast-computer-use devices          # windows and devices you can operate
uv run fast-computer-use serve            # open the printed URL in a browser
```

### Linux

An **X11 session** with an EWMH window manager (GNOME, KDE, Xfce, Openbox …). Wayland sessions are not supported. Installing needs a C compiler and Linux headers (to build `evdev`). Without a compositor, a covered window is captured with whatever covers it.

```bash
uv sync
uv run fast-computer-use devices          # windows and devices you can operate
uv run fast-computer-use serve            # open the printed URL in a browser
```

### Desktop app (Tauri 2)

Installers (`msi`, `deb`, `AppImage`) are artifacts of the [cross-platform workflow](https://github.com/bamin0422/fast-computer-use/actions/workflows/cross-platform.yml). They are unsigned, contain only the window shell, and need the engine: run `uv tool install .` so that `fast-computer-use` is on `PATH`, or set `FAST_COMPUTER_USE_BIN`. On macOS build it yourself:

```bash
cd app
npx -y @tauri-apps/cli@2 build
```

## Engine API

```python
from fast_computer_use import engine

dev = engine.devices()[0]                 # id, name, kind(mac|windows|linux|iphone|android), width, height
for jpeg in engine.frames(dev.id):        # one JPEG each time the screen changes
    break
engine.tap(dev.id, 0.5, 0.5)              # coordinates are ratios 0..1
engine.type_text(dev.id, "hello")
engine.key(dev.id, "return")
engine.scroll(dev.id, "down")
```

| HTTP (127.0.0.1, new token on every run) | What it does |
|---|---|
| `GET /` | viewer page |
| `GET /api/devices` | device list |
| `GET /api/stream?device=…&token=…` | MJPEG stream |
| `POST /api/input` | input |

## Use it from an AI agent (MCP)

```bash
claude mcp add fast-computer-use -- uv run --quiet --directory /path/to/fast-computer-use fast-computer-use-mcp
```

Tools: `status`, `list_targets`, `observe`, `act`, `stop`, `resume`, `run_scenario` and the voice tools. On Windows and Linux there is no accessibility tree or OCR yet, so the agent must click by coordinates, and `cmd` in key combinations means `ctrl`.

## Safety

- The server listens on `127.0.0.1` only and checks a token and the `Host` header.
- It does not click if another window covers the target point.
- `stop` halts all input. Holding Esc and saying "stop" work on macOS only.
- The MCP agent does not type text that looks like a password or token, and asks for the recipient in messenger and mail windows. HTTP input has neither check, so do not give the token to an agent.

## Tests

```bash
uv run python -m unittest discover -s tests     # unit tests
uv run python scripts/smoke.py                  # whole engine flow with a test window (moves the real pointer)
uv run python scripts/latency_bench.py          # latency per stage (macOS)
```

Design: [docs/DESIGN.md](docs/DESIGN.md). Research on models and streaming: [docs/RESEARCH.md](docs/RESEARCH.md) (both in Korean).

## License

[MIT](LICENSE)
