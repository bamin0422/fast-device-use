<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><a href="README.md">English</a> | <a href="README.ko.md">한국어</a> | <b>日本語</b> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-device-use

fast-device-use は、スマートフォンやコンピューターを遠隔操作するツールです。ブラウザーで端末の画面を見ながら自分でタップすることも、AI エージェントに操作を任せることもできます。エージェントとは MCP でつなぎます。MCP（Model Context Protocol）は、AI エージェントが外部のツールを呼び出すための標準プロトコルです。

操作のたびに画面全体を撮って送ることはしません。画面のうち変わった部分だけを送り、タップや入力などの複数の操作は 1 回のリクエストでまとめて実行します。そのため、モデルの呼び出し回数とモデルに送る画像の量が減ります。

![1 つの作業で、手順ごとにスクリーンショットを送る方法はモデルを 5 回呼び出し、画像トークンを 35,154 使います。fast-device-use は 2 回の呼び出しで 2,852 です。最初の呼び出しでタップ、入力、Enter、確認をまとめて送り、画面は変わった部分だけを受け取ります。2026-12-28 に Apple M1 の Mac でテストウィンドウを使って測った値で、モデルの応答時間は含みません。](docs/media/ja/flow.gif)

画像トークンは、モデルが画像を読むときに数える単位です。画像が大きいほど増え、料金もこの数で計算されます。図の値は Anthropic のドキュメントにある計算式で出した推定値です。

## 主な機能

- ブラウザーで端末の画面を見ながら、タップ、文字入力、キー送信ができます。
- AI エージェントが画面を読み取って操作します。ボタンは座標の代わりに名前や画面上の文字で探せます（macOS、Android）。
- 複数の操作を 1 回で送り、その結果の画面を同じ呼び出しで受け取ります。
- 操作の手順を YAML シナリオに書いておき、再実行できます（macOS）。
- macOS では、AI が操作している間、AI カーソルとクリックの波紋、ウィンドウの縁の光で何をしているかを示します。既定で有効で、`FAST_DEVICE_USE_FX=0` で無効にできます。クリックごとに 0.22 秒長くなり、この効果は AI が受け取る画面には入りません。
- Python からエンジンを直接呼び出せます。使い方は [docs/USAGE.md](docs/USAGE.md#日本語) にあります。

## 対応環境

| 対象 | 必要な環境 | 確認の程度 |
|---|---|---|
| macOS | 15.0 以降、Apple Silicon または Intel | Apple Silicon の実機で確認済み |
| Windows | 10、11（x64） | CI のみ |
| Linux | x86_64、glibc 2.35 以降、X11 セッション（Wayland は非対応） | CI のみ |
| Android | 5.0 以降、adb で接続 | Android 15 の実機で確認済み（macOS、USB） |
| iPhone | Mac の iPhone ミラーリング | 未確認 |
| iPhone | ケーブル接続（WebDriverAgent）、Xcode のある macOS | iPhone XS Max（iOS 18.7.13）の実機で確認 ([docs/IOS.md](docs/IOS.md)) |

「確認済み」は実機で動かしたという意味です。「CI のみ」は GitHub Actions のランナーでしか試していないという意味です。Windows と Linux では名前や文字で対象を探せないため、エージェントは座標を指定してタップする必要があります。機能ごとの確認状況と最低バージョンの根拠は [docs/INSTALL.md](docs/INSTALL.md#日本語) にあります。ケーブルでつないだ iPhone では、タップ、韓国語と英語の入力、スクロール、戻る、ホーム画面からのアプリ起動、Safari を確認しました。実機でタップしてから落ち着いた画面を受け取るまでは 5 回の中央値で 2.4 秒で、1 台で測った値です。最初の準備には Mac の Xcode と自分の Apple アカウントが必要で、ビルドするとその iPhone がアカウントの開発用デバイスとして登録されます。

## インストール

macOS と Linux ではターミナルで実行します。

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

Homebrew を使っている場合は、次のコマンドでもインストールできます。

```bash
brew install bamin0422/tap/fast-device-use
```

Windows では PowerShell で実行します。

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

インストールスクリプトは管理者権限を使わず、ユーザーフォルダーにだけインストールします。ダウンロードしたファイルは SHA-256 が一致したときだけインストールします。Python を事前に入れておく必要はありません。インストールが終わったらターミナルを開き直してください。macOS では初回の実行時に、システム設定の「プライバシーとセキュリティ」でターミナルに画面収録とアクセシビリティを許可してください。

`install.sh` か `install.ps1` でインストールすると、自動アップデートが既定で有効になります。1 日 1 回このリポジトリの最新リリースを確認し、新しいバージョンは次の起動から使われます。無効にするには環境変数 `FAST_DEVICE_USE_AUTO_UPDATE=0` を設定してください。Homebrew でインストールした場合は `brew upgrade fast-device-use` で自分で更新します。仕組みと制限は [docs/UPDATE.md](docs/UPDATE.md#日本語) にあります。

アンインストールの方法、インストール時のエラーと対処、ソースからの実行方法は [docs/INSTALL.md](docs/INSTALL.md#日本語) にあります。

## はじめに

### AI エージェントとの接続

Claude Code では、次のコマンドで MCP サーバーを登録します。

```bash
claude mcp add fast-device-use -- fast-device-use mcp
```

登録したら、エージェントに次のように頼んでみてください。どちらも画面を読むだけです。

- 「今操作できるウィンドウと端末を教えて」と頼むと、エージェントは `list_targets` を呼び出します。
- 「チェスの画面に何が表示されているか教えて」と頼むと、エージェントは `observe(app="チェス")` を呼び出し、ウィンドウの情報と画面の画像を受け取ります。

`app` には一覧に出てくるアプリ名を使います。macOS はアプリ名をシステムの言語で表示するため、日本語の macOS では「チェス」、英語の macOS では "Chess" です。幅 300 ピクセル以下の小さなウィンドウは一覧に出ません。電卓のウィンドウがこれにあたります。2 つのツールは 2026-12-30 に macOS 27.2 で直接呼び出して確認しました。タップや入力は `act` で行います。ツールの一覧とそれぞれの動作は [docs/USAGE.md](docs/USAGE.md#日本語) にあります。

`observe` は既定で画面の画像と変わった領域の情報を返し、アクセシビリティツリーは付けません。スクリーンリーダーが読むボタンと文字の一覧であるアクセシビリティツリーも必要なら、`observe(include_ax=true)` で呼び出してください。0.1.2 から更新する場合の変更点は [docs/USAGE.md](docs/USAGE.md#日本語) の「0.2.0 の変更点」にあります。

エージェントをつなぐと、操作する画面の画像と文字は、そのエージェントが使う AI モデルに送られます。パスワードや個人情報が表示される画面は操作対象に選ばないでください。

### ブラウザーでの操作

```bash
fast-device-use devices          # 操作できるウィンドウと端末の一覧
fast-device-use serve            # 表示されたアドレスをブラウザーで開く
```

`serve` は、このコンピューターの中からしか接続できないアドレス（`127.0.0.1`）で待ち受けます。実行するたびに新しいトークン付きのアドレスを表示します。

## 性能測定の結果

同じ機器と同じ画面で同じ作業をさせ、ほかのツールと比べました。プラットフォームごとに機器と作業が違うため、比較は同じプラットフォームのツール同士に限ります。どの値にも AI モデルの応答時間は含めていません。バージョン間の変化と回ごとの値は [docs/BENCHMARKS.md](docs/BENCHMARKS.md#日本語) にあります。

### Android

![Android エミュレーターで設定アプリの 4 作業を 5 つの方法で比べた棒グラフです。4 作業の合計時間は fast-device-use 30.3 秒、mobile-mcp 23.5 秒、appium-mcp 24.0 秒、uiautomator2 23.8 秒、手順ごとに screencap を撮る方法 22.1 秒です。20 回中の成功は 9、16、18、15、14 回です。モデルに送った画像トークンの推定値は 5,197、30,240、66,465、107,821、11,816 です。棒の長さは実際の比率です。](docs/media/ja/compare-android.gif)

<!-- compare-android: docs/motion/src/data.json と同じ値にする -->
| ツール | 4 作業の合計時間 | 20 回中の成功 | ツール呼び出し | 送った画像トークン (推定) |
|---|---|---|---|---|
| fast-device-use 0.3.0 | 30.3 秒 | 9 | 8 | 5,197 |
| mobile-mcp 1.0.25 | 23.5 秒 | 16 | 60 | 30,240 |
| appium-mcp 3.27.0 | 24.0 秒 | 18 | 58 | 66,465 |
| uiautomator2 3.17.0 | 23.8 秒 | 15 | 81 | 107,821 |
| 手順ごとに `adb screencap` | 22.1 秒 | 14 | 16 | 11,816 |

2026-12-31 に Android 15 エミュレーターで測った値で、実機の値ではありません。実機の値は測り直して別に載せます。設定アプリで検索語の入力、メニューを開く、一覧のスクロール、4 手順の移動という 4 作業を、ツールごとに 5 回ずつ交互に回しました。測定中の Mac の負荷平均は 25〜136 でした。1 手順は、操作のあと止まった結果画面を受け取った時点で終わります。結果画面を待たないツールは、画面が 0.35 秒変わらなくなるまでそのツールのスクリーンショットを繰り返し取り、その呼び出しと画像もすべて数えました。手順ごとにスクリーンショットを撮る方法は、Anthropic の computer use の例にならい、操作のあと 2 秒待って 1 枚取りました。受け取った画面が 1.5 秒後の画面と 2% を超えて違うか、期待した画面に着かなかった回は失敗としました。

この条件で fast-device-use は呼び出し数と画像の量が最も少なかった一方、最も遅く、失敗も最も多くなりました。失敗の多くは、タップのあと 2 秒以内に連続画面が止まらず、変化中の画面を返したものです。文字で対象を探すのに 1 手順あたり約 2 秒、検索語の入力に 7〜9 秒かかりました。ほかのツールが手順ごとに最後のスクリーンショット 1 枚だけをモデルに送るとすれば、mobile-mcp のトークンは 5,040 で fast-device-use より少なくなります。

### macOS

<!-- compare-macos: 結果が届いたらここに表と図を入れる -->
cua-driver と、手順ごとにスクリーンショットを撮る computer use の方法との比較を測定しています。

### Windows

<!-- compare-windows -->
測定しています。

### Linux

<!-- compare-linux -->
測定しています。

### iPhone

測定する予定です。

<!-- android-ocr-default: 既定値を変えたら 4 つの README でこの段落だけを直す -->
Android で画像の文字を読む OCR を使って対象を先に探す機能は 0.3.0 で追加され、既定では無効です。`FAST_DEVICE_USE_ANDROID_TEXT=ocr` で有効にすると、合成画面での文字探し 1 回は約 0.08 秒でした。ただし、ダイアログや半透明の幕に隠れたボタンを押すことがあります。

測定方法とツールごとの設定は [docs/BENCHMARKS.md](docs/BENCHMARKS.md#日本語) に、測定スクリプトは [scripts/compare_android.py](scripts/compare_android.py) にあります。ボトルネックの分析は [docs/PERFORMANCE.md](docs/PERFORMANCE.md) にあります。Android の 1 手順の時間の内訳は [docs/PERFORMANCE_RESEARCH.md](docs/PERFORMANCE_RESEARCH.md) に、実機での測り方は [docs/TESTING.md](docs/TESTING.md) にまとめました。

## 適用技術

![操作の後に画面が止まったとみなすタイミングを示す時間軸です。タップの後に新しいフレームが届き、最後のフレームから 0.3 秒間（Android は 0.35 秒間）新しいフレームがなければ止まった画面とみなして、その画面を返します。Android では、タップから 0.25 秒以内に届いたフレームを結果に数えません。2 秒を過ぎるとそれ以上は待ちません。時間軸は実際の比率で、フレームの到着時刻は例です。](docs/media/ja/settle.gif)

- **relay**：操作する対象ごとに 1 つずつ動くバックグラウンドスレッドで、画面の流れを受け取り続けます。ツールを呼ぶたびにキャプチャーを始め直すことはありません。使われない relay は 60 秒後に止まります。
- **変化だけを受け取る画面の流れ**：macOS のウィンドウは ScreenCaptureKit のストリームで受け取ります。Android では、端末に入っている `screenrecord` が出す H.264 の映像を Mac の VideoToolbox でデコードします。スマートフォンには何もインストールしません。この流れを使えない端末と、Windows、Linux は一定間隔でキャプチャーします。
- **静止の判定**：図のように、新しいフレームが 0.3 秒間（Android は 0.35 秒間）来なければ画面が止まったとみなします。描画途中の画面を返さないためです。
- **変わった領域だけを送る**：変わった画素が 0.4% 未満なら画像なしで「変化なし」だけを返します。それ以上なら変わった枠だけを切り出して送ります。
- **画像なしで対象を探す**：macOS では名前をアクセシビリティツリーから、文字を Vision OCR で探します。Android ではどちらも `uiautomator dump` から探します。

技術ごとに減らせる時間、コードの場所、全体の構成図は [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md#日本語) にあります。設計は [docs/DESIGN.md](docs/DESIGN.md)、モデルとストリーミングの調査は [docs/RESEARCH.md](docs/RESEARCH.md) にあります。

## 制約事項とセキュリティ

### 未検証の環境と制約事項

- Windows と Linux は実際のデスクトップで確認していません。スクロール、操作インジケーター、Esc での停止、音声、iPhone ミラーリングも実機では確認していません。
- Android 14 以前は確認していません。
- モデルが自分で判断する `agent_task` と音声入力を使うには、ソースからのインストールか追加のツールが必要です。
- 自動アップデートのチェックサムは、アーカイブと同じリリースから取得します。壊れたダウンロードは弾けます。しかし、リポジトリのアカウントを乗っ取った人がリリースを差し替えた場合は防げません。

### セキュリティ機構と注意事項

- HTTP サーバーは `127.0.0.1` でのみ待ち受けます。`0.0.0.0` などほかのアドレスで公開するオプションはありません。MCP サーバーは stdio で通信するため、ポートを開きません。
- `serve` を実行するたびに新しいトークンを発行します。トークンのないリクエストや、`Host` が `127.0.0.1`/`localhost` 以外のリクエストには 403 を返します。設定する項目はありません。
- トンネルやリバースプロキシ、ポート転送でポートを外部に公開しないでください。TLS もレート制限もないため、トークン付きの URL を知っている人は誰でも画面を見て入力できます。遠隔で使う必要があるときは、自分だけがアクセスできる SSH ポート転送（`ssh -L`）を使い、両側のポート番号をそろえてください。
- 押そうとする位置が別のウィンドウに隠れているときはクリックしません。
- `stop` を呼ぶとすべての入力が止まります。Esc の長押しや音声の「停止」で止められるのは macOS だけです。
- MCP のエージェントは、パスワードやトークンに見える文字列は入力しません。メッセンジャーやメールのウィンドウでは宛先の確認を求めます。HTTP 入力にはこの 2 つのチェックがないので、エージェントにトークンを渡さないでください。

## 参考文献

文書と論文はすべて 2026-12-30 に直接開きました。論文は arXiv のページにある書誌情報と要旨で確認し、21 番と 22 番だけは公開 PDF の本文を読み、引用した数値を表と節で確かめました。

**実装の根拠**

1. Apple. "SCStream". ScreenCaptureKit ドキュメント. <https://developer.apple.com/documentation/screencapturekit/scstream>（macOS ウィンドウのストリーム）
2. Apple. "VTDecompressionSession". VideoToolbox ドキュメント. <https://developer.apple.com/documentation/videotoolbox/vtdecompressionsession>（Android の H.264 デコード）
3. Android Open Source Project. `screenrecord.cpp`. frameworks/av, main ブランチ. <https://android.googlesource.com/platform/frameworks/av/+/refs/heads/main/cmds/screenrecord/screenrecord.cpp>（`--output-format=h264`、1 回あたり最大 180 秒）
4. Android Developers. "Android Debug Bridge (adb)". <https://developer.android.com/tools/adb>（端末の接続とシェルコマンド）
5. Android Open Source Project. uiautomator `DumpCommand.java`. frameworks/base, main ブランチ. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/uiautomator/cmds/uiautomator/src/com/android/commands/uiautomator/DumpCommand.java>（Android のアクセシビリティツリー）
6. Apple. "AXUIElement.h". Application Services ドキュメント. <https://developer.apple.com/documentation/applicationservices/axuielement_h>（macOS のアクセシビリティツリー）
7. Apple. "VNRecognizeTextRequest". Vision ドキュメント. <https://developer.apple.com/documentation/vision/vnrecognizetextrequest>（文字で対象を探す）
8. Model Context Protocol. "Specification" (2025-11-25). <https://modelcontextprotocol.io/specification/2025-11-25>（MCP サーバー）
9. Anthropic. "Vision". Claude 開発者ドキュメント. <https://platform.claude.com/docs/en/build-with-claude/vision>（表の画像トークン推定）
10. Android Open Source Project. `input.sh`. frameworks/base, main ブランチ. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/input/input.sh>（`input` は `cmd input` を呼ぶだけで、コマンドごとの費用は adb プロセスとシェルセッションにある。常駐シェル）
11. Android Open Source Project. "services.md". packages/modules/adb, main ブランチ. <https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/docs/dev/services.md>（`shell:` のセッション 1 つにコマンドを続けて送る）
12. Android Open Source Project. `InputShellCommand.java`. frameworks/base, main ブランチ. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/services/core/java/com/android/server/input/InputShellCommand.java>（タップの時間にアプリの処理完了待ちが含まれる根拠）
13. Apple. "boundingBox(for:)". Vision ドキュメント, `VNRecognizedText`. <https://developer.apple.com/documentation/vision/vnrecognizedtext/boundingbox(for:)>（OCR の行の中で単語の枠を得る）
14. Material Components for Android. dialog `tokens.xml`. master ブランチ. <https://github.com/material-components/material-components-android/blob/master/lib/java/com/google/android/material/dialog/res/values/tokens.xml>（`m3_comp_scrim_container_opacity` 0.32。幕の後ろの文字を判定する基準）

**判定基準と着想**

15. T. Ding, J. Zhou, L. Liang. "Clicking the Past: When Screen History Misdirects Computer-Use Agents". arXiv:2612.33907, 2026. <https://arxiv.org/abs/2612.33907>（過去の画面を積み重ねて送らず、今の画面だけを返す）
16. W3C. "Web Content Accessibility Guidelines (WCAG) 2.2". 達成基準 1.4.3、1.4.11. <https://www.w3.org/TR/WCAG22/#contrast-minimum>（大きな文字と UI 部品の最低コントラスト 3:1。線と背景のコントラストがこれより低い文字は幕の後ろとみなして回す）

**比較研究**

17. B. Li, N. Shi. "Agent-Computer Observation Interfaces Enable Dynamic Computer Use". arXiv:2606.29472, 2026. <https://arxiv.org/abs/2606.29472>（操作と切り離した観察の層。relay に最も近い構造）
18. Z. Zhu, J. Jiang, Y. Xia. "GUI-Geass: Reducing the Cost of GUI Agents via Region-of-Interest Observation". arXiv:2612.08556, 2026. <https://arxiv.org/abs/2612.08556>（低解像度の全画面と高解像度の注目領域を一緒に送る）
19. Android Developers. "UiAutomation". <https://developer.android.com/reference/android/app/UiAutomation>（`waitForIdle`: 静かな時間で idle を判定する。停止判定と同じ原理）
20. mobile.dev. Maestro `ScreenshotUtils.kt`. <https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/utils/ScreenshotUtils.kt>（スクリーンショットの差が 0.5% 以下なら静止とみなす基準。適応型の判定と比較）
21. S. Feng, M. Xie, C. Chen. "Efficiency Matters: Speeding Up Automated Testing with GUI Rendering Inference". ICSE 2023. arXiv:2212.05203. <https://arxiv.org/abs/2212.05203>（描画状態を学習モデルで判定する。推論 43.02ms のため、フレーム判定の代わりには使わない）
22. S. Ikeura ほか 8 名. "WaitLens: Temporal VLM-Based Adaptive Waiting for Industrial GUI Testing Agents". arXiv:2610.32482, 2026. <https://arxiv.org/abs/2610.32482>（産業データで固定の待ちが測定時間の 42.3%。VLM で待ちを縮めると早すぎる返却の率が 0.13% から 15.64% に増える。適応型を既定で有効にしない根拠の 1 つ）

## ライセンス

[MIT](LICENSE)
