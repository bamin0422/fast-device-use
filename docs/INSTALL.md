# Installation details / 설치 상세 / インストールの詳細 / 安装详解

[English](#english) | [한국어](#한국어) | [日本語](#日本語) | [简体中文](#简体中文)

## English

[README](../README.md)

### Feature support

In the table, Verified means it has been run on real hardware. CI means it passes on GitHub Actions runners but has not been checked on a real desktop. Unverified means the code exists but has never been run, and — means the feature is not there. Windows has been checked on one Windows 11 x64 PC only.

| Feature | macOS | Windows | Linux (X11) |
|---|---|---|---|
| List and capture windows | Verified | Verified | CI |
| Send only changed screens | Verified (stream) | Verified (polling) | CI (polling) |
| Click and type (incl. Korean) | Verified | Verified | CI |
| Special keys | Verified | Unverified | CI (Enter) |
| Scroll | Unverified | Verified | Unverified |
| MCP server | Verified | Verified | CI (loads only) |
| Find targets by accessibility or OCR | Verified | Verified (UI Automation, names only) | Unverified (AT-SPI, names only) |
| Indicator and Esc stop, voice | Unverified | — | — |
| YAML scenarios | Verified | — | — |
| Android over adb | Verified (Android 15, USB) | Unverified | Unverified |
| iPhone Mirroring | Unverified | — | — |
| iPhone cable (WebDriverAgent) | Real iPhone XS Max (iOS 18.7.13) | — | — |

### Supported versions

| Target | Supported | Checked on real hardware | CI only | Not checked |
|---|---|---|---|---|
| macOS, Apple Silicon | 15.0 or later | 27.2 (install.sh, Homebrew bottle) | 15 (release build) | 15 and 26 on real hardware |
| macOS, Intel | 15.0 or later | — | 15 (release build) | Real Intel Macs |
| Windows | 10 or 11, x64 | Windows 11, x64 (one PC) | Windows Server 2025, x64 | Windows 10 desktops, and other Windows 11 PCs. There is no Arm64 build, and x64 emulation on Arm64 has not been checked |
| Linux | x86_64, glibc 2.35 or later, X11 session | — | Ubuntu 22.04 (glibc 2.35) under Xvfb | Real desktops. Wayland is not supported. There is no arm64 build |
| Android device | 5.0 (API 21) or later | 15 (USB, adb; Korean and emoji typing checked in the Settings search box) | — | 14 and earlier. Splicing the continuous screen every 180 seconds (the `screenrecord` limit on 13 and earlier) was tested only with a fake helper |
| iPhone | Through iPhone Mirroring on a Mac, so Apple's requirements apply (macOS 15 or later, iOS 18 or later, Apple silicon or a Mac with the T2 chip, not offered in every region) | — | — | All |
| iPhone, USB cable (WebDriverAgent) | macOS with Xcode, your own Apple account (building registers the iPhone as a development device) | iPhone XS Max, iOS 18.7.13 (tap, Korean and English typing, scroll, back, opening apps from the home screen, Safari) | — | Other iPhone models and iOS versions |
| Python (source install) | 3.12 or later | 3.13 (unit tests on macOS) | 3.12 | 3.14 |

Where the minimums come from: the bundled macOS helpers (`fast_device_use_stream`, `fast_device_use_h264`, `scu_fx`) are built for macOS 15.0 (`vtool -show-build`). The bundled `libgcc_s` on Linux needs `GLIBC_2.35`. Android needs `adb exec-out`, which arrived in Android 5.0. The Android continuous screen uses the H.264 output of the device's own `screenrecord` and is turned on only on macOS. Devices that cannot provide it fall back to polling capture. The installers stop before downloading anything when the system is older.

You don't need Python or uv. The installer puts one self-contained folder in your user directory, without sudo or admin rights, and only installs it if the SHA-256 matches. Open a new terminal once it finishes.

### macOS

It needs macOS 15.0 or later (see the table above). The first time you run it, allow **Screen Recording** and **Accessibility** for your terminal under System Settings > Privacy & Security. Install with either Homebrew or curl.

```bash
brew install bamin0422/tap/fast-device-use
```

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

### Windows

You need Windows 10 or 11 on x64. Run the command in PowerShell. A process without admin rights cannot send input to a window that is running as administrator.

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### Linux

You need x64, an **X11 session** and a window manager that supports EWMH, such as GNOME, KDE, Xfce or Openbox. Wayland sessions are not supported. With compositing turned off, capturing a covered window also picks up whatever is on top of it, and the action effects (AI cursor, window border colours, window light) stay off because they need a compositor. Install with either curl or Homebrew.

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

```bash
brew install bamin0422/tap/fast-device-use
```

Then:

```bash
fast-device-use devices          # windows and devices you can operate
fast-device-use serve            # open the printed URL in a browser
```

Uninstall:

```bash
brew uninstall fast-device-use                                     # Homebrew
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh -s -- --uninstall    # curl
```

```powershell
$env:FAST_DEVICE_USE_UNINSTALL=1; irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### Install errors

| Message | What to do |
|---|---|
| `brew install` stops with "Xcode … is below the minimum supported version" or "Your Command Line Tools are below the minimum supported version" | Version 0.1.2 has no bottle, so Homebrew treats it as a source build and checks Xcode. Until a release with bottles is out, install with curl. You do not need to update Xcode. |
| `needs macOS 15.0 or later`, `needs glibc 2.35 or later`, `needs Windows 10 or later (x64)`, `needs an x64 (AMD64) PC` | The system is older than the table above allows. Nothing was downloaded or changed. |
| `Checksum mismatch` | The download is damaged or incomplete. Run the installer again. |
| `The downloaded program did not start` | The existing install was not changed. Report the printed message in an issue. |
| `Unsupported system` | There is no build for this OS or CPU. |

### Running from source

You need [uv](https://docs.astral.sh/uv/) and the GitHub CLI. On macOS you also need the Xcode command line tools. On Linux you need a C compiler and the Linux headers to build `evdev`.

```bash
gh repo clone bamin0422/fast-device-use
cd fast-device-use
uv sync
uv run fast-device-use devices
uv run fast-device-use serve
```

On macOS, also build the Swift helpers:

```bash
sh scripts/build.sh
```

## 한국어

[README](../README.ko.md)

### 기능별 지원 범위

표에서 확인됨은 실제 장비에서 실행해 봤다는 뜻입니다. CI는 GitHub Actions 러너에서만 통과했고 실제 데스크톱에서는 아직 확인하지 못했다는 뜻입니다. 미확인은 코드는 있지만 실행해 보지 않았다는 뜻입니다. —는 기능이 없다는 표시입니다. Windows는 Windows 11 x64 PC 1대에서만 확인했습니다.

| 기능 | macOS | Windows | Linux (X11) |
|---|---|---|---|
| 창 목록·캡처 | 확인됨 | 확인됨 | CI |
| 바뀐 화면만 전송 | 확인됨 (스트림) | 확인됨 (폴링) | CI (폴링) |
| 클릭·글자 입력(한글 포함) | 확인됨 | 확인됨 | CI |
| 특수 키 | 확인됨 | 미확인 | CI (Enter) |
| 스크롤 | 미확인 | 확인됨 | 미확인 |
| MCP 서버 | 확인됨 | 확인됨 | CI (불러오기만) |
| 접근성·OCR로 대상 찾기 | 확인됨 | 확인됨 (UI Automation, 이름만) | 미확인 (AT-SPI, 이름만) |
| 조작 표시창·Esc 중지·음성 | 미확인 | — | — |
| YAML 시나리오 | 확인됨 | — | — |
| Android (adb) | 확인됨 (Android 15, USB) | 미확인 | 미확인 |
| iPhone 미러링 | 미확인 | — | — |
| iPhone 케이블 연결 (WebDriverAgent) | iPhone XS Max(iOS 18.7.13) 실기에서 확인 | — | — |

### 지원 버전

| 대상 | 지원 | 실제 기기에서 확인함 | CI만 | 확인 안 함 |
|---|---|---|---|---|
| macOS, Apple Silicon | 15.0 이상 | 27.2 (install.sh, Homebrew bottle) | 15 (릴리스 빌드) | 실제 기기의 15, 26 |
| macOS, Intel | 15.0 이상 | — | 15 (릴리스 빌드) | 실제 Intel Mac |
| Windows | 10, 11 (x64) | Windows 11, x64 (1대) | Windows Server 2025, x64 | Windows 10 데스크톱, 다른 Windows 11 PC. Arm64용 빌드는 없고, Arm64의 x64 에뮬레이션도 확인하지 않았습니다 |
| Linux | x86_64, glibc 2.35 이상, X11 세션 | — | Ubuntu 22.04(glibc 2.35), Xvfb | 실제 데스크톱. Wayland는 지원하지 않습니다. arm64용 빌드는 없습니다 |
| Android 기기 | 5.0(API 21) 이상 | 15 (USB, adb, 한글·이모지 입력은 설정 검색창에서 확인) | — | 14 이하. 연속 화면을 180초마다 이어 붙이는 동작(13 이하의 `screenrecord` 최대 길이)은 가짜 도우미로만 시험했습니다 |
| iPhone | Mac의 iPhone 미러링을 거치므로 Apple의 조건을 따릅니다(macOS 15 이상, iOS 18 이상, Apple Silicon 또는 T2 칩 Mac, 일부 지역 미제공) | — | — | 전체 |
| iPhone, 케이블 연결 (WebDriverAgent) | Xcode가 있는 macOS, 본인 Apple 계정(빌드할 때 iPhone이 개발 기기로 등록됨) | iPhone XS Max, iOS 18.7.13 (누르기, 한글·영문 입력, 스크롤, 뒤로, 홈에서 앱 열기, Safari) | — | 다른 iPhone 기종과 iOS 버전 |
| Python (소스 설치) | 3.12 이상 | 3.13 (macOS 단위 시험) | 3.12 | 3.14 |

최소 버전의 근거는 다음과 같습니다. macOS용 도우미(`fast_device_use_stream`, `fast_device_use_h264`, `scu_fx`)는 macOS 15.0용으로 빌드됩니다(`vtool -show-build`). Linux 묶음의 `libgcc_s`는 `GLIBC_2.35`가 필요합니다. Android는 5.0부터 생긴 `adb exec-out`을 씁니다. Android 연속 화면은 기기에 들어 있는 `screenrecord`의 H.264 출력을 쓰며 macOS에서만 켜집니다. 쓸 수 없는 기기는 폴링 캡처로 돌아갑니다. 시스템이 이보다 오래되면 설치 스크립트는 아무것도 받지 않고 멈춥니다.

Python이나 uv를 미리 설치할 필요는 없습니다. 설치 스크립트는 sudo나 관리자 권한을 쓰지 않으며 사용자 폴더 안에만 설치합니다. 받은 파일은 SHA-256이 맞아야 설치합니다. 설치가 끝나면 터미널을 새로 여십시오.

### macOS

macOS 15.0 이상이 필요합니다(위 표 참고). 처음 실행할 때는 시스템 설정의 개인정보 보호 및 보안에서 터미널에 화면 기록과 손쉬운 사용 권한을 허용하십시오. 설치는 Homebrew와 curl 가운데 하나를 쓰면 됩니다.

```bash
brew install bamin0422/tap/fast-device-use
```

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

### Windows

Windows 10이나 11의 x64 환경이 필요하고 PowerShell에서 실행합니다. 일반 권한으로 실행하면 관리자 권한으로 띄운 창에는 입력할 수 없습니다.

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### Linux

x64에서 **X11 세션**을 써야 하고 GNOME, KDE, Xfce, Openbox처럼 EWMH를 지원하는 창 관리자가 필요합니다. Wayland 세션은 지원하지 않습니다. 합성(compositing)을 꺼 둔 상태에서 가려진 창을 캡처하면 위에 덮인 창까지 찍히고, 조작 효과(AI 커서·창 테두리 색·조명)는 합성기가 있어야 하므로 꺼집니다. 설치는 curl과 Homebrew 가운데 하나를 쓰면 됩니다.

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

```bash
brew install bamin0422/tap/fast-device-use
```

설치한 다음:

```bash
fast-device-use devices          # 조작할 수 있는 창과 기기 목록
fast-device-use serve            # 출력된 주소를 브라우저로 열기
```

제거:

```bash
brew uninstall fast-device-use                                     # Homebrew
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh -s -- --uninstall    # curl
```

```powershell
$env:FAST_DEVICE_USE_UNINSTALL=1; irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### 설치 오류

| 메시지 | 해결 |
|---|---|
| `brew install`이 "Xcode … is below the minimum supported version" 또는 "Your Command Line Tools are below the minimum supported version"으로 멈춤 | 0.1.2에는 bottle이 없어 Homebrew가 소스 빌드로 보고 Xcode를 검사합니다. bottle이 들어간 릴리스가 나오기 전까지는 curl로 설치하십시오. Xcode를 올릴 필요는 없습니다. |
| `needs macOS 15.0 or later`, `needs glibc 2.35 or later`, `needs Windows 10 or later (x64)`, `needs an x64 (AMD64) PC` | 위 표보다 오래된 시스템입니다. 아무것도 받거나 바꾸지 않았습니다. |
| `Checksum mismatch` | 받은 파일이 손상되었거나 덜 받았습니다. 설치 스크립트를 다시 실행하십시오. |
| `The downloaded program did not start` | 기존 설치는 그대로입니다. 출력된 메시지를 이슈로 알려 주십시오. |
| `Unsupported system` | 이 OS나 CPU용 빌드가 없습니다. |

### 소스 실행

[uv](https://docs.astral.sh/uv/)와 GitHub CLI가 필요합니다. macOS에서는 Xcode 명령줄 도구도 있어야 합니다. Linux에서는 `evdev`를 빌드할 C 컴파일러와 Linux 헤더가 더 필요합니다.

```bash
gh repo clone bamin0422/fast-device-use
cd fast-device-use
uv sync
uv run fast-device-use devices
uv run fast-device-use serve
```

macOS에서는 Swift 도우미도 빌드합니다.

```bash
sh scripts/build.sh
```

## 日本語

[README](../README.ja.md)

### 機能別の対応状況

表の「確認済み」は実機で実行したという意味です。「CI」は GitHub Actions のランナーでは成功したものの、実際のデスクトップではまだ確認していないという意味です。「未確認」はコードはあるが一度も実行していないもの、「—」は機能自体がないものです。Windows は Windows 11 x64 の PC 1 台でのみ確認しました。

| 機能 | macOS | Windows | Linux (X11) |
|---|---|---|---|
| ウィンドウ一覧と取得 | 確認済み | 確認済み | CI |
| 変化した画面のみ送信 | 確認済み (ストリーム) | 確認済み (ポーリング) | CI (ポーリング) |
| クリックと文字入力（韓国語を含む） | 確認済み | 確認済み | CI |
| 特殊キー | 確認済み | 未確認 | CI (Enter) |
| スクロール | 未確認 | 確認済み | 未確認 |
| MCP サーバー | 確認済み | 確認済み | CI (読み込みのみ) |
| アクセシビリティ・OCR で対象検索 | 確認済み | 確認済み (UI Automation、名前のみ) | 未確認 (AT-SPI、名前のみ) |
| 操作表示・Esc 停止・音声 | 未確認 | — | — |
| YAML シナリオ | 確認済み | — | — |
| Android (adb) | 確認済み (Android 15, USB) | 未確認 | 未確認 |
| iPhone ミラーリング | 未確認 | — | — |
| iPhone ケーブル接続（WebDriverAgent） | iPhone XS Max（iOS 18.7.13）の実機で確認 | — | — |

### 対応バージョン

| 対象 | 対応 | 実機で確認 | CI のみ | 未確認 |
|---|---|---|---|---|
| macOS（Apple Silicon） | 15.0 以降 | 27.2（install.sh、Homebrew bottle） | 15（リリースビルド） | 実機の 15、26 |
| macOS（Intel） | 15.0 以降 | — | 15（リリースビルド） | 実機の Intel Mac |
| Windows | 10、11（x64） | Windows 11、x64（1 台） | Windows Server 2025、x64 | Windows 10 のデスクトップ、ほかの Windows 11 PC。Arm64 版のビルドはなく、Arm64 上の x64 エミュレーションも未確認です |
| Linux | x86_64、glibc 2.35 以降、X11 セッション | — | Ubuntu 22.04（glibc 2.35）、Xvfb | 実機のデスクトップ。Wayland には対応していません。arm64 版のビルドはありません |
| Android 端末 | 5.0（API 21）以降 | 15（USB、adb。韓国語と絵文字の入力は設定の検索欄で確認） | — | 14 以前。連続画面を 180 秒ごとにつなぐ動作（13 以前の `screenrecord` の上限）は偽のヘルパーでのみ試験しました |
| iPhone | Mac の iPhone ミラーリングを使うため Apple の条件に従います（macOS 15 以降、iOS 18 以降、Apple シリコンまたは T2 チップ搭載 Mac、一部地域では提供なし） | — | — | すべて |
| iPhone、ケーブル接続（WebDriverAgent） | Xcode のある macOS、自分の Apple アカウント（ビルド時に iPhone が開発用デバイスとして登録される） | iPhone XS Max、iOS 18.7.13（タップ、韓国語・英語の入力、スクロール、戻る、ホームからのアプリ起動、Safari） | — | ほかの iPhone 機種と iOS バージョン |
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

x64 の **X11 セッション**と、GNOME、KDE、Xfce、Openbox などの EWMH に対応したウィンドウマネージャーが必要です。Wayland には対応していません。コンポジットを無効にしていると、隠れたウィンドウをキャプチャしたときに上に重なったウィンドウも写り、操作エフェクト（AI カーソル・ウィンドウの縁の色・照明）はコンポジターが必要なので無効になります。インストールには curl か Homebrew のどちらかを使います。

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

### インストールエラー

| メッセージ | 対処 |
|---|---|
| `brew install` が "Xcode … is below the minimum supported version" または "Your Command Line Tools are below the minimum supported version" で止まる | 0.1.2 には bottle がないため、Homebrew がソースビルドとみなして Xcode を検査します。bottle 入りのリリースが出るまでは curl でインストールしてください。Xcode を更新する必要はありません。 |
| `needs macOS 15.0 or later`、`needs glibc 2.35 or later`、`needs Windows 10 or later (x64)`、`needs an x64 (AMD64) PC` | 上の表より古いシステムです。何もダウンロード・変更していません。 |
| `Checksum mismatch` | ダウンロードしたファイルが壊れているか不完全です。インストーラーをもう一度実行してください。 |
| `The downloaded program did not start` | 既存のインストールは変わっていません。表示されたメッセージを issue で知らせてください。 |
| `Unsupported system` | この OS または CPU 向けのビルドはありません。 |

### ソースからの実行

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

## 简体中文

[README](../README.zh-CN.md)

### 功能支持范围

表中的“已验证”表示在真实设备上运行过。“CI”表示只在 GitHub Actions 运行器上通过，还没有在真实桌面上确认过。“未验证”表示代码写了但从没运行过，“—”表示没有这个功能。Windows 只在一台 Windows 11 x64 PC 上验证过。

| 功能 | macOS | Windows | Linux (X11) |
|---|---|---|---|
| 窗口列表与截取 | 已验证 | 已验证 | CI |
| 只发送变化画面 | 已验证 (视频流) | 已验证 (轮询) | CI (轮询) |
| 点击与文字输入（含韩文） | 已验证 | 已验证 | CI |
| 特殊按键 | 已验证 | 未验证 | CI (Enter) |
| 滚动 | 未验证 | 已验证 | 未验证 |
| MCP 服务器 | 已验证 | 已验证 | CI (仅加载) |
| 用无障碍或 OCR 查找目标 | 已验证 | 已验证 (UI Automation，仅名称) | 未验证 (AT-SPI，仅名称) |
| 操作指示、Esc 停止、语音 | 未验证 | — | — |
| YAML 场景 | 已验证 | — | — |
| Android (adb) | 已验证 (Android 15, USB) | 未验证 | 未验证 |
| iPhone 镜像 | 未验证 | — | — |
| iPhone 数据线连接（WebDriverAgent） | 已在 iPhone XS Max（iOS 18.7.13）真机上验证 | — | — |

### 支持的版本

| 对象 | 支持 | 已在真机验证 | 仅 CI | 未验证 |
|---|---|---|---|---|
| macOS（Apple Silicon） | 15.0 及以上 | 27.2（install.sh、Homebrew bottle） | 15（发布构建） | 真机上的 15、26 |
| macOS（Intel） | 15.0 及以上 | — | 15（发布构建） | 真机 Intel Mac |
| Windows | 10、11（x64） | Windows 11，x64（一台） | Windows Server 2025，x64 | Windows 10 桌面版、其他 Windows 11 PC。没有 Arm64 构建，也未验证 Arm64 上的 x64 模拟 |
| Linux | x86_64，glibc 2.35 及以上，X11 会话 | — | Ubuntu 22.04（glibc 2.35），Xvfb | 真实桌面。不支持 Wayland。没有 arm64 构建 |
| Android 设备 | 5.0（API 21）及以上 | 15（USB，adb；韩文和表情符号输入已在设置搜索框中验证） | — | 14 及以下。每 180 秒接续连续画面（13 及以下 `screenrecord` 的上限）只用假辅助程序测试过 |
| iPhone | 通过 Mac 的 iPhone 镜像操作，因此须满足 Apple 的条件（macOS 15 及以上、iOS 18 及以上、Apple 芯片或配备 T2 芯片的 Mac，部分地区不提供） | — | — | 全部 |
| iPhone，数据线连接（WebDriverAgent） | 装有 Xcode 的 macOS，你自己的 Apple 账户（构建时 iPhone 会登记为开发设备） | iPhone XS Max，iOS 18.7.13（点击、韩文和英文输入、滚动、返回、从主屏幕打开应用、Safari） | — | 其他 iPhone 机型和 iOS 版本 |
| Python（源码安装） | 3.12 及以上 | 3.13（macOS 单元测试） | 3.12 | 3.14 |

最低版本的依据：随附的 macOS 辅助程序（`fast_device_use_stream`、`fast_device_use_h264`、`scu_fx`）按 macOS 15.0 构建（`vtool -show-build`）。Linux 包中随附的 `libgcc_s` 需要 `GLIBC_2.35`。Android 使用 5.0 起才有的 `adb exec-out`。Android 连续画面使用设备自带 `screenrecord` 的 H.264 输出，只在 macOS 上启用。无法使用的设备退回轮询截图。系统低于这些版本时，安装脚本不会下载任何文件并直接停止。

不用事先安装 Python 或 uv。安装脚本不需要 sudo 或管理员权限，只安装到当前用户目录，并且要 SHA-256 校验通过才会安装。装好后请重新打开一个终端。

### macOS

需要 macOS 15.0 及以上（见上表）。第一次运行时，请在“系统设置 > 隐私与安全性”中为终端开启**屏幕录制**和**辅助功能**权限。用 Homebrew 或 curl 安装都可以。

```bash
brew install bamin0422/tap/fast-device-use
```

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

### Windows

需要 x64 的 Windows 10 或 11，在 PowerShell 中运行。以普通权限运行时，无法向以管理员身份打开的窗口输入内容。

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### Linux

需要 x64 和 **X11 会话**，窗口管理器要支持 EWMH，例如 GNOME、KDE、Xfce、Openbox。不支持 Wayland 会话。关闭合成器后，截取被遮挡的窗口时会把盖在上面的窗口一起截进去，操作效果（AI 光标、窗口边缘颜色、照明）需要合成器，因此不会开启。用 curl 或 Homebrew 安装都可以。

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

```bash
brew install bamin0422/tap/fast-device-use
```

安装后：

```bash
fast-device-use devices          # 可操作的窗口和设备列表
fast-device-use serve            # 在浏览器中打开输出的地址
```

卸载:

```bash
brew uninstall fast-device-use                                     # Homebrew
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh -s -- --uninstall    # curl
```

```powershell
$env:FAST_DEVICE_USE_UNINSTALL=1; irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### 安装错误

| 信息 | 处理方法 |
|---|---|
| `brew install` 因 "Xcode … is below the minimum supported version" 或 "Your Command Line Tools are below the minimum supported version" 而停止 | 0.1.2 没有 bottle，Homebrew 把它当作源码构建并检查 Xcode。在带 bottle 的版本发布之前，请用 curl 安装。不需要升级 Xcode。 |
| `needs macOS 15.0 or later`、`needs glibc 2.35 or later`、`needs Windows 10 or later (x64)`、`needs an x64 (AMD64) PC` | 系统低于上表的要求。没有下载或更改任何文件。 |
| `Checksum mismatch` | 下载的文件损坏或不完整。请重新运行安装脚本。 |
| `The downloaded program did not start` | 原有安装没有变化。请把输出的信息提交到 issue。 |
| `Unsupported system` | 没有适用于该操作系统或 CPU 的构建。 |

### 从源码运行

需要 [uv](https://docs.astral.sh/uv/) 和 GitHub CLI。macOS 上还要装 Xcode 命令行工具。Linux 上则需要 C 编译器和 Linux 头文件来构建 `evdev`。

```bash
gh repo clone bamin0422/fast-device-use
cd fast-device-use
uv sync
uv run fast-device-use devices
uv run fast-device-use serve
```

在 macOS 上还要构建 Swift 辅助程序：

```bash
sh scripts/build.sh
```
