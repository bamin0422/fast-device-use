<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><a href="README.md">English</a> | <a href="README.ko.md">한국어</a> | <a href="README.ja.md">日本語</a> | <b>简体中文</b></p>

# fast-device-use

fast-device-use 是一个替你快速操作其他手机、平板和电脑的工具。你可以在浏览器里看着设备画面直接点击，AI 代理也能通过 MCP 使用同一个引擎。它只在画面变化时传输变化的部分，所以速度很快。

各个平台验证到什么程度并不一样，建议先看一下[支持范围](#支持范围)。

![fast-device-use](docs/media/zh-CN/architecture.gif)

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
| Android (adb) | 未验证 | 未验证 | 未验证 |
| iPhone 镜像 | 未验证 | — | — |

## 安装与运行

不用事先安装 Python 或 uv。安装脚本不需要 sudo 或管理员权限，只安装到当前用户目录，并且要 SHA-256 校验通过才会安装。装好后请重新打开一个终端。

### macOS

已在搭载 Apple Silicon、系统为 macOS 15 及以上的环境中验证过。第一次运行时，请在“系统设置 > 隐私与安全性”中为终端开启**屏幕录制**和**辅助功能**权限。用 Homebrew 或 curl 安装都可以。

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
```

设计文档见 [docs/DESIGN.md](docs/DESIGN.md)，模型和流传输方面的调研见 [docs/RESEARCH.md](docs/RESEARCH.md)，两份都是韩文。

## 许可证

[MIT](LICENSE)
