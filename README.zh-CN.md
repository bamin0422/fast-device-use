<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><a href="README.md">English</a> | <a href="README.ko.md">한국어</a> | <a href="README.ja.md">日本語</a> | <b>简体中文</b></p>

# fast-device-use

fast-device-use 是一个远程操作手机和电脑的工具。你可以在浏览器里看着设备画面自己点击，也可以把操作交给 AI 代理。代理通过 MCP 接入。MCP（Model Context Protocol）是 AI 代理调用外部工具的标准协议。

它不会在每次操作后都截取整个屏幕发送，只发送画面中变化的部分；点击、输入等多个操作可以在一次请求中一起执行。因此，调用模型的次数和发给模型的图像量都会减少。

![完成一项任务时，每步截图的方式要调用模型 5 次，使用图像 token 35,154 个；fast-device-use 只需调用 2 次，使用 2,852 个。第一次调用就把点击、输入、Enter 和确认一起发出，画面只取回变化的部分。数据于 2026-12-28 在 Apple M1 Mac 上用测试窗口测得，不含模型响应时间。](docs/media/zh-CN/flow.gif)

图像 token 是模型读取图像时计数的单位。图像越大，token 越多，费用也按这个数量计算。图中的数值是按 Anthropic 文档中的公式算出的估算值。

## 实际运行

这些是 fast-device-use 操作各个平台时录下的画面。在 macOS、Windows、Android 和 iOS 的视频中，由 Claude 模型自己调用 MCP 工具完成操作，没有给它坐标。画面变化时按原速播放。等待模型响应、画面静止不动的部分缩短到 1 秒左右，第一次操作之前和最后一次操作之后的空闲时间也已剪掉。最后一个画面停留 1.8 秒后从头循环播放。它们是在虚拟机、虚拟环境、Android 模拟器和 iOS 模拟器中录制的，不是在真实设备上。视频长度不是性能数据。

<table>
<tr>
<td width="50%" valign="top"><img src="docs/media/demo/mac-calc.gif" alt="macOS 计算器窗口。数字键和运算键依次被按下，显示屏先后出现 128×37 和 4,736，AI 操作期间窗口边缘发光。"><br>macOS 计算器：128 × 37（macOS 虚拟机）</td>
<td width="50%" valign="top"><img src="docs/media/demo/windows-settings-nav.gif" alt="韩文版 Windows 11 设置窗口。AI 点击左侧菜单中的“个性化”，又点了一次，然后打开“颜色”页面。画面中的计算机名是 DEMO-PC。"><br>Windows 11 设置：经“个性化”打开“颜色”页面（虚拟机）</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/demo/linux-mousepad-menu.gif" alt="写有两行文字的 Mousepad 编辑器。View 菜单打开，选中 Line Numbers 后，左侧出现行号 1 和 2。"><br>Mousepad：从 View 菜单打开 Line Numbers（虚拟环境中的 X11 桌面）</td>
<td width="50%" valign="top"><img src="docs/media/demo/android-multi.gif" width="48%" alt="模拟器上的韩文版 Android 设置。点击搜索框，输入韩文搜索词，点开结果后出现屏幕自动锁定时间页面。顶部横条写明这是在模拟器而不是真实设备上录制的。"> <img src="docs/media/demo/ios-settings-menu.gif" width="48%" alt="模拟器上的韩文版 iOS 设置。点击“通用”，随后出现“键盘”页面。"><br>左：在 Android 设置中搜索并打开屏幕自动锁定时间页面（Android 模拟器）。右：在 iOS 设置中经“通用”打开“键盘”页面（iOS 模拟器）</td>
</tr>
</table>

## 主要功能

- 在浏览器中查看设备画面，并进行点击、输入文字和发送按键。
- 让 AI 代理读取画面并操作。按钮可以按名称或画面上的文字查找，不必指定坐标（macOS、Android）。Windows 和 Linux 上只能按名称查找。
- 一次调用发送多个操作，并在同一次调用中拿到结果画面。
- 把操作步骤写成 YAML 场景，之后可以重复执行（macOS）。
- 在 macOS、Windows 和 Linux（X11）上，AI 操作时会显示 AI 光标、沿窗口边缘流动的颜色，以及只让光标周围保持明亮、把窗口其余部分略微调暗的照明，让人看清它在做什么。默认开启，设置 `FAST_DEVICE_USE_FX=0` 即可关闭。效果由单独的辅助进程绘制，操作不等待效果（以前在 macOS 上每次点击多花 0.22 秒）。这些效果不会出现在 AI 收到的画面中。在 Wayland 和没有合成器的 X11 上不开启。
- 可以在 Python 中直接调用引擎，用法见 [docs/USAGE.md](docs/USAGE.md#简体中文)。

## 支持环境

| 对象 | 环境要求 | 验证程度 |
|---|---|---|
| macOS | 15.0 及以上，Apple Silicon 或 Intel | 已在 Apple Silicon 真机上验证 |
| Windows | 10、11（x64） | 已在一台 Windows 11 实体机上验证 |
| Linux | x86_64，glibc 2.35 及以上，X11 会话（不支持 Wayland） | 仅在虚拟 x86_64 环境中测试（GitHub Actions，Ubuntu 22.04，Xvfb） |
| Android | 5.0 及以上，通过 adb 连接 | 已在 Android 15 真机上验证（macOS，USB） |
| iPhone | Mac 上的 iPhone 镜像 | 未验证 |
| iPhone | 数据线连接（WebDriverAgent），装有 Xcode 的 macOS | 已在 iPhone XS Max（iOS 18.7.13）真机上验证 ([docs/IOS.md](docs/IOS.md)) |

“已验证”表示在真实设备上运行过；Linux 只在虚拟环境中测试过，没有在真实桌面上验证。Windows 通过 UI Automation 按名称查找目标（`FAST_DEVICE_USE_UIA=0` 可关闭）。Linux 通过 Linux 无障碍接口 AT-SPI 按名称查找目标（`FAST_DEVICE_USE_ATSPI_FIND=0` 可关闭）。这项功能只用模拟的无障碍总线测试过，没有在真实应用上运行过。按截图中的文字（OCR）查找目标只在 macOS 上可用。各功能的验证情况和最低版本的依据见 [docs/INSTALL.md](docs/INSTALL.md#简体中文)。在数据线连接的 iPhone 上，已验证点击、韩文和英文输入、滚动、返回、从主屏幕打开应用以及 Safari。在真机上从点击到拿到停稳的画面，5 次中位数为 2.4 秒，这是在一台设备上测得的值。首次准备需要 Mac 上的 Xcode 和你自己的 Apple 账户，构建时这台 iPhone 会登记为该账户的开发设备。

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

`app` 填列表中显示的应用名。macOS 用系统语言显示应用名，所以简体中文系统上是“国际象棋”，英文系统上是 "Chess"。宽度小于 100 或高度小于 60 的窗口（macOS 上单位为点，Windows 和 Linux 上为像素）会被视为工具提示或小弹窗，不出现在列表中。宽 230 点的 macOS 默认计算器窗口会出现在列表中。点击和输入通过 `act` 完成，工具列表和各工具的行为见 [docs/USAGE.md](docs/USAGE.md#简体中文)。

`observe` 默认返回画面图像和变化区域的信息，不附带无障碍树。无障碍树是读屏软件读取的按钮和文字列表；如果也需要它，请调用 `observe(include_ax=true)`。从 0.1.2 升级时的变化见 [docs/USAGE.md](docs/USAGE.md#简体中文) 中的“0.2.0 变更”。

接入代理后，被操作画面的图像和文字会发送给该代理使用的 AI 模型。不要把显示密码或个人信息的画面选为操作对象。

### 浏览器操作

```bash
fast-device-use devices          # 可操作的窗口和设备列表
fast-device-use serve            # 用浏览器打开输出的地址
```

`serve` 只监听本机才能访问的地址（`127.0.0.1`），每次运行都会输出一个带新令牌的地址。

## 性能测试结果

![在 Android 15 真机上对比 0.2.0 与 0.3.0 的条形图。4 个流程共 56 步中，连续画面中断的步骤从 17 降到 0，在画面变化途中返回的结果从 4 降到 0。邮件 4 步的中位数从 3.84 秒降到 3.64 秒，点击传递从 0.119 秒降到 0.077 秒。条形长度以每项的 0.2.0 值为 100%。](docs/media/zh-CN/bars.gif)

<!-- android-numbers: 必须与 docs/motion/src/data.json 一致 -->
Android 数据于 2026-12-30 在通过 USB 连接的 Android 15 真机上测得，在负载均值 5～20 的 Mac 上交替运行 0.2.0 和 0.3.0。改进最大的是稳定性。切换标签页、日历、公告板列表、滚动组织架构图这 4 个流程各跑 4 次，共 56 步，其中因连续画面中断而改用轮询或单次截图的步骤从 17 步降到 0 步。在画面变化途中返回的结果也从 4 个降到 0 个。邮件 4 步流程各跑 5 次，0.2.0 失败 1 次，0.3.0 全部成功。失败的那次是在结果画面停稳前就返回了。速度基本相同：邮件 4 步的中位数 0.2.0 为 3.84 秒（成功的 4 次），0.3.0 为 3.64 秒；4 个流程的单步中位数分别为 0.775 秒和 0.769 秒。把点击传到设备的时间从 0.119 秒缩短到 0.077 秒。连续画面是设备在画面变化时发送的 H.264 视频。无法使用它的设备会退回到按固定间隔截图的轮询方式。在 0.2.0 中测得的轮询路径比 0.1.2 还慢。

macOS 的 4 项于 2026-12-28 在 Apple M1 上打开一个测试窗口测得。检测画面变化从 280ms 降到 28ms，读取 Toast 从 986ms 降到 127ms，选择自动补全从 1,878ms 降到 598ms，限时按钮从 1,371ms 降到 406ms。检测画面变化取 20 次变化的中位数，其余 3 项取 10 次的中位数。不含模型响应时间。同样条件下，限时按钮的漏按次数从 10 次中 5 次降到 0 次。

<!-- android-ocr-default: 默认值改变时，只改四个 README 中的这一段 -->
0.3.0 为 Android 新增了先用 OCR（从图像中读取文字）按文字查找目标的功能，默认关闭。用 `FAST_DEVICE_USE_ANDROID_TEXT=ocr` 开启后，在合成画面上一次文字查找约 0.08 秒。不过，它可能会点到被对话框或半透明遮罩挡住的按钮。

各轮数据和测量条件见 [docs/BENCHMARKS.md](docs/BENCHMARKS.md#简体中文)。瓶颈分析见 [docs/PERFORMANCE.md](docs/PERFORMANCE.md)。Android 一步操作的耗时拆分见 [docs/PERFORMANCE_RESEARCH.md](docs/PERFORMANCE_RESEARCH.md)，真机测量方法见 [docs/TESTING.md](docs/TESTING.md)。

### Android 任务速度

在 Galaxy S22 上测量。

| 任务 | fast-device-use | phone-harness | scrcpy |
|---|---:|---:|---:|
| Chrome 搜索天气 | **4.6 秒** | 16.5 秒 | 失败 |
| 设置中搜索电池 | **3.8 秒** | 17.0 秒 | 7.8 秒（部分失败） |
| 计算器 128×37 | **1.0 秒** | 26.4 秒 | 2.2 秒 |
| 应用商店搜索 KakaoMap | **2.5 秒** | 失败 | 6.9 秒（部分失败） |

- fast-device-use 四个任务全部成功，而且最快。
- 比 phone-harness 快 4～26 倍，比 scrcpy 快 2～3 倍。

测量方法和各阶段耗时见 [docs/ANDROID_BENCHMARK.md](docs/ANDROID_BENCHMARK.md)（韩文）。

### 与 Claude computer use 的速度对比

| 系统 | 任务 | fast-device-use | 成功 | Claude computer use | 成功 |
|---|---|---:|---:|---:|---:|
| Windows | 在设置的搜索框中输入文字 | **8.1 秒** | 5/5 | 11.2 秒 | 5/5 |
| Windows | 从计算器菜单切换到科学型 | **9.0 秒** | 5/5 | 12.5 秒 | 5/5 |
| Windows | 用滚轮将设置列表向下滚动 5 格 | 8.1 秒 | 5/5 | 8.1 秒 | 5/5 |
| Windows | 计算器 7 + 8 = | **6.0 秒** | 5/5 | 16.1 秒 | 5/5 |
| macOS | 计算器 128 × 37 | **5.3 秒** | 5/5 | 6.1 秒 | 5/5 |
| macOS | 在系统设置的搜索框中输入文字 | **6.4 秒** | 5/5 | 8.7 秒 | 5/5 |
| macOS | 在 Safari 中搜索 | **9.2 秒** | 5/5 | 16.1 秒 | 5/5 |
| macOS | 在访达中打开下载文件夹 | **5.7 秒** | 5/5 | 6.1 秒 | 5/5 |

时间为每个任务运行 5 次的作业时间中位数。作业时间从工具连接后算起，到模型给出回答为止，包含模型响应时间。两边使用同一模型 claude-sonnet-5-6（effort medium）和同样的任务描述，均未提供坐标。Claude computer use 的数值不是在 Claude 应用中测得的，而是用按 Anthropic 公开的 computer use 工具规范和参考实现的等待、缩放参数编写的执行器，接入同一模型测得。Windows 在一台 Windows 11 x64 实体 PC 上测量，macOS 在 Mac 上的 macOS 26 虚拟机（屏幕 1024×768）中测量。所测的 fast-device-use 提交在 Windows 上为 dc5b116，在 macOS 上为 5b1781f。Windows 的 Claude computer use 数值是在同一天、同一台 PC 上，先于 fast-device-use 测得的。Windows 滚动的差距不到 0.1 秒，两者基本相同。以上结果仅针对这八项任务，并不表示在所有作业中都更快。

## 所用技术

![一条时间轴，说明操作后何时认定画面已静止。点击后新帧陆续到来，最后一帧之后 0.3 秒（Android 为 0.35 秒）内没有新帧，就认定画面已静止并返回该画面。在 Android 上，点击后 0.25 秒内到达的帧不计为结果。超过 2 秒就不再等待。时间轴按实际比例绘制，帧到达时间为示例。](docs/media/zh-CN/settle.gif)

- **relay**：每个操作对象各一个后台线程，持续接收画面。调用工具时不必每次重新开始截图。没人使用的 relay 会在 60 秒后停止。
- **只传变化的画面流**：macOS 窗口通过 ScreenCaptureKit 流接收。Android 上，由 Mac 用 VideoToolbox 解码设备自带的 `screenrecord` 输出的 H.264 视频，手机上不安装任何东西。无法使用这种画面流的设备，以及 Windows 和 Linux，按固定间隔截图。
- **静止判定**：如图所示，0.3 秒（Android 为 0.35 秒）内没有新帧就认定画面已静止，以免返回没画完的画面。在 Android 上，从内容最后一次变化开始计时，因此不计状态栏的变化。如果设备上的代理已看到点击、但还没看到画面切换，最多再等 0.7 秒。
- **只发送变化区域**：变化的像素不到 0.4% 时，不带图像，只返回“无变化”；否则只裁出变化的框发送。
- **不用图片查找目标**：在 macOS 上，名称从无障碍树中找，文字用 Vision OCR 找；在 Android 上，由在设备上启动的代理从无障碍树中查找目标，并直接在设备内点击。代理复制到 `/data/local/tmp` 并用 `app_process` 运行，不作为应用安装。读取一次无障碍树约需 10ms。在 Windows 上，名称来自 UI Automation；在 Linux 上，来自 AT-SPI。

各技术节省的时间、代码位置和完整结构图见 [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md#简体中文)。设计见 [docs/DESIGN.md](docs/DESIGN.md)，模型与流式传输的调研见 [docs/RESEARCH.md](docs/RESEARCH.md)。

## 限制事项与安全

### 未验证环境与限制事项

- Linux 尚未在真实桌面上验证，Windows 仅在一台 PC 上用上面速度对比中的任务验证过。操作提示窗、按 Esc 停止、语音和 iPhone 镜像也没有在真实设备上验证。
- Android 14 及以下尚未验证。
- 在数据线连接的 iPhone 上，输入文字后画面停顿超过 0.2 秒时，可能拿到尚未画完的画面。详见 [docs/IOS.md](docs/IOS.md)。
- Android 代理运行期间，同一设备上使用 uiautomator 的其他工具（Appium、phone-harness 等）无法工作，因为设备只允许一个 UiAutomation 连接。退出 fast-device-use 时代理也会一起退出。
- 在 Android 上，设备代理无法设置输入框文字时（找不到可编辑输入框或应用拒绝），会经由设备剪贴板粘贴一次。不在手机上安装应用，也不更改默认键盘；粘贴后会恢复原来的剪贴板内容。在 Android 15 真机的设置搜索框中把同一个韩文搜索词输入 7 次，7 次都准确无误，含输入确认的中位数为 1.74 秒。尚未确认键盘应用的剪贴板历史是否会留下输入的文字。详细行为见 [docs/USAGE.md](docs/USAGE.md#简体中文)。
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
16. W3C. "Web Content Accessibility Guidelines (WCAG) 2.2". 成功标准 1.4.3、1.4.11. <https://www.w3.org/TR/WCAG22/#contrast-minimum>（大字和 UI 组件的最低对比度 3:1。笔画与背景对比度低于此值的文字视为在遮罩后面，交给无障碍树）

**对比研究**

17. B. Li, N. Shi. "Agent-Computer Observation Interfaces Enable Dynamic Computer Use". arXiv:2606.29472, 2026. <https://arxiv.org/abs/2606.29472>（与操作分开的观察层，和 relay 最接近的结构）
18. Z. Zhu, J. Jiang, Y. Xia. "GUI-Geass: Reducing the Cost of GUI Agents via Region-of-Interest Observation". arXiv:2612.08556, 2026. <https://arxiv.org/abs/2612.08556>（同时发送低分辨率全屏和高分辨率关注区域）
19. Android Developers. "UiAutomation". <https://developer.android.com/reference/android/app/UiAutomation>（`waitForIdle`：用安静时间判定 idle，与停稳判定原理相同）
20. mobile.dev. Maestro `ScreenshotUtils.kt`. <https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/utils/ScreenshotUtils.kt>（截图差异在 0.5% 以下即视为静止，与自适应判定比较）
21. S. Feng, M. Xie, C. Chen. "Efficiency Matters: Speeding Up Automated Testing with GUI Rendering Inference". ICSE 2023. arXiv:2212.05203. <https://arxiv.org/abs/2212.05203>（用学习模型判定渲染状态。推理 43.02ms，所以不用它代替帧判定）
22. S. Ikeura 等 9 人. "WaitLens: Temporal VLM-Based Adaptive Waiting for Industrial GUI Testing Agents". arXiv:2610.32482, 2026. <https://arxiv.org/abs/2610.32482>（工业数据中固定等待占测量时间的 42.3%。用 VLM 缩短等待后，过早返回率从 0.13% 升到 15.64%。这是自适应判定默认关闭的依据之一）

## 许可证

[MIT](LICENSE)
