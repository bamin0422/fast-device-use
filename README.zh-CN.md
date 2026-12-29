<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><a href="README.md">English</a> | <a href="README.ko.md">한국어</a> | <a href="README.ja.md">日本語</a> | <b>简体中文</b></p>

# fast-device-use

**fast-device-use 是一个快速代你操作其他手机、平板和电脑的工具。** 在浏览器中看着设备画面直接点击，AI 代理通过 MCP 使用同一个引擎。只在画面变化时传输变化的部分，所以很快。

各平台的验证程度不同，请先阅读[支持范围](#支持范围)。

![fast-device-use](docs/media/zh-CN/architecture.gif)

## 快了多少

2026-12-28 在 Apple M1（macOS）上测得，不含模型响应时间。

| 项目 | 改进前 | 改进后 |
|---|---|---|
| 读取提示消息（10 次中位数） | 986 ms | 127 ms |
| 选择自动补全项 | 1,878 ms | 598 ms |
| 点击限时按钮 | 1,371 ms | 406 ms |
| 漏点限时按钮（10 次中） | 5 次 | 0 次 |
| 发给模型的图像 token（估算） | 35,154 | 2,852 |
| 模型调用次数 | 5 次 | 2 次 |
| 画面变化检测（循环截图 → 视频流） | 280 ms | 28 ms |

2026-12-29，在高负载的 macOS 上，一次点击的往返时间从 791 ms 降到 172 ms。瓶颈、测量方法和剩余改进项见 [docs/PERFORMANCE.md](docs/PERFORMANCE.md)（韩文，附英文摘要）。

第二轮改进后，窗口截图从 512ms 降到 102ms，在画面上查找英文单词从 850ms 降到 162ms（交替测量 5 组的中位数）。

第三轮改进（2026-12-30，平均负载 200 以上，交替测量 5 组的中位数）中，再次查找同一个韩文目标从 6,679ms 降到 442ms，窗口截图从 1,571ms 降到 1,057ms（20 组），操作并确认结果的工具调用从 2 次（2,866ms）变为 1 次（1,563ms）。

![快了多少](docs/media/zh-CN/before-after.gif)

## 为什么快

| 只发送变化的画面 | 减少模型调用 |
|---|---|
| ![只发送变化的画面](docs/media/zh-CN/change-detection.gif) | ![减少模型调用](docs/media/zh-CN/model-calls.gif) |

![relay](docs/media/zh-CN/relay.gif)

视频原件（mp4）在 `docs/media/<语言>/`，生成代码（Remotion）在 `video/`。

## 支持范围

**已验证**指在真实设备上运行过。**CI** 指只在 GitHub Actions 运行器上通过，未在真实桌面上确认。**未验证**指有代码但从未运行。— 表示没有该功能。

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

不需要 Python 或 uv。安装脚本只安装到当前用户目录，不需要 sudo 或管理员权限，并且先校验 SHA-256。安装后请打开新的终端。

### macOS

已在 Apple Silicon 的 macOS 15 及以上版本验证。首次运行时，请为终端开启**屏幕录制**和**辅助功能**权限（系统设置 > 隐私与安全性）。Homebrew 和 curl 任选其一。

```bash
brew install bamin0422/tap/fast-device-use
```

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

### Windows

Windows 10 或 11（x64），在 PowerShell 中运行。普通权限无法向管理员权限的窗口输入。

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

### Linux

需要 x64，以及使用支持 EWMH 的窗口管理器（GNOME、KDE、Xfce、Openbox 等）的 **X11 会话**。不支持 Wayland。如果关闭了合成器，被遮挡的窗口截图会包含上层窗口。curl 和 Homebrew 任选其一。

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

需要 [uv](https://docs.astral.sh/uv/) 和 GitHub CLI。macOS 还需要 Xcode 命令行工具，Linux 还需要 C 编译器和 Linux 头文件（用于构建 `evdev`）。

```bash
gh repo clone bamin0422/fast-device-use
cd fast-device-use
uv sync
uv run fast-device-use devices
uv run fast-device-use serve
```

仅 macOS：构建 Swift 辅助程序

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

由模型直接判断的 `agent_task` 和语音输入需要源码安装或额外工具，其余功能安装版即可使用。

工具包括 `status`、`list_targets`、`observe`、`act`、`stop`、`resume`、`run_scenario` 和语音工具。Windows 和 Linux 暂时没有无障碍树和 OCR，代理需要按坐标点击；组合键中的 `cmd` 会变为 `ctrl`。

## 安全

- HTTP 服务器只绑定 `127.0.0.1`，没有监听 `0.0.0.0` 或其他地址的选项。MCP 服务器使用 stdio，不开放端口。
- 每次运行 `serve` 都会生成新的随机令牌。没有令牌，或 `Host` 不是 `127.0.0.1`/`localhost` 的请求会返回 403。无需任何配置。
- 不要通过隧道、反向代理或端口转发把端口暴露到外部。拿到带令牌地址的人可以查看并操作你的屏幕，并且没有 TLS 和请求限速。需要远程使用时，请用只有你能访问的 SSH 端口转发（`ssh -L`），两端端口号保持一致。
- 如果目标位置被其他窗口遮挡，就不会点击。
- `stop` 会停止所有输入。长按 Esc 和语音“停止”仅支持 macOS。
- MCP 代理不会输入看起来像密码或令牌的文字，在聊天和邮件窗口中要求确认收件人。HTTP 输入没有这两项检查，请不要把令牌交给代理。

## 测试

```bash
uv run python -m unittest discover -s tests     # 单元测试
uv run python scripts/smoke.py                  # 用测试窗口检查整个引擎流程（会移动真实指针）
uv run python scripts/latency_bench.py          # 各阶段延迟（macOS）
```

设计见 [docs/DESIGN.md](docs/DESIGN.md)，模型与流传输调研见 [docs/RESEARCH.md](docs/RESEARCH.md)（均为韩文）。

## 许可证

[MIT](LICENSE)
