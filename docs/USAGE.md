# Engine API, MCP tools and tests / 엔진 API, MCP 도구, 시험 / エンジン API、MCP ツール、テスト / 引擎 API、MCP 工具与测试

[English](#english) | [한국어](#한국어) | [日本語](#日本語) | [简体中文](#简体中文)

## English

[README](../README.md)

### Changes in 0.2.0

> **Heads-up: the default of `include_ax` in `observe` changed from `true` to `false`.** Call `observe(include_ax=true)` when you need the accessibility tree. `click` with `element`/`text`, `wait_for` and typing checks still read it when they need it.

- MCP `observe`, `act(observe=true)`, `wait_for` and scenarios share one relay per target and only receive frames when the screen changes. On macOS, Android devices use a continuous screen from `screenrecord` H.264.
- Homebrew installs a bottle, so Xcode is no longer needed. The install scripts check the supported versions before downloading. The Homebrew install also needs macOS 15.0 or later.
- Numbers and conditions measured on a real Android 15 device are at the end of [MCP tools](#mcp-tools). The polling path, used by Android devices that cannot run the continuous screen, was slower than 0.1.2.

### Engine API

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

### MCP tools

```bash
claude mcp add fast-device-use -- fast-device-use mcp
```

The `agent_task` tool, where a model makes the decisions, and voice input need a source install or extra tools. Everything else works with the installed program.

The tools are `status`, `list_targets`, `observe`, `act`, `stop`, `resume`, `run_scenario` and the voice tools. Windows and Linux don't have an accessibility tree or OCR yet, so the agent has to click by coordinates there, and `cmd` in a key combination becomes `ctrl`.

How `observe` and `act` see the screen (since 0.2.0):

- Each target gets one relay that keeps running and hands over a frame only when the screen changes: the ScreenCaptureKit stream for Mac windows. On macOS, Android uses a continuous screen: the H.264 output of the device's `screenrecord`, decoded with VideoToolbox, without installing an app on the device or writing the screen to a file. Devices without it, and Windows and Linux, use a polling capture (`FAST_DEVICE_USE_ANDROID_STREAM=0` makes Android poll too). `observe`, `act(observe=true)`, `wait_for`, scenarios and `agent_task` share it, and return the latest frame and the changed region.
- `act(observe=true)` uses only frames captured after the action finished. When the screen changes it waits until it stops changing; when it does not change within `settle_timeout` seconds (default 2) it answers `changed_after_action: false`.
- The accessibility tree and OCR are read only when asked for (`observe(include_ax=true)`, which defaulted to `true` up to 0.1.2 and to `false` from 0.2.0) or when a target is found by name or text (`click` with `element`/`text`, `wait_for`, typing checks).
- Android `type` replaces the focused field with the on-device agent (ACTION_SET_TEXT), which handles Korean and emoji. If the agent finds no editable focused field, or the app refuses the action (some web views and custom-drawn fields), nothing has been typed yet, so the whole text is pasted once at the cursor instead. If the field still cannot be read afterwards, the result is reported as unchecked. A small helper shipped in the package (`fdu_paste.dex`, source in `native/android/FduPaste.java`) is copied to `/data/local/tmp` on the device and started with `app_process` under the shell user. It saves the current clipboard, puts the text on the clipboard, sends the paste key, and puts the original back once the app has handled the key. If the clipboard was empty, it is cleared. If the original cannot be read, it cannot be put back and the clipboard is cleared; if putting it back fails, a warning says the typed text may still be on the clipboard. Content the shell user cannot set again, such as images or file links from other apps, may also not come back. Single-line fields turn pasted line breaks into spaces, so the typing check compares line breaks as spaces. Pasting does not press Enter; send search or submit with `key`. If the helper stops answering, the text is not sent again, so it cannot go in twice, and an error is returned. The copied helper is deleted when the program exits. Mixed Korean and English, quotes and shell special characters, emoji and line breaks were checked in the Settings search box of a real Android 15 phone.
- If the relay fails or disconnects, the call falls back to a single capture and says so in `relay: {"used": false, "reason": ...}`. An unused relay stops after 60 seconds (`FAST_DEVICE_USE_RELAY_IDLE_S`); `FAST_DEVICE_USE_RELAY=0` turns it off.
- When the Android continuous screen breaks, the same relay starts it again. More than 3 breaks within 60 seconds switch it to polling. `observe` reports the count and the last reason in `relay.restarts` and `relay.last_break`.
- On macOS, Windows and Linux (X11), action effects are on by default: an AI cursor that moves to the point it presses, colours flowing around the border of the window being operated, and a light that dims that window except around the cursor (it darkens a little more and a coloured ring appears when it presses). The default colours are mint; `FAST_DEVICE_USE_FX_COLORS` (comma-separated hex colours for the border, e.g. `#08a7bf,#4fe3cf,#a5f0e2,#3aa8f0`) and `FAST_DEVICE_USE_FX_SHADE` (the dimming colour as `r,g,b`, default `6,40,50`) change them, and invalid values fall back to the defaults. macOS also draws an outline on the input field and step bubbles. `FAST_DEVICE_USE_FX=0` turns them off on every OS (0.2.0 had them off). On Windows the effect windows are excluded from screen capture (Windows 10 2004 or later). On Linux they need an X11 compositor; on Wayland, or on X11 without a compositor, they stay off. The effect window lets the mouse pass through and follows the window. The border and light go off 1 second after `act` ends, and at once on failure or stop. `observe` captures only the target window, so the effects never reach the AI. Android draws nothing on the phone; the phone frame in the browser view shows a glow and a cursor where it pressed. A separate helper process draws the effects and the action only writes one line to it, so actions do not wait: the click no longer waits 0.22 s for the cursor, and the helper starts the press effect when the cursor arrives (cursor travel `FAST_DEVICE_USE_FX_GLIDE_MS`, default 220). If the helper fails, actions continue without effects.
- On a real Android 15 device over USB, alternating 5 runs each, four `act(observe=true)` steps had a median of 4.34 seconds with 0.1.2 and 3.75 seconds with the 0.2.0 continuous screen. The returned frame was mid-transition 2 times and 0 times. **Polling with the continuous screen turned off took 5.05 seconds, slower than 0.1.2**, and returned a mid-transition frame 3 times. Android devices that cannot run the continuous screen use this path. During development, a build with only the polling relay slowed to 6.47 seconds (0.1.2 took 4.88 seconds in the same round) because it waited for a capture started before the action and took one more capture to see that the screen had stopped.
- A default `observe` call went from 3.16 to 3.30 seconds down to 0.04 to 0.05 seconds on a changed screen, and from 0.79 to 0.03 seconds on an unchanged one. **These do not compare the same work: 0.1.2 read the accessibility tree by default and 0.2.0 does not.** With `include_ax=true`, 0.2.0 takes 2.30 seconds. The continuous screen and screencap differed by 2.17/255 per pixel on average. Android 14 and earlier have not been checked. Method and per-phase numbers are in [docs/TESTING.md](TESTING.md).

### Tests

```bash
uv run python -m unittest discover -s tests     # unit tests
uv run python scripts/smoke.py                  # whole engine flow with a test window (moves the real pointer)
uv run python scripts/latency_bench.py          # latency per stage (macOS)
uv run python scripts/settle_bench.py           # Android settle rule on synthetic screens (no device, about 25 s)
uv run python scripts/ocr_bench.py              # Android text lookup (OCR) on synthetic screens (no device, about 5 s)
```

The design is described in [docs/DESIGN.md](DESIGN.md), and the research on models and streaming is in [docs/RESEARCH.md](RESEARCH.md). Both are written in Korean.

## 한국어

[README](../README.ko.md)

### 0.2.0 변경 사항

> **주의: `observe`의 `include_ax` 기본값이 `true`에서 `false`로 바뀌었습니다.** 접근성 트리가 필요하면 `observe(include_ax=true)`로 부르십시오. 이름이나 글자로 대상을 찾는 `click`(`element`·`text`), `wait_for`, 입력 확인은 지금도 필요할 때 접근성 트리를 읽습니다.

- MCP의 `observe`, `act(observe=true)`, `wait_for`, 시나리오가 대상마다 relay 하나를 함께 쓰고, 화면이 바뀔 때만 프레임을 받습니다. macOS에서 Android 기기는 `screenrecord` H.264 연속 화면을 씁니다.
- Homebrew 설치가 bottle을 받으므로 Xcode가 필요 없습니다. 설치 스크립트는 받기 전에 지원 버전을 확인합니다. Homebrew 설치도 macOS 15.0 이상이 필요합니다.
- 실제 Android 15에서 잰 값과 조건은 [MCP 도구](#mcp-도구) 절 끝에 있습니다. 연속 화면을 쓸 수 없는 Android 기기의 폴링 경로는 0.1.2보다 느렸습니다.

### 엔진 API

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

### MCP 도구

```bash
claude mcp add fast-device-use -- fast-device-use mcp
```

모델이 직접 판단하는 `agent_task`와 음성 입력을 쓰려면 소스로 설치하거나 도구를 더 갖춰야 합니다. 나머지 기능은 설치한 프로그램만으로 동작합니다.

도구로는 `status`, `list_targets`, `observe`, `act`, `stop`, `resume`, `run_scenario`와 음성 도구가 있습니다. Windows와 Linux에는 아직 접근성 트리와 OCR이 없어서 에이전트가 좌표를 지정해 눌러야 합니다. 이 두 플랫폼에서는 키 조합의 `cmd`가 `ctrl`로 바뀝니다.

`observe`와 `act`가 화면을 보는 방식(0.2.0부터)은 다음과 같습니다.

- 대상마다 relay 하나가 계속 돌며 화면이 바뀔 때만 프레임을 넘깁니다. Mac 창은 ScreenCaptureKit 스트림입니다. Android는 macOS에서 연속 화면을 씁니다. 기기의 `screenrecord` H.264 출력을 VideoToolbox로 풀며 기기에 앱을 설치하지 않고 화면을 파일로 남기지 않습니다. 연속 화면을 쓸 수 없는 기기와 Windows·Linux는 폴링 캡처입니다(`FAST_DEVICE_USE_ANDROID_STREAM=0`이면 Android도 폴링). `observe`, `act(observe=true)`, `wait_for`, 시나리오, `agent_task`가 이것을 함께 쓰고 최신 프레임과 바뀐 영역을 돌려줍니다.
- `act(observe=true)`는 조작이 끝난 뒤에 받은 프레임만 씁니다. 화면이 바뀌면 멈출 때까지 기다리고 `settle_timeout`초(기본 2초) 안에 바뀌지 않으면 `changed_after_action: false`로 답합니다.
- 접근성 트리와 OCR은 요청할 때(`observe(include_ax=true)`, 0.1.2까지는 기본값이 `true`, 0.2.0부터 `false`)나 이름·글자로 대상을 찾을 때(`click`의 `element`·`text`, `wait_for`, 입력 확인)만 읽습니다.
- Android `type`은 기기 에이전트가 커서가 있는 입력란의 글자를 통째로 바꿉니다(ACTION_SET_TEXT). 한글과 이모지도 이 방법으로 들어갑니다. 에이전트가 편집할 수 있는 입력란을 찾지 못하거나 앱이 이 동작을 거절하면(일부 웹뷰, 직접 그린 입력란) 아직 아무 글자도 들어가지 않았으므로, 커서 자리에 글자 전체를 한 번 붙여넣습니다. 붙여넣은 뒤에도 입력란을 읽을 수 없으면 확인하지 못했다고 알립니다. 패키지에 든 작은 도우미(`fdu_paste.dex`, 소스는 `native/android/FduPaste.java`)를 기기의 `/data/local/tmp`에 올리고 `app_process`로 셸 권한에서 띄웁니다. 도우미는 지금 클립보드를 읽어 둔 뒤 글자를 넣고 붙여넣기 키를 보내며, 앱이 키 처리를 마치면 원래 내용을 되돌립니다. 원래 클립보드가 비어 있었으면 비웁니다. 원래 내용을 읽지 못하면 되돌리지 못하므로 비우고, 되돌리기가 실패하면 넣은 글자가 클립보드에 남아 있을 수 있다고 경고합니다. 이미지나 다른 앱의 파일 주소처럼 셸 권한으로 다시 넣을 수 없는 내용도 되돌리지 못할 수 있습니다. 한 줄 입력란은 붙여넣은 줄바꿈을 공백으로 바꾸므로, 입력 확인도 줄바꿈을 공백으로 보고 비교합니다. 붙여넣기는 Enter를 누르지 않으므로 검색이나 전송은 `key`로 따로 보냅니다. 도우미가 응답하지 않으면 같은 글자가 두 번 들어가지 않도록 다시 보내지 않고 오류를 돌려줍니다. 올린 도우미는 프로그램이 끝날 때 지웁니다. Android 15 실기의 설정 검색창에서 한글과 영문 혼합, 따옴표와 셸 특수문자, 이모지, 줄바꿈을 확인했습니다.
- relay가 실패하거나 끊기면 단발 캡처로 돌아가고 `relay: {"used": false, "reason": ...}`로 알립니다. 쓰지 않는 relay는 60초 뒤 멈춥니다(`FAST_DEVICE_USE_RELAY_IDLE_S`). `FAST_DEVICE_USE_RELAY=0`이면 쓰지 않습니다.
- Android 연속 화면이 끊기면 같은 relay가 다시 띄웁니다. 60초 안에 3번을 넘게 끊기면 폴링으로 바꿉니다. `observe`는 다시 띄운 횟수와 마지막으로 끊긴 이유를 `relay.restarts`와 `relay.last_break`에 남깁니다.
- macOS, Windows, Linux(X11)에서는 조작 효과가 기본으로 켜져 있습니다. 누를 자리로 움직이는 AI 커서를 그리고, 조작 중인 창 둘레에 색을 흘리며, 커서 둘레만 밝게 두고 그 창을 옅게 어둡게 합니다(누를 때는 조금 더 어두워지고 색 고리가 나타납니다). 기본 색은 민트입니다. `FAST_DEVICE_USE_FX_COLORS`(테두리 색을 쉼표로 이은 16진수, 예: `#08a7bf,#4fe3cf,#a5f0e2,#3aa8f0`)와 `FAST_DEVICE_USE_FX_SHADE`(어두워지는 색 `r,g,b`, 기본 `6,40,50`)로 바꾸며, 값이 틀리면 기본값을 씁니다. 입력란 테두리와 단계 말풍선은 macOS에만 있습니다. `FAST_DEVICE_USE_FX=0`으로 세 OS 모두 끕니다(0.2.0까지는 기본 끔). Windows에서는 효과 창을 화면 캡처에서 뺍니다(Windows 10 2004 이상). Linux는 X11 합성기가 있어야 하며, Wayland나 합성기가 없는 X11에서는 꺼집니다. 효과 창은 마우스를 통과시키고 창을 따라갑니다. 테두리와 조명은 `act`가 끝나면 1초 뒤에, 실패하거나 중지하면 바로 꺼집니다. `observe`는 대상 창 하나만 찍으므로 효과는 AI가 받는 화면에 들어가지 않습니다. Android는 폰에 그리지 않고, 브라우저 조작 화면의 폰 틀에 빛과 누른 자리 커서를 보여 줍니다. 효과는 별도 도우미 프로세스가 그리고 조작은 한 줄을 보내고 곧바로 돌아가므로, 클릭이 커서를 0.22초 기다리지 않습니다. 커서가 닿으면 도우미가 누름 효과를 시작합니다(커서 이동 시간 `FAST_DEVICE_USE_FX_GLIDE_MS`, 기본 220). 도우미가 실패해도 조작은 효과 없이 계속됩니다.
- 실제 Android 15(USB)에서 번갈아 5회 잰 `act(observe=true)` 4단계 시간 중앙값은 0.1.2가 4.34초, 0.2.0의 연속 화면이 3.75초였습니다. 돌려준 프레임이 전환 중이었던 횟수는 2회와 0회였습니다. **연속 화면을 끈 폴링은 5.05초로 0.1.2보다 느렸고** 전환 중 화면을 3회 돌려주었습니다. 연속 화면을 쓸 수 없는 Android 기기가 이 경로를 씁니다. 개발 중 폴링 relay만 넣은 판은 6.47초까지 느려졌고(같은 회차의 0.1.2는 4.88초), 그 원인은 조작 전에 시작한 캡처를 기다리고 화면이 멈췄는지 한 번 더 찍는 것이었습니다.
- observe 기본 호출은 바뀐 화면에서 3.16~3.30초가 0.04~0.05초로, 그대로인 화면에서 0.79초가 0.03초로 줄었습니다. **다만 0.1.2는 기본으로 접근성 트리를 읽었고 0.2.0은 읽지 않으므로 같은 일을 비교한 값이 아닙니다.** 0.2.0에서 `include_ax=true`를 켜면 2.30초가 걸립니다. 연속 화면과 screencap의 색 차이는 픽셀 평균 2.17/255였습니다. Android 14 이하는 확인하지 않았습니다. 잰 방법과 구간별 값은 [docs/TESTING.md](TESTING.md)에 있습니다.

### 시험 명령

```bash
uv run python -m unittest discover -s tests     # 단위 시험
uv run python scripts/smoke.py                  # 시험 창으로 엔진 전체 흐름 (실제 포인터가 움직임)
uv run python scripts/latency_bench.py          # 구간별 지연 (macOS)
uv run python scripts/settle_bench.py           # Android 멈춤 판정, 합성 장면 (기기 없이 약 25초)
uv run python scripts/ocr_bench.py              # Android 글자 찾기(OCR), 합성 화면 (기기 없이 약 5초)
```

설계 문서는 [docs/DESIGN.md](DESIGN.md)입니다. 모델과 스트리밍을 조사한 내용은 [docs/RESEARCH.md](RESEARCH.md)에 있습니다.

## 日本語

[README](../README.ja.md)

### 0.2.0 の変更点

> **注意: `observe` の `include_ax` の既定値が `true` から `false` に変わりました。** アクセシビリティツリーが必要なときは `observe(include_ax=true)` を呼んでください。名前や文字で対象を探す `click`（`element`・`text`）、`wait_for`、入力の確認は、今も必要なときにアクセシビリティツリーを読みます。

- MCP の `observe`、`act(observe=true)`、`wait_for`、シナリオは対象ごとに relay を 1 つ共有し、画面が変わったときだけフレームを受け取ります。macOS では Android 端末に `screenrecord` H.264 の連続画面を使います。
- Homebrew のインストールは bottle を受け取るので、Xcode は不要になりました。インストールスクリプトはダウンロードの前に対応バージョンを確認します。Homebrew のインストールにも macOS 15.0 以降が必要です。
- 実機の Android 15 で測った値と条件は [MCP ツール](#mcp-ツール) の節の終わりにあります。連続画面を使えない Android 端末のポーリング経路は 0.1.2 より遅くなりました。

### エンジン API

```python
from fast_device_use import engine

dev = engine.devices()[0]                 # id, name, kind(mac|windows|linux|iphone|android), width, height
for jpeg in engine.frames(dev.id):        # 画面が変わるたびに JPEG を 1 枚
    break
engine.tap(dev.id, 0.5, 0.5)              # 座標は 0..1 の比率
engine.type_text(dev.id, "hello")
engine.key(dev.id, "return")
engine.scroll(dev.id, "down")
```

| HTTP（127.0.0.1、起動ごとに新しいトークン） | 内容 |
|---|---|
| `GET /` | 閲覧・操作ページ |
| `GET /api/devices` | 端末一覧 |
| `GET /api/stream?device=…&token=…` | MJPEG ストリーム |
| `POST /api/input` | 入力 |

### MCP ツール

```bash
claude mcp add fast-device-use -- fast-device-use mcp
```

モデル自身が判断する `agent_task` と音声入力を使うには、ソースからのインストールか追加のツールが必要です。そのほかの機能はインストールしたプログラムだけで動きます。

ツールは `status`、`list_targets`、`observe`、`act`、`stop`、`resume`、`run_scenario` と音声ツールです。Windows と Linux にはまだアクセシビリティツリーと OCR がないので、エージェントは座標を指定してクリックします。また、この 2 つではキー操作の `cmd` が `ctrl` に置き換わります。

`observe` と `act` が画面を見る方法（0.2.0 から）:

- 対象ごとに relay が 1 つ動き続け、画面が変わったときだけフレームを渡します。Mac のウィンドウは ScreenCaptureKit のストリームです。Android は macOS では連続画面を使います。端末の `screenrecord` の H.264 出力を VideoToolbox でデコードし、端末にアプリを入れず、画面をファイルに残しません。連続画面を使えない端末と Windows・Linux はポーリングでのキャプチャです（`FAST_DEVICE_USE_ANDROID_STREAM=0` なら Android もポーリング）。`observe`、`act(observe=true)`、`wait_for`、シナリオ、`agent_task` がこれを共有し、最新のフレームと変わった領域を返します。
- `act(observe=true)` は操作が終わった後に取得したフレームだけを使います。画面が変わったら止まるまで待ち、`settle_timeout` 秒（既定 2 秒）以内に変わらなければ `changed_after_action: false` と答えます。
- アクセシビリティツリーと OCR は、要求したとき（`observe(include_ax=true)`。0.1.2 までは既定が `true`、0.2.0 から `false`）か、名前や文字で対象を探すとき（`click` の `element`・`text`、`wait_for`、入力の確認）だけ読みます。
- Android の `type` は、端末上のエージェントがカーソルのある入力欄の文字を丸ごと置き換えます（ACTION_SET_TEXT）。韓国語や絵文字もこの方法で入ります。エージェントが編集できる入力欄を見つけられないか、アプリがこの操作を拒んだとき（一部の WebView や独自描画の入力欄）は、まだ何も入っていないため、カーソル位置に文字全体を一度貼り付けます。貼り付けた後も入力欄を読めないときは、確認できなかったと返します。パッケージに同梱した小さなヘルパー（`fdu_paste.dex`、ソースは `native/android/FduPaste.java`）を端末の `/data/local/tmp` に置き、`app_process` でシェル権限で起動します。ヘルパーは今のクリップボードを読んでおき、文字を入れて貼り付けキーを送り、アプリがキーの処理を終えたら元の内容を戻します。元のクリップボードが空だったときは空にします。元の内容を読めないときは戻せないため空にし、戻すのに失敗したときは入力した文字がクリップボードに残っている可能性があると警告します。画像やほかのアプリのファイルリンクのように、シェル権限で入れ直せない内容も戻せないことがあります。1 行の入力欄は貼り付けた改行を空白に変えるため、入力の確認でも改行を空白とみなして比べます。貼り付けでは Enter を押さないので、検索や送信は `key` で別に送ってください。ヘルパーが応答しないときは、同じ文字が二重に入らないよう送り直さずにエラーを返します。置いたヘルパーはプログラムの終了時に削除します。Android 15 実機の設定の検索欄で、韓国語と英語の混在、引用符とシェルの特殊文字、絵文字、改行を確認しました。
- relay が失敗したり切れたりすると単発キャプチャに戻り、`relay: {"used": false, "reason": ...}` で知らせます。使われない relay は 60 秒後に止まります（`FAST_DEVICE_USE_RELAY_IDLE_S`）。`FAST_DEVICE_USE_RELAY=0` で使わなくなります。
- Android の連続画面が切れると、同じ relay が起動し直します。60 秒以内に 3 回を超えて切れるとポーリングに切り替えます。`observe` は起動し直した回数と最後に切れた理由を `relay.restarts` と `relay.last_break` に残します。
- macOS、Windows、Linux（X11）では操作エフェクトが既定で有効です。押す位置へ動く AI カーソルを描き、操作中のウィンドウの縁に色を流し、カーソルの周りだけを明るく残してそのウィンドウを薄く暗くします（押すときは少し暗くなり、色の輪が現れます）。既定の色はミントです。`FAST_DEVICE_USE_FX_COLORS`（縁の色をカンマで区切った 16 進数。例: `#08a7bf,#4fe3cf,#a5f0e2,#3aa8f0`）と `FAST_DEVICE_USE_FX_SHADE`（暗くする色 `r,g,b`、既定 `6,40,50`）で変えられ、値が正しくなければ既定値を使います。入力欄の枠とステップの吹き出しは macOS だけです。`FAST_DEVICE_USE_FX=0` で三つの OS すべてで無効にします（0.2.0 までは既定で無効）。Windows ではエフェクトのウィンドウを画面キャプチャから除外します（Windows 10 2004 以降）。Linux は X11 のコンポジターが必要で、Wayland やコンポジターのない X11 では無効です。エフェクトのウィンドウはマウスを通し、ウィンドウに追従します。縁の色と照明は `act` が終わると 1 秒後に、失敗や停止のときはすぐに消えます。`observe` は対象のウィンドウだけを撮るので、エフェクトは AI が受け取る画面に入りません。Android は端末には描かず、ブラウザーの操作画面にある端末の枠に光と押した位置のカーソルを表示します。エフェクトは別のヘルパープロセスが描き、操作は 1 行を送ってすぐに戻るので、クリックはカーソルを 0.22 秒待ちません。カーソルが届くとヘルパーが押す効果を始めます（カーソルの移動時間 `FAST_DEVICE_USE_FX_GLIDE_MS`、既定 220）。ヘルパーが失敗しても操作はエフェクトなしで続きます。
- 実機の Android 15（USB）で交互に 5 回ずつ測った `act(observe=true)` 4 ステップの中央値は、0.1.2 が 4.34 秒、0.2.0 の連続画面が 3.75 秒でした。返したフレームが切り替わりの途中だった回数は 2 回と 0 回でした。**連続画面を切ったポーリングは 5.05 秒で 0.1.2 より遅く**、切り替わり途中の画面を 3 回返しました。連続画面を使えない Android 端末はこの経路を使います。開発中にポーリングの relay だけを入れた版は 6.47 秒まで遅くなりました（同じ回の 0.1.2 は 4.88 秒）。原因は、操作前に始まったキャプチャの終了を待ち、画面が止まったかをもう 1 回撮っていたことです。
- 既定の observe 呼び出しは、変わった画面で 3.16〜3.30 秒から 0.04〜0.05 秒に、変わらない画面で 0.79 秒から 0.03 秒になりました。**ただし 0.1.2 は既定でアクセシビリティツリーを読み、0.2.0 は読まないため、同じ処理の比較ではありません。** 0.2.0 で `include_ax=true` にすると 2.30 秒かかります。連続画面と screencap の色の差はピクセル平均 2.17/255 でした。Android 14 以前は確認していません。測り方と区間ごとの値は [docs/TESTING.md](TESTING.md) にあります。

### テスト

```bash
uv run python -m unittest discover -s tests     # 単体テスト
uv run python scripts/smoke.py                  # テスト用ウィンドウでエンジン全体を確認（実際のポインターが動きます）
uv run python scripts/latency_bench.py          # 区間ごとの遅延（macOS）
uv run python scripts/settle_bench.py           # Android の静止判定、合成画面（端末なしで約 25 秒）
uv run python scripts/ocr_bench.py              # Android の文字探し（OCR）、合成画面（端末なしで約 5 秒）
```

設計は [docs/DESIGN.md](DESIGN.md)、モデルとストリーミングの調査は [docs/RESEARCH.md](RESEARCH.md) にまとめています（どちらも韓国語です）。

## 简体中文

[README](../README.zh-CN.md)

### 0.2.0 变更

> **注意：`observe` 的 `include_ax` 默认值从 `true` 改为 `false`。** 需要无障碍树时，请调用 `observe(include_ax=true)`。按名称或文字查找目标的 `click`（`element`/`text`）、`wait_for` 和输入确认，仍会在需要时读取无障碍树。

- MCP 的 `observe`、`act(observe=true)`、`wait_for` 和场景按目标共用一个 relay，只在画面变化时接收帧。在 macOS 上，Android 设备使用 `screenrecord` H.264 连续画面。
- Homebrew 安装会下载 bottle，不再需要 Xcode。安装脚本在下载前先检查支持的版本。Homebrew 安装同样需要 macOS 15.0 及以上。
- 在真实 Android 15 设备上测得的数值和条件见 [MCP 工具](#mcp-工具) 一节末尾。无法使用连续画面的 Android 设备走轮询路径，比 0.1.2 慢。

### 引擎 API

```python
from fast_device_use import engine

dev = engine.devices()[0]                 # id, name, kind(mac|windows|linux|iphone|android), width, height
for jpeg in engine.frames(dev.id):        # 画面每次变化时给出一张 JPEG
    break
engine.tap(dev.id, 0.5, 0.5)              # 坐标为 0..1 的比例
engine.type_text(dev.id, "hello")
engine.key(dev.id, "return")
engine.scroll(dev.id, "down")
```

| HTTP（127.0.0.1，每次启动生成新令牌） | 作用 |
|---|---|
| `GET /` | 查看与操作页面 |
| `GET /api/devices` | 设备列表 |
| `GET /api/stream?device=…&token=…` | MJPEG 流 |
| `POST /api/input` | 输入 |

### MCP 工具

```bash
claude mcp add fast-device-use -- fast-device-use mcp
```

由模型自己做判断的 `agent_task` 和语音输入，需要从源码安装或另外装工具。其他功能用安装好的程序就能用。

提供的工具有 `status`、`list_targets`、`observe`、`act`、`stop`、`resume`、`run_scenario` 和语音工具。Windows 和 Linux 目前还没有无障碍树和 OCR，代理只能按坐标点击，组合键里的 `cmd` 也会换成 `ctrl`。

`observe` 和 `act` 查看画面的方式（0.2.0 起）：

- 每个目标有一个持续运行的 relay，只在画面变化时交出帧。Mac 窗口用 ScreenCaptureKit 流。Android 在 macOS 上用连续画面：用 VideoToolbox 解码设备 `screenrecord` 的 H.264 输出，不在设备上安装应用，也不把画面写入文件。无法使用连续画面的设备以及 Windows、Linux 用轮询截图（设置 `FAST_DEVICE_USE_ANDROID_STREAM=0` 时 Android 也轮询）。`observe`、`act(observe=true)`、`wait_for`、场景和 `agent_task` 共用它，返回最新的帧和变化区域。
- `act(observe=true)` 只使用操作结束之后取得的帧。画面变化时会等到它停止变化；如果 `settle_timeout` 秒（默认 2 秒）内没有变化，就返回 `changed_after_action: false`。
- 无障碍树和 OCR 只在请求时（`observe(include_ax=true)`，0.1.2 及以前默认是 `true`，0.2.0 起为 `false`）或按名称、文字查找目标时（`click` 的 `element`/`text`、`wait_for`、输入确认）读取。
- Android 的 `type` 由设备上的代理整体替换光标所在输入框的文字（ACTION_SET_TEXT），韩文和表情符号也用这种方式输入。如果代理找不到可编辑的焦点输入框，或应用拒绝该操作（部分 WebView、自绘输入框），此时尚未输入任何文字，于是在光标处把整段文字粘贴一次。粘贴后仍无法读取输入框时，会报告为未确认。包内附带的小型辅助程序（`fdu_paste.dex`，源码在 `native/android/FduPaste.java`）会被放到设备的 `/data/local/tmp`，并用 `app_process` 以 shell 权限启动。辅助程序先读取当前剪贴板，再放入文字并发送粘贴键，等应用处理完按键后恢复原内容。原剪贴板为空时则清空。读不到原内容时无法恢复，只能清空；恢复失败时会警告输入的文字可能仍留在剪贴板中。图片或其他应用的文件链接等 shell 权限无法重新放入的内容，也可能无法恢复。单行输入框会把粘贴的换行变成空格，因此输入确认也把换行视为空格来比较。粘贴不会按 Enter，搜索或发送请另用 `key`。辅助程序无响应时，为避免同一段文字输入两次，不会重发，而是返回错误。放到设备上的辅助程序会在程序退出时删除。已在 Android 15 真机的设置搜索框中验证韩英混合、引号和 shell 特殊字符、表情符号以及换行。
- relay 失败或断开时退回单次截图，并在 `relay: {"used": false, "reason": ...}` 中说明。不用的 relay 60 秒后停止（`FAST_DEVICE_USE_RELAY_IDLE_S`）。设置 `FAST_DEVICE_USE_RELAY=0` 即不使用。
- Android 连续画面中断时，同一个 relay 会重新启动它。60 秒内中断超过 3 次就改用轮询。`observe` 会在 `relay.restarts` 和 `relay.last_break` 中记录重启次数和最后一次中断的原因。
- 在 macOS、Windows 和 Linux（X11）上，操作效果默认开启：移向点击位置的 AI 光标、沿正被操作的窗口边缘流动的颜色，以及只让光标周围保持明亮、把该窗口略微调暗的照明（点击时会再暗一些，并出现彩色光环）。默认颜色为薄荷色；可用 `FAST_DEVICE_USE_FX_COLORS`（边缘颜色，逗号分隔的十六进制，例如 `#08a7bf,#4fe3cf,#a5f0e2,#3aa8f0`）和 `FAST_DEVICE_USE_FX_SHADE`（调暗颜色 `r,g,b`，默认 `6,40,50`）修改，值无效时使用默认值。输入框描边和步骤气泡只在 macOS 上有。设置 `FAST_DEVICE_USE_FX=0` 即可在三个系统上关闭（0.2.0 及以前默认关闭）。Windows 会把效果窗口排除在屏幕截图之外（Windows 10 2004 及以上）。Linux 需要 X11 合成器，在 Wayland 或没有合成器的 X11 上不开启。效果窗口让鼠标穿透，并跟随窗口移动。`act` 结束 1 秒后边缘颜色和照明熄灭，失败或停止时立即熄灭。`observe` 只截取目标窗口，所以这些效果不会进入 AI 收到的画面。Android 不在手机上绘制，而是在浏览器操作页面的手机外框上显示光效和点击位置的光标。效果由单独的辅助进程绘制，操作只写一行就返回，所以点击不再等光标 0.22 秒；光标到位时由辅助进程开始点击效果（光标移动时间 `FAST_DEVICE_USE_FX_GLIDE_MS`，默认 220）。辅助进程失败时，操作照常进行，只是没有效果。
- 在真实 Android 15 设备（USB）上交替各测 5 次，`act(observe=true)` 4 步耗时中位数：0.1.2 为 4.34 秒，0.2.0 的连续画面为 3.75 秒。返回的帧处于切换途中的次数分别为 2 次和 0 次。**关闭连续画面后的轮询为 5.05 秒，比 0.1.2 慢**，并 3 次返回切换途中的画面。无法使用连续画面的 Android 设备走这条路径。开发过程中只加入轮询 relay 的版本曾慢到 6.47 秒（同一轮 0.1.2 为 4.88 秒），原因是要等操作前开始的截图结束，并再截一次确认画面已停止。
- 默认的 observe 调用：画面变化后从 3.16～3.30 秒降到 0.04～0.05 秒，画面不变时从 0.79 秒降到 0.03 秒。**但 0.1.2 默认会读取无障碍树，0.2.0 默认不读，所以两者做的事情并不相同。** 0.2.0 打开 `include_ax=true` 时需要 2.30 秒。连续画面与 screencap 的颜色差为每像素平均 2.17/255。未验证 Android 14 及以下。测量方法和分段数值见 [docs/TESTING.md](TESTING.md)。

### 测试

```bash
uv run python -m unittest discover -s tests     # 单元测试
uv run python scripts/smoke.py                  # 用测试窗口检查整个引擎流程（会移动真实指针）
uv run python scripts/latency_bench.py          # 各阶段延迟（macOS）
uv run python scripts/settle_bench.py           # Android 静止判定，合成画面（无需设备，约 25 秒）
uv run python scripts/ocr_bench.py              # Android 按文字找目标（OCR），合成画面（无需设备，约 5 秒）
```

设计文档见 [docs/DESIGN.md](DESIGN.md)，模型和流传输方面的调研见 [docs/RESEARCH.md](RESEARCH.md)，两份都是韩文。
