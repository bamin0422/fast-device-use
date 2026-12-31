# Measurements / 측정 기록 / 測定記録 / 测量记录

[English](#english) | [한국어](#한국어) | [日本語](#日本語) | [简体中文](#简体中文)

## English

[README](../README.md)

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

In 0.3.0, one Android step (tap, then get the settled result screen; 0.97 s on a real phone) was broken down into stages. About a third of it is the wait before the screen counts as settled. The settle check now runs again at the exact moment that wait ends, which saves 11–27 ms per step on synthetic screens. Input then went through one `adb shell` kept open per device; it has since been replaced by the device agent ([ANDROID_BENCHMARK.md](ANDROID_BENCHMARK.md)). An adaptive settle rule that shortens the wait based on frame gaps (`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`) is included but off by default. Even with a safety fallback that returns to the fixed wait while a loading indicator keeps moving, it returned a partly drawn screen in 2 of 11 synthetic scenes and in 2 of 6 new scenes that were not used for tuning. When Android looks for a target by text (`click` with text, `wait_for`, typing checks), it uses `uiautomator dump` by default, as in 0.2.0 (2.30 s on the phone). With `FAST_DEVICE_USE_ANDROID_TEXT=ocr` it first reads the latest frame of the continuous screen with Vision OCR and taps only when the match is certain. A full read took about 80 ms on synthetic screens, and the estimate per query including hand-overs was 945 to 1,081 ms. It hands over to uiautomator when the text is missing, appears in more than one place, has low confidence, sits behind a dark scrim or has less than 3:1 contrast between stroke and background. On 14 queries over synthetic screens made after the rule was fixed, it tapped the wrong place once, on text behind a 43% white overlay. Because it can tap covered text, it is off by default. There is no on/off comparison measured on a phone yet. Text lookup on macOS does not depend on this setting. For MCP, put the variable in the server's `env`. The millisecond gains and OCR results in this paragraph are all from synthetic screens. The phone comparison of 0.2.0 and 0.3.0 is below. The breakdown, survey and numbers are in [docs/PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md) (Korean), and the sources are listed under [References](../README.md#references).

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

0.3.0에서는 Android 한 단계(누르고 멈춘 결과 화면 받기, 실기 0.97초)에 드는 시간을 구간별로 나눴습니다. 화면이 멈췄다고 판단하기까지 기다리는 시간이 약 3분의 1이었습니다. 그래서 그 대기가 끝나는 시각에 바로 화면을 다시 보도록 고쳤고, 합성 장면에서 단계당 11~27ms가 줄었습니다. 당시 입력은 기기마다 열어 둔 `adb shell` 하나로 보냈으며, 지금은 기기 에이전트로 바뀌었습니다([ANDROID_BENCHMARK.md](ANDROID_BENCHMARK.md)). 프레임 간격에 맞춰 대기를 줄이는 판정(`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`)도 넣었지만 기본으로는 켜지 않았습니다. 로딩 표시가 이어지면 고정 대기로 돌아가는 안전장치를 넣은 뒤에도 합성 장면 11개 중 2개와, 조정에 쓰지 않은 새 장면 6개 중 2개에서 덜 그려진 화면을 돌려주었기 때문입니다. Android에서 글자로 대상을 찾을 때(`click`의 text, `wait_for`, 입력 확인)는 기본으로 0.2.0처럼 `uiautomator dump`(실기 2.30초)를 씁니다. `FAST_DEVICE_USE_ANDROID_TEXT=ocr`로 켜면 연속 화면의 최신 프레임을 Vision OCR로 먼저 읽고, 확실할 때만 그 자리를 누릅니다. 합성 화면에서 전체 읽기는 약 80ms였습니다. 넘김까지 넣은 질의당 추정은 945~1,081ms였습니다. 글자가 없거나, 두 곳 이상에 있거나, 신뢰도가 낮거나, 어두운 막 뒤에 있거나, 획과 바탕의 대비가 3:1보다 낮으면 uiautomator로 넘깁니다. 규칙을 정한 뒤 새로 만든 합성 화면 14질의에서는 43% 흰 막 뒤 글자를 1회 잘못 눌렀습니다. 가려진 글자를 누를 수 있어 기본으로 켜지 않습니다. 폰에서 켠 것과 끈 것을 비교한 값은 아직 없습니다. macOS의 글자 찾기는 이 설정과 상관없습니다. MCP에서는 서버 설정의 `env`에 넣습니다. 이 문단의 ms 단위 개선값과 OCR 결과는 모두 합성 화면 값입니다. 폰에서 잰 0.2.0과 0.3.0 비교는 아래에 있습니다. 시간 분해, 조사, 수치는 [docs/PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md)에, 근거 자료는 [참고 문헌](../README.ko.md#참고-문헌)에 있습니다.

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

0.3.0 では、Android の 1 ステップ（タップして、落ち着いた結果画面を受け取るまで。実機で 0.97 秒）にかかる時間を区間ごとに分けました。画面が止まったと判断するまでの待ちが約 3 分の 1 を占めていました。そこで、その待ちが終わる時刻にすぐ判定し直すようにし、合成画面では 1 ステップあたり 11〜27ms 短くなりました。当時の入力は端末ごとに開いたままの `adb shell` 1 本で送っていましたが、現在は端末エージェントに置き換わりました（[ANDROID_BENCHMARK.md](ANDROID_BENCHMARK.md)）。フレーム間隔に合わせて待ちを縮める判定（`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`）も入れましたが、既定では無効です。読み込み表示が続くときは固定の待ちに戻る安全装置を入れた後も、合成画面 11 種のうち 2 種と、調整に使っていない新しい画面 6 種のうち 2 種で描画途中の画面を返したためです。Android で文字から対象を探すとき（`click` の text、`wait_for`、入力の確認）は、既定では 0.2.0 と同じく `uiautomator dump`（実機で 2.30 秒）を使います。`FAST_DEVICE_USE_ANDROID_TEXT=ocr` で有効にすると、連続画面の最新フレームを Vision OCR で先に読み、確実なときだけその位置をタップします。合成画面での全体の読み取りは約 80 ms でした。引き継ぎを含めた 1 クエリあたりの見積もりは 945〜1,081 ms でした。文字がない、2 か所以上にある、信頼度が低い、暗い幕の後ろにある、線と背景のコントラストが 3:1 未満のときは uiautomator に回します。規則を決めた後に新しく作った合成画面の 14 クエリでは、43% の白い幕の後ろの文字を 1 回誤ってタップしました。覆われた文字をタップしうるため、既定では有効にしません。実機で有効と無効を比べた値はまだありません。macOS の文字探しはこの設定に関係しません。MCP ではサーバー設定の `env` に入れます。この段落の ms 単位の改善値と OCR の結果はすべて合成画面の値です。実機で 0.2.0 と 0.3.0 を比べた値は下にあります。区間の内訳、調査、数値は [docs/PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md)（韓国語）に、根拠資料は[参考文献](../README.ja.md#参考文献)にあります。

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

在 0.3.0 中，我们把 Android 的一步（点击后拿到已稳定的结果画面，真机上 0.97 秒）按阶段拆开计时。判断画面已经停下之前的等待约占三分之一。因此现在在这段等待结束的时刻立即重新判断，合成画面中每步少用 11–27ms。当时输入通过每台设备保持打开的一个 `adb shell` 发送，现已改为设备代理（[ANDROID_BENCHMARK.md](ANDROID_BENCHMARK.md)）。按帧间隔缩短等待的判定（`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`）也已加入，但默认关闭。原因是加入“加载指示持续时退回固定等待”的安全措施后，它仍在 11 个合成场景中的 2 个、以及未用于调参的 6 个新场景中的 2 个里返回了尚未画完的画面。在 Android 上按文字找目标时（`click` 的 text、`wait_for`、输入确认），默认与 0.2.0 相同，使用 `uiautomator dump`（真机 2.30 秒）。设置 `FAST_DEVICE_USE_ANDROID_TEXT=ocr` 后，会先用 Vision OCR 读取连续画面的最新一帧，只有确定时才点击该位置。在合成画面上，整屏读取约 80 ms。包含转交在内，每次查询的估算为 945～1,081 ms。文字不存在、出现在两处以上、置信度低、位于暗色遮罩之后，或笔画与背景的对比度低于 3:1 时，交给 uiautomator。规则确定后新做的合成画面 14 次查询中，有 1 次误点了 43% 白色遮罩后的文字。由于可能点到被遮住的文字，默认不开启。尚无在手机上比较开启与关闭的数据。macOS 的文字查找与此设置无关。MCP 下请写在服务器配置的 `env` 中。本段以 ms 计的改进值和 OCR 结果都是合成画面的值。在手机上对比 0.2.0 与 0.3.0 的结果见下文。阶段拆分、调研和数据见 [docs/PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md)（韩文），依据资料见[参考文献](../README.zh-CN.md#参考文献)。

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
