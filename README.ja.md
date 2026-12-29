<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><a href="README.md">English</a> | <a href="README.ko.md">한국어</a> | <b>日本語</b> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-device-use

**fast-device-use は、ほかのスマートフォン、タブレット、パソコンを素早く代わりに操作するツールです。** ブラウザで端末の画面を見ながらタップでき、AI エージェントは MCP で同じエンジンを使います。画面が変わったときに変わった分だけをやり取りするので高速です。

確認できている範囲はプラットフォームごとに違います。まず[対応状況](#対応状況)をご覧ください。

![fast-device-use](docs/media/ja/architecture.gif)

## どれくらい速いか

2026-12-28 に Apple M1（macOS）で測定した値です。モデルの応答時間は含みません。

| 項目 | 改善前 | 改善後 |
|---|---|---|
| トーストの読み取り（10 回の中央値） | 986 ms | 127 ms |
| オートコンプリートの選択 | 1,878 ms | 598 ms |
| 時間制限ボタンを押す | 1,371 ms | 406 ms |
| 時間制限ボタンの取り逃し（10 回中） | 5 回 | 0 回 |
| モデルに送る画像トークン（推定） | 35,154 | 2,852 |
| モデル呼び出し回数 | 5 回 | 2 回 |
| 画面変化の検出（スクリーンショット反復 → ストリーム） | 280 ms | 28 ms |

2026-12-29 には、負荷の高い状態の macOS でタップの往復が 791 ms から 172 ms になりました。ボトルネック、測定方法、残りの改善案は [docs/PERFORMANCE.md](docs/PERFORMANCE.md)（韓国語、英語の要約付き）にまとめています。

2 回目の改善では、ウィンドウのキャプチャが 512ms から 102ms に、画面上の英単語を探す時間が 850ms から 162ms に短縮しました（交互に 5 組測った中央値）。

3 回目の改善（2026-12-30、負荷平均 200 以上、交互に 5 組の中央値）では、同じ韓国語の対象を再び探す時間が 6,679ms から 442ms に、ウィンドウのキャプチャが 1,571ms から 1,057ms に（20 組）、操作と結果確認のツール呼び出しが 2 回（2,866ms）から 1 回（1,563ms）になりました。

![どれくらい速いか](docs/media/ja/before-after.gif)

## 速い理由

| 変わった画面だけを送る | モデル呼び出しを減らす |
|---|---|
| ![変わった画面だけを送る](docs/media/ja/change-detection.gif) | ![モデル呼び出しを減らす](docs/media/ja/model-calls.gif) |

![relay](docs/media/ja/relay.gif)

動画の原本（mp4）は `docs/media/<言語>/`、生成コード（Remotion）は `video/` にあります。

## 対応状況

**確認済み**は実機で実行したことを意味します。**CI** は GitHub Actions のランナー上でのみ成功し、実際のデスクトップでは未確認です。**未確認**はコードはあるが実行していないもの、— は機能がないものです。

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
| Android (adb) | 未確認 | 未確認 | 未確認 |
| iPhone ミラーリング | 未確認 | — | — |

## インストールと実行

Python も uv も不要です。インストーラーは sudo や管理者権限を使わずユーザーフォルダーだけに入れ、先に SHA-256 を確認します。インストール後は新しいターミナルを開いてください。

### macOS

Apple Silicon の macOS 15 以降で確認しています。初回実行時に、ターミナルへ**画面収録**と**アクセシビリティ**の権限を許可してください（システム設定 > プライバシーとセキュリティ）。Homebrew か curl のどちらかを使います。

```bash
brew install bamin0422/tap/fast-device-use
```

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

### Windows

Windows 10 または 11（x64）。PowerShell で実行します。通常権限では管理者権限のウィンドウに入力できません。

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### Linux

x64 で、EWMH 対応のウィンドウマネージャー（GNOME、KDE、Xfce、Openbox など）を使う **X11 セッション**が必要です。Wayland には対応していません。コンポジットが無効な場合、隠れたウィンドウのキャプチャには上のウィンドウも写ります。curl か Homebrew のどちらかを使います。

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

### 開発者向け（ソースから実行）

[uv](https://docs.astral.sh/uv/) と GitHub CLI が必要です。macOS は Xcode コマンドラインツール、Linux は C コンパイラーと Linux ヘッダー（`evdev` のビルド用）も必要です。

```bash
gh repo clone bamin0422/fast-device-use
cd fast-device-use
uv sync
uv run fast-device-use devices
uv run fast-device-use serve
```

macOS のみ: Swift ヘルパーをビルド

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

モデルが直接判断する `agent_task` と音声入力には、ソースからのインストールや追加ツールが必要です。それ以外はインストール版で使えます。

ツールは `status`、`list_targets`、`observe`、`act`、`stop`、`resume`、`run_scenario` と音声ツールです。Windows と Linux にはまだアクセシビリティツリーと OCR がないため、座標でクリックする必要があります。キー操作の `cmd` は `ctrl` になります。

## セキュリティ

- HTTP サーバーは `127.0.0.1` だけで待ち受けます。`0.0.0.0` などで公開するオプションはありません。MCP サーバーは stdio を使い、ポートを開きません。
- `serve` を実行するたびに新しいトークンを作ります。トークンがない、または `Host` が `127.0.0.1`/`localhost` 以外のリクエストは 403 になります。設定は不要です。
- トンネル、リバースプロキシ、ポート転送でポートを外部に公開しないでください。トークン付き URL を持つ人は画面を見て入力でき、TLS もレート制限もありません。遠隔で使う場合は自分だけが使える SSH ポート転送（`ssh -L`）を使い、両側のポート番号を同じにしてください。
- 押す位置を別のウィンドウが隠している場合はクリックしません。
- `stop` はすべての入力を止めます。Esc の長押しと音声の「停止」は macOS のみです。
- MCP のエージェントはパスワードやトークンらしい文字列を入力せず、メッセンジャーやメールのウィンドウでは宛先の確認を求めます。HTTP 入力にはこの 2 つの確認がないため、エージェントにトークンを渡さないでください。

## テスト

```bash
uv run python -m unittest discover -s tests     # 単体テスト
uv run python scripts/smoke.py                  # テスト用ウィンドウでエンジン全体を確認（実際のポインターが動きます）
uv run python scripts/latency_bench.py          # 区間ごとの遅延（macOS）
```

設計は [docs/DESIGN.md](docs/DESIGN.md)、モデルとストリーミングの調査は [docs/RESEARCH.md](docs/RESEARCH.md) にあります（いずれも韓国語）。

## ライセンス

[MIT](LICENSE)
