<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><b>English</b> | <a href="README.ko.md">한국어</a> | <a href="README.ja.md">日本語</a> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-device-use

**fast-device-use quickly operates other phones, tablets and computers for you.** Watch a device screen in a browser and tap on it; AI agents use the same engine over MCP. It is fast because only changed screens travel.

What has been verified differs by platform. Read [Platform support](#platform-support) first.

![fast-device-use](docs/media/en/architecture.gif)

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

In a second round, window capture went from 512 ms to 102 ms and finding an English word on screen from 850 ms to 162 ms (median of 5 alternating pairs).

In a third round (2026-12-30, load average above 200, median of 5 alternating pairs): finding the same Korean target again went from 6,679 ms to 442 ms, capturing a window from 1,571 ms to 1,057 ms (20 pairs), and acting plus checking the result from 2 tool calls (2,866 ms) to 1 (1,563 ms).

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
| MCP server | Verified | CI (loads only) | CI (loads only) |
| Find targets by accessibility or OCR | Verified | — | — |
| Indicator and Esc stop, voice | Unverified | — | — |
| YAML scenarios | Verified | — | — |
| Android over adb | Unverified | Unverified | Unverified |
| iPhone Mirroring | Unverified | — | — |

## Install and run

No Python or uv needed. The installer puts one self-contained folder in your user directory without sudo or admin rights and checks its SHA-256 first. Open a new terminal after installing.

### macOS

Checked on Apple Silicon with macOS 15 or later. On first run, allow **Screen Recording** and **Accessibility** for your terminal (System Settings > Privacy & Security). Use Homebrew **or** curl.

```bash
brew install bamin0422/tap/fast-device-use
```

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

### Windows

Windows 10 or 11, x64. Run in PowerShell. A normal process cannot send input to a window running as administrator.

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### Linux

x64 with an **X11 session** and an EWMH window manager (GNOME, KDE, Xfce, Openbox …). Wayland sessions are not supported. Without a compositor, a covered window is captured with whatever covers it. Use curl **or** Homebrew.

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

```bash
brew install bamin0422/tap/fast-device-use
```

Then:

```bash
fast-device-use devices          # windows and devices you can operate
fast-device-use serve            # open the printed URL in a browser
```

Uninstall:

```bash
brew uninstall fast-device-use                                     # Homebrew
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh -s -- --uninstall    # curl
```

```powershell
$env:FAST_DEVICE_USE_UNINSTALL=1; irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### For developers (run from source)

You need [uv](https://docs.astral.sh/uv/) and the GitHub CLI. macOS also needs the Xcode command line tools; Linux needs a C compiler and Linux headers (for `evdev`).

```bash
gh repo clone bamin0422/fast-device-use
cd fast-device-use
uv sync
uv run fast-device-use devices
uv run fast-device-use serve
```

macOS only: build the Swift helpers

```bash
sh scripts/build.sh
```

## Engine API

```python
from fast_device_use import engine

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
claude mcp add fast-device-use -- fast-device-use mcp
```

The model-driven `agent_task` tool and voice input need the source install or extra tools; everything else works from the installed program.

Tools: `status`, `list_targets`, `observe`, `act`, `stop`, `resume`, `run_scenario` and the voice tools. On Windows and Linux there is no accessibility tree or OCR yet, so the agent must click by coordinates, and `cmd` in key combinations means `ctrl`.

## Security

- The HTTP server binds to `127.0.0.1` only. There is no option to listen on `0.0.0.0` or another address. The MCP server uses stdio and opens no port.
- Every run of `serve` creates a new random token. Requests without it, or with a `Host` other than `127.0.0.1`/`localhost`, get 403. There is nothing to configure.
- Do not publish the port through a tunnel, reverse proxy or port forwarding. Anyone who has the URL with its token can see your screen and type into it, and there is no TLS or rate limit. For remote use, go through SSH port forwarding that only you can reach (`ssh -L`), and keep the same port number on both ends.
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
