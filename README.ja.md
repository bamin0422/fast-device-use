<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><a href="README.md">English</a> | <a href="README.ko.md">한국어</a> | <b>日本語</b> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-device-use

fast-device-use は、ほかのスマートフォンやタブレット、パソコンを代わりに手早く操作してくれるツールです。ブラウザで端末の画面を見ながらタップでき、AI エージェントも MCP 経由で同じエンジンを使えます。画面に変化があったときに、変わった部分だけをやり取りするので高速です。

どこまで動作確認できているかはプラットフォームによって異なります。先に[対応状況](#対応状況)をご覧ください。

![fast-device-use](docs/media/ja/architecture.gif)

## 0.2.0 の変更点

> **注意: `observe` の `include_ax` の既定値が `true` から `false` に変わりました。** アクセシビリティツリーが必要なときは `observe(include_ax=true)` を呼んでください。名前や文字で対象を探す `click`（`element`・`text`）、`wait_for`、入力の確認は、今も必要なときにアクセシビリティツリーを読みます。

- MCP の `observe`、`act(observe=true)`、`wait_for`、シナリオは対象ごとに relay を 1 つ共有し、画面が変わったときだけフレームを受け取ります。macOS では Android 端末に `screenrecord` H.264 の連続画面を使います。
- Homebrew のインストールは bottle を受け取るので、Xcode は不要になりました。インストールスクリプトはダウンロードの前に対応バージョンを確認します。Homebrew のインストールにも macOS 15.0 以降が必要です。
- 実機の Android 15 で測った値と条件は [AI エージェントから使う（MCP）](#ai-エージェントから使うmcp) の節の終わりにあります。連続画面を使えない Android 端末のポーリング経路は 0.1.2 より遅くなりました。

## どれくらい速いか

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

2026-12-29 には、高負荷の macOS でのタップの往復時間が 791 ms から 172 ms に縮まりました。どこがボトルネックだったか、どう測ったか、ほかに何を改善できるかは [docs/PERFORMANCE.md](docs/PERFORMANCE.md)（韓国語、英語の要約付き）にまとめています。

![どれくらい速いか](docs/media/ja/before-after.gif)

2 回目の改善で、ウィンドウのキャプチャは 512ms から 102ms に、画面上の英単語を探す時間は 850ms から 162ms になりました。どちらも交互に 5 組測定した中央値です。

3 回目の改善は 2026-12-30 に、負荷平均が 200 を超える状態で交互に 5 組ずつ測り、中央値を取りました。同じ韓国語の対象をもう一度探す時間は 6,679ms から 442ms になりました。ウィンドウのキャプチャは 20 組測定して 1,571ms から 1,057ms です。操作して結果を確認するには、以前はツールを 2 回呼び出して 2,866ms かかっていましたが、今は 1 回の呼び出しで 1,563ms です。

0.3.0 では、Android の 1 ステップ（タップして、落ち着いた結果画面を受け取るまで。実機で 0.97 秒）にかかる時間を区間ごとに分けました。画面が止まったと判断するまでの待ちが約 3 分の 1 を占めていました。そこで、その待ちが終わる時刻にすぐ判定し直すようにし、合成画面では 1 ステップあたり 11〜27ms 短くなりました。入力は端末ごとに開いたままの `adb shell` 1 本で送ります。`FAST_DEVICE_USE_ADB_PERSIST=0` にすると従来どおりコマンドごとに起動します。フレーム間隔に合わせて待ちを縮める判定（`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`）も入れましたが、既定では無効です。読み込み表示が続くときは固定の待ちに戻る安全装置を入れた後も、合成画面 11 種のうち 2 種と、調整に使っていない新しい画面 6 種のうち 2 種で描画途中の画面を返したためです。Android で文字から対象を探すとき（`click` の text、`wait_for`、入力の確認）は、連続画面の最新フレームを先に Vision OCR で読みます。合成画面では全体の読み取りが約 80ms でした。`uiautomator dump`（実機で 2.30 秒）は、文字が見つからない、2 か所以上にある、信頼度が低い、暗い幕の後ろにある、線と背景のコントラストが 3:1 より低い、のいずれかのときだけ使います。規則を決めた後に新しく作った合成画面の問い合わせ 14 件では、43% の白い幕の後ろの文字を 1 回押し間違えました。`FAST_DEVICE_USE_ANDROID_OCR=0` にすると 0.2.0 と同じく uiautomator だけを使います。この段落の ms 単位の改善値と OCR の結果はすべて合成画面の値で、実機での前後比較はまだありません。区間の内訳、調査、数値は [docs/PERFORMANCE_RESEARCH.md](docs/PERFORMANCE_RESEARCH.md)（韓国語）に、根拠資料は[参考文献](#参考文献)にあります。

## 速い理由

| 変わった画面だけを送る | モデル呼び出しを減らす |
|---|---|
| ![変わった画面だけを送る](docs/media/ja/change-detection.gif) | ![モデル呼び出しを減らす](docs/media/ja/model-calls.gif) |

![relay](docs/media/ja/relay.gif)

動画の原本（mp4）は `docs/media/<言語>/` に、動画を生成する Remotion のコードは `video/` にあります。

## 対応状況

表の「確認済み」は実機で実行したという意味です。「CI」は GitHub Actions のランナーでは成功したものの、実際のデスクトップではまだ確認していないという意味です。「未確認」はコードはあるが一度も実行していないもの、「—」は機能自体がないものです。

| 機能 | macOS | Windows | Linux (X11) |
|---|---|---|---|
| ウィンドウ一覧と取得 | 確認済み | CI | CI |
| 変化した画面のみ送信 | 確認済み (ストリーム) | CI (ポーリング) | CI (ポーリング) |
| クリックと文字入力（韓国語を含む） | 確認済み | CI | CI |
| 特殊キー | 確認済み | 未確認 | CI (Enter) |
| スクロール | 未確認 | 未確認 | 未確認 |
| MCP サーバー | 確認済み | CI (読み込みのみ) | CI (読み込みのみ) |
| アクセシビリティ・OCR で対象検索 | 確認済み | — | — |
| 操作表示・Esc 停止・音声 | 未確認 | — | — |
| YAML シナリオ | 確認済み | — | — |
| Android (adb) | 確認済み (Android 15, USB) | 未確認 | 未確認 |
| iPhone ミラーリング | 未確認 | — | — |

## インストールと実行

### 対応バージョン

| 対象 | 対応 | 実機で確認 | CI のみ | 未確認 |
|---|---|---|---|---|
| macOS（Apple Silicon） | 15.0 以降 | 27.2（install.sh、Homebrew bottle） | 15（リリースビルド） | 実機の 15、26 |
| macOS（Intel） | 15.0 以降 | — | 15（リリースビルド） | 実機の Intel Mac |
| Windows | 10、11（x64） | — | Windows Server 2025、x64 | Windows 10・11 のデスクトップ。Arm64 版のビルドはなく、Arm64 上の x64 エミュレーションも未確認です |
| Linux | x86_64、glibc 2.35 以降、X11 セッション | — | Ubuntu 22.04（glibc 2.35）、Xvfb | 実機のデスクトップ。Wayland には対応していません。arm64 版のビルドはありません |
| Android 端末 | 5.0（API 21）以降 | 15（USB、adb） | — | 14 以前。連続画面を 180 秒ごとにつなぐ動作（13 以前の `screenrecord` の上限）は偽のヘルパーでのみ試験しました |
| iPhone | Mac の iPhone ミラーリングを使うため Apple の条件に従います（macOS 15 以降、iOS 18 以降、Apple シリコンまたは T2 チップ搭載 Mac、一部地域では提供なし） | — | — | すべて |
| Python（ソースからのインストール） | 3.12 以降 | 3.13（macOS の単体テスト） | 3.12 | 3.14 |

最小バージョンの根拠: 同梱の macOS 用ヘルパー（`fast_device_use_stream`、`fast_device_use_h264`、`scu_fx`）は macOS 15.0 向けにビルドされています（`vtool -show-build`）。Linux 版に同梱の `libgcc_s` は `GLIBC_2.35` を必要とします。Android は 5.0 で追加された `adb exec-out` を使います。Android の連続画面は端末内蔵の `screenrecord` の H.264 出力を使い、macOS でのみ有効です。使えない端末はポーリングでのキャプチャに戻ります。これより古いシステムでは、インストーラーは何もダウンロードせずに止まります。

Python や uv を用意する必要はありません。インストーラーは sudo や管理者権限を使わず、ユーザーフォルダーの中だけにインストールします。その前に SHA-256 が一致するかを確認します。インストールが終わったら、ターミナルを開き直してください。

### macOS

macOS 15.0 以降が必要です（上の表を参照）。初めて実行するときは、「システム設定 > プライバシーとセキュリティ」でターミナルに**画面収録**と**アクセシビリティ**を許可してください。インストールには Homebrew か curl のどちらかを使います。

```bash
brew install bamin0422/tap/fast-device-use
```

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

### Windows

Windows 10 または 11（x64）が必要で、PowerShell から実行します。通常の権限で動かすと、管理者権限で開いたウィンドウには入力できません。

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### Linux

x64 の **X11 セッション**と、GNOME、KDE、Xfce、Openbox などの EWMH に対応したウィンドウマネージャーが必要です。Wayland には対応していません。コンポジットを無効にしていると、隠れたウィンドウをキャプチャしたときに上に重なったウィンドウも写ります。インストールには curl か Homebrew のどちらかを使います。

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

```bash
brew install bamin0422/tap/fast-device-use
```

インストール後:

```bash
fast-device-use devices          # 操作できるウィンドウと端末の一覧
fast-device-use serve            # 表示された URL をブラウザで開く
```

アンインストール:

```bash
brew uninstall fast-device-use                                     # Homebrew
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh -s -- --uninstall    # curl
```

```powershell
$env:FAST_DEVICE_USE_UNINSTALL=1; irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### 自動アップデート

`install.sh` か `install.ps1` でインストールした場合は、自動で新しいバージョンに更新されます。既定で有効です。

- `serve` か `mcp` の起動から約 5 秒後に、バックグラウンドで 1 日 1 回このリポジトリの最新リリースを確認します。接続先は `https://api.github.com/repos/bamin0422/fast-device-use/releases/latest` と `https://github.com/bamin0422/fast-device-use/releases/download/` 以下のリリースファイルだけで、リクエストに端末やユーザーの情報は含めません。
- 新しいバージョンは、下書きでもプレリリースでもない、より新しい正式リリースで、アーカイブが同じリリースの `.sha256` と一致し、新しいプログラムが起動してそのバージョンを返したときだけ使います。次回の起動から反映されます。どこかで失敗すると、インストール済みのバージョンがそのまま残ります。
- バージョンごとにフォルダー（`versions/<バージョン>`）があり、`current` が使用中のものを指します。すでに動いているサーバーのファイルはそのまま残り、どこからも使われなくなった古いバージョンは後で削除します。
- Windows では実行中のプログラムのファイルを置き換えられないため、新しいバージョンをダウンロードしておき、fast-device-use が 1 つも動いていないときに切り替えます。実機の Windows PC では確認していません。
- Homebrew、pip、uv、ソースからの実行は変更しません。更新コマンド（例: `brew upgrade fast-device-use`）を stderr と `~/.fast-device-use/update.log` に書くだけで、MCP が使う stdout には何も書きません。
- 0.2.0 以前のインストールには更新機能がありません。インストールコマンドをもう一度実行してください。動いているサーバーはそのまま動き続けます。
- すぐに更新: `fast-device-use update`。確認だけ: `fast-device-use update --check`。
- 自動確認を止めるには `FAST_DEVICE_USE_AUTO_UPDATE=0` を設定します（MCP ではサーバー設定の `env` に入れます）。
- 限界: チェックサムはアーカイブと同じリリースから取得します。壊れたダウンロードや途中で切れたダウンロードは防げますが、リポジトリのアカウントを乗っ取った人がリリースを差し替えた場合は防げません。

### インストール時のエラー

| メッセージ | 対処 |
|---|---|
| `brew install` が "Xcode … is below the minimum supported version" または "Your Command Line Tools are below the minimum supported version" で止まる | 0.1.2 には bottle がないため、Homebrew がソースビルドとみなして Xcode を検査します。bottle 入りのリリースが出るまでは curl でインストールしてください。Xcode を更新する必要はありません。 |
| `needs macOS 15.0 or later`、`needs glibc 2.35 or later`、`needs Windows 10 or later (x64)`、`needs an x64 (AMD64) PC` | 上の表より古いシステムです。何もダウンロード・変更していません。 |
| `Checksum mismatch` | ダウンロードしたファイルが壊れているか不完全です。インストーラーをもう一度実行してください。 |
| `The downloaded program did not start` | 既存のインストールは変わっていません。表示されたメッセージを issue で知らせてください。 |
| `Unsupported system` | この OS または CPU 向けのビルドはありません。 |

### 開発者向け（ソースから実行）

[uv](https://docs.astral.sh/uv/) と GitHub CLI が必要です。macOS では Xcode コマンドラインツールも必要です。Linux ではさらに、`evdev` をビルドするための C コンパイラーと Linux ヘッダーを用意してください。

```bash
gh repo clone bamin0422/fast-device-use
cd fast-device-use
uv sync
uv run fast-device-use devices
uv run fast-device-use serve
```

macOS では Swift のヘルパーもビルドします。

```bash
sh scripts/build.sh
```

## エンジン API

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

## AI エージェントから使う（MCP）

```bash
claude mcp add fast-device-use -- fast-device-use mcp
```

モデル自身が判断する `agent_task` と音声入力を使うには、ソースからのインストールか追加のツールが必要です。そのほかの機能はインストールしたプログラムだけで動きます。

ツールは `status`、`list_targets`、`observe`、`act`、`stop`、`resume`、`run_scenario` と音声ツールです。Windows と Linux にはまだアクセシビリティツリーと OCR がないので、エージェントは座標を指定してクリックします。また、この 2 つではキー操作の `cmd` が `ctrl` に置き換わります。

`observe` と `act` が画面を見る方法（0.2.0 から）:

- 対象ごとに relay が 1 つ動き続け、画面が変わったときだけフレームを渡します。Mac のウィンドウは ScreenCaptureKit のストリームです。Android は macOS では連続画面を使います。端末の `screenrecord` の H.264 出力を VideoToolbox でデコードし、端末にアプリを入れず、画面をファイルに残しません。連続画面を使えない端末と Windows・Linux はポーリングでのキャプチャです（`FAST_DEVICE_USE_ANDROID_STREAM=0` なら Android もポーリング）。`observe`、`act(observe=true)`、`wait_for`、シナリオ、`agent_task` がこれを共有し、最新のフレームと変わった領域を返します。
- `act(observe=true)` は操作が終わった後に取得したフレームだけを使います。画面が変わったら止まるまで待ち、`settle_timeout` 秒（既定 2 秒）以内に変わらなければ `changed_after_action: false` と答えます。
- アクセシビリティツリーと OCR は、要求したとき（`observe(include_ax=true)`。0.1.2 までは既定が `true`、0.2.0 から `false`）か、名前や文字で対象を探すとき（`click` の `element`・`text`、`wait_for`、入力の確認）だけ読みます。
- relay が失敗したり切れたりすると単発キャプチャに戻り、`relay: {"used": false, "reason": ...}` で知らせます。使われない relay は 60 秒後に止まります（`FAST_DEVICE_USE_RELAY_IDLE_S`）。`FAST_DEVICE_USE_RELAY=0` で使わなくなります。
- 実機の Android 15（USB）で交互に 5 回ずつ測った `act(observe=true)` 4 ステップの中央値は、0.1.2 が 4.34 秒、0.2.0 の連続画面が 3.75 秒でした。返したフレームが切り替わりの途中だった回数は 2 回と 0 回でした。**連続画面を切ったポーリングは 5.05 秒で 0.1.2 より遅く**、切り替わり途中の画面を 3 回返しました。連続画面を使えない Android 端末はこの経路を使います。開発中にポーリングの relay だけを入れた版は 6.47 秒まで遅くなりました（同じ回の 0.1.2 は 4.88 秒）。原因は、操作前に始まったキャプチャの終了を待ち、画面が止まったかをもう 1 回撮っていたことです。
- 既定の observe 呼び出しは、変わった画面で 3.16〜3.30 秒から 0.04〜0.05 秒に、変わらない画面で 0.79 秒から 0.03 秒になりました。**ただし 0.1.2 は既定でアクセシビリティツリーを読み、0.2.0 は読まないため、同じ処理の比較ではありません。** 0.2.0 で `include_ax=true` にすると 2.30 秒かかります。連続画面と screencap の色の差はピクセル平均 2.17/255 でした。Android 14 以前は確認していません。測り方と区間ごとの値は [docs/TESTING.md](docs/TESTING.md) にあります。

## セキュリティ

- HTTP サーバーは `127.0.0.1` でのみ待ち受けます。`0.0.0.0` などほかのアドレスで公開するオプションはありません。MCP サーバーは stdio で通信するため、ポートを開きません。
- `serve` を実行するたびに新しいトークンを発行します。トークンのないリクエストや、`Host` が `127.0.0.1`/`localhost` 以外のリクエストには 403 を返します。設定する項目はありません。
- トンネルやリバースプロキシ、ポート転送でポートを外部に公開しないでください。TLS もレート制限もないため、トークン付きの URL を知っている人は誰でも画面を見て入力できます。遠隔で使う必要があるときは、自分だけがアクセスできる SSH ポート転送（`ssh -L`）を使い、両側のポート番号をそろえてください。
- 押そうとする位置が別のウィンドウに隠れているときはクリックしません。
- `stop` を呼ぶとすべての入力が止まります。Esc の長押しや音声の「停止」で止められるのは macOS だけです。
- MCP のエージェントは、パスワードやトークンに見える文字列は入力しません。メッセンジャーやメールのウィンドウでは宛先の確認を求めます。HTTP 入力にはこの 2 つのチェックがないので、エージェントにトークンを渡さないでください。

## テスト

```bash
uv run python -m unittest discover -s tests     # 単体テスト
uv run python scripts/smoke.py                  # テスト用ウィンドウでエンジン全体を確認（実際のポインターが動きます）
uv run python scripts/latency_bench.py          # 区間ごとの遅延（macOS）
uv run python scripts/settle_bench.py           # Android の静止判定、合成画面（端末なしで約 25 秒）
uv run python scripts/ocr_bench.py              # Android の文字探し（OCR）、合成画面（端末なしで約 5 秒）
```

設計は [docs/DESIGN.md](docs/DESIGN.md)、モデルとストリーミングの調査は [docs/RESEARCH.md](docs/RESEARCH.md) にまとめています（どちらも韓国語です）。

## どの技術で速いのか

```mermaid
flowchart LR
    A["エージェント（MCP）またはブラウザ"] -->|"act: 複数の手順を 1 回で"| B["actions"]
    B -->|"タップ、入力、キー"| D["端末またはウィンドウ"]
    D --> R["relay（対象ごとに 1 つ）"]
    R -->|"画素が変わったときだけフレーム"| S["停止判定: 0.3 秒新しいフレームなし"]
    S -->|"変わった領域だけ切り出し"| A
    B -.->|"名前で探す"| X["アクセシビリティツリー / uiautomator"]
    B -.->|"文字で探す"| V["Vision OCR"]
```

| 技術 | 内容 | 短縮する時間 | 場所 |
|---|---|---|---|
| 対象ごとに relay を 1 つ | `observe`、`act(observe=true)`、`wait_for`、シナリオが呼び出しのたびにキャプチャせず、対象ごとに動き続ける画面の流れを 1 つ共有します | 呼び出しごとの起動とキャプチャの時間 | `src/fast_device_use/relay.py` |
| macOS ウィンドウのストリーム | ScreenCaptureKit の `SCStream` がウィンドウのフレームを送り、ヘルパーが 4 ピクセルおきに画素を取り出して、最後に送ったフレームと 0.1% 以上違うときだけ渡します | 画面の変化に気づくまでの時間 | `native/fast_device_use_stream.swift` |
| Android の連続画面 | `adb exec-out screenrecord --output-format=h264 -` を Mac の VideoToolbox でデコードします。screenrecord は画面が変わったときだけフレームを送ります。スマートフォンには何もインストールせず、フレームはメモリにだけ置きます | 操作のたびにスクリーンショットを撮る時間 | `native/fast_device_use_h264.swift`、`relay.py` |
| 停止判定 | 新しいフレームが 0.3 秒来なければ画面が止まったとみなします（Android はエンコードと USB の遅延として 0.25 秒を足します）。2 秒を過ぎたらそれ以上待ちません | 描画途中の画面を返すこと、必要以上に待つこと | `relay.py` |
| 変わった領域だけ送る | 1/4 サイズのグレースケールでフレームを比べます。変わった画素が 0.4% 未満なら画像なしで「変化なし」だけを返し、そうでなければ長辺 1280 ピクセルのキャプチャから変わった枠（余白 24 ピクセル）だけを切り出して送ります | モデルに送る画像トークン | `src/fast_device_use/observe.py`、`engine.py` |
| 1 回で複数の手順 | `act` は手順の一覧を途中の観察なしで実行し、`act(observe=true)` は同じ呼び出しで結果画面を返します | モデルの呼び出し回数 | `src/fast_device_use/actions.py`、`server.py` |
| 画像なしで対象を探す | 名前は macOS のアクセシビリティツリー（`AXUIElement`）か Android の `uiautomator dump` から、文字は Vision OCR で探します。英数字の対象は高速な OCR を先に使い、以前に見つけた対象は前回の位置から読み直します | ボタンを探すためにスクリーンショットを送ること | `src/fast_device_use/driver_mac.py`、`android.py`、`ocr.py`、`actions.py` |
| 停止判定をちょうどの時刻に（0.3.0） | 0.05 秒ごとに起きて確かめるのをやめ、0.3 秒の待ちが終わる時刻にすぐ判定し直します | 1 ステップあたり 11〜27ms（合成画面） | `relay.py` |
| 常駐 adb シェル（0.3.0） | タップや入力を端末ごとに開いたままの `adb shell` 1 本で送り、コマンドの後の目印で終わりと終了コードを読みます。シェルが切れたら、そのコマンドだけ新しい adb プロセスで送ります | コマンドごとに adb プロセスとシェルセッションを開く時間 | `android.py` |
| Android の文字探しを OCR で先に（0.3.0） | 最新フレームを Vision で読み、単語の枠を使います。同じフレームは読み直さず、変わった帯だけを読みます。確かでなければ `uiautomator dump` に回します | 文字探し 1 回が 2.30 秒（実機）→ 約 0.08 秒（合成画面、見つかった場合） | `src/fast_device_use/screen_text.py`、`actions.py` |

測定値は次のとおりです。詳しい条件はリンク先の文書にあり、モデルの応答時間は含みません。

| 項目 | 前 | 後 | 条件 |
|---|---|---|---|
| 画面変化の検出（macOS） | 280ms（スクリーンショットの繰り返し） | 28ms（ストリーム） | Apple M1、変化 20 回、2026-12-28（[RESEARCH.md](docs/RESEARCH.md) 4 節） |
| 1 つの作業の画像トークン / モデル呼び出し | 35,154 / 5 回 | 2,852 / 2 回 | Apple M1、2026-12-28（[どれくらい速いか](#どれくらい速いか)） |
| タップの往復（macOS） | 791ms | 172ms | 高負荷の Mac、交互 3 回の中央値、2026-12-29（[PERFORMANCE.md](docs/PERFORMANCE.md)） |
| `act(observe=true)` 4 ステップ（Android 15、USB） | 4.34 秒（0.1.2） | 3.75 秒（0.2.0 の連続画面） | 交互 5 回の中央値、遷移中の画面 2 回 → 0 回（[TESTING.md](docs/TESTING.md)） |

## 参考文献

上の技術の根拠です。文書と論文は 2026-12-30 に直接開きました。論文のタイトル、著者、年、arXiv 番号は arXiv のページで、内容は要旨で確認しました。ただし AdaT と WaitLens（20、21 番）は公開 PDF の本文を読み、引用した数値を表と節で確かめました。

**そのまま実装したもの**

1. Apple. "SCStream". ScreenCaptureKit ドキュメント. <https://developer.apple.com/documentation/screencapturekit/scstream>（macOS ウィンドウのストリーム）
2. Apple. "VTDecompressionSession". VideoToolbox ドキュメント. <https://developer.apple.com/documentation/videotoolbox/vtdecompressionsession>（Android の H.264 デコード）
3. Android Open Source Project. `screenrecord.cpp`. frameworks/av, main ブランチ. <https://android.googlesource.com/platform/frameworks/av/+/refs/heads/main/cmds/screenrecord/screenrecord.cpp>（`--output-format=h264`、1 回あたり最大 180 秒）
4. Android Developers. "Android Debug Bridge (adb)". <https://developer.android.com/tools/adb>（端末の接続とシェルコマンド）
5. Android Open Source Project. uiautomator `DumpCommand.java`. frameworks/base, main ブランチ. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/uiautomator/cmds/uiautomator/src/com/android/commands/uiautomator/DumpCommand.java>（Android のアクセシビリティツリー）
6. Apple. "AXUIElement.h". Application Services ドキュメント. <https://developer.apple.com/documentation/applicationservices/axuielement_h>（macOS のアクセシビリティツリー）
7. Apple. "VNRecognizeTextRequest". Vision ドキュメント. <https://developer.apple.com/documentation/vision/vnrecognizetextrequest>（文字で対象を探す）
8. Model Context Protocol. "Specification" (2025-11-25). <https://modelcontextprotocol.io/specification/2025-11-25>（MCP サーバー）
9. Anthropic. "Vision". Claude 開発者ドキュメント. <https://platform.claude.com/docs/en/build-with-claude/vision>（表の画像トークン推定）

**考え方を借りたもの**

10. T. Ding, J. Zhou, L. Liang. "Clicking the Past: When Screen History Misdirects Computer-Use Agents". arXiv:2612.33907, 2026. <https://arxiv.org/abs/2612.33907>（過去の画面を積み重ねて送らず、今の画面だけを返す）

**比較しただけのもの**

11. B. Li, N. Shi. "Agent-Computer Observation Interfaces Enable Dynamic Computer Use". arXiv:2606.29472, 2026. <https://arxiv.org/abs/2606.29472>（操作と切り離した観察の層。relay に最も近い構造）
12. Z. Zhu, J. Jiang, Y. Xia. "GUI-Geass: Reducing the Cost of GUI Agents via Region-of-Interest Observation". arXiv:2612.08556, 2026. <https://arxiv.org/abs/2612.08556>（低解像度の全画面と高解像度の注目領域を一緒に送る）

**0.3.0 でそのまま実装したもの**

13. Android Open Source Project. `input.sh`. frameworks/base, main ブランチ. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/input/input.sh>（`input` は `cmd input` を呼ぶだけで、コマンドごとの費用は adb プロセスとシェルセッションにある。常駐シェル）
14. Android Open Source Project. "services.md". packages/modules/adb, main ブランチ. <https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/docs/dev/services.md>（`shell:` のセッション 1 つにコマンドを続けて送る）
15. Android Open Source Project. `InputShellCommand.java`. frameworks/base, main ブランチ. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/services/core/java/com/android/server/input/InputShellCommand.java>（タップの時間にアプリの処理完了待ちが含まれる根拠）
16. Apple. "boundingBox(for:)". Vision ドキュメント, `VNRecognizedText`. <https://developer.apple.com/documentation/vision/vnrecognizedtext/boundingbox(for:)>（OCR の行の中で単語の枠を得る）
17. Material Components for Android. dialog `tokens.xml`. master ブランチ. <https://github.com/material-components/material-components-android/blob/master/lib/java/com/google/android/material/dialog/res/values/tokens.xml>（`m3_comp_scrim_container_opacity` 0.32。幕の後ろの文字を判定する基準）

**0.3.0 で比較したもの**

18. Android Developers. "UiAutomation". <https://developer.android.com/reference/android/app/UiAutomation>（`waitForIdle`: 静かな時間で idle を判定する。停止判定と同じ原理）
19. mobile.dev. Maestro `ScreenshotUtils.kt`. <https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/utils/ScreenshotUtils.kt>（スクリーンショットの差が 0.5% 以下なら静止とみなす基準。適応型の判定と比較）
20. S. Feng, M. Xie, C. Chen. "Efficiency Matters: Speeding Up Automated Testing with GUI Rendering Inference". ICSE 2023. arXiv:2212.05203. <https://arxiv.org/abs/2212.05203>（描画状態を学習モデルで判定する。推論 43.02ms のため、フレーム判定の代わりには使わない）
21. S. Ikeura ほか 8 名. "WaitLens: Temporal VLM-Based Adaptive Waiting for Industrial GUI Testing Agents". arXiv:2610.32482, 2026. <https://arxiv.org/abs/2610.32482>（産業データで固定の待ちが測定時間の 42.3%。VLM で待ちを縮めると早すぎる返却の率が 0.13% から 15.64% に増える。適応型を既定で有効にしない根拠の 1 つ）

**0.3.0 で判定の基準にしたもの**

22. W3C. "Web Content Accessibility Guidelines (WCAG) 2.2". 達成基準 1.4.3、1.4.11. <https://www.w3.org/TR/WCAG22/#contrast-minimum>（大きな文字と UI 部品の最低コントラスト 3:1。線と背景のコントラストがこれより低い文字は幕の後ろとみなして回す）

## ライセンス

[MIT](LICENSE)
