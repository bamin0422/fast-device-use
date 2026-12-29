<p align="center"><img src="assets/icon.png" width="128" alt="fast-computer-use"></p>

<p align="center"><a href="README.md">English</a> | <a href="README.ko.md">한국어</a> | <a href="README.ja.md">日本語</a> | <b>简体中文</b></p>

# fast-computer-use

**fast-computer-use 是一个快速代你操作其他手机、平板和电脑的工具。** 在桌面应用或浏览器中看着设备画面直接点击，AI 代理通过 MCP 使用同一个引擎。只在画面变化时传输变化的部分，所以很快。

各平台的验证程度不同，请先阅读[支持范围](#支持范围)。

![fast-computer-use](docs/media/zh-CN/architecture.gif)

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
| 桌面应用 | 已验证 | CI (仅构建) | CI (仅构建) |
| 安装包 | — | CI (msi) | CI (deb, AppImage) |
| MCP 服务器 | 已验证 | CI (仅加载) | CI (仅加载) |
| 用无障碍或 OCR 查找目标 | 已验证 | — | — |
| 操作指示、Esc 停止、语音 | 未验证 | — | — |
| YAML 场景 | 已验证 | — | — |
| Android (adb) | 未验证 | 未验证 | 未验证 |
| iPhone 镜像 | 未验证 | — | — |

## 安装与运行

### macOS

需要 macOS 15 或更高版本（在 Apple Silicon 上确认）、Xcode 命令行工具和 [uv](https://docs.astral.sh/uv/)。请为终端开启**屏幕录制**和**辅助功能**权限（系统设置 > 隐私与安全性）。

```bash
uv sync
sh scripts/build.sh            # Swift
uv run fast-computer-use devices          # 可操作的窗口和设备列表
uv run fast-computer-use serve            # 在浏览器中打开输出的地址
```

### Windows

需要 Windows 10 或 11 以及 [uv](https://docs.astral.sh/uv/)。无需授权。普通权限的进程无法向以管理员身份运行的窗口输入。

```bash
uv sync
uv run fast-computer-use devices          # 可操作的窗口和设备列表
uv run fast-computer-use serve            # 在浏览器中打开输出的地址
```

### Linux

需要使用支持 EWMH 的窗口管理器（GNOME、KDE、Xfce、Openbox 等）的 **X11 会话**。不支持 Wayland 会话。安装时需要 C 编译器和 Linux 头文件（用于编译 `evdev`）。如果未启用合成器，截取被遮挡的窗口时会拍到上层窗口。

```bash
uv sync
uv run fast-computer-use devices          # 可操作的窗口和设备列表
uv run fast-computer-use serve            # 在浏览器中打开输出的地址
```

### 桌面应用（Tauri 2）

安装包（`msi`、`deb`、`AppImage`）是 [cross-platform 工作流](https://github.com/bamin0422/fast-computer-use/actions/workflows/cross-platform.yml) 的产物。安装包未签名，只包含窗口外壳，还需要引擎：运行 `uv tool install .` 让 `fast-computer-use` 位于 `PATH` 中，或设置 `FAST_COMPUTER_USE_BIN`。macOS 需要自行构建。

```bash
cd app
npx -y @tauri-apps/cli@2 build
```

## 引擎 API

```python
from fast_computer_use import engine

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
claude mcp add fast-computer-use -- uv run --quiet --directory /path/to/fast-computer-use fast-computer-use-mcp
```

工具包括 `status`、`list_targets`、`observe`、`act`、`stop`、`resume`、`run_scenario` 和语音工具。Windows 和 Linux 暂时没有无障碍树和 OCR，代理需要按坐标点击；组合键中的 `cmd` 会变为 `ctrl`。

## 安全措施

- 服务器只监听 `127.0.0.1`，并检查令牌和 `Host` 请求头。
- 如果点击位置被其他窗口遮挡，则不点击。
- `stop` 会停止所有输入。长按 Esc 和语音“停止”仅在 macOS 上可用。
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
