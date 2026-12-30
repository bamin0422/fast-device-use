<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><b>English</b> | <a href="README.ko.md">한국어</a> | <a href="README.ja.md">日本語</a> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-device-use

fast-device-use operates other phones, tablets and computers for you, and does it quickly. You can watch a device screen in a browser and tap on it, and AI agents drive the same engine over MCP. It is fast because it only sends what changed on the screen.

How much has been verified differs from platform to platform, so please check [Platform support](#platform-support) first.

![fast-device-use](docs/media/en/architecture.gif)

## What changed in 0.2.0

> **Heads-up: the default of `include_ax` in `observe` changed from `true` to `false`.** Call `observe(include_ax=true)` when you need the accessibility tree. `click` with `element`/`text`, `wait_for` and typing checks still read it when they need it.

- MCP `observe`, `act(observe=true)`, `wait_for` and scenarios share one relay per target and only receive frames when the screen changes. On macOS, Android devices use a continuous screen from `screenrecord` H.264.
- Homebrew installs a bottle, so Xcode is no longer needed. The install scripts check the supported versions before downloading. The Homebrew install also needs macOS 15.0 or later.
- Numbers and conditions measured on a real Android 15 device are at the end of [Use it from an AI agent (MCP)](#use-it-from-an-ai-agent-mcp). The polling path, used by Android devices that cannot run the continuous screen, was slower than 0.1.2.

## How fast

These numbers were measured on an Apple M1 running macOS on 2026-12-28. Model response time is not included.

| Item | Before | After |
|---|---|---|
| Read a toast (median of 10) | 986 ms | 127 ms |
| Pick an autocomplete item | 1,878 ms | 598 ms |
| Hit a timed button | 1,371 ms | 406 ms |
| Missed timed buttons (of 10) | 5 | 0 |
| Image tokens sent to the model (estimate) | 35,154 | 2,852 |
| Model calls | 5 | 2 |
| Screen change detection (screenshot loop → stream) | 280 ms | 28 ms |

On 2026-12-29 the tap round trip on a busy Mac dropped from 791 ms to 172 ms. [docs/PERFORMANCE.md](docs/PERFORMANCE.md) describes the bottlenecks, how they were measured and what is still left to improve (in Korean, with an English summary).

![How fast](docs/media/en/before-after.gif)

A second round brought window capture down from 512 ms to 102 ms, and finding an English word on screen from 850 ms to 162 ms. Both are medians of 5 alternating pairs.

The third round was measured on 2026-12-30 with a load average above 200, taking the median of 5 alternating pairs. Finding the same Korean target a second time went from 6,679 ms to 442 ms. Window capture, measured over 20 pairs, went from 1,571 ms to 1,057 ms. Acting and then checking the result used to take 2 tool calls and 2,866 ms; it now takes 1 call and 1,563 ms.

## Why it is fast

| Only changed screens | Fewer model calls |
|---|---|
| ![Only changed screens](docs/media/en/change-detection.gif) | ![Fewer model calls](docs/media/en/model-calls.gif) |

![relay](docs/media/en/relay.gif)

The original mp4 videos are in `docs/media/<language>/`, and the Remotion code that renders them is in `video/`.

## Platform support

In the table, Verified means it has been run on real hardware. CI means it passes on GitHub Actions runners but has not been checked on a real desktop. Unverified means the code exists but has never been run, and — means the feature is not there.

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

### Supported versions

| Target | Supported | Checked on real hardware | CI only | Not checked |
|---|---|---|---|---|
| macOS, Apple Silicon | 15.0 or later | 27.2 (install.sh, Homebrew bottle) | 15 (release build) | 15 and 26 on real hardware |
| macOS, Intel | 15.0 or later | — | 15 (release build) | Real Intel Macs |
| Windows | 10 or 11, x64 | — | Windows Server 2025, x64 | Windows 10 and 11 desktops. There is no Arm64 build, and x64 emulation on Arm64 has not been checked |
| Linux | x86_64, glibc 2.35 or later, X11 session | — | Ubuntu 22.04 (glibc 2.35) under Xvfb | Real desktops. Wayland is not supported. There is no arm64 build |
| Android device | 5.0 (API 21) or later | 15 (USB, adb) | — | 14 and earlier. Splicing the continuous screen every 180 seconds (the `screenrecord` limit on 13 and earlier) was tested only with a fake helper |
| iPhone | Through iPhone Mirroring on a Mac, so Apple's requirements apply (macOS 15 or later, iOS 18 or later, Apple silicon or a Mac with the T2 chip, not offered in every region) | — | — | All |
| Python (source install) | 3.12 or later | 3.13 (unit tests on macOS) | 3.12 | 3.14 |

Where the minimums come from: the bundled macOS helpers (`fast_device_use_stream`, `fast_device_use_h264`, `scu_fx`) are built for macOS 15.0 (`vtool -show-build`). The bundled `libgcc_s` on Linux needs `GLIBC_2.35`. Android needs `adb exec-out`, which arrived in Android 5.0. The Android continuous screen uses the H.264 output of the device's own `screenrecord` and is turned on only on macOS. Devices that cannot provide it fall back to polling capture. The installers stop before downloading anything when the system is older.

You don't need Python or uv. The installer puts one self-contained folder in your user directory, without sudo or admin rights, and only installs it if the SHA-256 matches. Open a new terminal once it finishes.

### macOS

It needs macOS 15.0 or later (see the table above). The first time you run it, allow **Screen Recording** and **Accessibility** for your terminal under System Settings > Privacy & Security. Install with either Homebrew or curl.

```bash
brew install bamin0422/tap/fast-device-use
```

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

### Windows

You need Windows 10 or 11 on x64. Run the command in PowerShell. A process without admin rights cannot send input to a window that is running as administrator.

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### Linux

You need x64, an **X11 session** and a window manager that supports EWMH, such as GNOME, KDE, Xfce or Openbox. Wayland sessions are not supported. With compositing turned off, capturing a covered window also picks up whatever is on top of it. Install with either curl or Homebrew.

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

### Install errors

| Message | What to do |
|---|---|
| `brew install` stops with "Xcode … is below the minimum supported version" or "Your Command Line Tools are below the minimum supported version" | Version 0.1.2 has no bottle, so Homebrew treats it as a source build and checks Xcode. Until a release with bottles is out, install with curl. You do not need to update Xcode. |
| `needs macOS 15.0 or later`, `needs glibc 2.35 or later`, `needs Windows 10 or later (x64)`, `needs an x64 (AMD64) PC` | The system is older than the table above allows. Nothing was downloaded or changed. |
| `Checksum mismatch` | The download is damaged or incomplete. Run the installer again. |
| `The downloaded program did not start` | The existing install was not changed. Report the printed message in an issue. |
| `Unsupported system` | There is no build for this OS or CPU. |

### For developers (run from source)

You need [uv](https://docs.astral.sh/uv/) and the GitHub CLI. On macOS you also need the Xcode command line tools. On Linux you need a C compiler and the Linux headers to build `evdev`.

```bash
gh repo clone bamin0422/fast-device-use
cd fast-device-use
uv sync
uv run fast-device-use devices
uv run fast-device-use serve
```

On macOS, also build the Swift helpers:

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

The `agent_task` tool, where a model makes the decisions, and voice input need a source install or extra tools. Everything else works with the installed program.

The tools are `status`, `list_targets`, `observe`, `act`, `stop`, `resume`, `run_scenario` and the voice tools. Windows and Linux don't have an accessibility tree or OCR yet, so the agent has to click by coordinates there, and `cmd` in a key combination becomes `ctrl`.

How `observe` and `act` see the screen (since 0.2.0):

- Each target gets one relay that keeps running and hands over a frame only when the screen changes: the ScreenCaptureKit stream for Mac windows. On macOS, Android uses a continuous screen: the H.264 output of the device's `screenrecord`, decoded with VideoToolbox, without installing an app on the device or writing the screen to a file. Devices without it, and Windows and Linux, use a polling capture (`FAST_DEVICE_USE_ANDROID_STREAM=0` makes Android poll too). `observe`, `act(observe=true)`, `wait_for`, scenarios and `agent_task` share it, and return the latest frame and the changed region.
- `act(observe=true)` uses only frames captured after the action finished. When the screen changes it waits until it stops changing; when it does not change within `settle_timeout` seconds (default 2) it answers `changed_after_action: false`.
- The accessibility tree and OCR are read only when asked for (`observe(include_ax=true)`, which defaulted to `true` up to 0.1.2 and to `false` from 0.2.0) or when a target is found by name or text (`click` with `element`/`text`, `wait_for`, typing checks).
- If the relay fails or disconnects, the call falls back to a single capture and says so in `relay: {"used": false, "reason": ...}`. An unused relay stops after 60 seconds (`FAST_DEVICE_USE_RELAY_IDLE_S`); `FAST_DEVICE_USE_RELAY=0` turns it off.
- On a real Android 15 device over USB, alternating 5 runs each, four `act(observe=true)` steps had a median of 4.34 seconds with 0.1.2 and 3.75 seconds with the 0.2.0 continuous screen. The returned frame was mid-transition 2 times and 0 times. **Polling with the continuous screen turned off took 5.05 seconds, slower than 0.1.2**, and returned a mid-transition frame 3 times. Android devices that cannot run the continuous screen use this path. During development, a build with only the polling relay slowed to 6.47 seconds (0.1.2 took 4.88 seconds in the same round) because it waited for a capture started before the action and took one more capture to see that the screen had stopped.
- A default `observe` call went from 3.16 to 3.30 seconds down to 0.04 to 0.05 seconds on a changed screen, and from 0.79 to 0.03 seconds on an unchanged one. **These do not compare the same work: 0.1.2 read the accessibility tree by default and 0.2.0 does not.** With `include_ax=true`, 0.2.0 takes 2.30 seconds. The continuous screen and screencap differed by 2.17/255 per pixel on average. Android 14 and earlier have not been checked. Method and per-phase numbers are in [docs/TESTING.md](docs/TESTING.md).

## Security

- The HTTP server listens on `127.0.0.1` only, and there is no option to use `0.0.0.0` or any other address. The MCP server talks over stdio and opens no port.
- Each run of `serve` creates a new random token. A request without it, or with a `Host` other than `127.0.0.1`/`localhost`, gets a 403. There is nothing to configure.
- Don't expose the port through a tunnel, reverse proxy or port forwarding. There is no TLS or rate limit, so anyone who has the URL with its token can see your screen and type into it. If you need remote access, use SSH port forwarding that only you can reach (`ssh -L`) and keep the same port number on both ends.
- If another window is covering the target point, it does not click.
- `stop` halts all input. Stopping by holding Esc or by saying "stop" works on macOS only.
- The MCP agent won't type text that looks like a password or token, and in messenger and mail windows it asks you to confirm the recipient. HTTP input has neither check, so don't give the token to an agent.

## Tests

```bash
uv run python -m unittest discover -s tests     # unit tests
uv run python scripts/smoke.py                  # whole engine flow with a test window (moves the real pointer)
uv run python scripts/latency_bench.py          # latency per stage (macOS)
```

The design is described in [docs/DESIGN.md](docs/DESIGN.md), and the research on models and streaming is in [docs/RESEARCH.md](docs/RESEARCH.md). Both are written in Korean.

## License

[MIT](LICENSE)
