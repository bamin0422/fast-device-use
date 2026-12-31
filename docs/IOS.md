# 케이블로 연결한 iPhone 조작 (WebDriverAgent)

2026-12-30에 작성했습니다. Apple 계정이 달라 iPhone 미러링을 쓸 수 없는 Mac에서도, 케이블로 연결한 iPhone을 Android와 같은 형식으로 조작합니다. 폰 안에서 Appium의 WebDriverAgent(WDA)를 띄우고, Mac은 케이블로 WDA에 명령을 보냅니다.

**실기는 iPhone XS Max(iOS 18.7.13, 케이블) 한 대에서 확인했습니다.** 설정에서 이름으로 누르기·뒤로·스크롤, 설정 검색창의 한글·영문 입력, 홈 화면에서 앱 열기, Safari 주소 입력과 페이지 열기가 동작했습니다. 누른 뒤 멈춘 화면을 받기까지 5회 중앙값은 2.4초였습니다. 한 대에서 잰 값이므로 기기에 따라 다릅니다. 따로 적지 않은 측정값은 iOS 시뮬레이터(iOS 27.3, iPhone 18 Pro, Xcode 27.3)에서 얻었습니다.

## 할 수 있는 것

`list_targets`에 `ios:<UDID>`로 나오고(앱 이름은 실기 `iOS`, 시뮬레이터 `iOS Simulator`이며 `app="ios"`로 거릅니다), `observe`, `act`, `wait_for`를 Android와 같은 형식으로 씁니다.

| 동작 | iPhone에서 하는 일 |
|---|---|
| `click` 좌표·`text`(화면 글자, OCR)·`element`(접근성 이름) | W3C 포인터 동작으로 누릅니다. 이름은 WDA `/source`에서 찾고, 못 찾으면 OCR로 넘어갑니다. |
| `type` | WDA `/wda/keys`로 입력하고 입력란 값으로 확인합니다. 한글 입력을 시뮬레이터에서 확인했습니다. |
| `key` | `home`·`volumeup`·`volumedown`은 기기 버튼, `return`·`enter`·`tab`·`delete`·`space`는 키보드 입력입니다. iOS에는 뒤로 키가 없어 `back`(`escape`)은 화면 왼쪽 끝에서 오른쪽으로 미는 동작으로 대신합니다. |
| `scroll` | 화면 가운데에서 밀기로 합니다(Android와 같은 거리). |
| `wait_for` | 접근성 트리, 그다음 OCR로 글자를 찾습니다. |

조작 효과는 Android와 같은 방식입니다. 폰 화면에는 그리지 않고, 누른 자리와 조작 중 여부를 상태 폴더에 남기면 조작 화면(viewer)이 폰 틀에 커서와 테두리 빛으로 보여 줍니다. `FAST_DEVICE_USE_FX=0`이면 남기지 않습니다.

안전 장치는 다른 대상과 같습니다. 중지(`stop`, Esc 길게)를 하면 모든 동작이 거부되고 relay가 멈춥니다. 비밀번호·토큰처럼 보이는 입력은 거부하고, 기록에는 가린 값만 남깁니다. 여기에 더해 커서가 비밀번호 칸(`SecureTextField`)에 있으면 입력하지 않으며, 화면 요소를 읽을 때도 비밀번호 칸의 값은 읽지 않습니다.

## 준비

Xcode가 있는 macOS가 필요합니다. Homebrew나 iproxy 같은 다른 도구는 필요하지 않습니다.

```sh
fast-device-use ios devices                  # 케이블 iPhone, 켜진 시뮬레이터, 실행 중인 WDA
fast-device-use ios setup                    # WDA 받기(시뮬레이터 앱 + 실기용 소스)
fast-device-use ios teams                    # 서명 팀 목록. 사용자가 직접 고릅니다
fast-device-use ios build --team <팀ID>       # 실기용 빌드(서명)
fast-device-use ios start [UDID]             # WDA 실행
fast-device-use ios check [UDID]             # 막힌 곳을 한 문장으로 알려 줍니다
fast-device-use ios stop [UDID]              # 이 도구가 띄운 WDA만 끝냅니다
```

- 서명 팀은 자동으로 고르지 않습니다. 회사 인증서일 수 있으므로 사용자가 `--team`으로 직접 정합니다. 이 도구는 팀 ID와 인증서 이름을 자기 설정과 로그에 적지 않으며, 빌드 오류를 보여 줄 때도 가립니다. 다만 Xcode가 만든 빌드 결과(`~/.fast-device-use/ios/build/device`의 프로비저닝 프로파일)에는 팀 정보가 들어 있고, 빌드하는 동안에는 `xcodebuild` 인자가 프로세스 목록에 보입니다.
- 무료 Apple 계정은 `com.facebook.WebDriverAgentRunner` 번들 ID를 쓸 수 없어, 처음 빌드할 때 겹치지 않는 접두어를 만들어 `~/.fast-device-use/ios/config.json`에 둡니다.
- 빌드는 `nice -n 15`, `-jobs 4`로 하나씩 돌리며, 5분 부하가 40을 넘으면 내려갈 때까지 시작하지 않습니다(`FAST_DEVICE_USE_BUILD_LOAD_LIMIT`).
- 시뮬레이터는 서명 없이 씁니다. 소스 빌드가 없으면 릴리스의 미리 빌드된 앱을 받습니다.

실패하면 `ios check`가 다음 중 하나를 알려 줍니다: 개발자 모드 켜기, 「이 컴퓨터를 신뢰」, 「VPN 및 기기 관리」에서 개발자 앱 신뢰, 서명 만료(무료 계정은 7일) 뒤 다시 빌드, 무료 계정의 앱 3개 한도, 잠금 해제, Xcode 계정 추가.

## 연결과 노출 범위

- **케이블로만 붙습니다.** 로컬 포트를 열지 않고, 요청마다 macOS의 usbmuxd 소켓(`/var/run/usbmuxd`)에 `Connect`를 보내 폰의 `127.0.0.1:8100`(명령)과 `127.0.0.1:9100`(화면)에 바로 붙습니다. usbmuxd 목록에서 연결 방식이 `USB`인 기기만 쓰고, Wi-Fi(`Network`)로 보이는 기기는 쓰지 않습니다.
- **WDA는 기본값으로 모든 주소에서 듣습니다**(WDA 소스 `FBWebServer.m`: `USE_IP`가 없으면 모든 인터페이스). 그대로 두면 같은 Wi-Fi의 다른 컴퓨터가 폰을 조작할 수 있습니다. 이 도구는 WDA를 `USE_IP=127.0.0.1`로 띄웁니다. v16.15.3부터 화면(MJPEG) 서버도 같은 주소를 따릅니다(#1299).
- 시뮬레이터에서는 WDA가 Mac의 포트를 씁니다. `127.0.0.1:18100`, `127.0.0.1:19100`에서만 듣는 것을 `lsof`로, Mac의 다른 두 주소로는 두 포트 모두 연결되지 않는 것을 `nc`로 확인했습니다.
- 실기(iPhone XS Max, iOS 18.7.13)에서 Wi-Fi 주소로는 WDA에 닿지 않는 것을 확인했습니다. `scripts/ios_check.py`가 폰이 알려 준 Wi-Fi 주소의 8100·9100에 연결을 시도해 닫혀 있는지 봅니다.
- 상태 파일은 `~/.fast-device-use/ios/`에 둡니다(`targets.json`, 권한 600). 실기 WDA를 붙잡고 있는 `xcodebuild`의 출력은 원인을 찾을 만한 줄만 가려서 `logs/`에 남깁니다. XCTest 활동 기록에는 입력한 글자가 섞일 수 있어, 따옴표 안의 글자는 지우고 WDA가 시작된 뒤의 오류는 분류 이름만 남깁니다.

## 화면을 받는 방법과 고른 이유

기본값은 WDA MJPEG입니다. WDA만 있으면 되고, 도우미 앱 빌드나 카메라 권한이 필요하지 않습니다. 다른 방법은 환경 변수로 고릅니다.

| 방법 | 고르는 법 | 지연·속도 | 필요한 것 | 판단 |
|---|---|---|---|---|
| WDA MJPEG 서버(9100) | 기본값(`FAST_DEVICE_USE_IOS_SCREEN=mjpeg`) | 30fps 설정에서 시뮬레이터는 약 24fps, 실기(iPhone XS Max)는 약 10fps였습니다. 캡처에서 도착까지 약 0.12초로 잡았습니다 | WDA만. 같은 케이블 경로 | **relay 기본값** |
| 케이블 화면 영상(H.264, CoreMediaIO·AVFoundation, QuickTime 방식) | `FAST_DEVICE_USE_IOS_SCREEN=h264` | 화면이 바뀔 때만 프레임이 옵니다 | 케이블 실기만(시뮬레이터 불가), 도우미 앱(`native/ios_screen`) 빌드, 도우미 앱의 카메라 권한 | 고를 수 있음. 켜지 못하면 60초 동안 MJPEG로 받고 이유를 `relay` 항목에 남깁니다 |
| WDA 스크린샷 API(`/screenshot`) | `FAST_DEVICE_USE_RELAY=0`(모든 대상의 relay를 끕니다) | 한 장 중앙값 154ms, 최대 258ms(PNG 3.2MB, 시뮬레이터) | WDA만 | 조작마다 한 장. relay가 끊겼을 때도 이 방법으로 돌아갑니다 |

MJPEG 서버는 화면이 바뀌지 않아도 정한 빈도로 JPEG을 보냅니다. 그래서 relay는 폴링과 같은 규칙으로 판정합니다. 프레임마다 바뀌었는지 비교하고, 바뀐 뒤 0.2초(`FAST_DEVICE_USE_IOS_QUIET_S`) 동안 같은 프레임이 이어지면 멈춘 화면으로 봅니다. MJPEG 서버에 닿지 않거나, 연결이 끊기거나, 3초 동안 프레임이 오지 않으면 이유를 결과의 `relay` 항목에 남기고 단발 캡처(`/screenshot`)로 돌아갑니다.

### 알려진 제한

- 글자 입력 뒤 화면이 0.2초 넘게 멈추면 아직 덜 그려진 화면을 받을 수 있습니다. 설정 검색처럼 입력한 뒤 결과 목록이 늦게 그려지는 화면에서, 결과가 그려지기 전의 화면을 멈춘 화면으로 판정합니다. 결과가 필요하면 `wait_for`로 기다릴 글자를 지정하십시오.

## 측정 (시뮬레이터, 실기 아님)

`scripts/ios_bench.py`: 설정 앱 첫 화면의 「일반」 줄을 좌표로 누르고 `act(observe=true)`가 멈춘 화면을 돌려줄 때까지를 20회 쟀습니다. 5분 부하 20~28인 Mac에서 쟀습니다.

| WDA | 누르기~멈춘 화면 중앙값 | p90 | 누르기 명령만 중앙값 | p90 |
|---|---|---|---|---|
| 미리 빌드된 릴리스 앱 | 982ms | 1198ms | 374ms | 388ms |
| 소스에서 빌드(서명 없음) | 1076ms | 1189ms | 382ms | 397ms |
| 소스에서 빌드, MJPEG 적체 처리 등 리뷰 수정 뒤 | 1046ms | 1113ms | 368ms | 387ms |

세 번 모두 20회 전부 `changed`(바뀌고 멈춤)로 판정되었습니다. WDA는 기본값이면 명령마다 앱이 잠잠해지기를 기다려 누르기 한 번에 0.7~1.0초가 걸립니다. 세션을 만들 때 이 기다림을 끄고(`shouldWaitForQuiescence=false`, `waitForIdleTimeout=0`, `animationCoolOffTimeout=0`), 멈춘 화면 판정은 relay가 합니다. 화면 요소(`/source`)는 기본 속성을 다 읽으면 5.5초, 쓰지 않는 네 속성을 빼면 0.5초였습니다.

## WDA 버전

`appium/WebDriverAgent` v16.15.3(커밋 `02cb92f0e9`, 2026-10-16)을 받습니다. 저장소에 WDA 소스를 넣지 않고, 시뮬레이터 앱은 sha256으로, 소스는 커밋으로 확인합니다.

- WDA 개발은 2026-10 이후 `appium/appium-ios` 모노레포로 옮겨졌고, 그쪽 최신은 17.8.0(2026-12-29)입니다. 하루에도 판이 여러 번 나와 0.3.0에서는 옛 저장소의 마지막 판으로 고정했습니다.
- v16.15.3 릴리스의 미리 빌드된 시뮬레이터 앱은 `/status`에 16.15.2로 나옵니다. 소스에서 빌드한 앱은 16.15.3으로 나옵니다.
- iOS 27.3 시뮬레이터에서 미리 빌드된 앱과 Xcode 27.3으로 소스에서 빌드한 앱(약 42초) 모두 실행되었습니다. iOS 27 지원을 명시한 문서는 찾지 못했습니다.
- 알려진 iOS 27 실기 문제: 홈 화면과 연락처 목록에서 `/source`를 부르면 WDA가 끝나는 문제가 열려 있습니다(appium/WebDriverAgent#1266). 이 도구는 `/source`가 실패하면 빈 목록을 돌려주고 OCR로 찾지만, WDA가 끝나면 `ios start`를 다시 해야 합니다.
- iOS 18 실기(iPhone XS Max, iOS 18.7.13에서 빌드·설치·실행을 확인했습니다):
  - XCUITest 드라이버 문서의 시스템 요구 사항 표는 iOS 18.x를 WDA 16.12.8까지 「지원」, 그 뒤 판을 「Latest (not tested)」로 적습니다. v16.15.3은 시험하지 않은 범위에 들어갑니다. 2026-10에 Xcode 26·27만 정식 지원한다는 방침에 따라 상한을 넣었다고 적혀 있으며, 기술적인 고장을 적은 것은 아닙니다(appium/appium-xcuitest-driver#3022).
  - v16.15.3의 최소 배포 대상은 iOS 15.0(`IPHONEOS_DEPLOYMENT_TARGET`)이라 iOS 18.7에 설치할 수 있습니다.
  - iOS 18.7이나 iPhone XS Max를 짚은 이슈는 찾지 못했습니다. iOS 18 실기에서 WDA가 뜨지 않던 이슈(#1036, #1054, #993)는 닫혔고, #1054는 기기를 Xcode에 먼저 연결해 준비를 마친 뒤 설치해 해결했습니다.
  - 드라이버 문서는 개발자 모드와 함께 설정 > 개발자 > 「UI 자동화 활성화」를 켜라고 적습니다.

## 실기에서 확인할 순서

1. Xcode > 설정 > 계정에 쓸 Apple 계정을 추가합니다(회사 계정이면 쓰기 전에 확인합니다).
2. iPhone을 케이블로 꽂고 잠금을 푼 뒤 「이 컴퓨터를 신뢰」를 누릅니다.
3. iPhone 설정 > 개인정보 보호 및 보안 > 개발자 모드를 켜고 재시동합니다.
   재시동한 뒤 설정 > 개발자 > 「UI 자동화 활성화」가 켜져 있는지 봅니다. Xcode > Window > Devices and Simulators에서 기기 준비가 끝날 때까지 기다립니다.
4. `fast-device-use ios setup` → `fast-device-use ios teams`에서 팀을 고르고 `fast-device-use ios build --team <팀ID>`를 실행합니다.
   계정을 새로 추가했으면 인증서가 아직 없어 `teams`에 나오지 않습니다. 이때는 [Apple 개발자 계정](https://developer.apple.com/account)의 멤버십 정보에서 팀 ID를 확인합니다. 빌드할 때 인증서가 만들어지고, 케이블로 꽂은 iPhone이 그 팀의 개발 기기로 등록됩니다. 유료 팀은 한 해에 등록할 수 있는 기기 수가 정해져 있습니다.
   회사 네트워크가 HTTPS를 검사하면 Xcode에서 Apple 계정 로그인이 실패합니다(「신원을 확인할 수 없습니다」). 검사하지 않는 네트워크에서 로그인하십시오.
5. `fast-device-use ios start`를 실행합니다. 처음에는 iPhone 설정 > 일반 > VPN 및 기기 관리에서 개발자 앱을 신뢰한 뒤 다시 `start`합니다.
6. `python scripts/ios_check.py`(1~2분)를 실행합니다. 케이블·신뢰·준비 상태·Wi-Fi 노출·목록·관찰·누르기·기다리기·뒤로·조작 5회 시간을 확인합니다.
7. 시간을 더 재려면 `python scripts/ios_bench.py --n 20`을 실행합니다.
8. 끝나면 `fast-device-use ios stop`을 실행합니다.
