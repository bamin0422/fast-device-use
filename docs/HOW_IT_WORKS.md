# Techniques / 적용 기술 / 適用技術 / 所用技术

[English](#english) | [한국어](#한국어) | [日本語](#日本語) | [简体中文](#简体中文)

## English

[README](../README.md)

```mermaid
flowchart LR
    A["Agent (MCP) or browser"] -->|"act: several steps in one call"| B["actions"]
    B -->|"tap, type, key"| D["Device or window"]
    D --> R["relay, one per target"]
    R -->|"frames only when pixels change"| S["settle: no new frame for 0.3 s (Android 0.35 s)"]
    S -->|"changed region, cropped"| A
    B -.->|"find by name"| X["Accessibility tree / device agent"]
    B -.->|"find by text"| V["Vision OCR"]
```

| Technique | What it does | Time it saves | Where |
|---|---|---|---|
| One relay per target | `observe`, `act(observe=true)`, `wait_for` and scenarios share one running screen source per target instead of capturing on every call | Start-up and capture time on each call | `src/fast_device_use/relay.py` |
| macOS window stream | ScreenCaptureKit `SCStream` sends window frames; the helper samples every 4th pixel and passes a frame on only when 0.1% or more differ from the last one sent | Noticing a screen change | `native/fast_device_use_stream.swift` |
| Android continuous screen | `adb exec-out screenrecord --output-format=h264 -` is decoded on the Mac with VideoToolbox. screenrecord only sends a frame when the screen changes. Nothing is installed on the phone, and frames stay in memory | Taking a screenshot after every action | `native/fast_device_use_h264.swift`, `relay.py` |
| Settle check | The screen counts as settled when no new frame has arrived for 0.3 s, or 0.35 s on Android (Android also adds 0.25 s for encoding and USB). It stops waiting after 2 s | Returning a half-drawn screen, or waiting longer than needed | `relay.py`, `settle.py` |
| Changed region only | Frames are compared in 1/4-size grayscale. Below 0.4% changed pixels the result is "no change" with no image; otherwise only the changed box (plus 24 px) is cropped from a capture with a long edge of 1280 px | Image tokens sent to the model | `src/fast_device_use/observe.py`, `engine.py` |
| Several steps per call | `act` runs a list of steps without observing in between, and `act(observe=true)` returns the result screen in the same call | Model calls | `src/fast_device_use/actions.py`, `server.py` |
| Find targets without an image | Names come from the macOS accessibility tree (`AXUIElement`) or the Android device agent; text comes from Vision OCR. ASCII targets are tried with the fast OCR mode first, and a target found before is looked for at its last position first | Sending screenshots to find a button | `src/fast_device_use/driver_mac.py`, `android.py`, `ocr.py`, `actions.py` |
| Settle re-check at the exact time (0.3.0) | Instead of waking every 0.05 s, the settle check runs again at the moment the wait ends | 11–27 ms per step (synthetic screens) | `relay.py` |
| Android device agent | A small agent started on the device with `app_process` keeps a UiAutomation connection. It reads the accessibility tree (about 10 ms), finds and taps a target in one call, and types with `ACTION_SET_TEXT`, then checks the field matches exactly | `uiautomator dump` (about 2.3 s per read) and a new adb process per input | `android.py`, `android_agent.py`, `native/android-agent` |
| Android text lookup with OCR first (0.3.0, off by default, `FAST_DEVICE_USE_ANDROID_TEXT=ocr` turns it on) | The latest frame is read with Vision and word boxes are used. The same frame is not read twice, and only the changed band is read again. When unsure it hands over to the accessibility tree | One text lookup: 2.30 s (phone) → about 0.08 s (synthetic screens, when found) | `src/fast_device_use/screen_text.py`, `actions.py` |

Measured values (the linked documents give the full conditions; model response time is not included):

| Item | Before | After | Conditions |
|---|---|---|---|
| Noticing a screen change (macOS) | 280 ms (repeated screenshots) | 28 ms (stream) | Apple M1, 20 changes, 2026-12-28 ([RESEARCH.md](RESEARCH.md) section 4) |
| Image tokens / model calls for one task | 35,154 / 5 | 2,852 / 2 | Apple M1, 2026-12-28 ([Measurements](BENCHMARKS.md#english)) |
| Tap round trip (macOS) | 791 ms | 172 ms | Busy Mac, median of 3 alternating rounds, 2026-12-29 ([PERFORMANCE.md](PERFORMANCE.md)) |
| `act(observe=true)`, 4 steps (Android 15, USB) | 4.34 s (0.1.2) | 3.75 s (0.2.0, continuous screen) | Median of 5 alternating runs; transitional screens returned 2 → 0 ([TESTING.md](TESTING.md)) |

## 한국어

[README](../README.ko.md)

```mermaid
flowchart LR
    A["에이전트(MCP) 또는 브라우저"] -->|"act: 여러 단계를 한 번에"| B["actions"]
    B -->|"누르기, 입력, 키"| D["기기 또는 창"]
    D --> R["relay(대상마다 하나)"]
    R -->|"화소가 바뀔 때만 프레임"| S["멈춤 판정: 0.3초(Android 0.35초) 동안 새 프레임 없음"]
    S -->|"바뀐 영역만 잘라서"| A
    B -.->|"이름으로 찾기"| X["접근성 트리 / 기기 에이전트"]
    B -.->|"글자로 찾기"| V["Vision OCR"]
```

| 기술 | 하는 일 | 줄이는 시간 | 위치 |
|---|---|---|---|
| 대상마다 relay 하나 | `observe`, `act(observe=true)`, `wait_for`, 시나리오가 부를 때마다 캡처하지 않고, 대상마다 계속 도는 화면 흐름 하나를 함께 씁니다 | 부를 때마다 드는 시작·캡처 시간 | `src/fast_device_use/relay.py` |
| macOS 창 스트림 | ScreenCaptureKit `SCStream`이 창 프레임을 보내면, 도우미가 4픽셀 간격으로 화소를 뽑아 마지막으로 보낸 프레임과 0.1% 이상 다를 때만 넘깁니다 | 화면 변화를 알아채는 시간 | `native/fast_device_use_stream.swift` |
| Android 연속 화면 | `adb exec-out screenrecord --output-format=h264 -`를 Mac에서 VideoToolbox로 풉니다. screenrecord는 화면이 바뀔 때만 프레임을 보냅니다. 폰에 아무것도 설치하지 않고, 프레임은 메모리에만 둡니다 | 조작마다 스크린샷을 찍는 시간 | `native/fast_device_use_h264.swift`, `relay.py` |
| 멈춤 판정 | 새 프레임이 0.3초(Android는 0.35초) 동안 오지 않으면 화면이 멈췄다고 봅니다. Android는 인코딩과 USB 지연으로 0.25초를 더 둡니다. 2초가 지나면 더 기다리지 않습니다 | 덜 그려진 화면을 돌려주거나 필요보다 오래 기다리는 일 | `relay.py`, `settle.py` |
| 바뀐 영역만 보내기 | 1/4 크기 흑백으로 프레임을 비교합니다. 바뀐 화소가 0.4% 미만이면 이미지 없이 "변화 없음"만 돌려주고, 아니면 긴 변 1280픽셀 캡처에서 바뀐 상자(여백 24픽셀)만 잘라 보냅니다 | 모델에 보내는 이미지 토큰 | `src/fast_device_use/observe.py`, `engine.py` |
| 한 번에 여러 단계 | `act`는 단계 목록을 중간 관찰 없이 실행하고, `act(observe=true)`는 같은 호출에서 결과 화면을 돌려줍니다 | 모델 호출 수 | `src/fast_device_use/actions.py`, `server.py` |
| 이미지 없이 대상 찾기 | 이름은 macOS 접근성 트리(`AXUIElement`)나 Android 기기 에이전트에서, 글자는 Vision OCR로 찾습니다. 영문·숫자 대상은 빠른 OCR을 먼저 쓰고, 전에 찾은 대상은 지난 자리부터 다시 읽습니다 | 버튼을 찾으려고 스크린샷을 보내는 일 | `src/fast_device_use/driver_mac.py`, `android.py`, `ocr.py`, `actions.py` |
| 정확한 시각에 멈춤 다시 보기 (0.3.0) | 0.05초마다 깨어나 보지 않고, 대기가 끝나는 시각에 바로 다시 판정합니다 | 단계당 11~27ms(합성 장면) | `relay.py` |
| Android 기기 에이전트 | 기기에 `app_process`로 띄운 작은 에이전트가 UiAutomation 연결을 유지합니다. 접근성 트리를 읽고(약 10ms), 찾기와 누르기를 한 번에 하며, `ACTION_SET_TEXT`로 입력한 뒤 입력란이 정확히 같은지 확인합니다 | `uiautomator dump`(한 번 약 2.3초)와 입력마다 adb 프로세스를 여는 시간 | `android.py`, `android_agent.py`, `native/android-agent` |
| 에이전트 수명과 대체 경로 | 30초 동안 쓰지 않으면 에이전트를 끄고(`FAST_DEVICE_USE_ANDROID_AGENT_IDLE_S`, 0이면 유지) 다음 요청에서 다시 띄웁니다. 에이전트는 연결이 끊기고 2초 뒤, 또는 명령 없이 120초가 지나면 스스로 끝나며 이때 기기에 올린 파일도 지웁니다. 띄우지 못하거나 도중에 끊기면 30초 동안 `uiautomator dump`와 `input` 방식으로 돌아갑니다. 읽기는 바로 다시 하고, 누르기·입력은 이미 들어갔을 수 있어 다시 보내지 않고 오류로 알립니다 | 다른 UI 자동화 도구가 막히는 시간, 에이전트 장애로 작업이 멈추는 일 | `android.py`, `android_agent.py`, `android_dump.py` |
| Android 멈춤 판정 | 연속 화면은 상태 표시줄(위쪽 4%) 밖에서 화소가 실제로 바뀐 마지막 프레임부터 조용한 시간을 셉니다. 누른 뒤 클릭 이벤트는 왔는데 창 전환(`TYPE_WINDOW_STATE_CHANGED`)이 아직 없으면, 기기 시각으로 클릭 뒤 0.7초까지 전환을 기다립니다 | 화면이 멈춘 뒤에도 오는 프레임 때문에 2초 상한까지 기다리는 일, 누름 효과만 그린 전환 전 화면을 결과로 돌려주는 일 | `relay.py`, `settle.py`, `android_settle.py`, `observe.py` |
| Android 글자 찾기를 OCR로 먼저 (0.3.0, 기본 끔, `FAST_DEVICE_USE_ANDROID_TEXT=ocr`로 켬) | 최신 프레임을 Vision으로 읽고 단어 상자를 씁니다. 같은 프레임은 다시 읽지 않고, 바뀐 띠만 읽습니다. 확실하지 않으면 접근성 트리로 넘깁니다 | 글자 찾기 한 번 2.30초(실기) → 약 0.08초(합성 화면, 찾은 경우) | `src/fast_device_use/screen_text.py`, `actions.py` |

잰 값은 아래와 같습니다. 모델 응답 시간은 넣지 않았으며 자세한 조건은 연결한 문서에 있습니다.

| 항목 | 전 | 후 | 조건 |
|---|---|---|---|
| 화면 변화 감지 (macOS) | 280ms (스크린샷 반복) | 28ms (스트림) | Apple M1, 변화 20번, 2026-12-28 ([RESEARCH.md](RESEARCH.md) 4절) |
| 작업 하나의 이미지 토큰 / 모델 호출 | 35,154 / 5회 | 2,852 / 2회 | Apple M1, 2026-12-28 ([측정 기록](BENCHMARKS.md#한국어)) |
| 탭 왕복 (macOS) | 791ms | 172ms | 부하가 높은 Mac, 번갈아 3회의 중앙값, 2026-12-29 ([PERFORMANCE.md](PERFORMANCE.md)) |
| `act(observe=true)` 4단계 (Android 15, USB) | 4.34초 (0.1.2) | 3.75초 (0.2.0 연속 화면) | 번갈아 5회의 중앙값, 전환 중 화면 2회 → 0회 ([TESTING.md](TESTING.md)) |

## 日本語

[README](../README.ja.md)

```mermaid
flowchart LR
    A["エージェント（MCP）またはブラウザ"] -->|"act: 複数の手順を 1 回で"| B["actions"]
    B -->|"タップ、入力、キー"| D["端末またはウィンドウ"]
    D --> R["relay（対象ごとに 1 つ）"]
    R -->|"画素が変わったときだけフレーム"| S["停止判定: 0.3 秒（Android 0.35 秒）新しいフレームなし"]
    S -->|"変わった領域だけ切り出し"| A
    B -.->|"名前で探す"| X["アクセシビリティツリー / 端末エージェント"]
    B -.->|"文字で探す"| V["Vision OCR"]
```

| 技術 | 内容 | 短縮する時間 | 場所 |
|---|---|---|---|
| 対象ごとに relay を 1 つ | `observe`、`act(observe=true)`、`wait_for`、シナリオが呼び出しのたびにキャプチャせず、対象ごとに動き続ける画面の流れを 1 つ共有します | 呼び出しごとの起動とキャプチャの時間 | `src/fast_device_use/relay.py` |
| macOS ウィンドウのストリーム | ScreenCaptureKit の `SCStream` がウィンドウのフレームを送り、ヘルパーが 4 ピクセルおきに画素を取り出して、最後に送ったフレームと 0.1% 以上違うときだけ渡します | 画面の変化に気づくまでの時間 | `native/fast_device_use_stream.swift` |
| Android の連続画面 | `adb exec-out screenrecord --output-format=h264 -` を Mac の VideoToolbox でデコードします。screenrecord は画面が変わったときだけフレームを送ります。スマートフォンには何もインストールせず、フレームはメモリにだけ置きます | 操作のたびにスクリーンショットを撮る時間 | `native/fast_device_use_h264.swift`、`relay.py` |
| 停止判定 | 新しいフレームが 0.3 秒（Android は 0.35 秒）来なければ画面が止まったとみなします。Android はエンコードと USB の遅延として 0.25 秒を足します。2 秒を過ぎたらそれ以上待ちません | 描画途中の画面を返すこと、必要以上に待つこと | `relay.py`, `settle.py` |
| 変わった領域だけ送る | 1/4 サイズのグレースケールでフレームを比べます。変わった画素が 0.4% 未満なら画像なしで「変化なし」だけを返し、そうでなければ長辺 1280 ピクセルのキャプチャから変わった枠（余白 24 ピクセル）だけを切り出して送ります | モデルに送る画像トークン | `src/fast_device_use/observe.py`、`engine.py` |
| 1 回で複数の手順 | `act` は手順の一覧を途中の観察なしで実行し、`act(observe=true)` は同じ呼び出しで結果画面を返します | モデルの呼び出し回数 | `src/fast_device_use/actions.py`、`server.py` |
| 画像なしで対象を探す | 名前は macOS のアクセシビリティツリー（`AXUIElement`）か Android の端末エージェントから、文字は Vision OCR で探します。英数字の対象は高速な OCR を先に使い、以前に見つけた対象は前回の位置から読み直します | ボタンを探すためにスクリーンショットを送ること | `src/fast_device_use/driver_mac.py`、`android.py`、`ocr.py`、`actions.py` |
| 停止判定をちょうどの時刻に（0.3.0） | 0.05 秒ごとに起きて確かめるのをやめ、待ちが終わる時刻にすぐ判定し直します | 1 ステップあたり 11〜27ms（合成画面） | `relay.py` |
| Android 端末エージェント | 端末上で `app_process` により起動した小さなエージェントが UiAutomation の接続を保ちます。アクセシビリティツリーを読み（約 10ms）、探してタップするまでを 1 回で行い、`ACTION_SET_TEXT` で入力したあと入力欄が完全に一致するか確かめます | `uiautomator dump`（1 回約 2.3 秒）と入力ごとに adb プロセスを開く時間 | `android.py`、`android_agent.py`、`native/android-agent` |
| Android の文字探しを OCR で先に（0.3.0、既定は無効、`FAST_DEVICE_USE_ANDROID_TEXT=ocr` で有効） | 最新フレームを Vision で読み、単語の枠を使います。同じフレームは読み直さず、変わった帯だけを読みます。確かでなければアクセシビリティツリーに回します | 文字探し 1 回が 2.30 秒（実機）→ 約 0.08 秒（合成画面、見つかった場合） | `src/fast_device_use/screen_text.py`、`actions.py` |

測定値は次のとおりです。詳しい条件はリンク先の文書にあり、モデルの応答時間は含みません。

| 項目 | 前 | 後 | 条件 |
|---|---|---|---|
| 画面変化の検出（macOS） | 280ms（スクリーンショットの繰り返し） | 28ms（ストリーム） | Apple M1、変化 20 回、2026-12-28（[RESEARCH.md](RESEARCH.md) 4 節） |
| 1 つの作業の画像トークン / モデル呼び出し | 35,154 / 5 回 | 2,852 / 2 回 | Apple M1、2026-12-28（[測定記録](BENCHMARKS.md#日本語)） |
| タップの往復（macOS） | 791ms | 172ms | 高負荷の Mac、交互 3 回の中央値、2026-12-29（[PERFORMANCE.md](PERFORMANCE.md)） |
| `act(observe=true)` 4 ステップ（Android 15、USB） | 4.34 秒（0.1.2） | 3.75 秒（0.2.0 の連続画面） | 交互 5 回の中央値、遷移中の画面 2 回 → 0 回（[TESTING.md](TESTING.md)） |

## 简体中文

[README](../README.zh-CN.md)

```mermaid
flowchart LR
    A["代理（MCP）或浏览器"] -->|"act：一次调用执行多步"| B["actions"]
    B -->|"点击、输入、按键"| D["设备或窗口"]
    D --> R["relay（每个目标一个）"]
    R -->|"像素变化时才有帧"| S["停稳判定：0.3 秒（Android 0.35 秒）没有新帧"]
    S -->|"只裁出变化区域"| A
    B -.->|"按名称查找"| X["无障碍树 / 设备代理"]
    B -.->|"按文字查找"| V["Vision OCR"]
```

| 技术 | 做什么 | 节省的时间 | 位置 |
|---|---|---|---|
| 每个目标一个 relay | `observe`、`act(observe=true)`、`wait_for` 和场景不再每次调用都截图，而是共用每个目标上持续运行的一路画面 | 每次调用的启动和截图时间 | `src/fast_device_use/relay.py` |
| macOS 窗口流 | ScreenCaptureKit 的 `SCStream` 发送窗口帧，辅助程序每隔 4 个像素取样，和上次发出的帧相差 0.1% 以上时才转发 | 发现画面变化的时间 | `native/fast_device_use_stream.swift` |
| Android 连续画面 | 在 Mac 上用 VideoToolbox 解码 `adb exec-out screenrecord --output-format=h264 -`。screenrecord 只在画面变化时发帧。手机上不安装任何东西，帧只放在内存里 | 每次操作后截图的时间 | `native/fast_device_use_h264.swift`、`relay.py` |
| 停稳判定 | 0.3 秒（Android 为 0.35 秒）没有新帧就认为画面已停下。Android 另加 0.25 秒作为编码和 USB 延迟。超过 2 秒不再等待 | 返回没画完的画面，或等得比需要的更久 | `relay.py`, `settle.py` |
| 只发变化区域 | 用 1/4 大小的灰度图比较帧。变化像素不到 0.4% 时只返回“没有变化”，不带图片；否则从长边 1280 像素的截图中只裁出变化框（外加 24 像素）发送 | 发给模型的图片 token | `src/fast_device_use/observe.py`、`engine.py` |
| 一次调用多步 | `act` 依次执行步骤列表，中间不观察；`act(observe=true)` 在同一次调用里返回结果画面 | 模型调用次数 | `src/fast_device_use/actions.py`、`server.py` |
| 不用图片找目标 | 名称从 macOS 无障碍树（`AXUIElement`）或 Android 设备代理中找，文字用 Vision OCR 找。英文和数字目标先用快速 OCR，之前找到过的目标先从上次的位置重读 | 为了找按钮而发送截图 | `src/fast_device_use/driver_mac.py`、`android.py`、`ocr.py`、`actions.py` |
| 在准确时刻重新判定停稳（0.3.0） | 不再每 0.05 秒醒来检查，而是在等待结束的时刻立即重新判定 | 每步 11–27ms（合成画面） | `relay.py` |
| Android 设备代理 | 在设备上用 `app_process` 启动的小代理保持 UiAutomation 连接。读取无障碍树（约 10ms），一次完成查找和点击，用 `ACTION_SET_TEXT` 输入后检查输入框是否完全一致 | `uiautomator dump`（每次约 2.3 秒）以及每次输入新开 adb 进程的时间 | `android.py`、`android_agent.py`、`native/android-agent` |
| Android 先用 OCR 按文字找目标（0.3.0，默认关闭，用 `FAST_DEVICE_USE_ANDROID_TEXT=ocr` 开启） | 用 Vision 读取最新一帧并使用单词框。同一帧不重复读取，只读变化的横条。不确定时交给无障碍树 | 一次文字查找从 2.30 秒（真机）→ 约 0.08 秒（合成画面，找到时） | `src/fast_device_use/screen_text.py`、`actions.py` |

测得的数值如下。详细条件见链接的文档，不包含模型的响应时间。

| 项目 | 之前 | 之后 | 条件 |
|---|---|---|---|
| 检测画面变化（macOS） | 280ms（反复截图） | 28ms（流） | Apple M1，变化 20 次，2026-12-28（[RESEARCH.md](RESEARCH.md) 第 4 节） |
| 一项任务的图片 token / 模型调用 | 35,154 / 5 次 | 2,852 / 2 次 | Apple M1，2026-12-28（[测量记录](BENCHMARKS.md#简体中文)） |
| 点击往返（macOS） | 791ms | 172ms | 高负载的 Mac，交替 3 轮的中位数，2026-12-29（[PERFORMANCE.md](PERFORMANCE.md)） |
| `act(observe=true)` 4 步（Android 15，USB） | 4.34 秒（0.1.2） | 3.75 秒（0.2.0 连续画面） | 交替 5 次的中位数，过渡画面 2 次 → 0 次（[TESTING.md](TESTING.md)） |
