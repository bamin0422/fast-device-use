# Automatic updates / 자동 업데이트 / 自動アップデート / 自动更新

[English](#english) | [한국어](#한국어) | [日本語](#日本語) | [简体中文](#简体中文)

## English

[README](../README.md)

Installs made with `install.sh` or `install.ps1` update themselves. This is on by default.

- About 5 seconds after `serve` or `mcp` starts, a background thread checks the latest release of this repository once a day. It only contacts `https://api.github.com/repos/bamin0422/fast-device-use/releases/latest` and the release files under `https://github.com/bamin0422/fast-device-use/releases/download/`, and the requests carry no device or user information.
- A new version is used only if it is a newer stable release (not a draft or prerelease), its archive matches the `.sha256` file of the same release, and the new program starts and reports that version. It takes effect at the next start. If any step fails, the installed version stays as it is.
- Each version has its own folder (`versions/<version>`) and `current` points to the one in use, so a server that is already running keeps its files. Versions that nothing runs any more are removed later.
- On Windows the files of a running program cannot be replaced, so the new version is downloaded and takes over once no fast-device-use is running. This has not been checked on a real Windows PC.
- Homebrew, pip, uv and source checkouts are not changed. They only write the update command (for example `brew upgrade fast-device-use`) to stderr and `~/.fast-device-use/update.log`. Nothing is written to stdout, which MCP uses.
- Installs of 0.2.0 or earlier have no updater. Run the install command once more; a server that is already running keeps running.
- Update now: `fast-device-use update`. Check only: `fast-device-use update --check`.
- Turn the automatic check off with `FAST_DEVICE_USE_AUTO_UPDATE=0` (for MCP, put it in the server's `env`).
- Limit: the checksum comes from the same release as the archive. It catches broken or cut-off downloads, but not a release replaced by someone who took over the repository account.

## 한국어

[README](../README.ko.md)

`install.sh`나 `install.ps1`로 설치하면 스스로 새 버전으로 바뀝니다. 기본으로 켜져 있습니다.

- `serve`나 `mcp`가 시작되고 5초쯤 지나면 백그라운드에서 하루 한 번 이 저장소의 최신 릴리스를 확인합니다. 접속하는 곳은 `https://api.github.com/repos/bamin0422/fast-device-use/releases/latest`와 `https://github.com/bamin0422/fast-device-use/releases/download/` 아래 릴리스 파일뿐이며, 요청에 기기 정보나 사용자 정보를 싣지 않습니다.
- 새 버전은 초안이나 시험판이 아닌 더 높은 정식 릴리스이고, 압축 파일이 같은 릴리스의 `.sha256`과 맞고, 새 프로그램이 시작되어 그 버전을 말할 때만 씁니다. 바뀐 버전은 다음 실행부터 적용됩니다. 어느 단계든 실패하면 설치된 버전이 그대로 남습니다.
- 버전마다 폴더(`versions/<버전>`)가 따로 있고 `current`가 지금 버전을 가리킵니다. 그래서 이미 켜져 있는 서버의 파일은 그대로 남고, 아무도 쓰지 않는 옛 버전은 나중에 지웁니다.
- Windows는 실행 중인 프로그램의 파일을 바꿀 수 없어서, 새 버전을 받아 두었다가 켜져 있는 fast-device-use가 없을 때 바꿉니다. 실제 Windows PC에서는 확인하지 않았습니다.
- Homebrew, pip, uv, 소스 실행은 바꾸지 않습니다. 올리는 명령(예: `brew upgrade fast-device-use`)만 stderr와 `~/.fast-device-use/update.log`에 남기며, MCP가 쓰는 stdout에는 아무것도 쓰지 않습니다.
- 0.2.0 이하 설치에는 업데이트 기능이 없습니다. 설치 명령을 한 번 더 실행하십시오. 켜져 있던 서버는 계속 동작합니다.
- 바로 갱신: `fast-device-use update`. 확인만: `fast-device-use update --check`.
- 자동 확인을 끄려면 `FAST_DEVICE_USE_AUTO_UPDATE=0`을 설정하십시오(MCP는 서버 설정의 `env`에 넣습니다).
- 한계: 체크섬이 압축 파일과 같은 릴리스에서 옵니다. 깨지거나 끊긴 다운로드는 걸러 내지만, 저장소 계정을 빼앗은 사람이 릴리스를 바꾸면 막지 못합니다.

## 日本語

[README](../README.ja.md)

`install.sh` か `install.ps1` でインストールした場合は、自動で新しいバージョンに更新されます。既定で有効です。

- `serve` か `mcp` の起動から約 5 秒後に、バックグラウンドで 1 日 1 回このリポジトリの最新リリースを確認します。接続先は `https://api.github.com/repos/bamin0422/fast-device-use/releases/latest` と `https://github.com/bamin0422/fast-device-use/releases/download/` 以下のリリースファイルだけで、リクエストに端末やユーザーの情報は含めません。
- 新しいバージョンは、下書きでもプレリリースでもない、より新しい正式リリースで、アーカイブが同じリリースの `.sha256` と一致し、新しいプログラムが起動してそのバージョンを返したときだけ使います。次回の起動から反映されます。どこかで失敗すると、インストール済みのバージョンがそのまま残ります。
- バージョンごとにフォルダー（`versions/<バージョン>`）があり、`current` が使用中のものを指します。すでに動いているサーバーのファイルはそのまま残り、どこからも使われなくなった古いバージョンは後で削除します。
- Windows では実行中のプログラムのファイルを置き換えられないため、新しいバージョンをダウンロードしておき、fast-device-use が 1 つも動いていないときに切り替えます。実機の Windows PC では確認していません。
- Homebrew、pip、uv、ソースからの実行は変更しません。更新コマンド（例: `brew upgrade fast-device-use`）を stderr と `~/.fast-device-use/update.log` に書くだけで、MCP が使う stdout には何も書きません。
- 0.2.0 以前のインストールには更新機能がありません。インストールコマンドをもう一度実行してください。動いているサーバーはそのまま動き続けます。
- すぐに更新: `fast-device-use update`。確認だけ: `fast-device-use update --check`。
- 自動確認を止めるには `FAST_DEVICE_USE_AUTO_UPDATE=0` を設定します（MCP ではサーバー設定の `env` に入れます）。
- 限界: チェックサムはアーカイブと同じリリースから取得します。壊れたダウンロードや途中で切れたダウンロードは防げますが、リポジトリのアカウントを乗っ取った人がリリースを差し替えた場合は防げません。

## 简体中文

[README](../README.zh-CN.md)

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
