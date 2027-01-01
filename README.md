<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><b>English</b> | <a href="README.ko.md">한국어</a> | <a href="README.ja.md">日本語</a> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-device-use

fast-device-use controls phones and computers remotely. You can watch a device's screen in a browser and tap on it yourself, or hand the work to an AI agent. Agents connect over MCP (Model Context Protocol), the standard way for an AI agent to call external tools.

It does not take a full screenshot after every action. It sends only the part of the screen that changed, and it runs several actions, such as a tap followed by typing, from a single request. That cuts the number of model calls and the amount of image data sent to the model.

![For one task, taking a screenshot at every step needs 5 model calls and 35,154 image tokens. fast-device-use needs 2 calls and 2,852 tokens: the first call sends tap, type, Enter and check together, and only the changed part of the screen comes back. Measured on an Apple M1 Mac with a test window on 2026-12-28; model response time is not included.](docs/media/en/flow.gif)

Image tokens are the units a model counts when it reads an image. Larger images use more of them, and usage is billed by that count. The numbers in the diagram are estimates from the formula in Anthropic's documentation.

## Real runs

Screen recordings of fast-device-use operating each platform. In the macOS, Windows, Android and iOS clips, a Claude model calls the MCP tools itself; it was given no coordinates. While the screen is changing, the clips play at the original speed. Stretches where the screen stays still while waiting for the model's response were shortened to about 1 second, and the idle time before the first action and after the last one was trimmed. The last screen is shown for 1.8 seconds before the clip repeats. They were recorded in virtual machines, a virtual environment, an emulator and a simulator, not on real devices. The clip lengths are not performance figures.

<table>
<tr>
<td width="50%" valign="top"><img src="docs/media/demo/mac-calc.gif" alt="The macOS Calculator window. The keys are pressed in turn, the display shows 128×37 and then 4,736, and the window border glows while the AI works."><br>macOS calculator: 128 × 37 (macOS virtual machine)</td>
<td width="50%" valign="top"><img src="docs/media/demo/windows-settings-nav.gif" alt="Windows 11 Settings in Korean. The AI clicks Personalization in the left menu, clicks it once more, and then opens the Colors page. The computer name shown is DEMO-PC."><br>Windows 11 Settings: Personalization, then Colors (virtual machine)</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/demo/linux-mousepad-menu.gif" alt="A Mousepad text editor with two lines of text. The View menu opens, Line Numbers is chosen, and line numbers 1 and 2 appear on the left."><br>Mousepad: turning on Line Numbers from the View menu (X11 desktop in a virtual environment)</td>
<td width="50%" valign="top"><img src="docs/media/demo/android-multi.gif" width="48%" alt="Android Settings in Korean on an emulator. The search box is tapped, a Korean search term is typed, a result is opened, and the screen timeout page appears. A banner at the top says it was recorded on an emulator, not a real device."> <img src="docs/media/demo/ios-settings-menu.gif" width="48%" alt="iOS Settings in Korean on a simulator. General is opened, and then the Keyboard page appears."><br>Left: Android Settings, searching for a setting and opening the screen timeout page (Android emulator). Right: iOS Settings, opening General and then Keyboard (iOS simulator)</td>
</tr>
</table>

## Features

- Shows a device's screen in the browser, where you can tap, type text and send keys.
- Lets an AI agent read the screen and operate it. Buttons can be found by name or by the text on screen instead of coordinates (macOS, Android), and by name only on Windows and Linux.
- Sends several actions in one call and returns the resulting screen from the same call.
- Replays a sequence of actions written as a YAML scenario (macOS).
- On macOS, Windows and Linux (X11), an AI cursor, colours flowing around the window border and a light that dims the window except around the cursor show what the AI is doing. They are on by default, and `FAST_DEVICE_USE_FX=0` turns them off. A separate helper process draws them, so actions do not wait for the effects (a click used to take 0.22 s longer on macOS). The effects do not appear in the screen the AI receives. On Wayland, and on X11 without a compositor, they stay off.
- Can be used directly from Python. See [docs/USAGE.md](docs/USAGE.md#english).

## Supported platforms

| Target | Requirements | How far it is verified |
|---|---|---|
| macOS | 15.0 or later, Apple Silicon or Intel | Verified on Apple Silicon hardware |
| Windows | 10 or 11 (x64) | Verified on one Windows 11 PC |
| Linux | x86_64, glibc 2.35 or later, X11 session (no Wayland) | Tested only in virtual x86_64 environments (GitHub Actions, Ubuntu 22.04 under Xvfb) |
| Android | 5.0 or later, connected over adb | Verified on an Android 15 phone (macOS, USB) |
| iPhone | iPhone Mirroring on a Mac | Not verified |
| iPhone | USB cable (WebDriverAgent), macOS with Xcode | Real iPhone XS Max (iOS 18.7.13) ([docs/IOS.md](docs/IOS.md)) |

Verified means it has been run on real hardware. Linux has been tested only in virtual environments, not on a real desktop. On Windows, targets are found by name through UI Automation, which `FAST_DEVICE_USE_UIA=0` turns off. On Linux, targets are found by name through AT-SPI, the Linux accessibility interface, which `FAST_DEVICE_USE_ATSPI_FIND=0` turns off. This has been tested only against a simulated accessibility bus and has not been run with real apps. Finding targets by the text in a screenshot (OCR) works only on macOS. Feature-by-feature status and the reasons for each minimum version are in [docs/INSTALL.md](docs/INSTALL.md#english). On the cable-connected iPhone, tapping, typing Korean and English, scrolling, going back, opening apps from the home screen and Safari were checked. From a tap to the settled screen took a median of 2.4 s over 5 runs, measured on one device. The first setup needs Xcode on the Mac and your own Apple account, and building registers that iPhone as a development device on the account.

## Installation

On macOS and Linux, run this in a terminal:

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

If you use Homebrew, this works too:

```bash
brew install bamin0422/tap/fast-device-use
```

On Windows, run this in PowerShell:

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

The install scripts need no administrator rights and install into your user folder only. A downloaded file is installed only if its SHA-256 matches. You don't need Python beforehand. Open a new terminal once the install finishes. On macOS, the first time you run it, allow Screen Recording and Accessibility for your terminal in System Settings, under Privacy & Security.

Installs made with `install.sh` or `install.ps1` update themselves by default. Once a day they check this repository's latest release, and a new version takes effect at the next start. To turn this off, set the environment variable `FAST_DEVICE_USE_AUTO_UPDATE=0`. With Homebrew, upgrade yourself with `brew upgrade fast-device-use`. How it works and its limits are in [docs/UPDATE.md](docs/UPDATE.md#english).

Uninstalling, install errors and their fixes, and running from source are covered in [docs/INSTALL.md](docs/INSTALL.md#english).

## Getting started

### AI agent connection

In Claude Code, register the MCP server with:

```bash
claude mcp add fast-device-use -- fast-device-use mcp
```

Then try asking your agent something like the following. Both requests only read the screen.

- "Which windows and devices can you control right now?" The agent calls `list_targets`.
- "What is on the Chess screen?" The agent calls `observe(app="Chess")` and gets the window details and a screenshot.

For `app`, use the app name shown in the list. macOS shows app names in the system language, so it is "Chess" on an English system and "체스" on a Korean one. Windows narrower than 100 or shorter than 60 (points on macOS, pixels on Windows and Linux), such as tooltips and small popups, are left out of the list. The default macOS Calculator window, 230 points wide, is included. Taps and typing go through `act`; the full tool list and what each tool does are in [docs/USAGE.md](docs/USAGE.md#english).

By default `observe` returns a screenshot and the changed region, without the accessibility tree. If you also need the accessibility tree, the list of buttons and text that screen readers use, call `observe(include_ax=true)`. If you are upgrading from 0.1.2, see "Changes in 0.2.0" in [docs/USAGE.md](docs/USAGE.md#english).

Once an agent is connected, the images and text of the screen it operates are sent to the AI model that agent uses. Don't pick a screen that shows passwords or personal information as a target.

### Browser control

```bash
fast-device-use devices          # windows and devices you can control
fast-device-use serve            # open the printed address in a browser
```

`serve` listens on an address reachable only from this computer (`127.0.0.1`). Each run prints an address with a new token.

## Benchmark results

![Bar chart comparing 0.2.0 and 0.3.0 on a real Android 15 phone. Of 56 steps in four flows, steps where the continuous screen broke went from 17 to 0, and results returned while the screen was changing went from 4 to 0. The four-step mail flow median went from 3.84 s to 3.64 s, and delivering a tap went from 0.119 s to 0.077 s. Each bar is drawn as a share of that row's 0.2.0 value, which is 100%.](docs/media/en/bars.gif)

<!-- android-numbers: must match docs/motion/src/data.json -->
The Android numbers were measured on 2026-12-30 on a real Android 15 phone over USB, alternating 0.2.0 and 0.3.0 on a Mac with a load average of 5 to 20. The biggest gain is stability. Over 56 steps (four flows run four times each: switching tabs, the calendar, a board list and scrolling the org chart), steps handled by polling or a single capture because the continuous screen broke went from 17 to 0. Results returned while the screen was still changing went from 4 to 0. In five runs of a four-step mail flow, 0.2.0 failed once and 0.3.0 succeeded every time. The failure was a result returned before the screen had stopped. Speed is about the same. The mail flow median was 3.84 s for 0.2.0 (its 4 successful runs) and 3.64 s for 0.3.0, and the median step across the four flows was 0.775 s and 0.769 s. Delivering a tap to the device went from 0.119 s to 0.077 s. The continuous screen is the H.264 video the device sends whenever its screen changes. Devices that cannot provide it fall back to polling, which captures at fixed intervals. Measured in 0.2.0, the polling path was slower than 0.1.2.

The four macOS numbers were measured on 2026-12-28 on an Apple M1 with a single test window. Noticing a change went from 280 ms to 28 ms, reading a toast from 986 ms to 127 ms, picking an autocomplete entry from 1,878 ms to 598 ms and pressing a timed button from 1,371 ms to 406 ms. Noticing a change is the median of 20 changes, and the other three are medians of 10 runs. Model response time is not included. Under the same conditions, the timed button was missed 5 times out of 10 before and 0 times after.

<!-- android-ocr-default: if the default changes, edit only this paragraph in all four READMEs -->
0.3.0 adds an option for Android to find targets by text with OCR, which reads text from images, before anything else; it is off by default. With `FAST_DEVICE_USE_ANDROID_TEXT=ocr`, one text lookup took about 0.08 s on synthetic screens. It can, however, tap a button that is covered by a dialog or a translucent scrim.

Per-round numbers and measurement conditions are in [docs/BENCHMARKS.md](docs/BENCHMARKS.md#english). The bottleneck analysis is in [docs/PERFORMANCE.md](docs/PERFORMANCE.md). The time breakdown of one Android step is in [docs/PERFORMANCE_RESEARCH.md](docs/PERFORMANCE_RESEARCH.md), and how the phone was measured is in [docs/TESTING.md](docs/TESTING.md).

### Android task speed

Measured on a Galaxy S22.

| Task | fast-device-use | phone-harness | scrcpy |
|---|---:|---:|---:|
| Chrome weather search | **4.6 s** | 16.5 s | failed |
| Settings battery search | **3.8 s** | 17.0 s | 7.8 s (some runs failed) |
| Calculator 128×37 | **1.0 s** | 26.4 s | 2.2 s |
| Play Store KakaoMap search | **2.5 s** | failed | 6.9 s (some runs failed) |

- fast-device-use succeeded in all four tasks and was the fastest.
- It is 4 to 26 times faster than phone-harness and 2 to 3 times faster than scrcpy.

How it was measured and the per-phase times are in [docs/ANDROID_BENCHMARK.md](docs/ANDROID_BENCHMARK.md) (Korean).

### Speed compared with Claude computer use

| OS | Task | fast-device-use | Succeeded | Claude computer use | Succeeded |
|---|---|---:|---:|---:|---:|
| Windows | Type text into the Settings search box | **8.1 s** | 5/5 | 11.2 s | 5/5 |
| Windows | Switch Calculator to Scientific from its menu | **9.0 s** | 5/5 | 12.5 s | 5/5 |
| Windows | Scroll the Settings list down 5 wheel notches | 8.1 s | 5/5 | 8.1 s | 5/5 |
| Windows | Calculator 7 + 8 = | **6.0 s** | 5/5 | 16.1 s | 5/5 |
| macOS | Calculator 128 × 37 | **5.3 s** | 5/5 | 6.1 s | 5/5 |
| macOS | Type text into the System Settings search box | **6.4 s** | 5/5 | 8.7 s | 5/5 |
| macOS | Search in Safari | **9.2 s** | 5/5 | 16.1 s | 5/5 |
| macOS | Open the Downloads folder in Finder | **5.7 s** | 5/5 | 6.1 s | 5/5 |

Times are medians of 5 runs per task. A run is timed from when the tools are connected until the model finishes its answer, so model response time is included. Both sides used the same model, claude-sonnet-5-6 with effort medium, and the same task prompts. No coordinates were given. The Claude computer use numbers were not measured in the Claude app. They come from an executor built to Anthropic's published computer use tool spec, with the wait and downscaling values of its reference implementation, driven by the same model. Windows was measured on a real Windows 11 x64 PC. macOS was measured in a macOS 26 virtual machine on a Mac, with a 1024×768 screen. The fast-device-use commits measured were dc5b116 on Windows and 5b1781f on macOS. On Windows, the Claude computer use numbers were measured on the same PC on the same day, before the fast-device-use numbers. Windows scrolling differs by less than 0.1 s, so the two are about the same. These results cover only the eight tasks above; they do not mean fast-device-use is faster at every task.

## Techniques

![A time axis showing when the screen counts as still after an action. After the tap, new frames arrive; once 0.3 s (0.35 s on Android) pass after the last frame with no new one, the screen counts as still and that frame is returned. On Android, frames that arrive within 0.25 s of the tap are not counted as the result. After 2 s it stops waiting. The time axis is to scale; the frame times are an example.](docs/media/en/settle.gif)

- **relay**: a background thread, one per target, that keeps receiving the screen. Tools don't start a new capture each time they are called. A relay that nobody uses stops after 60 seconds.
- **A screen stream that carries only changes**: macOS windows come through a ScreenCaptureKit stream. On Android, the H.264 video from the `screenrecord` tool already on the device is decoded on the Mac with VideoToolbox. Nothing is installed on the phone. Devices without this stream, and Windows and Linux, capture at fixed intervals.
- **Deciding the screen is still**: as in the diagram, the screen counts as still when no new frame arrives for 0.3 s (0.35 s on Android). This keeps half-drawn screens from being returned. On Android, the time counts from the last change to the content, so the status bar is ignored. If the on-device agent has seen a tap but no screen transition yet, it waits up to 0.7 s for the transition.
- **Sending only the changed region**: if less than 0.4% of the pixels changed, it returns "no change" with no image. Otherwise it crops and sends only the box that changed.
- **Finding targets without an image**: on macOS, names come from the accessibility tree and text comes from Vision OCR. On Android, an agent started on the device finds targets in the accessibility tree and taps them on the device. The agent is copied to `/data/local/tmp` and run with `app_process`; it is not installed as an app. One tree read takes about 10 ms. On Windows, names come from UI Automation, and on Linux from AT-SPI.

What each technique saves, where it lives in the code, and the full diagram are in [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md#english). The design is in [docs/DESIGN.md](docs/DESIGN.md), and the research on models and streaming is in [docs/RESEARCH.md](docs/RESEARCH.md).

## Limitations and security

### Unverified environments and limitations

- Linux has not been checked on a real desktop, and Windows has been checked on one PC with the tasks in the speed comparison above. The action indicator, stopping with Esc, voice and iPhone Mirroring have not been checked on real hardware either.
- Android 14 and earlier have not been checked.
- On a cable-connected iPhone, if the screen stays still for more than 0.2 s after typing, the returned screen may not be fully drawn yet. Details are in [docs/IOS.md](docs/IOS.md).
- While the Android agent runs, other tools that use uiautomator on the same device (Appium, phone-harness and others) do not work, because a device allows only one UiAutomation connection. The agent stops when fast-device-use exits.
- On Android, when the on-device agent cannot set the text of the focused field (no editable field found, or the app refuses), the text is pasted once through the device clipboard. Nothing is installed on the phone and the default keyboard is not changed; the original clipboard is put back after pasting. In the Settings search box of a real Android 15 phone, the same Korean search term was typed 7 times and came out exactly right all 7 times, with a median of 1.74 s including the typing check. Whether the keyboard app's clipboard history keeps the pasted text has not been checked. Details are in [docs/USAGE.md](docs/USAGE.md#english).
- `agent_task`, where the model makes its own decisions, and voice input need a source install or extra tools.
- The auto-update checksum comes from the same release as the archive. It catches broken downloads. It does not stop someone who has taken over the repository account from replacing a release.

### Safeguards and precautions

- The HTTP server listens on `127.0.0.1` only, and there is no option to use `0.0.0.0` or any other address. The MCP server talks over stdio and opens no port.
- Each run of `serve` creates a new random token. A request without it, or with a `Host` other than `127.0.0.1`/`localhost`, gets a 403. There is nothing to configure.
- Don't expose the port through a tunnel, reverse proxy or port forwarding. There is no TLS or rate limit, so anyone who has the URL with its token can see your screen and type into it. If you need remote access, use SSH port forwarding that only you can reach (`ssh -L`) and keep the same port number on both ends.
- If another window is covering the target point, it does not click.
- `stop` halts all input. Stopping by holding Esc or by saying "stop" works on macOS only.
- The MCP agent won't type text that looks like a password or token, and in messenger and mail windows it asks you to confirm the recipient. HTTP input has neither check, so don't give the token to an agent.

## References

All documentation pages and papers were opened on 2026-12-30. Papers were checked against the bibliographic details and abstract on their arXiv pages; only 21 and 22 were read in full, and each quoted number was matched to its table or section in the public PDF.

**Implementation sources**

1. Apple. "SCStream". ScreenCaptureKit documentation. <https://developer.apple.com/documentation/screencapturekit/scstream> (macOS window stream)
2. Apple. "VTDecompressionSession". VideoToolbox documentation. <https://developer.apple.com/documentation/videotoolbox/vtdecompressionsession> (Android H.264 decoding)
3. Android Open Source Project. `screenrecord.cpp`. frameworks/av, main branch. <https://android.googlesource.com/platform/frameworks/av/+/refs/heads/main/cmds/screenrecord/screenrecord.cpp> (`--output-format=h264`, 180-second limit per run)
4. Android Developers. "Android Debug Bridge (adb)". <https://developer.android.com/tools/adb> (device connection and shell commands)
5. Android Open Source Project. uiautomator `DumpCommand.java`. frameworks/base, main branch. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/uiautomator/cmds/uiautomator/src/com/android/commands/uiautomator/DumpCommand.java> (Android accessibility tree)
6. Apple. "AXUIElement.h". Application Services documentation. <https://developer.apple.com/documentation/applicationservices/axuielement_h> (macOS accessibility tree)
7. Apple. "VNRecognizeTextRequest". Vision documentation. <https://developer.apple.com/documentation/vision/vnrecognizetextrequest> (finding targets by text)
8. Model Context Protocol. "Specification" (2025-11-25). <https://modelcontextprotocol.io/specification/2025-11-25> (the MCP server)
9. Anthropic. "Vision". Claude developer documentation. <https://platform.claude.com/docs/en/build-with-claude/vision> (image token estimate in the tables)
10. Android Open Source Project. `input.sh`. frameworks/base, main branch. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/input/input.sh> (`input` only calls `cmd input`, so the per-command cost is the adb process and shell session; persistent shell)
11. Android Open Source Project. "services.md". packages/modules/adb, main branch. <https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/docs/dev/services.md> (sending commands one after another through one `shell:` session)
12. Android Open Source Project. `InputShellCommand.java`. frameworks/base, main branch. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/services/core/java/com/android/server/input/InputShellCommand.java> (why tap time includes waiting for the app to finish handling the event)
13. Apple. "boundingBox(for:)". Vision documentation, `VNRecognizedText`. <https://developer.apple.com/documentation/vision/vnrecognizedtext/boundingbox(for:)> (word boxes inside an OCR line)
14. Material Components for Android. dialog `tokens.xml`. master branch. <https://github.com/material-components/material-components-android/blob/master/lib/java/com/google/android/material/dialog/res/values/tokens.xml> (`m3_comp_scrim_container_opacity` 0.32; the basis for telling text behind a scrim)

**Criteria and inspiration**

15. T. Ding, J. Zhou, L. Liang. "Clicking the Past: When Screen History Misdirects Computer-Use Agents". arXiv:2612.33907, 2026. <https://arxiv.org/abs/2612.33907> (return only the current screen, not a stack of past ones)
16. W3C. "Web Content Accessibility Guidelines (WCAG) 2.2". Success criteria 1.4.3 and 1.4.11. <https://www.w3.org/TR/WCAG22/#contrast-minimum> (minimum contrast of 3:1 for large text and UI components; text whose stroke contrast is below this is treated as behind an overlay and handed over)

**Comparative studies**

17. B. Li, N. Shi. "Agent-Computer Observation Interfaces Enable Dynamic Computer Use". arXiv:2606.29472, 2026. <https://arxiv.org/abs/2606.29472> (an observation layer separate from actions; the closest design to the relay)
18. Z. Zhu, J. Jiang, Y. Xia. "GUI-Geass: Reducing the Cost of GUI Agents via Region-of-Interest Observation". arXiv:2612.08556, 2026. <https://arxiv.org/abs/2612.08556> (sending a low-resolution full screen with a high-resolution region)
19. Android Developers. "UiAutomation". <https://developer.android.com/reference/android/app/UiAutomation> (`waitForIdle`: idle after a quiet period, the same principle as the settle check)
20. mobile.dev. Maestro `ScreenshotUtils.kt`. <https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/utils/ScreenshotUtils.kt> (a screenshot difference of 0.5% or less counts as still; compared with the adaptive rule)
21. S. Feng, M. Xie, C. Chen. "Efficiency Matters: Speeding Up Automated Testing with GUI Rendering Inference". ICSE 2023. arXiv:2212.05203. <https://arxiv.org/abs/2212.05203> (rendering state judged by a learned model; inference takes 43.02 ms, so it is not used in place of the frame check)
22. S. Ikeura et al. "WaitLens: Temporal VLM-Based Adaptive Waiting for Industrial GUI Testing Agents". arXiv:2610.32482, 2026. <https://arxiv.org/abs/2610.32482> (fixed waits were 42.3% of measured time in an industrial sample; shortening waits with a VLM raised the premature return rate from 0.13% to 15.64%; one reason the adaptive rule stays off by default)

## License

[MIT](LICENSE)
