<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><a href="README.md">English</a> | <a href="README.ko.md">한국어</a> | <a href="README.ja.md">日本語</a> | <b>简体中文</b></p>

# fast-device-use

fast-device-use 是一个替你快速操作其他手机、平板和电脑的工具。你可以在浏览器里看着设备画面直接点击，AI 代理也能通过 MCP 使用同一个引擎。它只在画面变化时传输变化的部分，所以速度很快。

各个平台验证到什么程度并不一样，建议先看一下[支持范围](#支持范围)。

![fast-device-use](docs/media/zh-CN/architecture.gif)

## 0.2.0 的变化

> **注意：`observe` 的 `include_ax` 默认值从 `true` 改为 `false`。** 需要无障碍树时，请调用 `observe(include_ax=true)`。按名称或文字查找目标的 `click`（`element`/`text`）、`wait_for` 和输入确认，仍会在需要时读取无障碍树。

- MCP 的 `observe`、`act(observe=true)`、`wait_for` 和场景按目标共用一个 relay，只在画面变化时接收帧。在 macOS 上，Android 设备使用 `screenrecord` H.264 连续画面。
- Homebrew 安装会下载 bottle，不再需要 Xcode。安装脚本在下载前先检查支持的版本。Homebrew 安装同样需要 macOS 15.0 及以上。
- 在真实 Android 15 设备上测得的数值和条件见 [接入 AI 代理（MCP）](#接入-ai-代理mcp) 一节末尾。无法使用连续画面的 Android 设备走轮询路径，比 0.1.2 慢。

## 快了多少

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

2026-12-29，在高负载的 macOS 上，点击的往返时间从 791 ms 降到了 172 ms。瓶颈在哪里、怎么测的、还有哪些可以改进，都写在 [docs/PERFORMANCE.md](docs/PERFORMANCE.md) 里（韩文，附英文摘要）。

![快了多少](docs/media/zh-CN/before-after.gif)

第二轮改进把窗口截图时间从 512ms 降到 102ms，在画面上查找英文单词的时间从 850ms 降到 162ms。两个数字都是交替测量 5 组后取的中位数。

第三轮改进是在 2026-12-30、平均负载超过 200 的情况下测的，交替测量 5 组取中位数。再次查找同一个韩文目标的时间从 6,679ms 降到 442ms。窗口截图测了 20 组，从 1,571ms 降到 1,057ms。执行操作再确认结果，原来要调用 2 次工具、耗时 2,866ms，现在调用 1 次、耗时 1,563ms。

在 0.3.0 中，我们把 Android 的一步（点击后拿到已稳定的结果画面，真机上 0.97 秒）按阶段拆开计时。判断画面已经停下之前的等待约占三分之一。因此现在在这段等待结束的时刻立即重新判断，合成画面中每步少用 11–27ms。输入通过每台设备保持打开的一个 `adb shell` 发送；设置 `FAST_DEVICE_USE_ADB_PERSIST=0` 时和以前一样每条命令新开一个。按帧间隔缩短等待的判定（`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`）也已加入，但默认关闭。原因是加入“加载指示持续时退回固定等待”的安全措施后，它仍在 11 个合成场景中的 2 个、以及未用于调参的 6 个新场景中的 2 个里返回了尚未画完的画面。在 Android 上按文字找目标时（`click` 的 text、`wait_for`、输入确认），先用 Vision OCR 读取连续画面的最新一帧。合成画面上整屏读取约 80ms。只有文字找不到、出现在两处以上、置信度低、位于暗色遮罩后面，或笔画与背景的对比度低于 3:1 时，才使用 `uiautomator dump`（真机 2.30 秒）。在规则确定后新做的合成画面 14 次查询中，点错 1 次，是 43% 白色遮罩后面的文字。设置 `FAST_DEVICE_USE_ANDROID_OCR=0` 时和 0.2.0 一样只用 uiautomator。本段以 ms 计的改进值和 OCR 结果都是合成画面的值，还没有在手机上测前后对比。阶段拆分、调研和数据见 [docs/PERFORMANCE_RESEARCH.md](docs/PERFORMANCE_RESEARCH.md)（韩文），依据资料见[参考文献](#参考文献)。

## 为什么快

| 只发送变化的画面 | 减少模型调用 |
|---|---|
| ![只发送变化的画面](docs/media/zh-CN/change-detection.gif) | ![减少模型调用](docs/media/zh-CN/model-calls.gif) |

![relay](docs/media/zh-CN/relay.gif)

视频的 mp4 原件放在 `docs/media/<语言>/`，生成视频的 Remotion 代码在 `video/`。

## 支持范围

表中的“已验证”表示在真实设备上运行过。“CI”表示只在 GitHub Actions 运行器上通过，还没有在真实桌面上确认过。“未验证”表示代码写了但从没运行过，“—”表示没有这个功能。

| 功能 | macOS | Windows | Linux (X11) |
|---|---|---|---|
| 窗口列表与截取 | 已验证 | CI | CI |
| 只发送变化画面 | 已验证 (视频流) | CI (轮询) | CI (轮询) |
| 点击与文字输入（含韩文） | 已验证 | CI | CI |
| 特殊按键 | 已验证 | 未验证 | CI (Enter) |
| 滚动 | 未验证 | 未验证 | 未验证 |
| MCP 服务器 | 已验证 | CI (仅加载) | CI (仅加载) |
| 用无障碍或 OCR 查找目标 | 已验证 | — | — |
| 操作指示、Esc 停止、语音 | 未验证 | — | — |
| YAML 场景 | 已验证 | — | — |
| Android (adb) | 已验证 (Android 15, USB) | 未验证 | 未验证 |
| iPhone 镜像 | 未验证 | — | — |

## 安装与运行

### 支持的版本

| 对象 | 支持 | 已在真机验证 | 仅 CI | 未验证 |
|---|---|---|---|---|
| macOS（Apple Silicon） | 15.0 及以上 | 27.2（install.sh、Homebrew bottle） | 15（发布构建） | 真机上的 15、26 |
| macOS（Intel） | 15.0 及以上 | — | 15（发布构建） | 真机 Intel Mac |
| Windows | 10、11（x64） | — | Windows Server 2025，x64 | Windows 10、11 桌面版。没有 Arm64 构建，也未验证 Arm64 上的 x64 模拟 |
| Linux | x86_64，glibc 2.35 及以上，X11 会话 | — | Ubuntu 22.04（glibc 2.35），Xvfb | 真实桌面。不支持 Wayland。没有 arm64 构建 |
| Android 设备 | 5.0（API 21）及以上 | 15（USB，adb） | — | 14 及以下。每 180 秒接续连续画面（13 及以下 `screenrecord` 的上限）只用假辅助程序测试过 |
| iPhone | 通过 Mac 的 iPhone 镜像操作，因此须满足 Apple 的条件（macOS 15 及以上、iOS 18 及以上、Apple 芯片或配备 T2 芯片的 Mac，部分地区不提供） | — | — | 全部 |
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

需要 x64 和 **X11 会话**，窗口管理器要支持 EWMH，例如 GNOME、KDE、Xfce、Openbox。不支持 Wayland 会话。关闭合成器后，截取被遮挡的窗口时会把盖在上面的窗口一起截进去。用 curl 或 Homebrew 安装都可以。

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

### 自动更新

用 `install.sh` 或 `install.ps1` 安装的版本会自动更新，默认开启。

- `serve` 或 `mcp` 启动约 5 秒后，后台每天检查一次本仓库的最新发布。只访问 `https://api.github.com/repos/bamin0422/fast-device-use/releases/latest` 和 `https://github.com/bamin0422/fast-device-use/releases/download/` 下的发布文件，请求中不包含设备或用户信息。
- 只有当新版本是更高的正式发布（不是草稿或预发布）、压缩包与同一发布中的 `.sha256` 一致、并且新程序能启动并报告该版本时才会使用。新版本从下次启动起生效。任何一步失败，已安装的版本都保持不变。
- 每个版本有自己的文件夹（`versions/<版本>`），`current` 指向正在使用的版本。已经在运行的服务器的文件会保留，不再被任何进程使用的旧版本稍后删除。
- Windows 无法替换正在运行的程序文件，因此会先下载新版本，等没有任何 fast-device-use 在运行时再切换。尚未在真实的 Windows PC 上验证。
- Homebrew、pip、uv 和源码运行不会被修改，只会把更新命令（例如 `brew upgrade fast-device-use`）写到 stderr 和 `~/.fast-device-use/update.log`，不会向 MCP 使用的 stdout 写任何内容。
- 0.2.0 及更早的安装没有更新功能。请再运行一次安装命令，正在运行的服务器会继续运行。
- 立即更新：`fast-device-use update`。只检查：`fast-device-use update --check`。
- 设置 `FAST_DEVICE_USE_AUTO_UPDATE=0` 可关闭自动检查（MCP 请放在服务器配置的 `env` 中）。
- 局限：校验和与压缩包来自同一个发布。它能发现损坏或中断的下载，但如果有人夺取了仓库账号并替换发布，就无法防住。

### 安装错误

| 信息 | 处理方法 |
|---|---|
| `brew install` 因 "Xcode … is below the minimum supported version" 或 "Your Command Line Tools are below the minimum supported version" 而停止 | 0.1.2 没有 bottle，Homebrew 把它当作源码构建并检查 Xcode。在带 bottle 的版本发布之前，请用 curl 安装。不需要升级 Xcode。 |
| `needs macOS 15.0 or later`、`needs glibc 2.35 or later`、`needs Windows 10 or later (x64)`、`needs an x64 (AMD64) PC` | 系统低于上表的要求。没有下载或更改任何文件。 |
| `Checksum mismatch` | 下载的文件损坏或不完整。请重新运行安装脚本。 |
| `The downloaded program did not start` | 原有安装没有变化。请把输出的信息提交到 issue。 |
| `Unsupported system` | 没有适用于该操作系统或 CPU 的构建。 |

### 开发者（从源码运行）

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

## 引擎 API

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

## 接入 AI 代理（MCP）

```bash
claude mcp add fast-device-use -- fast-device-use mcp
```

由模型自己做判断的 `agent_task` 和语音输入，需要从源码安装或另外装工具。其他功能用安装好的程序就能用。

提供的工具有 `status`、`list_targets`、`observe`、`act`、`stop`、`resume`、`run_scenario` 和语音工具。Windows 和 Linux 目前还没有无障碍树和 OCR，代理只能按坐标点击，组合键里的 `cmd` 也会换成 `ctrl`。

`observe` 和 `act` 查看画面的方式（0.2.0 起）：

- 每个目标有一个持续运行的 relay，只在画面变化时交出帧。Mac 窗口用 ScreenCaptureKit 流。Android 在 macOS 上用连续画面：用 VideoToolbox 解码设备 `screenrecord` 的 H.264 输出，不在设备上安装应用，也不把画面写入文件。无法使用连续画面的设备以及 Windows、Linux 用轮询截图（设置 `FAST_DEVICE_USE_ANDROID_STREAM=0` 时 Android 也轮询）。`observe`、`act(observe=true)`、`wait_for`、场景和 `agent_task` 共用它，返回最新的帧和变化区域。
- `act(observe=true)` 只使用操作结束之后取得的帧。画面变化时会等到它停止变化；如果 `settle_timeout` 秒（默认 2 秒）内没有变化，就返回 `changed_after_action: false`。
- 无障碍树和 OCR 只在请求时（`observe(include_ax=true)`，0.1.2 及以前默认是 `true`，0.2.0 起为 `false`）或按名称、文字查找目标时（`click` 的 `element`/`text`、`wait_for`、输入确认）读取。
- relay 失败或断开时退回单次截图，并在 `relay: {"used": false, "reason": ...}` 中说明。不用的 relay 60 秒后停止（`FAST_DEVICE_USE_RELAY_IDLE_S`）。设置 `FAST_DEVICE_USE_RELAY=0` 即不使用。
- 在真实 Android 15 设备（USB）上交替各测 5 次，`act(observe=true)` 4 步耗时中位数：0.1.2 为 4.34 秒，0.2.0 的连续画面为 3.75 秒。返回的帧处于切换途中的次数分别为 2 次和 0 次。**关闭连续画面后的轮询为 5.05 秒，比 0.1.2 慢**，并 3 次返回切换途中的画面。无法使用连续画面的 Android 设备走这条路径。开发过程中只加入轮询 relay 的版本曾慢到 6.47 秒（同一轮 0.1.2 为 4.88 秒），原因是要等操作前开始的截图结束，并再截一次确认画面已停止。
- 默认的 observe 调用：画面变化后从 3.16～3.30 秒降到 0.04～0.05 秒，画面不变时从 0.79 秒降到 0.03 秒。**但 0.1.2 默认会读取无障碍树，0.2.0 默认不读，所以两者做的事情并不相同。** 0.2.0 打开 `include_ax=true` 时需要 2.30 秒。连续画面与 screencap 的颜色差为每像素平均 2.17/255。未验证 Android 14 及以下。测量方法和分段数值见 [docs/TESTING.md](docs/TESTING.md)。

## 安全

- HTTP 服务器只监听 `127.0.0.1`，没有改成 `0.0.0.0` 或其他地址的选项。MCP 服务器通过 stdio 通信，不开放任何端口。
- 每次运行 `serve` 都会生成一个新的随机令牌。没带令牌，或者 `Host` 不是 `127.0.0.1`/`localhost` 的请求会收到 403。这些不需要任何配置。
- 不要用隧道、反向代理或端口转发把端口暴露到外部。它没有 TLS，也不限制请求频率，任何拿到带令牌地址的人都能看到你的画面并输入内容。如果确实要远程使用，请用只有你自己能访问的 SSH 端口转发（`ssh -L`），两端的端口号保持一致。
- 要点击的位置被其他窗口挡住时，不会点击。
- 调用 `stop` 会停止所有输入。长按 Esc 或说“停止”来中断的方式只在 macOS 上可用。
- MCP 代理不会输入看起来像密码或令牌的文字，在聊天和邮件窗口中会要求确认收件人。HTTP 输入没有这两项检查，所以不要把令牌交给代理。

## 测试

```bash
uv run python -m unittest discover -s tests     # 单元测试
uv run python scripts/smoke.py                  # 用测试窗口检查整个引擎流程（会移动真实指针）
uv run python scripts/latency_bench.py          # 各阶段延迟（macOS）
uv run python scripts/settle_bench.py           # Android 静止判定，合成画面（无需设备，约 25 秒）
uv run python scripts/ocr_bench.py              # Android 按文字找目标（OCR），合成画面（无需设备，约 5 秒）
```

设计文档见 [docs/DESIGN.md](docs/DESIGN.md)，模型和流传输方面的调研见 [docs/RESEARCH.md](docs/RESEARCH.md)，两份都是韩文。

## 用了哪些技术

```mermaid
flowchart LR
    A["代理（MCP）或浏览器"] -->|"act：一次调用执行多步"| B["actions"]
    B -->|"点击、输入、按键"| D["设备或窗口"]
    D --> R["relay（每个目标一个）"]
    R -->|"像素变化时才有帧"| S["停稳判定：0.3 秒没有新帧"]
    S -->|"只裁出变化区域"| A
    B -.->|"按名称查找"| X["无障碍树 / uiautomator"]
    B -.->|"按文字查找"| V["Vision OCR"]
```

| 技术 | 做什么 | 节省的时间 | 位置 |
|---|---|---|---|
| 每个目标一个 relay | `observe`、`act(observe=true)`、`wait_for` 和场景不再每次调用都截图，而是共用每个目标上持续运行的一路画面 | 每次调用的启动和截图时间 | `src/fast_device_use/relay.py` |
| macOS 窗口流 | ScreenCaptureKit 的 `SCStream` 发送窗口帧，辅助程序每隔 4 个像素取样，和上次发出的帧相差 0.1% 以上时才转发 | 发现画面变化的时间 | `native/fast_device_use_stream.swift` |
| Android 连续画面 | 在 Mac 上用 VideoToolbox 解码 `adb exec-out screenrecord --output-format=h264 -`。screenrecord 只在画面变化时发帧。手机上不安装任何东西，帧只放在内存里 | 每次操作后截图的时间 | `native/fast_device_use_h264.swift`、`relay.py` |
| 停稳判定 | 0.3 秒没有新帧就认为画面已停下（Android 另加 0.25 秒作为编码和 USB 延迟）。超过 2 秒不再等待 | 返回没画完的画面，或等得比需要的更久 | `relay.py` |
| 只发变化区域 | 用 1/4 大小的灰度图比较帧。变化像素不到 0.4% 时只返回“没有变化”，不带图片；否则从长边 1280 像素的截图中只裁出变化框（外加 24 像素）发送 | 发给模型的图片 token | `src/fast_device_use/observe.py`、`engine.py` |
| 一次调用多步 | `act` 依次执行步骤列表，中间不观察；`act(observe=true)` 在同一次调用里返回结果画面 | 模型调用次数 | `src/fast_device_use/actions.py`、`server.py` |
| 不用图片找目标 | 名称从 macOS 无障碍树（`AXUIElement`）或 Android `uiautomator dump` 中找，文字用 Vision OCR 找。英文和数字目标先用快速 OCR，之前找到过的目标先从上次的位置重读 | 为了找按钮而发送截图 | `src/fast_device_use/driver_mac.py`、`android.py`、`ocr.py`、`actions.py` |
| 在准确时刻重新判定停稳（0.3.0） | 不再每 0.05 秒醒来检查，而是在 0.3 秒等待结束的时刻立即重新判定 | 每步 11–27ms（合成画面） | `relay.py` |
| 常驻 adb shell（0.3.0） | 点击和输入通过每台设备保持打开的一个 `adb shell` 发送，用命令后的标记读取结束和退出码。shell 断开时，只把这条命令用新的 adb 进程发送 | 每条命令打开 adb 进程和 shell 会话的时间 | `android.py` |
| Android 先用 OCR 按文字找目标（0.3.0） | 用 Vision 读取最新一帧并使用单词框。同一帧不重复读取，只读变化的横条。不确定时交给 `uiautomator dump` | 一次文字查找从 2.30 秒（真机）→ 约 0.08 秒（合成画面，找到时） | `src/fast_device_use/screen_text.py`、`actions.py` |

测得的数值如下。详细条件见链接的文档，不包含模型的响应时间。

| 项目 | 之前 | 之后 | 条件 |
|---|---|---|---|
| 检测画面变化（macOS） | 280ms（反复截图） | 28ms（流） | Apple M1，变化 20 次，2026-12-28（[RESEARCH.md](docs/RESEARCH.md) 第 4 节） |
| 一项任务的图片 token / 模型调用 | 35,154 / 5 次 | 2,852 / 2 次 | Apple M1，2026-12-28（[快了多少](#快了多少)） |
| 点击往返（macOS） | 791ms | 172ms | 高负载的 Mac，交替 3 轮的中位数，2026-12-29（[PERFORMANCE.md](docs/PERFORMANCE.md)） |
| `act(observe=true)` 4 步（Android 15，USB） | 4.34 秒（0.1.2） | 3.75 秒（0.2.0 连续画面） | 交替 5 次的中位数，过渡画面 2 次 → 0 次（[TESTING.md](docs/TESTING.md)） |

## 参考文献

以上技术的依据。文档和论文都在 2026-12-30 直接打开过。论文的标题、作者、年份和 arXiv 编号在 arXiv 页面上核对过，内容依据摘要核对。其中 AdaT 和 WaitLens（第 20、21 条）读了公开 PDF 的正文，引用的数字已在对应的表和章节中核对。

**照着实现的**

1. Apple. "SCStream". ScreenCaptureKit 文档. <https://developer.apple.com/documentation/screencapturekit/scstream>（macOS 窗口流）
2. Apple. "VTDecompressionSession". VideoToolbox 文档. <https://developer.apple.com/documentation/videotoolbox/vtdecompressionsession>（Android H.264 解码）
3. Android Open Source Project. `screenrecord.cpp`. frameworks/av, main 分支. <https://android.googlesource.com/platform/frameworks/av/+/refs/heads/main/cmds/screenrecord/screenrecord.cpp>（`--output-format=h264`，每次最长 180 秒）
4. Android Developers. "Android Debug Bridge (adb)". <https://developer.android.com/tools/adb>（设备连接和 shell 命令）
5. Android Open Source Project. uiautomator `DumpCommand.java`. frameworks/base, main 分支. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/uiautomator/cmds/uiautomator/src/com/android/commands/uiautomator/DumpCommand.java>（Android 无障碍树）
6. Apple. "AXUIElement.h". Application Services 文档. <https://developer.apple.com/documentation/applicationservices/axuielement_h>（macOS 无障碍树）
7. Apple. "VNRecognizeTextRequest". Vision 文档. <https://developer.apple.com/documentation/vision/vnrecognizetextrequest>（按文字找目标）
8. Model Context Protocol. "Specification" (2025-11-25). <https://modelcontextprotocol.io/specification/2025-11-25>（MCP 服务器）
9. Anthropic. "Vision". Claude 开发者文档. <https://platform.claude.com/docs/en/build-with-claude/vision>（表中的图片 token 估算）

**借用了思路的**

10. T. Ding, J. Zhou, L. Liang. "Clicking the Past: When Screen History Misdirects Computer-Use Agents". arXiv:2612.33907, 2026. <https://arxiv.org/abs/2612.33907>（不叠加发送过去的画面，只返回当前画面）

**只做了比较的**

11. B. Li, N. Shi. "Agent-Computer Observation Interfaces Enable Dynamic Computer Use". arXiv:2606.29472, 2026. <https://arxiv.org/abs/2606.29472>（与操作分开的观察层，和 relay 最接近的结构）
12. Z. Zhu, J. Jiang, Y. Xia. "GUI-Geass: Reducing the Cost of GUI Agents via Region-of-Interest Observation". arXiv:2612.08556, 2026. <https://arxiv.org/abs/2612.08556>（同时发送低分辨率全屏和高分辨率关注区域）

**0.3.0 中照着实现的**

13. Android Open Source Project. `input.sh`. frameworks/base, main 分支. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/input/input.sh>（`input` 只是调用 `cmd input`，每条命令的开销在 adb 进程和 shell 会话上。常驻 shell）
14. Android Open Source Project. "services.md". packages/modules/adb, main 分支. <https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/docs/dev/services.md>（在一个 `shell:` 会话中连续发送命令）
15. Android Open Source Project. `InputShellCommand.java`. frameworks/base, main 分支. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/services/core/java/com/android/server/input/InputShellCommand.java>（点击时间中包含等待应用处理完成的依据）
16. Apple. "boundingBox(for:)". Vision 文档, `VNRecognizedText`. <https://developer.apple.com/documentation/vision/vnrecognizedtext/boundingbox(for:)>（在 OCR 的一行中取得单词框）
17. Material Components for Android. dialog `tokens.xml`. master 分支. <https://github.com/material-components/material-components-android/blob/master/lib/java/com/google/android/material/dialog/res/values/tokens.xml>（`m3_comp_scrim_container_opacity` 0.32，判定遮罩后文字的依据）

**0.3.0 中做了比较的**

18. Android Developers. "UiAutomation". <https://developer.android.com/reference/android/app/UiAutomation>（`waitForIdle`：用安静时间判定 idle，与停稳判定原理相同）
19. mobile.dev. Maestro `ScreenshotUtils.kt`. <https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/utils/ScreenshotUtils.kt>（截图差异在 0.5% 以下即视为静止，与自适应判定比较）
20. S. Feng, M. Xie, C. Chen. "Efficiency Matters: Speeding Up Automated Testing with GUI Rendering Inference". ICSE 2023. arXiv:2212.05203. <https://arxiv.org/abs/2212.05203>（用学习模型判定渲染状态。推理 43.02ms，所以不用它代替帧判定）
21. S. Ikeura 等 9 人. "WaitLens: Temporal VLM-Based Adaptive Waiting for Industrial GUI Testing Agents". arXiv:2610.32482, 2026. <https://arxiv.org/abs/2610.32482>（工业数据中固定等待占测量时间的 42.3%。用 VLM 缩短等待后，过早返回率从 0.13% 升到 15.64%。这是自适应判定默认关闭的依据之一）

**0.3.0 中用作判定标准的**

22. W3C. "Web Content Accessibility Guidelines (WCAG) 2.2". 成功标准 1.4.3、1.4.11. <https://www.w3.org/TR/WCAG22/#contrast-minimum>（大字和 UI 组件的最低对比度 3:1。笔画与背景对比度低于此值的文字视为在遮罩后面，交给 uiautomator）

## 许可证

[MIT](LICENSE)
