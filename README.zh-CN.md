<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><a href="README.md">English</a> | <a href="README.ko.md">한국어</a> | <a href="README.ja.md">日本語</a> | <b>简体中文</b></p>

# fast-device-use

fast-device-use 是一个远程操作手机和电脑的工具。你可以在浏览器里看着设备画面自己点击，也可以把操作交给 AI 代理。代理通过 MCP 接入。MCP（Model Context Protocol）是 AI 代理调用外部工具的标准协议。

它不会在每次操作后都截取整个屏幕发送，只发送画面中变化的部分；点击、输入等多个操作可以在一次请求中一起执行。因此，调用模型的次数和发给模型的图像量都会减少。

![完成一项任务时，每步截图的方式要调用模型 5 次，使用图像 token 35,154 个；fast-device-use 只需调用 2 次，使用 2,852 个。第一次调用就把点击、输入、Enter 和确认一起发出，画面只取回变化的部分。数据于 2026-12-28 在 Apple M1 Mac 上用测试窗口测得，不含模型响应时间。](docs/media/zh-CN/flow.gif)

图像 token 是模型读取图像时计数的单位。图像越大，token 越多，费用也按这个数量计算。图中的数值是按 Anthropic 文档中的公式算出的估算值。

## 主要功能

- 在浏览器中查看设备画面，并进行点击、输入文字和发送按键。
- 让 AI 代理读取画面并操作。按钮可以按名称或画面上的文字查找，不必指定坐标（macOS、Android）。
- 一次调用发送多个操作，并在同一次调用中拿到结果画面。
- 把操作步骤写成 YAML 场景，之后可以重复执行（macOS）。
- 在 macOS 上，AI 操作时会显示 AI 光标、点击波纹和窗口四周的光效，让人看清它在做什么。默认开启，设置 `FAST_DEVICE_USE_FX=0` 即可关闭。每次点击多花 0.22 秒，这些效果不会出现在 AI 收到的画面中。
- 可以在 Python 中直接调用引擎，用法见 [docs/USAGE.md](docs/USAGE.md#简体中文)。

## 支持环境

| 对象 | 环境要求 | 验证程度 |
|---|---|---|
| macOS | 15.0 及以上，Apple Silicon 或 Intel | 已在 Apple Silicon 真机上验证 |
| Windows | 10、11（x64） | 仅 CI |
| Linux | x86_64，glibc 2.35 及以上，X11 会话（不支持 Wayland） | 仅 CI |
| Android | 5.0 及以上，通过 adb 连接 | 已在 Android 15 真机上验证（macOS，USB） |
| iPhone | Mac 上的 iPhone 镜像 | 未验证 |
| iPhone | 数据线连接（WebDriverAgent），装有 Xcode 的 macOS | 已在 iPhone XS Max（iOS 18.7.13）真机上验证 ([docs/IOS.md](docs/IOS.md)) |

“已验证”表示在真实设备上运行过；“仅 CI”表示只在 GitHub Actions 运行器上测试过。Windows 和 Linux 不能按名称或文字查找目标，代理需要指定坐标点击。各功能的验证情况和最低版本的依据见 [docs/INSTALL.md](docs/INSTALL.md#简体中文)。在数据线连接的 iPhone 上，已验证点击、韩文和英文输入、滚动、返回、从主屏幕打开应用以及 Safari。在真机上从点击到拿到停稳的画面，5 次中位数为 2.4 秒，这是在一台设备上测得的值。首次准备需要 Mac 上的 Xcode 和你自己的 Apple 账户，构建时这台 iPhone 会登记为该账户的开发设备。

## 安装

在 macOS 和 Linux 上，在终端中运行：

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

如果使用 Homebrew，也可以用下面的命令安装：

```bash
brew install bamin0422/tap/fast-device-use
```

在 Windows 上，在 PowerShell 中运行：

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

安装脚本不需要管理员权限，只安装到用户目录。下载的文件只有在 SHA-256 一致时才会安装。无需事先安装 Python。安装完成后请重新打开终端。在 macOS 上首次运行时，请在“系统设置”的“隐私与安全性”中为终端开启“录屏”和“辅助功能”权限。

用 `install.sh` 或 `install.ps1` 安装后，自动更新默认开启。它每天检查一次本仓库的最新发布，新版本在下次启动时生效。要关闭它，请设置环境变量 `FAST_DEVICE_USE_AUTO_UPDATE=0`。用 Homebrew 安装的，请自行运行 `brew upgrade fast-device-use` 升级。工作方式和限制见 [docs/UPDATE.md](docs/UPDATE.md#简体中文)。

卸载方法、安装错误及解决办法、从源码运行的方法见 [docs/INSTALL.md](docs/INSTALL.md#简体中文)。

## 快速上手

### AI 代理接入

在 Claude Code 中用下面的命令注册 MCP 服务器：

```bash
claude mcp add fast-device-use -- fast-device-use mcp
```

注册后，可以像下面这样向代理提问。这两个请求都只读取画面。

- 问“现在能操作哪些窗口和设备？”，代理会调用 `list_targets`。
- 问“国际象棋窗口里显示了什么？”，代理会调用 `observe(app="国际象棋")`，拿到窗口信息和画面图像。

`app` 填列表中显示的应用名。macOS 用系统语言显示应用名，所以简体中文系统上是“国际象棋”，英文系统上是 "Chess"。宽度不超过 300 像素的小窗口不会出现在列表中，计算器窗口就是这样。这两个工具已于 2026-12-30 在 macOS 27.2 上直接调用确认。点击和输入通过 `act` 完成，工具列表和各工具的行为见 [docs/USAGE.md](docs/USAGE.md#简体中文)。

`observe` 默认返回画面图像和变化区域的信息，不附带无障碍树。无障碍树是读屏软件读取的按钮和文字列表；如果也需要它，请调用 `observe(include_ax=true)`。从 0.1.2 升级时的变化见 [docs/USAGE.md](docs/USAGE.md#简体中文) 中的“0.2.0 变更”。

接入代理后，被操作画面的图像和文字会发送给该代理使用的 AI 模型。不要把显示密码或个人信息的画面选为操作对象。

### 浏览器操作

```bash
fast-device-use devices          # 可操作的窗口和设备列表
fast-device-use serve            # 用浏览器打开输出的地址
```

`serve` 只监听本机才能访问的地址（`127.0.0.1`），每次运行都会输出一个带新令牌的地址。

## 性能测试结果

在同一台设备、同一画面上让各工具执行相同任务，与其他工具进行比较。各平台的设备和任务不同，因此只在同一平台内比较工具。所有数值都不含 AI 模型的响应时间。版本之间的变化和各轮数据见 [docs/BENCHMARKS.md](docs/BENCHMARKS.md#简体中文)。

### Android

![在 Android 模拟器上用 5 种方式完成设置应用中 4 个任务的条形图。4 个任务的总时间：fast-device-use 30.3 秒，mobile-mcp 23.5 秒，appium-mcp 24.0 秒，uiautomator2 23.8 秒，每步截一次 screencap 的方式 22.1 秒。20 次中成功 9、16、18、15、14 次。发送给模型的图像 token 估算为 5,197、30,240、66,465、107,821、11,816。条形长度按实际比例。](docs/media/zh-CN/compare-android.gif)

<!-- compare-android: 必须与 docs/motion/src/data.json 一致 -->
| 工具 | 4 个任务的总时间 | 20 次中成功 | 工具调用 | 发送的图像 token（估算） |
|---|---|---|---|---|
| fast-device-use 0.3.0 | 30.3 秒 | 9 | 8 | 5,197 |
| mobile-mcp 1.0.25 | 23.5 秒 | 16 | 60 | 30,240 |
| appium-mcp 3.27.0 | 24.0 秒 | 18 | 58 | 66,465 |
| uiautomator2 3.17.0 | 23.8 秒 | 15 | 81 | 107,821 |
| 每步 `adb screencap` | 22.1 秒 | 14 | 16 | 11,816 |

2026-12-31 在 Android 15 模拟器上测得，不是真机数值。真机数值将重新测量并另行列出。在设置应用中执行输入搜索词、打开菜单、滚动列表、4 步跳转共 4 个任务，每个工具交替运行 5 次。测量期间 Mac 的负载平均为 25～136。一步在收到操作后已静止的结果画面时结束。不等待结果的工具，用它自己的截图调用反复获取，直到画面 0.35 秒内不再变化，这些调用和图像全部计入。每步截图的方式按照 Anthropic computer use 示例，操作后等待 2 秒再截一张。返回的画面与 1.5 秒后的画面差异超过 2%，或没有到达预期画面，即记为失败。

在这些条件下，fast-device-use 的调用次数和图像量最少，但速度最慢，失败也最多。失败大多是点击后 2 秒内连续画面没有静止，返回了仍在变化的画面。按文字查找目标每步约需 2 秒，输入搜索词需要 7～9 秒。如果其他工具每步只把最后一张截图发给模型，mobile-mcp 发送的 token 为 5,040，少于 fast-device-use。

### macOS

<!-- compare-macos: 收到结果后在此放入表格和图表 -->
正在测量与 cua-driver 以及每步截图的 computer use 方式的对比。

### Windows

<!-- compare-windows -->
正在测量。

### Linux

<!-- compare-linux -->
正在测量。

### iPhone

计划测量。

<!-- android-ocr-default: 默认值改变时，只改四个 README 中的这一段 -->
0.3.0 为 Android 新增了先用 OCR（从图像中读取文字）按文字查找目标的功能，默认关闭。用 `FAST_DEVICE_USE_ANDROID_TEXT=ocr` 开启后，在合成画面上一次文字查找约 0.08 秒。不过，它可能会点到被对话框或半透明遮罩挡住的按钮。

测量方法和各工具的设置见 [docs/BENCHMARKS.md](docs/BENCHMARKS.md#简体中文)，测量脚本见 [scripts/compare_android.py](scripts/compare_android.py)。瓶颈分析见 [docs/PERFORMANCE.md](docs/PERFORMANCE.md)。Android 一步操作的耗时拆分见 [docs/PERFORMANCE_RESEARCH.md](docs/PERFORMANCE_RESEARCH.md)，真机测量方法见 [docs/TESTING.md](docs/TESTING.md)。

## 所用技术

![一条时间轴，说明操作后何时认定画面已静止。点击后新帧陆续到来，最后一帧之后 0.3 秒（Android 为 0.35 秒）内没有新帧，就认定画面已静止并返回该画面。在 Android 上，点击后 0.25 秒内到达的帧不计为结果。超过 2 秒就不再等待。时间轴按实际比例绘制，帧到达时间为示例。](docs/media/zh-CN/settle.gif)

- **relay**：每个操作对象各一个后台线程，持续接收画面。调用工具时不必每次重新开始截图。没人使用的 relay 会在 60 秒后停止。
- **只传变化的画面流**：macOS 窗口通过 ScreenCaptureKit 流接收。Android 上，由 Mac 用 VideoToolbox 解码设备自带的 `screenrecord` 输出的 H.264 视频，手机上不安装任何东西。无法使用这种画面流的设备，以及 Windows 和 Linux，按固定间隔截图。
- **静止判定**：如图所示，0.3 秒（Android 为 0.35 秒）内没有新帧就认定画面已静止，以免返回没画完的画面。
- **只发送变化区域**：变化的像素不到 0.4% 时，不带图像，只返回“无变化”；否则只裁出变化的框发送。
- **不用图片查找目标**：在 macOS 上，名称从无障碍树中找，文字用 Vision OCR 找；在 Android 上，两者都从 `uiautomator dump` 中找。

各技术节省的时间、代码位置和完整结构图见 [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md#简体中文)。设计见 [docs/DESIGN.md](docs/DESIGN.md)，模型与流式传输的调研见 [docs/RESEARCH.md](docs/RESEARCH.md)。

## 限制事项与安全

### 未验证环境与限制事项

- Windows 和 Linux 尚未在真实桌面上验证。滚动、操作提示窗、按 Esc 停止、语音和 iPhone 镜像也没有在真实设备上验证。
- Android 14 及以下尚未验证。
- 由模型自行判断的 `agent_task` 和语音输入，需要从源码安装或额外准备工具。
- 自动更新的校验和与压缩包来自同一个发布。它能挡住损坏的下载，但如果有人盗用仓库账号替换了发布，就防不住。

### 安全机制与注意事项

- HTTP 服务器只监听 `127.0.0.1`，没有改成 `0.0.0.0` 或其他地址的选项。MCP 服务器通过 stdio 通信，不开放任何端口。
- 每次运行 `serve` 都会生成一个新的随机令牌。没带令牌，或者 `Host` 不是 `127.0.0.1`/`localhost` 的请求会收到 403。这些不需要任何配置。
- 不要用隧道、反向代理或端口转发把端口暴露到外部。它没有 TLS，也不限制请求频率，任何拿到带令牌地址的人都能看到你的画面并输入内容。如果确实要远程使用，请用只有你自己能访问的 SSH 端口转发（`ssh -L`），两端的端口号保持一致。
- 要点击的位置被其他窗口挡住时，不会点击。
- 调用 `stop` 会停止所有输入。长按 Esc 或说“停止”来中断的方式只在 macOS 上可用。
- MCP 代理不会输入看起来像密码或令牌的文字，在聊天和邮件窗口中会要求确认收件人。HTTP 输入没有这两项检查，所以不要把令牌交给代理。

## 参考文献

所有文档和论文都在 2026-12-30 直接打开过。论文依据 arXiv 页面上的书目信息和摘要核对；只有第 21、22 条读了公开 PDF 的正文，引用的数字已在对应的表和章节中核对。

**实现依据**

1. Apple. "SCStream". ScreenCaptureKit 文档. <https://developer.apple.com/documentation/screencapturekit/scstream>（macOS 窗口流）
2. Apple. "VTDecompressionSession". VideoToolbox 文档. <https://developer.apple.com/documentation/videotoolbox/vtdecompressionsession>（Android H.264 解码）
3. Android Open Source Project. `screenrecord.cpp`. frameworks/av, main 分支. <https://android.googlesource.com/platform/frameworks/av/+/refs/heads/main/cmds/screenrecord/screenrecord.cpp>（`--output-format=h264`，每次最长 180 秒）
4. Android Developers. "Android Debug Bridge (adb)". <https://developer.android.com/tools/adb>（设备连接和 shell 命令）
5. Android Open Source Project. uiautomator `DumpCommand.java`. frameworks/base, main 分支. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/uiautomator/cmds/uiautomator/src/com/android/commands/uiautomator/DumpCommand.java>（Android 无障碍树）
6. Apple. "AXUIElement.h". Application Services 文档. <https://developer.apple.com/documentation/applicationservices/axuielement_h>（macOS 无障碍树）
7. Apple. "VNRecognizeTextRequest". Vision 文档. <https://developer.apple.com/documentation/vision/vnrecognizetextrequest>（按文字找目标）
8. Model Context Protocol. "Specification" (2025-11-25). <https://modelcontextprotocol.io/specification/2025-11-25>（MCP 服务器）
9. Anthropic. "Vision". Claude 开发者文档. <https://platform.claude.com/docs/en/build-with-claude/vision>（表中的图片 token 估算）
10. Android Open Source Project. `input.sh`. frameworks/base, main 分支. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/input/input.sh>（`input` 只是调用 `cmd input`，每条命令的开销在 adb 进程和 shell 会话上。常驻 shell）
11. Android Open Source Project. "services.md". packages/modules/adb, main 分支. <https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/docs/dev/services.md>（在一个 `shell:` 会话中连续发送命令）
12. Android Open Source Project. `InputShellCommand.java`. frameworks/base, main 分支. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/services/core/java/com/android/server/input/InputShellCommand.java>（点击时间中包含等待应用处理完成的依据）
13. Apple. "boundingBox(for:)". Vision 文档, `VNRecognizedText`. <https://developer.apple.com/documentation/vision/vnrecognizedtext/boundingbox(for:)>（在 OCR 的一行中取得单词框）
14. Material Components for Android. dialog `tokens.xml`. master 分支. <https://github.com/material-components/material-components-android/blob/master/lib/java/com/google/android/material/dialog/res/values/tokens.xml>（`m3_comp_scrim_container_opacity` 0.32，判定遮罩后文字的依据）

**判定标准与思路来源**

15. T. Ding, J. Zhou, L. Liang. "Clicking the Past: When Screen History Misdirects Computer-Use Agents". arXiv:2612.33907, 2026. <https://arxiv.org/abs/2612.33907>（不叠加发送过去的画面，只返回当前画面）
16. W3C. "Web Content Accessibility Guidelines (WCAG) 2.2". 成功标准 1.4.3、1.4.11. <https://www.w3.org/TR/WCAG22/#contrast-minimum>（大字和 UI 组件的最低对比度 3:1。笔画与背景对比度低于此值的文字视为在遮罩后面，交给 uiautomator）

**对比研究**

17. B. Li, N. Shi. "Agent-Computer Observation Interfaces Enable Dynamic Computer Use". arXiv:2606.29472, 2026. <https://arxiv.org/abs/2606.29472>（与操作分开的观察层，和 relay 最接近的结构）
18. Z. Zhu, J. Jiang, Y. Xia. "GUI-Geass: Reducing the Cost of GUI Agents via Region-of-Interest Observation". arXiv:2612.08556, 2026. <https://arxiv.org/abs/2612.08556>（同时发送低分辨率全屏和高分辨率关注区域）
19. Android Developers. "UiAutomation". <https://developer.android.com/reference/android/app/UiAutomation>（`waitForIdle`：用安静时间判定 idle，与停稳判定原理相同）
20. mobile.dev. Maestro `ScreenshotUtils.kt`. <https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/utils/ScreenshotUtils.kt>（截图差异在 0.5% 以下即视为静止，与自适应判定比较）
21. S. Feng, M. Xie, C. Chen. "Efficiency Matters: Speeding Up Automated Testing with GUI Rendering Inference". ICSE 2023. arXiv:2212.05203. <https://arxiv.org/abs/2212.05203>（用学习模型判定渲染状态。推理 43.02ms，所以不用它代替帧判定）
22. S. Ikeura 等 9 人. "WaitLens: Temporal VLM-Based Adaptive Waiting for Industrial GUI Testing Agents". arXiv:2610.32482, 2026. <https://arxiv.org/abs/2610.32482>（工业数据中固定等待占测量时间的 42.3%。用 VLM 缩短等待后，过早返回率从 0.13% 升到 15.64%。这是自适应判定默认关闭的依据之一）

## 许可证

[MIT](LICENSE)
