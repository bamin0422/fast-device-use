<p align="center"><img src="assets/icon.png" width="128" alt="fast-device-use"></p>

<p align="center"><a href="README.md">English</a> | <b>한국어</b> | <a href="README.ja.md">日本語</a> | <a href="README.zh-CN.md">简体中文</a></p>

# fast-device-use

fast-device-use는 폰과 컴퓨터를 원격으로 조작하는 도구입니다. 브라우저에서 기기 화면을 보며 직접 누를 수 있고 AI 에이전트에게 조작을 맡길 수도 있습니다. 에이전트와는 MCP로 연결합니다. MCP(Model Context Protocol)는 AI 에이전트가 외부 도구를 불러 쓰는 표준 규약입니다.

조작할 때마다 화면 전체를 찍어 보내지 않고 화면에서 바뀐 부분만 보냅니다. 누르기와 입력 같은 동작 여러 개는 한 번에 받아 실행합니다. 그래서 모델을 부르는 횟수와 모델에 보내는 이미지가 줄어듭니다.

![작업 하나를 처리하는 동안 단계마다 스크린샷을 보내는 방식은 모델을 5번 부르고 이미지 토큰 35,154개를 씁니다. fast-device-use는 모델을 2번 부르고 2,852개를 씁니다. 첫 호출에 누르기, 입력, Enter, 확인을 함께 보냅니다. 화면은 바뀐 곳만 돌려받습니다. Apple M1 macOS 시험 창에서 2026-12-28에 잰 값이며 모델 응답 시간은 넣지 않았습니다.](docs/media/ko/flow.gif)

이미지 토큰은 모델이 이미지를 읽을 때 세는 단위입니다. 이미지가 클수록 많아지며 요금도 이 수로 계산됩니다. 도표의 값은 Anthropic 문서의 계산식으로 낸 추정값입니다.

## 실제 동작

fast-device-use가 각 플랫폼을 조작하는 화면을 녹화한 것입니다. macOS, Windows, Android, iOS 영상에서는 Claude 모델이 MCP 도구를 직접 불러 조작했으며, 좌표는 주지 않았습니다. 화면이 움직이는 동안은 원래 속도로 재생합니다. 모델의 응답을 기다리느라 화면이 멈춰 있는 구간은 1초 안팎으로 줄였고, 첫 조작 전과 마지막 조작 뒤의 빈 시간도 잘라 냈습니다. 마지막 화면은 1.8초 보여 준 뒤 처음부터 다시 재생합니다. 실제 장비가 아니라 가상 머신, 가상 환경, 에뮬레이터, 시뮬레이터에서 찍었습니다. 영상 길이는 성능 수치가 아닙니다.

<table>
<tr>
<td width="50%" valign="top"><img src="docs/media/demo/mac-calc.gif" alt="macOS 계산기 창입니다. 숫자와 연산 키가 차례로 눌려 화면에 128×37과 4,736이 나타나며, AI가 조작하는 동안 창 둘레가 빛납니다."><br>macOS 계산기: 128 × 37 (macOS 가상 머신)</td>
<td width="50%" valign="top"><img src="docs/media/demo/windows-settings-nav.gif" alt="한국어 Windows 11 설정 창입니다. AI가 왼쪽 메뉴의 개인 설정을 누르고, 한 번 더 누른 뒤 색 화면을 엽니다. 화면에 보이는 컴퓨터 이름은 DEMO-PC입니다."><br>Windows 11 설정: 개인 설정을 거쳐 색 화면 열기 (가상 머신)</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/demo/linux-mousepad-menu.gif" alt="두 줄이 적힌 Mousepad 편집기입니다. View 메뉴가 열리고 Line Numbers를 고르자 왼쪽에 줄 번호 1과 2가 나타납니다."><br>Mousepad: View 메뉴에서 Line Numbers 켜기 (가상 환경의 X11 데스크톱)</td>
<td width="50%" valign="top"><img src="docs/media/demo/android-multi.gif" width="48%" alt="에뮬레이터의 한국어 Android 설정입니다. 검색 상자를 누르고 '화면 자동'을 입력한 뒤 결과를 눌러 화면 자동 잠금 시간 화면이 나타납니다. 위쪽 띠에 실제 기기가 아닌 에뮬레이터에서 찍었다고 적혀 있습니다."> <img src="docs/media/demo/ios-settings-menu.gif" width="48%" alt="시뮬레이터의 한국어 iOS 설정입니다. 일반을 누르고, 이어서 키보드 화면이 나타납니다."><br>왼쪽: Android 설정에서 검색해 화면 자동 잠금 시간 화면 열기 (Android 에뮬레이터). 오른쪽: iOS 설정에서 일반을 거쳐 키보드 화면 열기 (iOS 시뮬레이터)</td>
</tr>
</table>

## 주요 기능

- 브라우저에서 기기 화면을 보며 누르고, 글자를 입력하고, 키를 보냅니다.
- AI 에이전트가 화면을 읽고 조작합니다. 버튼은 좌표 대신 이름이나 화면의 글자로 찾을 수 있습니다(macOS, Android). Windows와 Linux에서는 이름으로만 찾습니다.
- 동작 여러 개를 한 번에 보냅니다. 그 결과 화면은 같은 호출에서 받습니다.
- 조작 순서를 YAML 시나리오로 적어 두고 다시 실행합니다(macOS).
- macOS, Windows, Linux(X11)에서는 AI가 조작하는 동안 AI 커서, 창 둘레를 흐르는 색, 커서 둘레만 밝게 두고 창을 옅게 어둡게 하는 조명으로 무엇을 하는지 보여 줍니다. 기본으로 켜져 있으며 `FAST_DEVICE_USE_FX=0`으로 끕니다. 효과는 별도 도우미 프로세스가 그리므로 조작은 효과를 기다리지 않습니다(전에는 macOS에서 클릭마다 0.22초가 늘었습니다). 이 효과는 AI가 받는 화면에 들어가지 않습니다. Wayland와 합성기가 없는 X11에서는 꺼집니다.
- Python에서 엔진을 직접 불러 씁니다. 사용법은 [docs/USAGE.md](docs/USAGE.md#한국어)에 있습니다.

## 지원 환경

| 대상 | 필요한 환경 | 확인한 정도 |
|---|---|---|
| macOS | 15.0 이상, Apple Silicon 또는 Intel | Apple Silicon 실기 확인 |
| Windows | 10, 11 (x64) | Windows 11 실기 1대에서 확인 |
| Linux | x86_64, glibc 2.35 이상, X11 세션 (Wayland 미지원) | 가상 x86_64 환경에서만 시험 (GitHub Actions, Ubuntu 22.04, Xvfb) |
| Android | 5.0 이상, adb로 연결 | Android 15 실기 확인 (macOS, USB) |
| iPhone | Mac의 iPhone 미러링 | 확인 안 함 |
| iPhone | 케이블 연결(WebDriverAgent), Xcode가 있는 macOS | iPhone XS Max(iOS 18.7.13) 실기에서 확인 ([docs/IOS.md](docs/IOS.md)) |

실기 확인은 실제 장비에서 돌려 봤다는 뜻입니다. Linux는 가상 환경에서만 시험했고 실제 데스크톱에서는 확인하지 않았습니다. Windows에서는 UI Automation으로 이름을 찾아 대상을 지정합니다. 이 기능은 `FAST_DEVICE_USE_UIA=0`으로 끕니다. Linux에서는 Linux 접근성 인터페이스인 AT-SPI로 이름을 찾아 대상을 지정합니다. 이 기능은 `FAST_DEVICE_USE_ATSPI_FIND=0`으로 끕니다. 흉내 낸 접근성 버스로만 시험했고 실제 앱에서는 돌려 보지 않았습니다. 스크린샷의 글자(OCR)로 대상을 찾는 기능은 macOS에서만 됩니다. 기능별 확인 상황과 최소 버전의 근거는 [docs/INSTALL.md](docs/INSTALL.md#한국어)에 있습니다. 케이블로 연결한 iPhone에서는 누르기, 한글과 영문 입력, 스크롤, 뒤로, 홈 화면에서 앱 열기, Safari를 확인했습니다. 실기에서 누른 뒤 멈춘 화면을 받기까지는 5회 중앙값 2.4초였으며, 한 대에서 잰 값입니다. 첫 준비에는 Mac의 Xcode와 본인 Apple 계정이 필요하고, 빌드할 때 그 iPhone이 계정의 개발 기기로 등록됩니다.

## 설치

macOS와 Linux에서는 터미널에서 실행합니다.

```bash
curl -fsSL https://github.com/bamin0422/fast-device-use/releases/latest/download/install.sh | sh
```

Homebrew를 쓴다면 이 명령으로 설치해도 됩니다.

```bash
brew install bamin0422/tap/fast-device-use
```

Windows에서는 PowerShell에서 실행합니다.

```powershell
irm https://github.com/bamin0422/fast-device-use/releases/latest/download/install.ps1 | iex
```

설치 스크립트는 관리자 권한을 쓰지 않고 사용자 폴더에만 설치합니다. 받은 파일은 SHA-256이 맞을 때만 설치합니다. Python을 미리 설치할 필요는 없습니다. 설치가 끝나면 터미널을 새로 여십시오. macOS에서는 처음 실행할 때 시스템 설정의 개인정보 보호 및 보안에서 터미널에 화면 기록과 손쉬운 사용 권한을 허용하십시오.

`install.sh`나 `install.ps1`로 설치하면 자동 업데이트가 기본으로 켜집니다. 하루 한 번 이 저장소의 최신 릴리스를 확인하고 새 버전은 다음 실행부터 씁니다. 끄려면 환경 변수 `FAST_DEVICE_USE_AUTO_UPDATE=0`을 설정하십시오. Homebrew로 설치했다면 `brew upgrade fast-device-use`로 직접 올립니다. 동작 방식과 한계는 [docs/UPDATE.md](docs/UPDATE.md#한국어)에 있습니다.

제거 방법, 설치 오류와 해결, 소스에서 실행하는 방법은 [docs/INSTALL.md](docs/INSTALL.md#한국어)에 있습니다.

## 시작하기

### AI 에이전트 연결

Claude Code에서는 다음 명령으로 MCP 서버를 등록합니다.

```bash
claude mcp add fast-device-use -- fast-device-use mcp
```

등록한 뒤 에이전트에게 다음처럼 요청해 보십시오. 두 요청 모두 화면을 읽기만 합니다.

- 「지금 조작할 수 있는 창과 기기를 알려 줘」라고 하면 에이전트가 `list_targets`를 부릅니다.
- 「체스 화면에 무엇이 보이는지 알려 줘」라고 하면 에이전트가 `observe(app="체스")`를 부르고 창 정보와 화면 이미지를 받습니다.

`app`에는 목록에 나온 앱 이름을 씁니다. macOS는 앱 이름을 시스템 언어로 보여 주므로 한국어 macOS에서는 "체스", 영어 macOS에서는 "Chess"입니다. 폭 100 미만이거나 높이 60 미만인 창(macOS는 포인트, Windows와 Linux는 픽셀)은 툴팁이나 작은 팝업으로 보고 목록에서 뺍니다. 폭 230포인트인 macOS 기본 계산기 창은 목록에 나옵니다. 누르기와 입력은 `act`로 하며, 도구 목록과 각 도구의 동작은 [docs/USAGE.md](docs/USAGE.md#한국어)에 있습니다.

`observe`는 기본으로 화면 이미지와 바뀐 영역 정보를 돌려주며 접근성 트리는 붙이지 않습니다. 버튼과 글자 목록인 접근성 트리도 필요하면 `observe(include_ax=true)`로 부르십시오. 0.1.2에서 올리는 경우에 달라지는 점은 [docs/USAGE.md](docs/USAGE.md#한국어)의 「0.2.0 변경 사항」에 있습니다.

에이전트를 연결하면 조작하는 화면의 이미지와 글자가 그 에이전트가 쓰는 AI 모델로 전달됩니다. 비밀번호나 개인 정보가 보이는 화면은 조작 대상으로 고르지 마십시오.

### 브라우저 조작

```bash
fast-device-use devices          # 조작할 수 있는 창과 기기 목록
fast-device-use serve            # 출력된 주소를 브라우저로 열기
```

`serve`는 이 컴퓨터 안에서만 접속할 수 있는 주소(`127.0.0.1`)에 열립니다. 실행할 때마다 새 토큰이 든 주소를 출력합니다.

## 성능 측정 결과

![Android 15 실기에서 0.2.0과 0.3.0을 비교한 막대 도표입니다. 네 흐름 56단계 가운데 연속 화면이 끊긴 단계는 17개에서 0개, 화면이 바뀌는 중에 돌려준 결과는 4개에서 0개입니다. 메일 네 단계 중앙값은 3.84초에서 3.64초, 누르기 전달은 0.119초에서 0.077초입니다. 막대 길이는 항목마다 0.2.0 값을 100%로 둔 비율입니다.](docs/media/ko/bars.gif)

<!-- android-numbers: docs/motion/src/data.json 과 같은 값이어야 합니다 -->
Android는 2026-12-30에 실제 Android 15 폰을 USB로 연결하고, 부하 평균 5~20인 Mac에서 0.2.0과 0.3.0을 번갈아 쟀습니다. 가장 크게 나아진 것은 안정성입니다. 탭 이동, 캘린더, 게시판 목록, 조직도 스크롤의 네 흐름을 네 번씩 돌린 56단계에서, 연속 화면이 끊겨 폴링이나 단발 캡처로 처리한 단계가 17개에서 0개로 줄었습니다. 화면이 바뀌는 중에 돌려준 결과도 4개에서 0개가 되었습니다. 메일 네 단계 이동을 다섯 번씩 돌렸을 때 0.2.0은 한 번 실패했고 0.3.0은 모두 성공했습니다. 실패한 한 번은 결과 화면이 멈추기 전에 돌려준 경우입니다. 속도는 거의 같습니다. 메일 네 단계 중앙값은 0.2.0이 3.84초(성공한 4회), 0.3.0이 3.64초였고, 네 흐름의 단계 중앙값은 0.775초와 0.769초였습니다. 누르기를 기기에 전달하는 시간은 0.119초에서 0.077초로 줄었습니다. 연속 화면은 기기가 화면이 바뀔 때마다 보내는 H.264 영상입니다. 이것을 쓸 수 없는 기기는 일정 간격으로 캡처하는 폴링으로 돌아갑니다. 0.2.0에서 잰 폴링 경로는 0.1.2보다 느렸습니다.

macOS의 네 항목은 2026-12-28에 Apple M1에서 시험 창 하나를 띄워 쟀습니다. 화면 변화 감지는 280ms에서 28ms로, 토스트 읽기는 986ms에서 127ms로, 자동완성 고르기는 1,878ms에서 598ms로, 제한 시간 버튼은 1,371ms에서 406ms로 줄었습니다. 화면 변화 감지는 변화 20번의 중앙값입니다. 나머지 세 항목은 10회의 중앙값입니다. 모델 응답 시간은 넣지 않았습니다. 같은 조건에서 제한 시간 버튼을 놓친 횟수는 10회 중 5번에서 0번이 되었습니다.

<!-- android-ocr-default: 기본값을 바꾸면 네 README에서 이 문단만 고칩니다 -->
Android에서 이미지의 글자를 읽는 OCR로 대상을 먼저 찾는 기능은 0.3.0에 추가되었으며 기본으로 꺼져 있습니다. `FAST_DEVICE_USE_ANDROID_TEXT=ocr`로 켜면 합성 화면에서 글자 찾기 한 번이 약 0.08초였습니다. 다만 안내 창이나 반투명한 막에 가려진 버튼을 누를 수 있습니다.

회차별 값과 측정 조건은 [docs/BENCHMARKS.md](docs/BENCHMARKS.md#한국어)에 있습니다. 병목 분석은 [docs/PERFORMANCE.md](docs/PERFORMANCE.md)에서 다룹니다. Android 한 단계의 시간 분해는 [docs/PERFORMANCE_RESEARCH.md](docs/PERFORMANCE_RESEARCH.md)에, 실기 측정 방법은 [docs/TESTING.md](docs/TESTING.md)에 정리했습니다.

### Android 미션 속도

Galaxy S22 기준입니다.

| 미션 | fast-device-use | phone-harness | scrcpy |
|---|---:|---:|---:|
| Chrome 날씨 검색 | **4.6초** | 16.5초 | 실패 |
| 설정 배터리 검색 | **3.8초** | 17.0초 | 7.8초 (일부 실패) |
| 계산기 128×37 | **1.0초** | 26.4초 | 2.2초 |
| 스토어 카카오맵 | **2.5초** | 실패 | 6.9초 (일부 실패) |

- fast-device-use는 네 미션 모두 성공했고, 가장 빨랐습니다.
- phone-harness보다 4~26배, scrcpy보다 2~3배 빠릅니다.

측정 방법과 단계별 시간은 [docs/ANDROID_BENCHMARK.md](docs/ANDROID_BENCHMARK.md)에 있습니다.

### Claude computer use와의 속도 비교

| 운영체제 | 과제 | fast-device-use | 성공 | Claude computer use | 성공 |
|---|---|---:|---:|---:|---:|
| Windows | 설정 검색 상자에 글자 입력 | **8.1초** | 5/5 | 11.2초 | 5/5 |
| Windows | 계산기 메뉴에서 공학용으로 전환 | **9.0초** | 5/5 | 12.5초 | 5/5 |
| Windows | 설정 목록을 휠로 5칸 스크롤 | 8.1초 | 5/5 | 8.1초 | 5/5 |
| Windows | 계산기 7 + 8 = | **6.0초** | 5/5 | 16.1초 | 5/5 |
| macOS | 계산기 128 × 37 | **5.3초** | 5/5 | 6.1초 | 5/5 |
| macOS | 시스템 설정 검색 상자에 글자 입력 | **6.4초** | 5/5 | 8.7초 | 5/5 |
| macOS | Safari에서 검색 | **9.2초** | 5/5 | 16.1초 | 5/5 |
| macOS | Finder에서 다운로드 폴더 열기 | **5.7초** | 5/5 | 6.1초 | 5/5 |

시간은 과제마다 5회 돌린 작업 시간의 중앙값입니다. 작업 시간은 도구가 연결된 뒤부터 모델이 답을 마칠 때까지이며 모델 응답 시간도 들어 있습니다. 두 쪽 모두 같은 모델 claude-sonnet-5-6과 effort medium 설정, 같은 과제 문장을 썼습니다. 좌표는 알려 주지 않았습니다. Claude computer use 값은 Anthropic이 공개한 computer use 도구 규격과 참고 구현의 대기·축소 값을 따라 만든 실행기에 같은 모델을 붙여 잰 것입니다. Claude 앱에서 잰 값은 아닙니다. Windows 값은 Windows 11 x64 실제 PC에서 쟀습니다. macOS 값은 Mac에서 띄운 macOS 26 가상 머신에서 화면 1024×768로 쟀습니다. 잰 fast-device-use 커밋은 Windows가 dc5b116, macOS가 5b1781f입니다. Windows의 Claude computer use 값은 같은 날 같은 PC에서 fast-device-use보다 먼저 쟀습니다. Windows 스크롤은 차이가 0.1초 안쪽이어서 두 쪽이 비슷합니다. 이 결과는 위 여덟 과제에만 해당합니다. 다른 작업에서도 빠르다는 뜻은 아닙니다.

## 적용 기술

![조작한 뒤 화면이 멈췄다고 보는 때를 보여 주는 시간 축입니다. 누른 뒤 새 프레임이 들어오다가 마지막 프레임 뒤 0.3초(Android는 0.35초) 동안 새 프레임이 없으면 멈춘 화면으로 보고 그 화면을 돌려줍니다. Android는 누른 뒤 0.25초 안에 온 프레임을 결과로 세지 않습니다. 2초가 지나면 더 기다리지 않습니다. 시간 축은 실제 비율입니다. 프레임이 오는 시각은 예시입니다.](docs/media/ko/settle.gif)

- **relay**: 조작할 대상마다 하나씩 도는 백그라운드 스레드로, 화면 흐름을 계속 받아 둡니다. 도구를 부를 때마다 캡처를 새로 시작하지 않습니다. 쓰지 않는 relay는 60초 뒤 멈춥니다.
- **변화만 받는 화면 흐름**: macOS 창은 ScreenCaptureKit 스트림으로 받습니다. Android는 기기에 들어 있는 `screenrecord`가 내보내는 H.264 영상을 Mac에서 VideoToolbox로 디코딩합니다. 폰에 앱을 설치하지 않습니다. 이 흐름을 쓸 수 없는 기기와 Windows, Linux는 일정 간격으로 캡처합니다.
- **멈춤 판정**: 위 그림처럼 새 프레임이 0.3초(Android는 0.35초) 동안 오지 않으면 화면이 멈췄다고 봅니다. 덜 그려진 화면을 돌려주지 않기 위해서입니다. Android에서는 내용이 마지막으로 바뀐 때부터 시간을 재므로 상태 표시줄의 변화는 세지 않습니다. 기기 에이전트가 누름은 보았으나 화면 전환을 아직 보지 못했으면 전환을 최대 0.7초까지 기다립니다.
- **바뀐 영역만 보내기**: 바뀐 화소가 0.4% 미만이면 이미지 없이 "변화 없음"만 돌려줍니다. 그 이상이면 바뀐 상자만 잘라 보냅니다.
- **이미지 없이 대상 찾기**: macOS에서는 이름을 접근성 트리에서, 글자를 Vision OCR로 찾습니다. Android에서는 기기에 띄운 에이전트가 접근성 트리에서 찾고, 찾은 자리를 기기 안에서 바로 누릅니다. 에이전트는 `/data/local/tmp`에 복사해 `app_process`로 실행하며, 앱으로 설치하지 않습니다. 트리 읽기 한 번이 약 10ms입니다. Windows에서는 UI Automation에서, Linux에서는 AT-SPI에서 이름을 찾습니다.

기술별로 줄이는 시간, 코드 위치, 전체 구조도는 [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md#한국어)에 있습니다. 설계 문서는 [docs/DESIGN.md](docs/DESIGN.md)입니다. 모델과 스트리밍을 조사한 내용은 [docs/RESEARCH.md](docs/RESEARCH.md)에 정리했습니다.

## 제약 사항과 보안

### 미검증 환경과 제약 사항

- Linux는 실제 데스크톱에서 확인하지 않았습니다. Windows는 위 속도 비교의 과제로 PC 1대에서만 확인했습니다. 조작 표시창, Esc 중지, 음성, iPhone 미러링도 실제 장비에서 확인하지 않았습니다.
- Android 14 이하는 확인하지 않았습니다.
- 케이블로 연결한 iPhone에서 글자 입력 뒤 화면이 0.2초 넘게 멈추면 아직 덜 그려진 화면을 받을 수 있습니다. 자세한 내용은 [docs/IOS.md](docs/IOS.md)에 있습니다.
- Android 에이전트가 떠 있는 동안에는 같은 기기에서 uiautomator를 쓰는 다른 도구(Appium, phone-harness 등)가 동작하지 않습니다. 기기에 UiAutomation 연결이 하나만 허용되기 때문입니다. fast-device-use를 끝내면 에이전트도 함께 끝납니다.
- Android에서 기기 에이전트가 입력란 글자를 바꾸지 못하면(편집할 수 있는 입력란이 없거나 앱이 거절하면) 기기 클립보드를 거쳐 한 번 붙여넣습니다. 폰에 앱을 설치하지 않고 기본 키보드도 바꾸지 않으며, 붙여넣은 뒤 원래 클립보드를 되돌립니다. Android 15 실기의 설정 검색창에서 같은 한글 검색어를 7번 넣었을 때 7번 모두 정확했고, 입력 확인까지 중앙값 1.74초가 걸렸습니다. 키보드 앱의 클립보드 기록에 넣은 글자가 남는지는 확인하지 않았습니다. 자세한 동작은 [docs/USAGE.md](docs/USAGE.md#한국어)에 있습니다.
- 모델이 직접 판단하는 `agent_task`와 음성 입력은 소스로 설치하거나 도구를 더 갖춰야 씁니다.
- 자동 업데이트의 체크섬은 압축 파일과 같은 릴리스에서 옵니다. 깨진 다운로드는 걸러 냅니다. 그러나 저장소 계정을 빼앗은 사람이 릴리스를 바꾸면 막지 못합니다.

### 보안 장치와 주의 사항

- HTTP 서버는 `127.0.0.1`에서만 열리며 `0.0.0.0` 같은 다른 주소로 여는 옵션은 없습니다. MCP 서버는 stdio로 통신해서 포트를 열지 않습니다.
- `serve`를 실행할 때마다 토큰을 새로 만듭니다. 토큰이 없거나 `Host`가 `127.0.0.1`이나 `localhost`가 아닌 요청은 403으로 거절합니다.
- 터널, 리버스 프록시, 포트 포워딩으로 포트를 외부에 공개하지 마십시오. TLS와 요청 제한이 없어서 토큰이 든 주소를 아는 사람은 누구나 화면을 보고 입력할 수 있습니다. 원격에서 써야 한다면 본인만 접속할 수 있는 SSH 포트 전달(`ssh -L`)을 쓰고 양쪽 포트 번호를 같게 맞추십시오.
- 누르려는 자리를 다른 창이 가리고 있으면 누르지 않습니다.
- `stop` 도구를 부르면 모든 입력이 멈춥니다. Esc를 길게 누르거나 음성으로 "정지"라고 말해 멈추는 방법은 macOS에서만 됩니다.
- MCP 에이전트는 비밀번호나 토큰처럼 보이는 글자를 입력하지 않습니다. 메신저와 메일 창에서는 받는 사람을 확인하도록 요구합니다. HTTP 입력에는 이 두 가지 검사가 없으니 에이전트에게 토큰을 주지 마십시오.

## 참고 문헌

모든 문서와 논문은 2026-12-30에 직접 열었습니다. 논문은 arXiv의 서지와 초록으로 확인했고 21번과 22번만 공개 PDF 본문에서 인용한 수치를 표와 절까지 찾아 맞췄습니다.

**구현 근거**

1. Apple. "SCStream". ScreenCaptureKit 문서. <https://developer.apple.com/documentation/screencapturekit/scstream> (macOS 창 스트림)
2. Apple. "VTDecompressionSession". VideoToolbox 문서. <https://developer.apple.com/documentation/videotoolbox/vtdecompressionsession> (Android H.264 풀기)
3. Android Open Source Project. `screenrecord.cpp`. frameworks/av, main 브랜치. <https://android.googlesource.com/platform/frameworks/av/+/refs/heads/main/cmds/screenrecord/screenrecord.cpp> (`--output-format=h264`, 한 번에 최대 180초)
4. Android Developers. "Android Debug Bridge (adb)". <https://developer.android.com/tools/adb> (기기 연결과 셸 명령)
5. Android Open Source Project. uiautomator `DumpCommand.java`. frameworks/base, main 브랜치. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/uiautomator/cmds/uiautomator/src/com/android/commands/uiautomator/DumpCommand.java> (Android 접근성 트리)
6. Apple. "AXUIElement.h". Application Services 문서. <https://developer.apple.com/documentation/applicationservices/axuielement_h> (macOS 접근성 트리)
7. Apple. "VNRecognizeTextRequest". Vision 문서. <https://developer.apple.com/documentation/vision/vnrecognizetextrequest> (글자로 대상 찾기)
8. Model Context Protocol. "Specification" (2025-11-25). <https://modelcontextprotocol.io/specification/2025-11-25> (MCP 서버)
9. Anthropic. "Vision". Claude 개발자 문서. <https://platform.claude.com/docs/en/build-with-claude/vision> (표의 이미지 토큰 추정)
10. Android Open Source Project. `input.sh`. frameworks/base, main 브랜치. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/input/input.sh> (`input`은 `cmd input`을 부를 뿐이라 명령마다 드는 비용은 adb 프로세스와 셸 세션에 있음. 상주 셸)
11. Android Open Source Project. "services.md". packages/modules/adb, main 브랜치. <https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/docs/dev/services.md> (`shell:` 세션 하나에 명령을 이어 보내기)
12. Android Open Source Project. `InputShellCommand.java`. frameworks/base, main 브랜치. <https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/services/core/java/com/android/server/input/InputShellCommand.java> (누르기 시간에 앱 처리 완료 대기가 들어 있다는 근거)
13. Apple. "boundingBox(for:)". Vision 문서, `VNRecognizedText`. <https://developer.apple.com/documentation/vision/vnrecognizedtext/boundingbox(for:)> (OCR 줄 안에서 단어 상자 얻기)
14. Material Components for Android. dialog `tokens.xml`. master 브랜치. <https://github.com/material-components/material-components-android/blob/master/lib/java/com/google/android/material/dialog/res/values/tokens.xml> (`m3_comp_scrim_container_opacity` 0.32. 막 뒤 글자를 가르는 기준)

**판정 기준과 착안점**

15. T. Ding, J. Zhou, L. Liang. "Clicking the Past: When Screen History Misdirects Computer-Use Agents". arXiv:2612.33907, 2026. <https://arxiv.org/abs/2612.33907> (지난 화면을 쌓아 보내지 않고 지금 화면만 돌려주기)
16. W3C. "Web Content Accessibility Guidelines (WCAG) 2.2". 성공 기준 1.4.3, 1.4.11. <https://www.w3.org/TR/WCAG22/#contrast-minimum> (큰 글자와 UI 부품의 최소 대비 3:1. 획과 바탕의 대비가 이보다 낮은 글자는 막 뒤로 보고 넘김)

**비교 연구**

17. B. Li, N. Shi. "Agent-Computer Observation Interfaces Enable Dynamic Computer Use". arXiv:2606.29472, 2026. <https://arxiv.org/abs/2606.29472> (조작과 분리된 관찰 층. relay와 가장 가까운 구조)
18. Z. Zhu, J. Jiang, Y. Xia. "GUI-Geass: Reducing the Cost of GUI Agents via Region-of-Interest Observation". arXiv:2612.08556, 2026. <https://arxiv.org/abs/2612.08556> (저해상도 전체 화면과 고해상도 관심 영역을 함께 보내기)
19. Android Developers. "UiAutomation". <https://developer.android.com/reference/android/app/UiAutomation> (`waitForIdle`: 조용한 시간으로 idle을 판정. 멈춤 판정과 같은 원리)
20. mobile.dev. Maestro `ScreenshotUtils.kt`. <https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/utils/ScreenshotUtils.kt> (스크린샷 차이 0.5% 이하를 정지로 보는 기준. 적응형 판정과 비교)
21. S. Feng, M. Xie, C. Chen. "Efficiency Matters: Speeding Up Automated Testing with GUI Rendering Inference". ICSE 2023. arXiv:2212.05203. <https://arxiv.org/abs/2212.05203> (렌더링 상태를 학습 모델로 판정. 추론이 43.02ms라 프레임 판정 대신 쓰지 않음)
22. S. Ikeura 외 8명. "WaitLens: Temporal VLM-Based Adaptive Waiting for Industrial GUI Testing Agents". arXiv:2610.32482, 2026. <https://arxiv.org/abs/2610.32482> (산업 표본에서 고정 대기가 측정 시간의 42.3%. VLM으로 대기를 줄이자 조기 반환율이 0.13%에서 15.64%로 늘어남. 적응형을 기본으로 켜지 않은 근거 가운데 하나)

## 라이선스

[MIT](LICENSE)
