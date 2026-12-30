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

In 0.3.0, one Android step (tap, then get the settled result screen; 0.97 s on a real phone) was broken down into stages. About a third of it is the wait before the screen counts as settled. The settle check now runs again at the exact moment that wait ends, which saves 11–27 ms per step on synthetic screens. Input goes through one `adb shell` kept open per device; `FAST_DEVICE_USE_ADB_PERSIST=0` starts a new one per command as before. An adaptive settle rule that shortens the wait based on frame gaps (`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`) is included but off by default. Even with a safety fallback that returns to the fixed wait while a loading indicator keeps moving, it returned a partly drawn screen in 2 of 11 synthetic scenes and in 2 of 6 new scenes that were not used for tuning. When an Android target is found by text (`click` with text, `wait_for`, typing checks), the latest frame of the continuous screen is read with Vision OCR first; a full read took about 80 ms on synthetic screens. `uiautomator dump` (2.30 s on the phone) is used only when the text is missing, appears in more than one place, has low confidence, sits behind a dark scrim or has less than 3:1 contrast between stroke and background. On 14 queries over synthetic screens made after the rule was fixed, it tapped the wrong place once, on text behind a 43% white overlay. `FAST_DEVICE_USE_ANDROID_OCR=0` goes back to uiautomator only, as in 0.2.0. The millisecond gains and OCR results in this paragraph are all from synthetic screens; before/after values on a phone have not been measured yet. The breakdown, survey and numbers are in [docs/PERFORMANCE_RESEARCH.md](docs/PERFORMANCE_RESEARCH.md) (Korean), and the sources are listed under [References](#references).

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
| Android over adb | Verified (Android 15, USB) | Unverified | Unverified |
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

### Automatic updates

Installs made with `install.sh` or `install.ps1` update themselves. This is on by default.

- About 5 seconds after `serve` or `mcp` starts, a background thread checks the latest release of this repository once a day. It only contacts `https://api.github.com/repos/bamin0422/fast-device-use/releases/latest` and the release files under `https://github.com/bamin0422/fast-device-use/releases/download/`, and the requests carry no device or user information.
- A new version is used only if it is a newer stable release (not a draft or prerelease), its archive matches the `.sha256` file of the same release, and the new program starts and reports that version. It takes effect at the next start. If any step fails, the installed version stays as it is.
- Each version has its own folder (`versions/<version>`) and `current` points to the one in use, so a server that is already running keeps its files. Versions that nothing runs any more are removed later.
- On Windows the files of a running program cannot be replaced, so the new version is downloaded and takes over once no fast-device-use is running. This has not been checked on a real Windows PC.
- Homebrew, pip, uv and source checkouts are not changed. They only write the update command (for example `brew upgrade fast-device-use`) to stderr and `~/.fast-device-use/update.log`. Nothing is written to stdout, which MCP uses.
- Installs of 0.2.0 or earlier have no updater. Run the install command once more; a server that is already running keeps running.
- Update now: `fast-device-use update`. Check only: `fast-device-use update --check`.
- Turn the automatic check off with `FAST_DEVICE_USE_AUTO_UPDATE=0` (for MCP, put it in the server's `env`).
- Limit: the checksum comes from the same release as the archive. It catches broken or cut-off downloads, but not a release replaced by someone who took over the repository account.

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
uv run python scripts/settle_bench.py           # Android settle rule on synthetic screens (no device, about 25 s)
uv run python scripts/ocr_bench.py              # Android text lookup (OCR) on synthetic screens (no device, about 5 s)
```

The design is described in [docs/DESIGN.md](docs/DESIGN.md), and the research on models and streaming is in [docs/RESEARCH.md](docs/RESEARCH.md). Both are written in Korean.

## How it works

```mermaid
flowchart LR
    A["Agent (MCP) or browser"] -->|"act: several steps in one call"| B["actions"]
    B -->|"tap, type, key"| D["Device or window"]
    D --> R["relay, one per target"]
    R -->|"frames only when pixels change"| S["settle: no new frame for 0.3 s"]
    S -->|"changed region, cropped"| A
    B -.->|"find by name"| X["Accessibility tree / uiautomator"]
    B -.->|"find by text"| V["Vision OCR"]
```

| Technique | What it does | Time it saves | Where |
|---|---|---|---|
| One relay per target | `observe`, `act(observe=true)`, `wait_for` and scenarios share one running screen source per target instead of capturing on every call | Start-up and capture time on each call | `src/fast_device_use/relay.py` |
| macOS window stream | ScreenCaptureKit `SCStream` sends window frames; the helper samples every 4th pixel and passes a frame on only when 0.1% or more differ from the last one sent | Noticing a screen change | `native/fast_device_use_stream.swift` |
| Android continuous screen | `adb exec-out screenrecord --output-format=h264 -` is decoded on the Mac with VideoToolbox. screenrecord only sends a frame when the screen changes. Nothing is installed on the phone, and frames stay in memory | Taking a screenshot after every action | `native/fast_device_use_h264.swift`, `relay.py` |
| Settle check | The screen counts as settled when no new frame has arrived for 0.3 s (Android adds 0.25 s for encoding and USB). It stops waiting after 2 s | Returning a half-drawn screen, or waiting longer than needed | `relay.py` |
| Changed region only | Frames are compared in 1/4-size grayscale. Below 0.4% changed pixels the result is "no change" with no image; otherwise only the changed box (plus 24 px) is cropped from a capture with a long edge of 1280 px | Image tokens sent to the model | `src/fast_device_use/observe.py`, `engine.py` |
| Several steps per call | `act` runs a list of steps without observing in between, and `act(observe=true)` returns the result screen in the same call | Model calls | `src/fast_device_use/actions.py`, `server.py` |
| Find targets without an image | Names come from the macOS accessibility tree (`AXUIElement`) or Android `uiautomator dump`; text comes from Vision OCR. ASCII targets are tried with the fast OCR mode first, and a target found before is looked for at its last position first | Sending screenshots to find a button | `src/fast_device_use/driver_mac.py`, `android.py`, `ocr.py`, `actions.py` |
| Settle re-check at the exact time (0.3.0) | Instead of waking every 0.05 s, the settle check runs again at the moment the 0.3 s wait ends | 11–27 ms per step (synthetic screens) | `relay.py` |
| Persistent adb shell (0.3.0) | Taps and typing go through one `adb shell` kept open per device, and a marker after each command gives its end and exit code. If the shell drops, only that command is sent with a new adb process | Starting an adb process and shell session per command | `android.py` |
| Android text lookup with OCR first (0.3.0) | The latest frame is read with Vision and word boxes are used. The same frame is not read twice, and only the changed band is read again. When unsure it hands over to `uiautomator dump` | One text lookup: 2.30 s (phone) → about 0.08 s (synthetic screens, when found) | `src/fast_device_use/screen_text.py`, `actions.py` |

Measured values (the linked documents give the full conditions; model response time is not included):

| Item | Before | After | Conditions |
|---|---|---|---|
| Noticing a screen change (macOS) | 280 ms (repeated screenshots) | 28 ms (stream) | Apple M1, 20 changes, 2026-12-28 ([RESEARCH.md](docs/RESEARCH.md) section 4) |
| Image tokens / model calls for one task | 35,154 / 5 | 2,852 / 2 | Apple M1, 2026-12-28 ([How fast](#how-fast)) |
| Tap round trip (macOS) | 791 ms | 172 ms | Busy Mac, median of 3 alternating rounds, 2026-12-29 ([PERFORMANCE.md](docs/PERFORMANCE.md)) |
| `act(observe=true)`, 4 steps (Android 15, USB) | 4.34 s (0.1.2) | 3.75 s (0.2.0, continuous screen) | Median of 5 alternating runs; transitional screens returned 2 → 0 ([TESTING.md](docs/TESTING.md)) |

## References

These are the sources behind the techniques above. The documentation pages and papers were opened on 2026-12-30. Each paper's title, authors, year and arXiv number were checked on its arXiv page, and its content was checked from the abstract. For AdaT and WaitLens (20 and 21) the public PDF was read in full, and each quoted number was matched to its table or section.

**Implemented as described**

1. Apple. "SCStream". ScreenCaptureKit documentation. <https://developer.apple.com/documentation/screencapturekit/scstream> (macOS window stream)
2. Apple. "VTDecompressionSession". VideoToolbox documentation. <https://developer.apple.com/documentation/videotoolbox/vtdecompressionsession> (Android H.264 decoding)
3. Android Open Source Project. `screenrecord.cpp`. frameworks/av, main branch. <https://android.googlesource.com/platform/frameworks/av/+/refs/heads/main/cmds/screenrecord/screenrecord.cpp> (`--output-format=h264`, 180-second limit per run)
4. Android Developers. "Android Debug Bridge (adb)". <https://developer.android.com/tools/adb> (device connection and shell commands)
5. Android Open Source Project. uiautomator `DumpCommand.java`. frameworks/base, main branch. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/uiautomator/cmds/uiautomator/src/com/android/commands/uiautomator/DumpCommand.java> (Android accessibility tree)
6. Apple. "AXUIElement.h". Application Services documentation. <https://developer.apple.com/documentation/applicationservices/axuielement_h> (macOS accessibility tree)
7. Apple. "VNRecognizeTextRequest". Vision documentation. <https://developer.apple.com/documentation/vision/vnrecognizetextrequest> (finding targets by text)
8. Model Context Protocol. "Specification" (2025-11-25). <https://modelcontextprotocol.io/specification/2025-11-25> (the MCP server)
9. Anthropic. "Vision". Claude developer documentation. <https://platform.claude.com/docs/en/build-with-claude/vision> (image token estimate in the tables)

**Ideas borrowed**

10. T. Ding, J. Zhou, L. Liang. "Clicking the Past: When Screen History Misdirects Computer-Use Agents". arXiv:2612.33907, 2026. <https://arxiv.org/abs/2612.33907> (return only the current screen, not a stack of past ones)

**Compared only**

11. B. Li, N. Shi. "Agent-Computer Observation Interfaces Enable Dynamic Computer Use". arXiv:2606.29472, 2026. <https://arxiv.org/abs/2606.29472> (an observation layer separate from actions; the closest design to the relay)
12. Z. Zhu, J. Jiang, Y. Xia. "GUI-Geass: Reducing the Cost of GUI Agents via Region-of-Interest Observation". arXiv:2612.08556, 2026. <https://arxiv.org/abs/2612.08556> (sending a low-resolution full screen with a high-resolution region)

**Implemented in 0.3.0**

13. Android Open Source Project. `input.sh`. frameworks/base, main branch. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/input/input.sh> (`input` only calls `cmd input`, so the per-command cost is the adb process and shell session; persistent shell)
14. Android Open Source Project. "services.md". packages/modules/adb, main branch. <https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/docs/dev/services.md> (sending commands one after another through one `shell:` session)
15. Android Open Source Project. `InputShellCommand.java`. frameworks/base, main branch. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/services/core/java/com/android/server/input/InputShellCommand.java> (why tap time includes waiting for the app to finish handling the event)
16. Apple. "boundingBox(for:)". Vision documentation, `VNRecognizedText`. <https://developer.apple.com/documentation/vision/vnrecognizedtext/boundingbox(for:)> (word boxes inside an OCR line)
17. Material Components for Android. dialog `tokens.xml`. master branch. <https://github.com/material-components/material-components-android/blob/master/lib/java/com/google/android/material/dialog/res/values/tokens.xml> (`m3_comp_scrim_container_opacity` 0.32; the basis for telling text behind a scrim)

**Compared in 0.3.0**

18. Android Developers. "UiAutomation". <https://developer.android.com/reference/android/app/UiAutomation> (`waitForIdle`: idle after a quiet period, the same principle as the settle check)
19. mobile.dev. Maestro `ScreenshotUtils.kt`. <https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/utils/ScreenshotUtils.kt> (a screenshot difference of 0.5% or less counts as still; compared with the adaptive rule)
20. S. Feng, M. Xie, C. Chen. "Efficiency Matters: Speeding Up Automated Testing with GUI Rendering Inference". ICSE 2023. arXiv:2212.05203. <https://arxiv.org/abs/2212.05203> (rendering state judged by a learned model; inference takes 43.02 ms, so it is not used in place of the frame check)
21. S. Ikeura et al. "WaitLens: Temporal VLM-Based Adaptive Waiting for Industrial GUI Testing Agents". arXiv:2610.32482, 2026. <https://arxiv.org/abs/2610.32482> (fixed waits were 42.3% of measured time in an industrial sample; shortening waits with a VLM raised the premature return rate from 0.13% to 15.64%; one reason the adaptive rule stays off by default)

**Used as a threshold in 0.3.0**

22. W3C. "Web Content Accessibility Guidelines (WCAG) 2.2". Success criteria 1.4.3 and 1.4.11. <https://www.w3.org/TR/WCAG22/#contrast-minimum> (minimum contrast of 3:1 for large text and UI components; text whose stroke contrast is below this is treated as behind an overlay and handed over)

## License

[MIT](LICENSE)
