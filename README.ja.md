<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><a href="README.md">English</a> | <a href="README.ko.md">한국어</a> | <b>日本語</b> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-device-use

fast-device-use は、スマートフォンやコンピューターを遠隔操作するツールです。ブラウザーで端末の画面を見ながら自分でタップすることも、AI エージェントに操作を任せることもできます。エージェントとは MCP でつなぎます。MCP（Model Context Protocol）は、AI エージェントが外部のツールを呼び出すための標準プロトコルです。

操作のたびに画面全体を撮って送ることはしません。画面のうち変わった部分だけを送り、タップや入力などの複数の操作は 1 回のリクエストでまとめて実行します。そのため、モデルの呼び出し回数とモデルに送る画像の量が減ります。

![1 つの作業で、手順ごとにスクリーンショットを送る方法はモデルを 5 回呼び出し、画像トークンを 35,154 使います。fast-device-use は 2 回の呼び出しで 2,852 です。最初の呼び出しでタップ、入力、Enter、確認をまとめて送り、画面は変わった部分だけを受け取ります。2026-12-28 に Apple M1 の Mac でテストウィンドウを使って測った値で、モデルの応答時間は含みません。](docs/media/ja/flow.gif)

画像トークンは、モデルが画像を読むときに数える単位です。画像が大きいほど増え、料金もこの数で計算されます。図の値は Anthropic のドキュメントにある計算式で出した推定値です。

## 実際の動作

fast-device-use が各プラットフォームを操作する画面を録画したものです。macOS、Windows、Android、iOS の動画では、Claude のモデルが MCP ツールを自分で呼び出して操作しており、座標は与えていません。画面が動いている間は元の速さで再生します。モデルの応答を待つ間に画面が止まっている区間は 1 秒前後に縮め、最初の操作の前と最後の操作の後の空き時間も切り落としました。最後の画面を 1.8 秒見せてから最初に戻ります。実機ではなく、仮想マシン、仮想環境、エミュレーター、シミュレーターで撮りました。動画の長さは性能の数値ではありません。

<table>
<tr>
<td width="50%" valign="top"><img src="docs/media/demo/mac-calc.gif" alt="macOS の計算機ウィンドウです。数字と演算キーが順に押され、表示に 128×37 と 4,736 が出ます。AI が操作している間、ウィンドウの縁が光ります。"><br>macOS の計算機: 128 × 37（macOS 仮想マシン）</td>
<td width="50%" valign="top"><img src="docs/media/demo/windows-settings-nav.gif" alt="韓国語の Windows 11 の設定ウィンドウです。AI が左のメニューの個人用設定を押し、もう一度押してから色の画面を開きます。表示されているコンピューター名は DEMO-PC です。"><br>Windows 11 の設定: 個人用設定を経て色の画面を開く（仮想マシン）</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/demo/linux-mousepad-menu.gif" alt="2 行の文字が入った Mousepad エディターです。View メニューが開き、Line Numbers を選ぶと左に行番号 1 と 2 が出ます。"><br>Mousepad: View メニューから Line Numbers をオンにする（仮想環境の X11 デスクトップ）</td>
<td width="50%" valign="top"><img src="docs/media/demo/android-multi.gif" width="48%" alt="エミュレーター上の韓国語の Android 設定です。検索ボックスを押して韓国語の検索語を入力し、結果を押すと画面消灯の時間の画面が出ます。上の帯に、実機ではなくエミュレーターで撮ったと書かれています。"> <img src="docs/media/demo/ios-settings-menu.gif" width="48%" alt="シミュレーター上の韓国語の iOS 設定です。一般を押し、続いてキーボードの画面が出ます。"><br>左: Android の設定で検索して画面消灯の時間の画面を開く（Android エミュレーター）。右: iOS の設定で一般を経てキーボードの画面を開く（iOS シミュレーター）</td>
</tr>
</table>

## 主な機能

- ブラウザーで端末の画面を見ながら、タップ、文字入力、キー送信ができます。
- AI エージェントが画面を読み取って操作します。ボタンは座標の代わりに名前や画面上の文字で探せます（macOS、Android）。Windows と Linux では名前でのみ探します。
- 複数の操作を 1 回で送り、その結果の画面を同じ呼び出しで受け取ります。
- 操作の手順を YAML シナリオに書いておき、再実行できます（macOS）。
- macOS、Windows、Linux（X11）では、AI が操作している間、AI カーソル、ウィンドウの縁を流れる色、カーソルの周りだけを明るく残してウィンドウを薄く暗くする照明で、何をしているかを示します。既定で有効で、`FAST_DEVICE_USE_FX=0` で無効にできます。効果は別のヘルパープロセスが描くので、操作は効果を待ちません（以前は macOS でクリックごとに 0.22 秒長くなっていました）。この効果は AI が受け取る画面には入りません。Wayland と、コンポジターのない X11 では無効になります。
- Python からエンジンを直接呼び出せます。使い方は [docs/USAGE.md](docs/USAGE.md#日本語) にあります。

## 対応環境

| 対象 | 必要な環境 | 確認の程度 |
|---|---|---|
| macOS | 15.0 以降、Apple Silicon または Intel | Apple Silicon の実機で確認済み |
| Windows | 10、11（x64） | Windows 11 実機 1 台で確認 |
| Linux | x86_64、glibc 2.35 以降、X11 セッション（Wayland は非対応） | 仮想 x86_64 環境でのみ試験（GitHub Actions、Ubuntu 22.04、Xvfb） |
| Android | 5.0 以降、adb で接続 | Android 15 の実機で確認済み（macOS、USB） |
| iPhone | Mac の iPhone ミラーリング | 未確認 |
| iPhone | ケーブル接続（WebDriverAgent）、Xcode のある macOS | iPhone XS Max（iOS 18.7.13）の実機で確認 ([docs/IOS.md](docs/IOS.md)) |

「確認済み」は実機で動かしたという意味です。Linux は仮想環境でのみ試しており、実際のデスクトップでは確認していません。Windows では UI Automation で名前から対象を探します（`FAST_DEVICE_USE_UIA=0` で無効）。Linux では Linux のアクセシビリティインターフェースである AT-SPI で名前から対象を探します（`FAST_DEVICE_USE_ATSPI_FIND=0` で無効）。模擬のアクセシビリティバスでのみ試しており、実際のアプリでは動かしていません。スクリーンショットの文字（OCR）で対象を探す機能は macOS でのみ使えます。機能ごとの確認状況と最低バージョンの根拠は [docs/INSTALL.md](docs/INSTALL.md#日本語) にあります。ケーブルでつないだ iPhone では、タップ、韓国語と英語の入力、スクロール、戻る、ホーム画面からのアプリ起動、Safari を確認しました。実機でタップしてから落ち着いた画面を受け取るまでは 5 回の中央値で 2.4 秒で、1 台で測った値です。最初の準備には Mac の Xcode と自分の Apple アカウントが必要で、ビルドするとその iPhone がアカウントの開発用デバイスとして登録されます。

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

`app` には一覧に出てくるアプリ名を使います。macOS はアプリ名をシステムの言語で表示するため、日本語の macOS では「チェス」、英語の macOS では "Chess" です。幅 100 未満または高さ 60 未満のウィンドウ（macOS はポイント、Windows と Linux はピクセル）は、ツールチップや小さなポップアップとみなして一覧から外します。幅 230 ポイントの macOS 標準の電卓ウィンドウは一覧に出ます。タップや入力は `act` で行います。ツールの一覧とそれぞれの動作は [docs/USAGE.md](docs/USAGE.md#日本語) にあります。

`observe` は既定で画面の画像と変わった領域の情報を返し、アクセシビリティツリーは付けません。スクリーンリーダーが読むボタンと文字の一覧であるアクセシビリティツリーも必要なら、`observe(include_ax=true)` で呼び出してください。0.1.2 から更新する場合の変更点は [docs/USAGE.md](docs/USAGE.md#日本語) の「0.2.0 の変更点」にあります。

エージェントをつなぐと、操作する画面の画像と文字は、そのエージェントが使う AI モデルに送られます。パスワードや個人情報が表示される画面は操作対象に選ばないでください。

### ブラウザーでの操作

```bash
fast-device-use devices          # 操作できるウィンドウと端末の一覧
fast-device-use serve            # 表示されたアドレスをブラウザーで開く
```

`serve` は、このコンピューターの中からしか接続できないアドレス（`127.0.0.1`）で待ち受けます。実行するたびに新しいトークン付きのアドレスを表示します。

## 性能測定の結果

![Android 15 の実機で 0.2.0 と 0.3.0 を比べた棒グラフです。4 つの流れの 56 ステップのうち、連続画面が切れたステップは 17 から 0、画面が変わっている途中に返した結果は 4 から 0 です。メール 4 ステップの中央値は 3.84 秒から 3.64 秒、タップの伝達は 0.119 秒から 0.077 秒です。棒の長さは各項目の 0.2.0 の値を 100% とした割合です。](docs/media/ja/bars.gif)

<!-- android-numbers: docs/motion/src/data.json と同じ値にすること -->
Android は 2026-12-30 に、実機の Android 15 を USB でつなぎ、負荷平均 5〜20 の Mac で 0.2.0 と 0.3.0 を交互に測りました。いちばん大きく良くなったのは安定性です。タブ移動、カレンダー、掲示板一覧、組織図のスクロールの 4 つの流れを 4 回ずつ回した 56 ステップで、連続画面が切れてポーリングや単発キャプチャーで処理したステップは 17 から 0 になりました。画面が変わっている途中に返した結果も 4 から 0 になりました。メールの 4 ステップを 5 回ずつ回したところ、0.2.0 は 1 回失敗し、0.3.0 はすべて成功しました。失敗した 1 回は、結果画面が止まる前に返したものです。速度はほぼ同じです。メール 4 ステップの中央値は 0.2.0 が 3.84 秒（成功した 4 回）、0.3.0 が 3.64 秒で、4 つの流れのステップ中央値は 0.775 秒と 0.769 秒でした。タップを端末に届ける時間は 0.119 秒から 0.077 秒に縮みました。連続画面とは、画面が変わるたびに端末が送る H.264 の映像です。これを使えない端末は、一定間隔でキャプチャーするポーリングに戻ります。0.2.0 で測ったポーリング経路は 0.1.2 より遅くなりました。

macOS の 4 項目は、2026-12-28 に Apple M1 でテストウィンドウを 1 つ開いて測りました。画面の変化検出は 280ms から 28ms、トースト読み取りは 986ms から 127ms、補完候補の選択は 1,878ms から 598ms、制限時間ボタンは 1,371ms から 406ms になりました。画面の変化検出は変化 20 回の中央値です。残りの 3 項目は 10 回の中央値です。モデルの応答時間は含みません。同じ条件で、制限時間ボタンを押し損ねた回数は 10 回中 5 回から 0 回になりました。

<!-- android-ocr-default: 既定値を変えたら 4 つの README でこの段落だけを直す -->
Android で画像の文字を読む OCR を使って対象を先に探す機能は 0.3.0 で追加され、既定では無効です。`FAST_DEVICE_USE_ANDROID_TEXT=ocr` で有効にすると、合成画面での文字探し 1 回は約 0.08 秒でした。ただし、ダイアログや半透明の幕に隠れたボタンを押すことがあります。

回ごとの値と測定条件は [docs/BENCHMARKS.md](docs/BENCHMARKS.md#日本語) にあります。ボトルネックの分析は [docs/PERFORMANCE.md](docs/PERFORMANCE.md) にあります。Android の 1 手順の時間の内訳は [docs/PERFORMANCE_RESEARCH.md](docs/PERFORMANCE_RESEARCH.md) に、実機での測り方は [docs/TESTING.md](docs/TESTING.md) にまとめました。

### Android ミッションの速度

Galaxy S22 で測りました。

| ミッション | fast-device-use | phone-harness | scrcpy |
|---|---:|---:|---:|
| Chrome で天気を検索 | **4.6 秒** | 16.5 秒 | 失敗 |
| 設定でバッテリーを検索 | **3.8 秒** | 17.0 秒 | 7.8 秒（一部失敗） |
| 電卓 128×37 | **1.0 秒** | 26.4 秒 | 2.2 秒 |
| ストアでカカオマップを検索 | **2.5 秒** | 失敗 | 6.9 秒（一部失敗） |

- fast-device-use は 4 つのミッションすべてに成功し、最も速くなりました。
- phone-harness より 4〜26 倍、scrcpy より 2〜3 倍速いです。

測定方法と段階ごとの時間は [docs/ANDROID_BENCHMARK.md](docs/ANDROID_BENCHMARK.md)（韓国語）にあります。

### Claude computer use との速度比較

| OS | タスク | fast-device-use | 成功 | Claude computer use | 成功 |
|---|---|---:|---:|---:|---:|
| Windows | 設定の検索ボックスに文字を入力 | **8.1 秒** | 5/5 | 11.2 秒 | 5/5 |
| Windows | 電卓のメニューから関数電卓に切り替え | **9.0 秒** | 5/5 | 12.5 秒 | 5/5 |
| Windows | 設定の一覧をホイールで 5 段スクロール | 8.1 秒 | 5/5 | 8.1 秒 | 5/5 |
| Windows | 電卓 7 + 8 = | **6.0 秒** | 5/5 | 16.1 秒 | 5/5 |
| macOS | 計算機 128 × 37 | **5.3 秒** | 5/5 | 6.1 秒 | 5/5 |
| macOS | システム設定の検索ボックスに文字を入力 | **6.4 秒** | 5/5 | 8.7 秒 | 5/5 |
| macOS | Safari で検索 | **9.2 秒** | 5/5 | 16.1 秒 | 5/5 |
| macOS | Finder でダウンロードフォルダを開く | **5.7 秒** | 5/5 | 6.1 秒 | 5/5 |

時間はタスクごとに 5 回実行した作業時間の中央値です。作業時間はツールが接続されてからモデルが回答を終えるまでで、モデルの応答時間を含みます。両方とも同じモデル claude-sonnet-5-6（effort medium）と同じタスク文を使い、座標は伝えていません。Claude computer use の値は Claude アプリで測ったものではありません。Anthropic が公開している computer use ツールの仕様と、参照実装の待機・縮小の値に従って作った実行器に同じモデルをつないで測りました。Windows は Windows 11 x64 の実機 PC で、macOS は Mac 上の macOS 26 仮想マシン（画面 1024×768）で測りました。測った fast-device-use のコミットは Windows が dc5b116、macOS が 5b1781f です。Windows の Claude computer use の値は、同じ日に同じ PC で fast-device-use より先に測りました。Windows のスクロールは差が 0.1 秒未満で、両者はほぼ同じです。この結果は上の 8 つのタスクに限ったもので、ほかの作業でも速いという意味ではありません。

## 適用技術

![操作の後に画面が止まったとみなすタイミングを示す時間軸です。タップの後に新しいフレームが届き、最後のフレームから 0.3 秒間（Android は 0.35 秒間）新しいフレームがなければ止まった画面とみなして、その画面を返します。Android では、タップから 0.25 秒以内に届いたフレームを結果に数えません。2 秒を過ぎるとそれ以上は待ちません。時間軸は実際の比率で、フレームの到着時刻は例です。](docs/media/ja/settle.gif)

- **relay**：操作する対象ごとに 1 つずつ動くバックグラウンドスレッドで、画面の流れを受け取り続けます。ツールを呼ぶたびにキャプチャーを始め直すことはありません。使われない relay は 60 秒後に止まります。
- **変化だけを受け取る画面の流れ**：macOS のウィンドウは ScreenCaptureKit のストリームで受け取ります。Android では、端末に入っている `screenrecord` が出す H.264 の映像を Mac の VideoToolbox でデコードします。スマートフォンには何もインストールしません。この流れを使えない端末と、Windows、Linux は一定間隔でキャプチャーします。
- **静止の判定**：図のように、新しいフレームが 0.3 秒間（Android は 0.35 秒間）来なければ画面が止まったとみなします。描画途中の画面を返さないためです。Android では内容が最後に変わった時点から時間を測るため、ステータスバーの変化は数えません。端末上のエージェントがタップを検知したのに画面遷移をまだ検知していなければ、遷移を最大 0.7 秒待ちます。
- **変わった領域だけを送る**：変わった画素が 0.4% 未満なら画像なしで「変化なし」だけを返します。それ以上なら変わった枠だけを切り出して送ります。
- **画像なしで対象を探す**：macOS では名前をアクセシビリティツリーから、文字を Vision OCR で探します。Android では端末上で起動したエージェントがアクセシビリティツリーから対象を探し、端末内でそのままタップします。エージェントは `/data/local/tmp` にコピーして `app_process` で実行し、アプリとしてはインストールしません。ツリーの読み取りは 1 回約 10ms です。Windows では UI Automation から、Linux では AT-SPI から名前を探します。

技術ごとに減らせる時間、コードの場所、全体の構成図は [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md#日本語) にあります。設計は [docs/DESIGN.md](docs/DESIGN.md)、モデルとストリーミングの調査は [docs/RESEARCH.md](docs/RESEARCH.md) にあります。

## 制約事項とセキュリティ

### 未検証の環境と制約事項

- Linux は実際のデスクトップで確認していません。Windows は上の速度比較のタスクで PC 1 台でのみ確認しました。操作インジケーター、Esc での停止、音声、iPhone ミラーリングも実機では確認していません。
- Android 14 以前は確認していません。
- ケーブル接続の iPhone で、文字入力の後に画面が 0.2 秒を超えて止まると、まだ描き終わっていない画面を受け取ることがあります。詳しくは [docs/IOS.md](docs/IOS.md) にあります。
- Android のエージェントが動いている間は、同じ端末で uiautomator を使う他のツール（Appium、phone-harness など）は動きません。端末には UiAutomation の接続が 1 つしか許されないためです。fast-device-use を終了するとエージェントも終了します。
- Android で端末上のエージェントが入力欄の文字を設定できないとき（編集できる入力欄がない、またはアプリが拒んだとき）は、端末のクリップボードを経由して一度貼り付けます。スマートフォンにアプリをインストールせず、既定のキーボードも変えません。貼り付けた後に元のクリップボードを戻します。Android 15 実機の設定の検索欄で同じ韓国語の検索語を 7 回入力し、7 回とも正確に入りました。入力の確認までの中央値は 1.74 秒でした。キーボードアプリのクリップボード履歴に入力した文字が残るかは確認していません。詳しい動作は [docs/USAGE.md](docs/USAGE.md#日本語) にあります。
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
