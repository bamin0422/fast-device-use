# Measurements / 측정 기록 / 測定記録 / 测量记录

[English](#english) | [한국어](#한국어) | [日本語](#日本語) | [简体中文](#简体中文)

## English

[README](../README.md)

### Comparison with other tools (2026-12-31)

These emulator numbers are not used as the README's headline numbers, because they were taken on an emulator while the Mac's load average was 25 to 136; the Android table in the README will be filled with numbers measured again on a real phone. The script is [scripts/compare_android.py](../scripts/compare_android.py); anyone can measure again with these commands.

```bash
python scripts/compare_android.py --serial emulator-5554 --rounds 5 --out compare-android.jsonl
python scripts/compare_android.py --summary compare-android.jsonl
```

#### Method

- Device: Android 15 emulator (Pixel 7 image, 1080×2400, English UI, started with `-gpu auto` and no window). These are not real phone numbers. On a real phone only the tools that need no app install will be measured again and listed separately.
- Host: an Apple Silicon Mac. Other work ran at the same time, and the load average was 25.1 to 136.1. The load average is stored with every run, and runs under high load were kept.
- Tasks, in the Settings app only. Settings is force-stopped and opened again before every task (not timed).
  - Search: tap "Search settings" and type `battery`. appium-mcp's key tool has no Android Enter key, so no tool pressed Enter. Results appear while typing.
  - Menu: tap "Battery".
  - Scroll: scroll the first list down once. Every tool that takes coordinates uses the same 900-pixel drag.
  - Several steps: tap "Apps", then "Default apps", then go back twice.
- Order: each round runs the five methods one after another, and the starting method moves by one every round. Five rounds, 20 task runs per method.
- End of a step: when the settled screen after the action has been received.
  - fast-device-use gets the settled screen in one call, `act` with `observe=true`.
  - Tools that return at once are polled with their own screenshot call until the screen differs from the one before the action and has not changed for 0.35 s, the quiet time fast-device-use uses on Android. Every one of those calls and images is counted.
  - The screencap-after-every-step method follows Anthropic's computer use example (`_screenshot_delay = 2.0` in `computer_use_demo`): wait 2 s after the action, then take one screenshot.
- Finding targets: by their text, the way each tool's documentation suggests. For the screencap method the model is assumed to pick coordinates from the screenshot; they come from uiautomator outside the timed part.
- Checks (not timed): 1.5 s after each step the same tool takes the screen again, and it is compared with the screen that was returned. At 1/4 size in grayscale, without the status bar, the share of pixels whose brightness differs by more than 18 is counted. At 2% or more, or when the expected text is missing, the run fails. Successes counted at 0.4% are listed too, because late icons and search results moved 0.6 to 1.1% of the screen on every tool.
- Image tokens: estimated with the formula in Anthropic's documentation (images over 1568 px on the long edge or about 1.15 megapixels are scaled down, then width × height ÷ 750). No model was called, so model response time is not included.
- Screens were compared in memory only and never written to disk.

#### Tools and settings

| Method | Version | License | Settings used | Left on the device |
|---|---|---|---|---|
| fast-device-use | 0.3.0 (public release build) | MIT | MCP `act` with `observe=true`, targets by `element`, `FAST_DEVICE_USE_AUTO_UPDATE=0` | Nothing (`screenrecord` and `uiautomator` run over adb) |
| mobile-mcp | 1.0.25 (mobilecli 1.0.32) | Apache-2.0 | Defaults. Tap by ref from `mobile_list_elements_on_screen`, check with `mobile_take_screenshot` (long edge 1024). `MOBILEMCP_DISABLE_TELEMETRY=1`, `DO_NOT_TRACK=1` | `/data/local/tmp/mobilecli.dex`, run with `app_process` (no app install) |
| appium-mcp | 3.27.0 (UiAutomator2 driver 10.13.4) | Apache-2.0 | Bundled driver, `-android uiautomator` locators, `appium_gesture`. Screenshots for the checks taken with `returnRawBase64=true` | Three apps installed (`io.appium.settings`, `io.appium.uiautomator2.server`, `.test`) |
| uiautomator2 | 3.17.0 | MIT | Python library defaults, `d(text=...).click()`, `d.screenshot()` | `/data/local/tmp/u2.apk`, run with `app_process` (no app install) |
| `adb screencap` after every step | adb 1.0.41 | n/a | Act with `adb shell input`, then `adb exec-out screencap -p` after 2 s | Nothing |

Licenses were read from each package's metadata. Neither the licenses nor the repository documents of the four tools restrict publishing benchmarks. Features that need a sign-in or a paid key (mobile-mcp remote devices, appium-mcp AI vision search) were not used. appium-mcp's documentation recommends saving screenshots to a file only; a model following it reads page source text instead of images, so the appium-mcp image numbers in the result table are the screens taken for the checks.

#### Android emulator results

Times are medians over runs that finished every step, successful or not. Image tokens are given twice: every image received, and only the last image of each step.

| Method | Task | Successes (2%) | Successes (0.4%) | Median task time (s) | Median step time (s) | Tool calls | Images | Image tokens (all / last per step) | Load average |
|---|---|---|---|---|---|---|---|---|---|
| fast-device-use | search | 1/5 | 1/5 | 12.46 | 5.77 | 2 | 2 | 1,811 / 1,811 | 35.7–59.3 |
| fast-device-use | menu | 2/5 | 2/5 | 4.30 | 4.30 | 1 | 1 | 133 / 133 | 35.7–63.5 |
| fast-device-use | scroll | 5/5 | 5/5 | 1.80 | 1.80 | 1 | 1 | 875 / 875 | 33.3–64.5 |
| fast-device-use | multi | 1/5 | 0/5 | 11.74 | 2.54 | 4 | 4 | 2,378 / 2,378 | 31.4–76.6 |
| mobile-mcp | search | 3/5 | 0/5 | 6.05 | 3.16 | 14 | 11 | 6,930 / 1,260 | 31.4–116.3 |
| mobile-mcp | menu | 5/5 | 5/5 | 2.89 | 2.89 | 10 | 8 | 5,040 / 630 | 32.0–130.9 |
| mobile-mcp | scroll | 5/5 | 5/5 | 2.33 | 2.33 | 5 | 4 | 2,520 / 630 | 32.4–136.1 |
| mobile-mcp | multi | 3/5 | 0/5 | 12.27 | 2.66 | 31 | 25 | 15,750 / 2,520 | 29.3–121.4 |
| appium-mcp | search | 5/5 | 0/5 | 6.39 | 3.31 | 17 | 13 | 19,201 / 2,954 | 27.7–65.3 |
| appium-mcp | menu | 5/5 | 5/5 | 2.60 | 2.60 | 9 | 7 | 10,339 / 1,477 | 25.5–64.3 |
| appium-mcp | scroll | 5/5 | 5/5 | 2.51 | 2.51 | 5 | 4 | 5,908 / 1,477 | 25.1–67.0 |
| appium-mcp | multi | 3/5 | 0/5 | 12.54 | 2.57 | 27 | 21 | 31,017 / 5,908 | 28.3–66.2 |
| uiautomator2 | search | 2/5 | 1/5 | 6.62 | 3.31 | 19 | 17 | 25,109 / 2,954 | 26.3–107.3 |
| uiautomator2 | menu | 4/5 | 4/5 | 2.88 | 2.88 | 10 | 9 | 13,293 / 1,477 | 29.0–102.5 |
| uiautomator2 | scroll | 5/5 | 5/5 | 3.94 | 3.94 | 7 | 6 | 8,862 / 1,477 | 27.7–93.1 |
| uiautomator2 | multi | 4/5 | 0/5 | 10.39 | 2.12 | 45 | 41 | 60,557 / 5,908 | 25.5–83.7 |
| `adb screencap` after every step | search | 2/5 | 0/5 | 6.51 | 3.29 | 4 | 2 | 2,954 / 2,954 | 31.9–85.1 |
| `adb screencap` after every step | menu | 4/5 | 4/5 | 2.42 | 2.42 | 2 | 1 | 1,477 / 1,477 | 30.4–98.1 |
| `adb screencap` after every step | scroll | 5/5 | 5/5 | 2.93 | 2.93 | 2 | 1 | 1,477 / 1,477 | 29.1–100.5 |
| `adb screencap` after every step | multi | 3/5 | 0/5 | 10.22 | 2.51 | 8 | 4 | 5,908 / 5,908 | 30.1–71.4 |

Median by kind of step (s):

| Method | Tap | Type | Scroll | Back |
|---|---|---|---|---|
| fast-device-use | 4.12 | 8.40 | 1.80 | 1.94 |
| mobile-mcp | 3.14 | 2.82 | 2.33 | 2.21 |
| appium-mcp | 3.53 | 2.42 | 2.51 | 1.98 |
| uiautomator2 | 3.52 | 3.51 | 3.94 | 1.70 |
| `adb screencap` after every step | 2.52 | 3.90 | 2.93 | 2.43 |

fast-device-use was ahead on tool calls, image tokens received and scroll time. It was behind on successes, tap time and typing time; with 9 successes out of 20 it had the fewest. Most failed steps returned a screen that was still changing because the continuous screen did not settle within 2 s after the tap (`changed_unsettled`), and in some the screen had changed but was reported as unchanged (`unchanged`). Every lookup by text spent about 2 s in `uiautomator dump`, and typing took 8.4 s. On the same emulator the continuous screen also broke and restarted (`frame split across reads`), or fell back to polling when no first frame came within 5 s. If the other tools sent only the last screenshot of each step to the model, mobile-mcp (5,040) would send fewer tokens than fast-device-use (5,197). On a real phone on 2026-12-30 (version records below), 0 of 56 steps returned a screen that was still changing, so whether the emulator and the high load caused these results can only be decided by measuring on a real phone again.

`--summary` also splits fast-device-use's wrong screens by what the tool said. At the 2% threshold 14 of its 36 completed steps returned a wrong screen. In 6 of them it answered `changed_unsettled`, saying the screen was still changing. In the other 8 it answered `changed`, `unchanged` or `no_baseline`, saying the screen had settled. In 3 more steps it answered `changed_unsettled` although the screen it returned was right. The real-phone run measures fast-device-use twice, with its defaults and with `FAST_DEVICE_USE_ANDROID_TEXT=ocr`.

#### Defects found in fast-device-use

- At a load average of 76.6, `act` ended with `substring not found` in one run of the several-step task. `raw.index("<?xml")` in `src/fast_device_use/android.py` raises `ValueError` when the `uiautomator dump` output has no XML, with no retry and no readable message. Since this branch it raises `AdbError` with the dump output instead (with a regression test).
- On the emulator, a screen that had changed after a tap was reported as unchanged (no image in the menu task).

#### Other platforms

macOS, Windows and Linux are being measured and will be added here in the same format. iPhone is to be measured. cua-driver does not support Android and is not in the Android comparison.

### Version records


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

On 2026-12-29 the tap round trip on a busy Mac dropped from 791 ms to 172 ms. [docs/PERFORMANCE.md](PERFORMANCE.md) describes the bottlenecks, how they were measured and what is still left to improve (in Korean, with an English summary).

A second round brought window capture down from 512 ms to 102 ms, and finding an English word on screen from 850 ms to 162 ms. Both are medians of 5 alternating pairs.

The third round was measured on 2026-12-30 with a load average above 200, taking the median of 5 alternating pairs. Finding the same Korean target a second time went from 6,679 ms to 442 ms. Window capture, measured over 20 pairs, went from 1,571 ms to 1,057 ms. Acting and then checking the result used to take 2 tool calls and 2,866 ms; it now takes 1 call and 1,563 ms.

In 0.3.0, one Android step (tap, then get the settled result screen; 0.97 s on a real phone) was broken down into stages. About a third of it is the wait before the screen counts as settled. The settle check now runs again at the exact moment that wait ends, which saves 11–27 ms per step on synthetic screens. Input goes through one `adb shell` kept open per device; `FAST_DEVICE_USE_ADB_PERSIST=0` starts a new one per command as before. An adaptive settle rule that shortens the wait based on frame gaps (`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`) is included but off by default. Even with a safety fallback that returns to the fixed wait while a loading indicator keeps moving, it returned a partly drawn screen in 2 of 11 synthetic scenes and in 2 of 6 new scenes that were not used for tuning. When Android looks for a target by text (`click` with text, `wait_for`, typing checks), it uses `uiautomator dump` by default, as in 0.2.0 (2.30 s on the phone). With `FAST_DEVICE_USE_ANDROID_TEXT=ocr` it first reads the latest frame of the continuous screen with Vision OCR and taps only when the match is certain. A full read took about 80 ms on synthetic screens, and the estimate per query including hand-overs was 945 to 1,081 ms. It hands over to uiautomator when the text is missing, appears in more than one place, has low confidence, sits behind a dark scrim or has less than 3:1 contrast between stroke and background. On 14 queries over synthetic screens made after the rule was fixed, it tapped the wrong place once, on text behind a 43% white overlay. Because it can tap covered text, it is off by default. There is no on/off comparison measured on a phone yet. Text lookup on macOS does not depend on this setting. For MCP, put the variable in the server's `env`. The millisecond gains and OCR results in this paragraph are all from synthetic screens. The phone comparison of 0.2.0 and 0.3.0 is below. The breakdown, survey and numbers are in [docs/PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md) (Korean), and the sources are listed under [References](../README.md#references).

On 2026-12-30, 0.2.0 and 0.3.0 were run alternately on a real Android 15 phone over USB, on a Mac with a load average of 5 to 20. Runs measured under high load (16:31 to 16:43) are not used.

| Item | 0.2.0 | 0.3.0 |
|---|---|---|
| Mail, 4 steps, 5 runs each: successes | 4 (one result returned before the screen stopped) | 5 |
| Mail, 4 steps: median | 3.84 s (4.42, 3.66, 3.56, 4.01) | 3.64 s (4.15, 3.82, 3.50, 3.64, 3.44) |
| Switching tabs, total, median of 4 | 2.84 s | 2.88 s |
| Calendar, total, median of 4 | 2.72 s | 2.67 s |
| Board list, total, median of 4 | 4.04 s | 4.00 s |
| Org chart scroll, total, median of 4 | 3.77 s | 3.62 s |
| Median step in the four flows | 0.775 s | 0.769 s |
| Steps handled by polling or a single capture because the continuous screen broke (56 steps) | 17 | 0 |
| Results returned while the screen was changing (56 steps) | 4 | 0 |
| 60 s of repeated steps | Broke at 28.5 s, polled to the end | Broke once, restarted at once, all 32 steps on the continuous screen |
| Delivering a tap (20 pairs) | 0.119 s | 0.077 s |

On an idle computer the two versions run at about the same speed; the gain is stability.

## 한국어

[README](../README.ko.md)

### 다른 도구와 비교 (2026-12-31)

이 절의 에뮬레이터 값은 README 대표값으로 쓰지 않습니다. 에뮬레이터에서 Mac 부하 평균이 25~136일 때 잰 값이기 때문입니다. README의 Android 표는 실제 폰에서 다시 잰 값으로 채웁니다. 측정 스크립트는 [scripts/compare_android.py](../scripts/compare_android.py)입니다. 아래 명령으로 누구나 다시 잴 수 있습니다.

```bash
python scripts/compare_android.py --serial emulator-5554 --rounds 5 --out compare-android.jsonl
python scripts/compare_android.py --summary compare-android.jsonl
```

#### 측정 방법

- 기기: Android 15 에뮬레이터(Pixel 7 이미지, 1080×2400, 영어 화면, `-gpu auto`로 창 없이 실행). 실제 폰 값이 아닙니다. 실제 폰은 앱을 설치하지 않아도 되는 도구만 다시 재서 따로 적습니다.
- 호스트: Apple Silicon Mac. 측정하는 동안 다른 작업이 함께 돌아 부하 평균이 25.1~136.1이었습니다. 회차마다 부하 평균을 결과 파일에 적었습니다. 부하가 높았던 회차도 빼지 않았습니다.
- 작업: 설정 앱만 씁니다. 매 작업 전에 설정 앱을 강제로 끝내고 다시 엽니다(시간 밖).
  - 검색: 「Search settings」를 누르고 `battery`를 입력합니다. appium-mcp의 키 도구에는 Android Enter 키가 없어서 모든 도구에서 Enter를 누르지 않았습니다. 결과는 입력하는 동안 나타납니다.
  - 메뉴: 「Battery」를 누릅니다.
  - 스크롤: 첫 목록을 아래로 한 번 넘깁니다. 좌표를 받는 도구는 모두 같은 900픽셀 끌기를 씁니다.
  - 여러 단계: 「Apps」, 「Default apps」를 차례로 누른 뒤 뒤로 가기를 두 번 합니다.
- 순서: 한 회차에서 다섯 방식을 차례로 돌렸습니다. 시작 순서는 회차마다 한 칸씩 옮겼습니다. 방식마다 다섯 회차, 작업 20회입니다.
- 끝나는 기준: 누른 뒤 멈춘 결과 화면을 받을 때까지입니다.
  - fast-device-use는 `act`에 `observe=true`를 주어 한 번의 호출로 멈춘 화면을 받습니다.
  - 결과 화면을 기다리지 않는 도구는 그 도구의 스크린샷 호출을 거듭해, 받은 화면이 조작 전 화면과 다르고 0.35초 동안 바뀌지 않으면 끝냅니다. 0.35초는 fast-device-use가 Android에서 쓰는 정지 판정 시간입니다. 이렇게 받은 호출과 이미지는 모두 셉니다.
  - 단계마다 screencap을 찍는 방식은 Anthropic computer use 예제(`computer_use_demo`의 `_screenshot_delay = 2.0`)처럼 조작 뒤 2초를 기다려 한 장을 받습니다.
- 대상 찾기: 각 도구 문서가 권하는 방법으로 글자를 찾아 누릅니다. 단계마다 screencap을 찍는 방식은 모델이 스크린샷을 보고 좌표를 고른다고 가정합니다. 그 좌표는 시간 밖에서 uiautomator로 구해 넘깁니다.
- 판정(시간 밖): 단계마다 1.5초 뒤 같은 도구로 화면을 한 번 더 받아, 돌려받은 화면과 비교합니다. 흑백 1/4 크기에서 상태 표시줄을 뺀 뒤 밝기 차이가 18을 넘는 화소의 비율을 셉니다. 이 비율이 2% 이상이거나 기대한 글자가 화면에 없으면 실패입니다. 0.4% 기준으로 센 성공 수도 함께 적습니다. 늦게 뜨는 아이콘과 검색 결과 때문에 모든 도구에서 0.6~1.1%의 차이가 났기 때문입니다.
- 이미지 토큰: Anthropic 문서의 계산식(긴 변 1568픽셀, 약 115만 화소를 넘으면 줄인 뒤 가로×세로÷750)으로 추정했습니다. 측정 중에 모델을 부르지 않았으므로 모델 응답 시간은 들어 있지 않습니다.
- 화면은 메모리에서만 비교하고 파일로 남기지 않았습니다.

#### 도구와 설정

| 방식 | 버전 | 라이선스 | 쓴 설정 | 기기에 놓는 것 |
|---|---|---|---|---|
| fast-device-use | 0.3.0 (공개 설치 파일) | MIT | MCP `act`(`observe=true`), 대상은 `element`로 찾음. `FAST_DEVICE_USE_AUTO_UPDATE=0` | 없음 (`screenrecord`, `uiautomator`를 adb로 실행) |
| mobile-mcp | 1.0.25 (mobilecli 1.0.32) | Apache-2.0 | 기본 설정. `mobile_list_elements_on_screen`의 ref로 누르고 `mobile_take_screenshot`(긴 변 1024)으로 확인. `MOBILEMCP_DISABLE_TELEMETRY=1`, `DO_NOT_TRACK=1` | `/data/local/tmp/mobilecli.dex`를 `app_process`로 실행 (앱 설치 없음) |
| appium-mcp | 3.27.0 (UiAutomator2 드라이버 10.13.4) | Apache-2.0 | 내장 드라이버, `-android uiautomator` 로케이터, `appium_gesture`. 판정용 스크린샷은 `returnRawBase64=true`로 받음 | 앱 3개 설치(`io.appium.settings`, `io.appium.uiautomator2.server`, `.test`) |
| uiautomator2 | 3.17.0 | MIT | Python 라이브러리 기본값. `d(text=...).click()`, `d.screenshot()` | `/data/local/tmp/u2.apk`를 `app_process`로 실행 (앱 설치 없음) |
| 단계마다 `adb screencap` | adb 1.0.41 | 해당 없음 | `adb shell input`으로 조작, 2초 뒤 `adb exec-out screencap -p` | 없음 |

라이선스는 각 패키지 메타데이터에서 확인했습니다. 네 도구의 라이선스와 저장소 문서에는 벤치마크 공개를 막는 조항이 없었습니다. 로그인이나 유료 키가 필요한 기능(mobile-mcp 원격 기기, appium-mcp의 AI 비전 찾기)은 쓰지 않았습니다. appium-mcp 문서는 스크린샷을 파일로만 저장하라고 권하며 그 설정을 따르는 모델은 이미지를 받지 않고 페이지 소스 글자를 읽습니다. 그래서 결과 표의 appium-mcp 이미지 값은 판정하려고 받은 화면의 양입니다.

#### Android 에뮬레이터 결과

시간은 모든 단계를 마친 회차의 중앙값입니다(성공과 실패를 함께 셉니다). 이미지 토큰은 받은 이미지를 모두 센 값과 단계마다 마지막 이미지 한 장만 센 값을 함께 적었습니다.

| 방식 | 작업 | 성공 (2% 기준) | 성공 (0.4% 기준) | 작업 시간 중앙값 (초) | 단계 시간 중앙값 (초) | 도구 호출 | 이미지 수 | 이미지 토큰 (전체 / 단계마다 마지막) | 부하 평균 |
|---|---|---|---|---|---|---|---|---|---|
| fast-device-use | search | 1/5 | 1/5 | 12.46 | 5.77 | 2 | 2 | 1,811 / 1,811 | 35.7–59.3 |
| fast-device-use | menu | 2/5 | 2/5 | 4.30 | 4.30 | 1 | 1 | 133 / 133 | 35.7–63.5 |
| fast-device-use | scroll | 5/5 | 5/5 | 1.80 | 1.80 | 1 | 1 | 875 / 875 | 33.3–64.5 |
| fast-device-use | multi | 1/5 | 0/5 | 11.74 | 2.54 | 4 | 4 | 2,378 / 2,378 | 31.4–76.6 |
| mobile-mcp | search | 3/5 | 0/5 | 6.05 | 3.16 | 14 | 11 | 6,930 / 1,260 | 31.4–116.3 |
| mobile-mcp | menu | 5/5 | 5/5 | 2.89 | 2.89 | 10 | 8 | 5,040 / 630 | 32.0–130.9 |
| mobile-mcp | scroll | 5/5 | 5/5 | 2.33 | 2.33 | 5 | 4 | 2,520 / 630 | 32.4–136.1 |
| mobile-mcp | multi | 3/5 | 0/5 | 12.27 | 2.66 | 31 | 25 | 15,750 / 2,520 | 29.3–121.4 |
| appium-mcp | search | 5/5 | 0/5 | 6.39 | 3.31 | 17 | 13 | 19,201 / 2,954 | 27.7–65.3 |
| appium-mcp | menu | 5/5 | 5/5 | 2.60 | 2.60 | 9 | 7 | 10,339 / 1,477 | 25.5–64.3 |
| appium-mcp | scroll | 5/5 | 5/5 | 2.51 | 2.51 | 5 | 4 | 5,908 / 1,477 | 25.1–67.0 |
| appium-mcp | multi | 3/5 | 0/5 | 12.54 | 2.57 | 27 | 21 | 31,017 / 5,908 | 28.3–66.2 |
| uiautomator2 | search | 2/5 | 1/5 | 6.62 | 3.31 | 19 | 17 | 25,109 / 2,954 | 26.3–107.3 |
| uiautomator2 | menu | 4/5 | 4/5 | 2.88 | 2.88 | 10 | 9 | 13,293 / 1,477 | 29.0–102.5 |
| uiautomator2 | scroll | 5/5 | 5/5 | 3.94 | 3.94 | 7 | 6 | 8,862 / 1,477 | 27.7–93.1 |
| uiautomator2 | multi | 4/5 | 0/5 | 10.39 | 2.12 | 45 | 41 | 60,557 / 5,908 | 25.5–83.7 |
| 단계마다 `adb screencap` | search | 2/5 | 0/5 | 6.51 | 3.29 | 4 | 2 | 2,954 / 2,954 | 31.9–85.1 |
| 단계마다 `adb screencap` | menu | 4/5 | 4/5 | 2.42 | 2.42 | 2 | 1 | 1,477 / 1,477 | 30.4–98.1 |
| 단계마다 `adb screencap` | scroll | 5/5 | 5/5 | 2.93 | 2.93 | 2 | 1 | 1,477 / 1,477 | 29.1–100.5 |
| 단계마다 `adb screencap` | multi | 3/5 | 0/5 | 10.22 | 2.51 | 8 | 4 | 5,908 / 5,908 | 30.1–71.4 |

단계 종류별 중앙값(초)은 다음과 같습니다.

| 방식 | 누르기 | 입력 | 스크롤 | 뒤로 |
|---|---|---|---|---|
| fast-device-use | 4.12 | 8.40 | 1.80 | 1.94 |
| mobile-mcp | 3.14 | 2.82 | 2.33 | 2.21 |
| appium-mcp | 3.53 | 2.42 | 2.51 | 1.98 |
| uiautomator2 | 3.52 | 3.51 | 3.94 | 1.70 |
| 단계마다 `adb screencap` | 2.52 | 3.90 | 2.93 | 2.43 |

fast-device-use가 앞선 항목은 도구 호출 수, 받은 이미지 토큰, 스크롤 시간입니다. 뒤진 항목은 성공 수와 누르기, 입력 시간입니다. 성공은 20회 중 9회로 가장 적었습니다. 실패한 단계는 대부분 누른 뒤 2초 안에 연속 화면이 멈추지 않아(`changed_unsettled`) 바뀌는 중인 화면을 돌려준 경우였고 결과 화면이 바뀌었는데도 바뀌지 않았다고 답한 경우(`unchanged`)도 있었습니다. 글자로 대상을 찾을 때마다 `uiautomator dump`에 2초쯤 걸렸고 입력에는 8.4초가 걸렸습니다. 같은 에뮬레이터에서 연속 화면 흐름이 끊겨 다시 띄우거나(`frame split across reads`) 5초 안에 첫 화면이 오지 않아 폴링으로 돌아간 경우도 보였습니다. 다른 도구가 단계마다 마지막 스크린샷만 모델에 보낸다고 치면 mobile-mcp(5,040)가 fast-device-use(5,197)보다 적습니다. 2026-12-30 실제 폰 측정(아래 버전 간 기록)에서는 56단계 가운데 바뀌는 중인 화면을 돌려준 단계가 0개였으므로, 에뮬레이터와 높은 부하가 결과에 영향을 주었는지는 실제 폰에서 다시 재야 판정할 수 있습니다.

`--summary`는 fast-device-use가 틀린 화면을 돌려준 단계를 도구가 한 대답에 따라 나누어 셉니다. 2% 기준으로 모든 단계를 마친 36단계 가운데 14단계가 틀린 화면이었습니다. 그중 6단계에서는 `changed_unsettled`로 화면이 아직 바뀌는 중이라고 알렸습니다. 나머지 8단계에서는 `changed`, `unchanged`, `no_baseline`으로 화면이 멈췄다고 답했습니다. `changed_unsettled`라고 답했지만 돌려준 화면이 맞았던 단계도 3개 있었습니다. 실제 폰 측정에서는 fast-device-use를 기본값과 `FAST_DEVICE_USE_ANDROID_TEXT=ocr` 두 가지로 잽니다.

#### fast-device-use에서 찾은 결함

- 부하 평균이 76.6일 때 여러 단계 작업 한 번에서 `act`가 `substring not found`로 끝났습니다. `src/fast_device_use/android.py`의 `raw.index("<?xml")`가 `uiautomator dump` 출력에 XML이 없을 때 그대로 `ValueError`를 냅니다. 재시도나 알아볼 수 있는 오류 문구가 없습니다. 이 브랜치에서 덤프 출력을 담은 `AdbError`를 내도록 고쳤고 재현 시험을 넣었습니다.
- 에뮬레이터에서 누른 뒤 바뀐 화면을 「바뀌지 않음」으로 돌려준 경우가 있었습니다(메뉴 작업에서 이미지 0장).

#### 다른 플랫폼

macOS, Windows, Linux는 측정 중이며 결과가 나오면 이 절에 같은 형식으로 넣습니다. iPhone은 측정할 예정입니다. cua-driver는 Android를 지원하지 않아 Android 비교에 넣지 않았습니다.

### 버전 간 기록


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

2026-12-29에는 부하가 높은 macOS에서 잰 탭 왕복 시간이 791ms에서 172ms로 줄었습니다. 병목이 어디였는지, 어떻게 쟀는지, 더 고칠 것이 무엇인지는 [docs/PERFORMANCE.md](PERFORMANCE.md)에 적어 두었습니다.

2차 개선에서는 창 캡처 시간이 512ms에서 102ms로 줄었습니다. 화면에서 영문 글자를 찾는 시간도 850ms에서 162ms가 되었습니다. 두 값은 번갈아 5쌍을 재서 낸 중앙값입니다.

3차 개선에서는 2026-12-30에 부하 평균이 200을 넘는 상태에서 번갈아 5쌍씩 재고 중앙값을 냈습니다. 같은 한글 대상을 다시 찾는 시간은 6,679ms에서 442ms로 줄었습니다. 창 캡처는 20쌍을 쟀는데 1,571ms에서 1,057ms가 되었습니다. 조작하고 결과를 확인할 때는 도구를 2번 불러 2,866ms가 걸렸지만 지금은 1번 부르고 1,563ms가 걸립니다.

0.3.0에서는 Android 한 단계(누르고 멈춘 결과 화면 받기, 실기 0.97초)에 드는 시간을 구간별로 나눴습니다. 화면이 멈췄다고 판단하기까지 기다리는 시간이 약 3분의 1이었습니다. 그래서 그 대기가 끝나는 시각에 바로 화면을 다시 보도록 고쳤고, 합성 장면에서 단계당 11~27ms가 줄었습니다. 입력은 기기마다 열어 둔 `adb shell` 하나로 보냅니다. `FAST_DEVICE_USE_ADB_PERSIST=0`이면 예전처럼 명령마다 새로 띄웁니다. 프레임 간격에 맞춰 대기를 줄이는 판정(`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`)도 넣었지만 기본으로는 켜지 않았습니다. 로딩 표시가 이어지면 고정 대기로 돌아가는 안전장치를 넣은 뒤에도 합성 장면 11개 중 2개와, 조정에 쓰지 않은 새 장면 6개 중 2개에서 덜 그려진 화면을 돌려주었기 때문입니다. Android에서 글자로 대상을 찾을 때(`click`의 text, `wait_for`, 입력 확인)는 기본으로 0.2.0처럼 `uiautomator dump`(실기 2.30초)를 씁니다. `FAST_DEVICE_USE_ANDROID_TEXT=ocr`로 켜면 연속 화면의 최신 프레임을 Vision OCR로 먼저 읽고, 확실할 때만 그 자리를 누릅니다. 합성 화면에서 전체 읽기는 약 80ms였습니다. 넘김까지 넣은 질의당 추정은 945~1,081ms였습니다. 글자가 없거나, 두 곳 이상에 있거나, 신뢰도가 낮거나, 어두운 막 뒤에 있거나, 획과 바탕의 대비가 3:1보다 낮으면 uiautomator로 넘깁니다. 규칙을 정한 뒤 새로 만든 합성 화면 14질의에서는 43% 흰 막 뒤 글자를 1회 잘못 눌렀습니다. 가려진 글자를 누를 수 있어 기본으로 켜지 않습니다. 폰에서 켠 것과 끈 것을 비교한 값은 아직 없습니다. macOS의 글자 찾기는 이 설정과 상관없습니다. MCP에서는 서버 설정의 `env`에 넣습니다. 이 문단의 ms 단위 개선값과 OCR 결과는 모두 합성 화면 값입니다. 폰에서 잰 0.2.0과 0.3.0 비교는 아래에 있습니다. 시간 분해, 조사, 수치는 [docs/PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md)에, 근거 자료는 [참고 문헌](../README.ko.md#참고-문헌)에 있습니다.

2026-12-30에 실제 Android 15 폰을 USB로 연결하고, 부하 평균 5~20인 Mac에서 0.2.0과 0.3.0을 번갈아 쟀습니다. 부하가 높을 때(16:31~16:43) 잰 회차는 쓰지 않았습니다.

| 항목 | 0.2.0 | 0.3.0 |
|---|---|---|
| 메일 네 단계, 다섯 번씩: 성공 | 4번 (1번은 결과 화면이 멈추기 전에 돌려줌) | 5번 |
| 메일 네 단계: 중앙값 | 3.84초 (4.42, 3.66, 3.56, 4.01) | 3.64초 (4.15, 3.82, 3.50, 3.64, 3.44) |
| 탭 이동 합계, 4회 중앙값 | 2.84초 | 2.88초 |
| 캘린더 합계, 4회 중앙값 | 2.72초 | 2.67초 |
| 게시판 목록 합계, 4회 중앙값 | 4.04초 | 4.00초 |
| 조직도 스크롤 합계, 4회 중앙값 | 3.77초 | 3.62초 |
| 네 흐름의 단계 중앙값 | 0.775초 | 0.769초 |
| 연속 화면이 끊겨 폴링이나 단발 캡처로 처리한 단계 (56단계) | 17개 | 0개 |
| 화면이 바뀌는 중에 돌려준 결과 (56단계) | 4개 | 0개 |
| 60초 되풀이 | 28.5초에 끊긴 뒤 끝까지 폴링 | 한 번 끊겼으나 바로 다시 이어져 32단계 모두 연속 화면 |
| 누르기 전달 (20쌍) | 0.119초 | 0.077초 |

한가한 컴퓨터에서는 두 판의 속도가 거의 같고, 나아진 것은 안정성입니다.

## 日本語

[README](../README.ja.md)

### ほかのツールとの比較 (2026-12-31)

この節のエミュレーターの値は README の代表値には使いません。Mac の負荷平均が 25〜136 のときにエミュレーターで測った値だからです。README の Android の表は実機で測り直した値で埋めます。測定スクリプトは [scripts/compare_android.py](../scripts/compare_android.py) で、次のコマンドで誰でも測り直せます。

```bash
python scripts/compare_android.py --serial emulator-5554 --rounds 5 --out compare-android.jsonl
python scripts/compare_android.py --summary compare-android.jsonl
```

#### 測定方法

- 機器: Android 15 エミュレーター (Pixel 7 イメージ、1080×2400、英語表示、`-gpu auto` でウィンドウなしで起動)。実機の値ではありません。実機ではアプリのインストールが要らないツールだけを測り直し、別に載せます。
- ホスト: Apple Silicon の Mac。測定中はほかの作業も動いており、負荷平均は 25.1〜136.1 でした。回ごとの負荷平均を結果ファイルに記録し、負荷の高かった回も除いていません。
- 作業は設定アプリだけで行います。作業の前に毎回設定アプリを強制終了して開き直します (時間外)。
  - 検索: 「Search settings」をタップし、`battery` を入力します。appium-mcp のキー操作ツールには Android の Enter キーがないため、どのツールでも Enter は押していません。結果は入力中に表示されます。
  - メニュー: 「Battery」をタップします。
  - スクロール: 最初の一覧を 1 回下へ送ります。座標を受け取るツールはすべて同じ 900 ピクセルのドラッグを使います。
  - 複数手順: 「Apps」、「Default apps」を順にタップし、戻るを 2 回行います。
- 順序: 1 回の中で 5 つの方法を順に回し、開始する方法を回ごとに 1 つずつずらしました。方法ごとに 5 回、作業 20 回です。
- 終わりの基準: 操作のあと止まった結果画面を受け取るまでです。
  - fast-device-use は `act` に `observe=true` を付け、1 回の呼び出しで止まった画面を受け取ります。
  - 結果画面を待たないツールは、そのツールのスクリーンショット呼び出しを繰り返し、操作前の画面と違い、かつ 0.35 秒変わらない画面を受け取った時点で終わります。0.35 秒は fast-device-use が Android で使う静止判定の時間です。この呼び出しと画像はすべて数えます。
  - 手順ごとに screencap を撮る方法は、Anthropic の computer use の例 (`computer_use_demo` の `_screenshot_delay = 2.0`) にならい、操作のあと 2 秒待って 1 枚撮ります。
- 対象の探し方: 各ツールの文書が勧める方法で文字から探してタップします。screencap の方法では、モデルがスクリーンショットを見て座標を選ぶとみなし、座標は時間外に uiautomator で求めて渡します。
- 判定 (時間外): 各手順の 1.5 秒後に同じツールで画面をもう一度取り、返された画面と比べます。1/4 サイズのグレースケールでステータスバーを除き、明るさの差が 18 を超える画素の割合を数えます。2% 以上か、期待した文字が画面になければ失敗です。0.4% 基準の成功数も載せます。遅れて表示されるアイコンや検索結果のために、どのツールでも 0.6〜1.1% の差が出たためです。
- 画像トークン: Anthropic の文書の計算式 (長辺 1568 ピクセルか約 115 万画素を超える画像を縮小したうえで 幅×高さ÷750) で推定しました。モデルは呼んでいないため、モデルの応答時間は含みません。
- 画面はメモリ上でだけ比べ、ファイルには残していません。

#### ツールと設定

| 方法 | バージョン | ライセンス | 使った設定 | 機器に置くもの |
|---|---|---|---|---|
| fast-device-use | 0.3.0 (公開インストーラー) | MIT | MCP `act` (`observe=true`)、対象は `element` で指定、`FAST_DEVICE_USE_AUTO_UPDATE=0` | なし (`screenrecord` と `uiautomator` を adb で実行) |
| mobile-mcp | 1.0.25 (mobilecli 1.0.32) | Apache-2.0 | 既定の設定。`mobile_list_elements_on_screen` の ref でタップし、`mobile_take_screenshot` (長辺 1024) で確認。`MOBILEMCP_DISABLE_TELEMETRY=1`、`DO_NOT_TRACK=1` | `/data/local/tmp/mobilecli.dex` を `app_process` で実行 (アプリのインストールなし) |
| appium-mcp | 3.27.0 (UiAutomator2 ドライバー 10.13.4) | Apache-2.0 | 同梱ドライバー、`-android uiautomator` ロケーター、`appium_gesture`。判定用のスクリーンショットは `returnRawBase64=true` で取得 | アプリ 3 つをインストール (`io.appium.settings`、`io.appium.uiautomator2.server`、`.test`) |
| uiautomator2 | 3.17.0 | MIT | Python ライブラリの既定値。`d(text=...).click()`、`d.screenshot()` | `/data/local/tmp/u2.apk` を `app_process` で実行 (アプリのインストールなし) |
| 手順ごとに `adb screencap` | adb 1.0.41 | 該当なし | `adb shell input` で操作し、2 秒後に `adb exec-out screencap -p` | なし |

ライセンスは各パッケージのメタデータで確認しました。4 つのツールのライセンスとリポジトリの文書に、ベンチマークの公開を禁じる条項はありませんでした。ログインや有料キーが必要な機能 (mobile-mcp のリモート機器、appium-mcp の AI ビジョン検索) は使っていません。appium-mcp の文書はスクリーンショットをファイルにだけ保存するよう勧めており、それに従うモデルは画像ではなくページソースの文字を読みます。そのため結果表の appium-mcp の画像の値は、判定のために取った画面の量です。

#### Android エミュレーターの結果

時間は全手順を終えた回の中央値です (成功と失敗の両方を含みます)。画像トークンは、受け取った画像をすべて数えた値と、手順ごとに最後の 1 枚だけを数えた値を併記しました。

| 方法 | 作業 | 成功 (2% 基準) | 成功 (0.4% 基準) | 作業時間の中央値 (秒) | 手順時間の中央値 (秒) | ツール呼び出し | 画像数 | 画像トークン (すべて / 手順ごとの最後) | 負荷平均 |
|---|---|---|---|---|---|---|---|---|---|
| fast-device-use | search | 1/5 | 1/5 | 12.46 | 5.77 | 2 | 2 | 1,811 / 1,811 | 35.7–59.3 |
| fast-device-use | menu | 2/5 | 2/5 | 4.30 | 4.30 | 1 | 1 | 133 / 133 | 35.7–63.5 |
| fast-device-use | scroll | 5/5 | 5/5 | 1.80 | 1.80 | 1 | 1 | 875 / 875 | 33.3–64.5 |
| fast-device-use | multi | 1/5 | 0/5 | 11.74 | 2.54 | 4 | 4 | 2,378 / 2,378 | 31.4–76.6 |
| mobile-mcp | search | 3/5 | 0/5 | 6.05 | 3.16 | 14 | 11 | 6,930 / 1,260 | 31.4–116.3 |
| mobile-mcp | menu | 5/5 | 5/5 | 2.89 | 2.89 | 10 | 8 | 5,040 / 630 | 32.0–130.9 |
| mobile-mcp | scroll | 5/5 | 5/5 | 2.33 | 2.33 | 5 | 4 | 2,520 / 630 | 32.4–136.1 |
| mobile-mcp | multi | 3/5 | 0/5 | 12.27 | 2.66 | 31 | 25 | 15,750 / 2,520 | 29.3–121.4 |
| appium-mcp | search | 5/5 | 0/5 | 6.39 | 3.31 | 17 | 13 | 19,201 / 2,954 | 27.7–65.3 |
| appium-mcp | menu | 5/5 | 5/5 | 2.60 | 2.60 | 9 | 7 | 10,339 / 1,477 | 25.5–64.3 |
| appium-mcp | scroll | 5/5 | 5/5 | 2.51 | 2.51 | 5 | 4 | 5,908 / 1,477 | 25.1–67.0 |
| appium-mcp | multi | 3/5 | 0/5 | 12.54 | 2.57 | 27 | 21 | 31,017 / 5,908 | 28.3–66.2 |
| uiautomator2 | search | 2/5 | 1/5 | 6.62 | 3.31 | 19 | 17 | 25,109 / 2,954 | 26.3–107.3 |
| uiautomator2 | menu | 4/5 | 4/5 | 2.88 | 2.88 | 10 | 9 | 13,293 / 1,477 | 29.0–102.5 |
| uiautomator2 | scroll | 5/5 | 5/5 | 3.94 | 3.94 | 7 | 6 | 8,862 / 1,477 | 27.7–93.1 |
| uiautomator2 | multi | 4/5 | 0/5 | 10.39 | 2.12 | 45 | 41 | 60,557 / 5,908 | 25.5–83.7 |
| 手順ごとに `adb screencap` | search | 2/5 | 0/5 | 6.51 | 3.29 | 4 | 2 | 2,954 / 2,954 | 31.9–85.1 |
| 手順ごとに `adb screencap` | menu | 4/5 | 4/5 | 2.42 | 2.42 | 2 | 1 | 1,477 / 1,477 | 30.4–98.1 |
| 手順ごとに `adb screencap` | scroll | 5/5 | 5/5 | 2.93 | 2.93 | 2 | 1 | 1,477 / 1,477 | 29.1–100.5 |
| 手順ごとに `adb screencap` | multi | 3/5 | 0/5 | 10.22 | 2.51 | 8 | 4 | 5,908 / 5,908 | 30.1–71.4 |

手順の種類ごとの中央値 (秒) です。

| 方法 | タップ | 入力 | スクロール | 戻る |
|---|---|---|---|---|
| fast-device-use | 4.12 | 8.40 | 1.80 | 1.94 |
| mobile-mcp | 3.14 | 2.82 | 2.33 | 2.21 |
| appium-mcp | 3.53 | 2.42 | 2.51 | 1.98 |
| uiautomator2 | 3.52 | 3.51 | 3.94 | 1.70 |
| 手順ごとに `adb screencap` | 2.52 | 3.90 | 2.93 | 2.43 |

fast-device-use が上回ったのは、ツール呼び出し数、受け取った画像トークン、スクロール時間です。下回ったのは成功数、タップと入力の時間で、成功は 20 回中 9 回と最も少なくなりました。失敗した手順の多くは、タップのあと 2 秒以内に連続画面が止まらず (`changed_unsettled`)、変化中の画面を返したものです。画面が変わったのに変わっていないと答えたもの (`unchanged`) もありました。文字で対象を探すたびに `uiautomator dump` に約 2 秒かかり、入力には 8.4 秒かかりました。同じエミュレーターでは、連続画面が切れて起動し直したもの (`frame split across reads`) や、5 秒以内に最初の画面が来ずポーリングに戻ったものも見られました。ほかのツールが手順ごとに最後のスクリーンショットだけをモデルに送るとすれば、mobile-mcp (5,040) は fast-device-use (5,197) より少なくなります。2026-12-30 の実機測定 (下のバージョン間の記録) では 56 手順のうち変化中の画面を返した手順は 0 でした。エミュレーターと高い負荷が結果に影響したかどうかは、実機で測り直して判断します。

`--summary` は、fast-device-use が誤った画面を返した手順を、ツールの答えによって分けて数えます。2% 基準では、すべての手順を終えた 36 手順のうち 14 手順が誤った画面でした。そのうち 6 手順では `changed_unsettled` で画面がまだ変化中だと知らせました。残りの 8 手順では `changed`、`unchanged`、`no_baseline` で画面が止まったと答えました。`changed_unsettled` と答えたのに返した画面が正しかった手順も 3 つありました。実機の測定では fast-device-use を既定値と `FAST_DEVICE_USE_ANDROID_TEXT=ocr` の 2 通りで測ります。

#### fast-device-use で見つかった欠陥

- 負荷平均 76.6 のとき、複数手順の作業 1 回で `act` が `substring not found` で終わりました。`src/fast_device_use/android.py` の `raw.index("<?xml")` が、`uiautomator dump` の出力に XML がないとそのまま `ValueError` を出します。再試行も、わかりやすいエラー文もありません。このブランチでダンプの出力を含む `AdbError` を出すように直し、再現テストを加えました。
- エミュレーターで、タップのあと変わった画面を「変化なし」と返したことがありました (メニュー作業で画像 0 枚)。

#### ほかのプラットフォーム

macOS、Windows、Linux は測定中で、結果が出たらこの節に同じ形式で入れます。iPhone は測定する予定です。cua-driver は Android に対応していないため、Android の比較には入れていません。

### バージョン間の記録


以下は 2026-12-28 に Apple M1 の macOS で測定した値です。モデルの応答時間は含まれていません。

| 項目 | 改善前 | 改善後 |
|---|---|---|
| トーストの読み取り（10 回の中央値） | 986 ms | 127 ms |
| オートコンプリートの選択 | 1,878 ms | 598 ms |
| 時間制限ボタンを押す | 1,371 ms | 406 ms |
| 時間制限ボタンの取り逃し（10 回中） | 5 回 | 0 回 |
| モデルに送る画像トークン（推定） | 35,154 | 2,852 |
| モデル呼び出し回数 | 5 回 | 2 回 |
| 画面変化の検出（スクリーンショット反復 → ストリーム） | 280 ms | 28 ms |

2026-12-29 には、高負荷の macOS でのタップの往復時間が 791 ms から 172 ms に縮まりました。どこがボトルネックだったか、どう測ったか、ほかに何を改善できるかは [docs/PERFORMANCE.md](PERFORMANCE.md)（韓国語、英語の要約付き）にまとめています。

2 回目の改善で、ウィンドウのキャプチャは 512ms から 102ms に、画面上の英単語を探す時間は 850ms から 162ms になりました。どちらも交互に 5 組測定した中央値です。

3 回目の改善は 2026-12-30 に、負荷平均が 200 を超える状態で交互に 5 組ずつ測り、中央値を取りました。同じ韓国語の対象をもう一度探す時間は 6,679ms から 442ms になりました。ウィンドウのキャプチャは 20 組測定して 1,571ms から 1,057ms です。操作して結果を確認するには、以前はツールを 2 回呼び出して 2,866ms かかっていましたが、今は 1 回の呼び出しで 1,563ms です。

0.3.0 では、Android の 1 ステップ（タップして、落ち着いた結果画面を受け取るまで。実機で 0.97 秒）にかかる時間を区間ごとに分けました。画面が止まったと判断するまでの待ちが約 3 分の 1 を占めていました。そこで、その待ちが終わる時刻にすぐ判定し直すようにし、合成画面では 1 ステップあたり 11〜27ms 短くなりました。入力は端末ごとに開いたままの `adb shell` 1 本で送ります。`FAST_DEVICE_USE_ADB_PERSIST=0` にすると従来どおりコマンドごとに起動します。フレーム間隔に合わせて待ちを縮める判定（`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`）も入れましたが、既定では無効です。読み込み表示が続くときは固定の待ちに戻る安全装置を入れた後も、合成画面 11 種のうち 2 種と、調整に使っていない新しい画面 6 種のうち 2 種で描画途中の画面を返したためです。Android で文字から対象を探すとき（`click` の text、`wait_for`、入力の確認）は、既定では 0.2.0 と同じく `uiautomator dump`（実機で 2.30 秒）を使います。`FAST_DEVICE_USE_ANDROID_TEXT=ocr` で有効にすると、連続画面の最新フレームを Vision OCR で先に読み、確実なときだけその位置をタップします。合成画面での全体の読み取りは約 80 ms でした。引き継ぎを含めた 1 クエリあたりの見積もりは 945〜1,081 ms でした。文字がない、2 か所以上にある、信頼度が低い、暗い幕の後ろにある、線と背景のコントラストが 3:1 未満のときは uiautomator に回します。規則を決めた後に新しく作った合成画面の 14 クエリでは、43% の白い幕の後ろの文字を 1 回誤ってタップしました。覆われた文字をタップしうるため、既定では有効にしません。実機で有効と無効を比べた値はまだありません。macOS の文字探しはこの設定に関係しません。MCP ではサーバー設定の `env` に入れます。この段落の ms 単位の改善値と OCR の結果はすべて合成画面の値です。実機で 0.2.0 と 0.3.0 を比べた値は下にあります。区間の内訳、調査、数値は [docs/PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md)（韓国語）に、根拠資料は[参考文献](../README.ja.md#参考文献)にあります。

2026-12-30 に、実機の Android 15 を USB でつなぎ、負荷平均 5〜20 の Mac で 0.2.0 と 0.3.0 を交互に測りました。負荷が高いとき（16:31〜16:43）に測った回は使っていません。

| 項目 | 0.2.0 | 0.3.0 |
|---|---|---|
| メール 4 ステップ、5 回ずつ：成功 | 4 回（1 回は結果画面が止まる前に返した） | 5 回 |
| メール 4 ステップ：中央値 | 3.84 秒（4.42、3.66、3.56、4.01） | 3.64 秒（4.15、3.82、3.50、3.64、3.44） |
| タブ移動の合計、4 回の中央値 | 2.84 秒 | 2.88 秒 |
| カレンダーの合計、4 回の中央値 | 2.72 秒 | 2.67 秒 |
| 掲示板一覧の合計、4 回の中央値 | 4.04 秒 | 4.00 秒 |
| 組織図スクロールの合計、4 回の中央値 | 3.77 秒 | 3.62 秒 |
| 4 つの流れのステップ中央値 | 0.775 秒 | 0.769 秒 |
| 連続画面が切れてポーリングや単発キャプチャーで処理したステップ（56 ステップ） | 17 | 0 |
| 画面が変わっている途中に返した結果（56 ステップ） | 4 | 0 |
| 60 秒の繰り返し | 28.5 秒で切れ、最後までポーリング | 1 回切れたがすぐにつながり直し、32 ステップすべて連続画面 |
| タップの伝達（20 組） | 0.119 秒 | 0.077 秒 |

負荷の低いコンピューターでは 2 つの版の速度はほぼ同じで、良くなったのは安定性です。

## 简体中文

[README](../README.zh-CN.md)

### 与其他工具的对比 (2026-12-31)

本节的模拟器数值不作为 README 的代表值，因为它们是在 Mac 负载平均为 25～136 时于模拟器上测得的。README 的 Android 表将填入在真机上重新测得的数值。测量脚本是 [scripts/compare_android.py](../scripts/compare_android.py)，任何人都可以用下面的命令重新测量。

```bash
python scripts/compare_android.py --serial emulator-5554 --rounds 5 --out compare-android.jsonl
python scripts/compare_android.py --summary compare-android.jsonl
```

#### 测量方法

- 设备：Android 15 模拟器（Pixel 7 镜像，1080×2400，英文界面，以 `-gpu auto` 无窗口启动）。不是真机数值。真机上只重新测量无需安装应用的工具，并另行列出。
- 主机：Apple Silicon Mac。测量期间还有其他任务在运行，负载平均为 25.1～136.1。每轮的负载平均都记录在结果文件中，负载高的轮次也没有剔除。
- 任务只在设置应用中进行。每个任务前都强制停止并重新打开设置应用（不计时）。
  - 搜索：点击「Search settings」，输入 `battery`。appium-mcp 的按键工具没有 Android 的 Enter 键，因此所有工具都不按 Enter。输入过程中结果就会出现。
  - 菜单：点击「Battery」。
  - 滚动：把第一个列表向下滚动一次。接受坐标的工具都使用同样的 900 像素拖动。
  - 多步：依次点击「Apps」「Default apps」，再返回两次。
- 顺序：每轮依次运行 5 种方式，每轮的起始方式向后移一位。每种方式 5 轮，共 20 次任务。
- 一步的结束：收到操作后已静止的结果画面时。
  - fast-device-use 给 `act` 加上 `observe=true`，一次调用即可拿到静止的画面。
  - 不等待结果的工具反复调用它自己的截图，直到画面与操作前不同且 0.35 秒内没有变化。0.35 秒是 fast-device-use 在 Android 上使用的静止判定时间。这些调用和图像全部计入。
  - 每步截图的方式按照 Anthropic computer use 示例（`computer_use_demo` 中的 `_screenshot_delay = 2.0`），操作后等待 2 秒再截一张。
- 查找目标：按各工具文档推荐的方法，按文字查找后点击。screencap 方式假定模型看截图选择坐标，坐标在计时之外用 uiautomator 求得。
- 判定（不计时）：每步 1.5 秒后用同一工具再取一次画面，与返回的画面比较。在 1/4 大小的灰度图中去掉状态栏，统计亮度差超过 18 的像素比例。达到 2% 或画面上没有预期文字即为失败。同时列出按 0.4% 统计的成功次数，因为延迟加载的图标和搜索结果在所有工具上都造成了 0.6～1.1% 的差异。
- 图像 token：按 Anthropic 文档的公式估算（长边超过 1568 像素或约 115 万像素的图像先缩小，再按 宽×高÷750 计算）。没有调用模型，因此不含模型响应时间。
- 画面只在内存中比较，没有写入文件。

#### 工具与设置

| 方式 | 版本 | 许可证 | 使用的设置 | 在设备上放置的内容 |
|---|---|---|---|---|
| fast-device-use | 0.3.0（公开安装包） | MIT | MCP `act`（`observe=true`），目标用 `element` 查找，`FAST_DEVICE_USE_AUTO_UPDATE=0` | 无（通过 adb 运行 `screenrecord` 和 `uiautomator`） |
| mobile-mcp | 1.0.25（mobilecli 1.0.32） | Apache-2.0 | 默认设置。用 `mobile_list_elements_on_screen` 的 ref 点击，用 `mobile_take_screenshot`（长边 1024）确认。`MOBILEMCP_DISABLE_TELEMETRY=1`、`DO_NOT_TRACK=1` | 用 `app_process` 运行 `/data/local/tmp/mobilecli.dex`（不安装应用） |
| appium-mcp | 3.27.0（UiAutomator2 驱动 10.13.4） | Apache-2.0 | 内置驱动、`-android uiautomator` 定位器、`appium_gesture`。判定用截图通过 `returnRawBase64=true` 获取 | 安装 3 个应用（`io.appium.settings`、`io.appium.uiautomator2.server`、`.test`） |
| uiautomator2 | 3.17.0 | MIT | Python 库默认值，`d(text=...).click()`、`d.screenshot()` | 用 `app_process` 运行 `/data/local/tmp/u2.apk`（不安装应用） |
| 每步 `adb screencap` | adb 1.0.41 | 不适用 | 用 `adb shell input` 操作，2 秒后 `adb exec-out screencap -p` | 无 |

许可证从各软件包的元数据中确认。4 个工具的许可证和仓库文档中都没有禁止公开基准测试的条款。需要登录或付费密钥的功能（mobile-mcp 远程设备、appium-mcp 的 AI 视觉查找）没有使用。appium-mcp 文档建议只把截图保存到文件，遵循这一设置的模型读取的是页面源码文字而不是图像，因此结果表中 appium-mcp 的图像数值是为判定而获取的画面量。

#### Android 模拟器结果

时间是完成全部步骤的轮次的中位数（成功和失败都计入）。图像 token 同时列出收到的全部图像和每步只算最后一张的数值。

| 方式 | 任务 | 成功（2% 标准） | 成功（0.4% 标准） | 任务时间中位数（秒） | 单步时间中位数（秒） | 工具调用 | 图像数 | 图像 token（全部 / 每步最后一张） | 负载平均 |
|---|---|---|---|---|---|---|---|---|---|
| fast-device-use | search | 1/5 | 1/5 | 12.46 | 5.77 | 2 | 2 | 1,811 / 1,811 | 35.7–59.3 |
| fast-device-use | menu | 2/5 | 2/5 | 4.30 | 4.30 | 1 | 1 | 133 / 133 | 35.7–63.5 |
| fast-device-use | scroll | 5/5 | 5/5 | 1.80 | 1.80 | 1 | 1 | 875 / 875 | 33.3–64.5 |
| fast-device-use | multi | 1/5 | 0/5 | 11.74 | 2.54 | 4 | 4 | 2,378 / 2,378 | 31.4–76.6 |
| mobile-mcp | search | 3/5 | 0/5 | 6.05 | 3.16 | 14 | 11 | 6,930 / 1,260 | 31.4–116.3 |
| mobile-mcp | menu | 5/5 | 5/5 | 2.89 | 2.89 | 10 | 8 | 5,040 / 630 | 32.0–130.9 |
| mobile-mcp | scroll | 5/5 | 5/5 | 2.33 | 2.33 | 5 | 4 | 2,520 / 630 | 32.4–136.1 |
| mobile-mcp | multi | 3/5 | 0/5 | 12.27 | 2.66 | 31 | 25 | 15,750 / 2,520 | 29.3–121.4 |
| appium-mcp | search | 5/5 | 0/5 | 6.39 | 3.31 | 17 | 13 | 19,201 / 2,954 | 27.7–65.3 |
| appium-mcp | menu | 5/5 | 5/5 | 2.60 | 2.60 | 9 | 7 | 10,339 / 1,477 | 25.5–64.3 |
| appium-mcp | scroll | 5/5 | 5/5 | 2.51 | 2.51 | 5 | 4 | 5,908 / 1,477 | 25.1–67.0 |
| appium-mcp | multi | 3/5 | 0/5 | 12.54 | 2.57 | 27 | 21 | 31,017 / 5,908 | 28.3–66.2 |
| uiautomator2 | search | 2/5 | 1/5 | 6.62 | 3.31 | 19 | 17 | 25,109 / 2,954 | 26.3–107.3 |
| uiautomator2 | menu | 4/5 | 4/5 | 2.88 | 2.88 | 10 | 9 | 13,293 / 1,477 | 29.0–102.5 |
| uiautomator2 | scroll | 5/5 | 5/5 | 3.94 | 3.94 | 7 | 6 | 8,862 / 1,477 | 27.7–93.1 |
| uiautomator2 | multi | 4/5 | 0/5 | 10.39 | 2.12 | 45 | 41 | 60,557 / 5,908 | 25.5–83.7 |
| 每步 `adb screencap` | search | 2/5 | 0/5 | 6.51 | 3.29 | 4 | 2 | 2,954 / 2,954 | 31.9–85.1 |
| 每步 `adb screencap` | menu | 4/5 | 4/5 | 2.42 | 2.42 | 2 | 1 | 1,477 / 1,477 | 30.4–98.1 |
| 每步 `adb screencap` | scroll | 5/5 | 5/5 | 2.93 | 2.93 | 2 | 1 | 1,477 / 1,477 | 29.1–100.5 |
| 每步 `adb screencap` | multi | 3/5 | 0/5 | 10.22 | 2.51 | 8 | 4 | 5,908 / 5,908 | 30.1–71.4 |

按步骤类型的中位数（秒）：

| 方式 | 点击 | 输入 | 滚动 | 返回 |
|---|---|---|---|---|
| fast-device-use | 4.12 | 8.40 | 1.80 | 1.94 |
| mobile-mcp | 3.14 | 2.82 | 2.33 | 2.21 |
| appium-mcp | 3.53 | 2.42 | 2.51 | 1.98 |
| uiautomator2 | 3.52 | 3.51 | 3.94 | 1.70 |
| 每步 `adb screencap` | 2.52 | 3.90 | 2.93 | 2.43 |

fast-device-use 领先的项目是工具调用次数、收到的图像 token 和滚动时间。落后的项目是成功次数以及点击和输入时间，成功 20 次中只有 9 次，为最少。失败的步骤大多是点击后 2 秒内连续画面没有静止（`changed_unsettled`），返回了仍在变化的画面；也有画面已经变化却回答没有变化的情况（`unchanged`）。每次按文字查找目标，`uiautomator dump` 都要约 2 秒，输入需要 8.4 秒。在同一模拟器上还出现了连续画面中断后重启（`frame split across reads`），以及 5 秒内没有收到第一帧而退回轮询的情况。如果其他工具每步只把最后一张截图发给模型，mobile-mcp（5,040）会少于 fast-device-use（5,197）。在 2026-12-30 的真机测量（见下方版本间记录）中，56 步里返回变化中画面的步骤为 0，因此模拟器和高负载是否影响了这些结果，只有在真机上重新测量才能判断。

`--summary` 会按工具的回答把 fast-device-use 返回错误画面的步骤分开统计。按 2% 标准，在完成全部步骤的 36 步中有 14 步返回了错误画面。其中 6 步回答 `changed_unsettled`，表示画面仍在变化；其余 8 步回答 `changed`、`unchanged` 或 `no_baseline`，表示画面已经静止。另有 3 步回答了 `changed_unsettled`，但返回的画面是正确的。真机测量时 fast-device-use 将以默认值和 `FAST_DEVICE_USE_ANDROID_TEXT=ocr` 两种方式各测一次。

#### 在 fast-device-use 中发现的缺陷

- 负载平均 76.6 时，多步任务中有一次 `act` 以 `substring not found` 结束。`src/fast_device_use/android.py` 中的 `raw.index("<?xml")` 在 `uiautomator dump` 输出里没有 XML 时直接抛出 `ValueError`，既没有重试，也没有易懂的错误信息。本分支已改为抛出带有 dump 输出的 `AdbError`，并加入了回归测试。
- 在模拟器上，点击后已经变化的画面曾被报告为“无变化”（菜单任务中图像为 0 张）。

#### 其他平台

macOS、Windows、Linux 正在测量，结果出来后会以同样的格式放入本节。iPhone 计划测量。cua-driver 不支持 Android，因此没有放入 Android 对比。

### 版本间记录


下面是 2026-12-28 在运行 macOS 的 Apple M1 上测得的数据，不包含模型的响应时间。

| 项目 | 改进前 | 改进后 |
|---|---|---|
| 读取提示消息（10 次中位数） | 986 ms | 127 ms |
| 选择自动补全项 | 1,878 ms | 598 ms |
| 点击限时按钮 | 1,371 ms | 406 ms |
| 漏点限时按钮（10 次中） | 5 次 | 0 次 |
| 发给模型的图像 token（估算） | 35,154 | 2,852 |
| 模型调用次数 | 5 次 | 2 次 |
| 画面变化检测（循环截图 → 视频流） | 280 ms | 28 ms |

2026-12-29，在高负载的 macOS 上，点击的往返时间从 791 ms 降到了 172 ms。瓶颈在哪里、怎么测的、还有哪些可以改进，都写在 [docs/PERFORMANCE.md](PERFORMANCE.md) 里（韩文，附英文摘要）。

第二轮改进把窗口截图时间从 512ms 降到 102ms，在画面上查找英文单词的时间从 850ms 降到 162ms。两个数字都是交替测量 5 组后取的中位数。

第三轮改进是在 2026-12-30、平均负载超过 200 的情况下测的，交替测量 5 组取中位数。再次查找同一个韩文目标的时间从 6,679ms 降到 442ms。窗口截图测了 20 组，从 1,571ms 降到 1,057ms。执行操作再确认结果，原来要调用 2 次工具、耗时 2,866ms，现在调用 1 次、耗时 1,563ms。

在 0.3.0 中，我们把 Android 的一步（点击后拿到已稳定的结果画面，真机上 0.97 秒）按阶段拆开计时。判断画面已经停下之前的等待约占三分之一。因此现在在这段等待结束的时刻立即重新判断，合成画面中每步少用 11–27ms。输入通过每台设备保持打开的一个 `adb shell` 发送；设置 `FAST_DEVICE_USE_ADB_PERSIST=0` 时和以前一样每条命令新开一个。按帧间隔缩短等待的判定（`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`）也已加入，但默认关闭。原因是加入“加载指示持续时退回固定等待”的安全措施后，它仍在 11 个合成场景中的 2 个、以及未用于调参的 6 个新场景中的 2 个里返回了尚未画完的画面。在 Android 上按文字找目标时（`click` 的 text、`wait_for`、输入确认），默认与 0.2.0 相同，使用 `uiautomator dump`（真机 2.30 秒）。设置 `FAST_DEVICE_USE_ANDROID_TEXT=ocr` 后，会先用 Vision OCR 读取连续画面的最新一帧，只有确定时才点击该位置。在合成画面上，整屏读取约 80 ms。包含转交在内，每次查询的估算为 945～1,081 ms。文字不存在、出现在两处以上、置信度低、位于暗色遮罩之后，或笔画与背景的对比度低于 3:1 时，交给 uiautomator。规则确定后新做的合成画面 14 次查询中，有 1 次误点了 43% 白色遮罩后的文字。由于可能点到被遮住的文字，默认不开启。尚无在手机上比较开启与关闭的数据。macOS 的文字查找与此设置无关。MCP 下请写在服务器配置的 `env` 中。本段以 ms 计的改进值和 OCR 结果都是合成画面的值。在手机上对比 0.2.0 与 0.3.0 的结果见下文。阶段拆分、调研和数据见 [docs/PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md)（韩文），依据资料见[参考文献](../README.zh-CN.md#参考文献)。

2026-12-30，在通过 USB 连接的 Android 15 真机上，于负载均值 5～20 的 Mac 上交替运行 0.2.0 和 0.3.0。负载高时（16:31～16:43）测的轮次不计入。

| 项目 | 0.2.0 | 0.3.0 |
|---|---|---|
| 邮件 4 步，各 5 次：成功 | 4 次（1 次在结果画面停稳前返回） | 5 次 |
| 邮件 4 步：中位数 | 3.84 秒（4.42、3.66、3.56、4.01） | 3.64 秒（4.15、3.82、3.50、3.64、3.44） |
| 切换标签页合计，4 次中位数 | 2.84 秒 | 2.88 秒 |
| 日历合计，4 次中位数 | 2.72 秒 | 2.67 秒 |
| 公告板列表合计，4 次中位数 | 4.04 秒 | 4.00 秒 |
| 组织架构图滚动合计，4 次中位数 | 3.77 秒 | 3.62 秒 |
| 4 个流程的单步中位数 | 0.775 秒 | 0.769 秒 |
| 因连续画面中断而改用轮询或单次截图的步骤（56 步） | 17 | 0 |
| 在画面变化途中返回的结果（56 步） | 4 | 0 |
| 60 秒重复操作 | 28.5 秒中断后一直轮询 | 中断 1 次后立即恢复，32 步全部使用连续画面 |
| 点击传递（20 对） | 0.119 秒 | 0.077 秒 |

在空闲的电脑上两个版本速度基本相同，改进在于稳定性。
