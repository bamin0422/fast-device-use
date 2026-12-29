<p align="center"><img src="assets/icon.png" width="128" alt="fast-computer-use"></p>

<p align="center"><a href="README.md">English</a> | <a href="README.ko.md">한국어</a> | <b>日本語</b> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-computer-use

**fast-computer-use は、ほかのスマートフォン、タブレット、パソコンを素早く代わりに操作するツールです。** デスクトップアプリやブラウザで端末の画面を見ながらタップでき、AI エージェントは MCP で同じエンジンを使います。画面が変わったときに変わった分だけをやり取りするので高速です。

確認できている範囲はプラットフォームごとに違います。まず[対応状況](#対応状況)をご覧ください。

![fast-computer-use](docs/media/ja/architecture.gif)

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
| デスクトップアプリ | 確認済み | CI (ビルドのみ) | CI (ビルドのみ) |
| インストーラー | — | CI (msi) | CI (deb, AppImage) |
| MCP サーバー | 確認済み | CI (読み込みのみ) | CI (読み込みのみ) |
| アクセシビリティ・OCR で対象検索 | 確認済み | — | — |
| 操作表示・Esc 停止・音声 | 未確認 | — | — |
| YAML シナリオ | 確認済み | — | — |
| Android (adb) | 未確認 | 未確認 | 未確認 |
| iPhone ミラーリング | 未確認 | — | — |

## インストールと実行

### macOS

macOS 15 以降（Apple Silicon で確認）、Xcode コマンドラインツール、[uv](https://docs.astral.sh/uv/) が必要です。ターミナルに**画面収録**と**アクセシビリティ**の権限を与えてください（システム設定 > プライバシーとセキュリティ）。

```bash
uv sync
sh scripts/build.sh            # Swift
uv run fast-computer-use devices          # 操作できるウィンドウと端末の一覧
uv run fast-computer-use serve            # 表示された URL をブラウザで開く
```

### Windows

Windows 10 または 11 と [uv](https://docs.astral.sh/uv/) が必要です。権限の設定はありません。通常権限のプロセスからは、管理者権限で動くウィンドウに入力できません。

```bash
uv sync
uv run fast-computer-use devices          # 操作できるウィンドウと端末の一覧
uv run fast-computer-use serve            # 表示された URL をブラウザで開く
```

### Linux

EWMH 対応のウィンドウマネージャー（GNOME、KDE、Xfce、Openbox など）を使う **X11 セッション**が必要です。Wayland セッションには対応していません。インストールには C コンパイラーと Linux ヘッダーが必要です（`evdev` のビルド）。コンポジットが無効だと、隠れたウィンドウの取得時に上のウィンドウが写ります。

```bash
uv sync
uv run fast-computer-use devices          # 操作できるウィンドウと端末の一覧
uv run fast-computer-use serve            # 表示された URL をブラウザで開く
```

### デスクトップアプリ（Tauri 2）

インストーラー（`msi`、`deb`、`AppImage`）は [cross-platform ワークフロー](https://github.com/bamin0422/fast-computer-use/actions/workflows/cross-platform.yml) の成果物です。署名はなく、ウィンドウ部分のみを含むためエンジンが別途必要です。`uv tool install .` で `fast-computer-use` を `PATH` に置くか、`FAST_COMPUTER_USE_BIN` を指定してください。macOS では自分でビルドします。

```bash
cd app
npx -y @tauri-apps/cli@2 build
```

## エンジン API

```python
from fast_computer_use import engine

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
claude mcp add fast-computer-use -- uv run --quiet --directory /path/to/fast-computer-use fast-computer-use-mcp
```

ツールは `status`、`list_targets`、`observe`、`act`、`stop`、`resume`、`run_scenario` と音声ツールです。Windows と Linux にはまだアクセシビリティツリーと OCR がないため、座標でクリックする必要があります。キー操作の `cmd` は `ctrl` になります。

## 安全対策

- サーバーは `127.0.0.1` のみで待ち受け、トークンと `Host` ヘッダーを確認します。
- クリック位置が別のウィンドウに隠れている場合はクリックしません。
- `stop` ですべての入力が止まります。Esc 長押しと音声の「停止」は macOS のみです。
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
