# Android 조작 한 단계의 시간: 분해, 조사, 적용 (2026-12-30)

[English](../README.md) | [한국어](../README.ko.md) | [日本語](../README.ja.md) | [简体中文](../README.zh-CN.md)

*English summary: one Android step (tap and get the settled result screen) takes 0.97 s on a real Android 15 phone. About a third of it is the 0.3 s quiet window used to decide that the screen has stopped changing. This round wakes the settle check exactly when the quiet window ends instead of every 50 ms, sends input through one persistent `adb shell` per device instead of a new adb process per command, and adds an opt-in adaptive quiet window that ignores small persistent motion (spinners, cursors). The adaptive window is off by default because synthetic two-phase screens showed it can return a screen between phases; real-device frame timelines decide its threshold. A safety fallback now keeps the fixed 0.3 s window whenever small motion follows the last wide change (spinners), which removed the spinner failure, but two-phase screens still return early, including on six held-out scenes built after tuning (2 of 6), so it stays off. Android text lookups (`click` by text, `wait_for`, typing checks) now read the latest stream frame with macOS Vision OCR (about 80 ms, a repeated screen reuses the result) and fall back to `uiautomator dump` (2.3 s on the phone) only when the text is missing, appears more than once, has low confidence, or sits behind a dimming scrim. On synthetic screens it found 18 of 25 development queries and 12 to 13 of 21 held-out queries, handed the rest to uiautomator, and mis-tapped once (text behind a white translucent loading overlay).*

측정한 Mac은 Apple Silicon이며, 측정하는 동안 1분 부하 평균이 12\~140으로 높았습니다. 그래서 전후 비교는 같은 장면을 번갈아 잰 값으로 하고, 절대값보다 차이를 봅니다. 폰 실기 측정은 이번에 하지 않았습니다(9절의 명령으로 합니다). 이 문서는 [PERFORMANCE.md](PERFORMANCE.md)(macOS 개선 기록)와 [RESEARCH.md](RESEARCH.md)(모델·스트리밍 조사)에 이어 Android 단계 시간만 다룹니다.

> 2026-12-31 이후 Android의 화면 트리 읽기와 입력은 기기 에이전트가 맡습니다([ANDROID_BENCHMARK.md](ANDROID_BENCHMARK.md), [DESIGN.md](DESIGN.md)). 이 문서의 상주 adb 셸 입력(6.2절)과 `uiautomator dump` 수치는 그 전의 기록입니다.

## 1. 요약

| 항목 | 내용 | 기본값 |
|---|---|---|
| 멈춤 판정을 정확한 시각에 다시 보기 | 0.05초마다 깨어나 보던 것을, 조용한 시간(Q)이 끝나는 그 시각에 깨어나 보게 했습니다. 합성 장면 11개에서 장면당 11\~27ms 줄었고 전환 중 화면은 0회 그대로입니다 | 켬 |
| 상주 adb 셸 입력 | tap·swipe·text·keyevent를 기기마다 열어 둔 `adb shell` 하나로 보냅니다. 호스트 adb 클라이언트 한 번이 약 14ms이고, `adb shell true` 왕복이 0.04\~0.06초입니다. 실기 효과는 아직 재지 않았습니다 | 켬 (`FAST_DEVICE_USE_ADB_PERSIST=0`으로 끔) |
| 적응형 멈춤 판정 | 이번 전환의 프레임 간격으로 Q를 0.15\~0.3초에서 고르고, 넓은 변화가 멈춘 뒤 1초 동안 좁은 영역만 움직이면(로딩 표시·커서) 그 화면을 돌려줍니다. 합성 11장면 합계 11.47초 → 8.45초였으나 위험 장면 3개에서 전환 중 화면을 돌려줬습니다. 로딩 표시 뒤에는 고정 0.3초로 돌아가는 안전장치를 넣어 1개를 없앴지만, 조정에 쓰지 않은 새 6장면에서도 2개가 전환 중이었습니다(6.3절) | 끔 (`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`로 켬) |
| Android 글자 찾기를 Vision OCR로 먼저 | `click`의 text, `wait_for`, 입력 확인이 연속 화면의 최신 프레임을 Vision으로 읽습니다(전체 약 80ms, 같은 화면은 다시 읽지 않음). 글자가 없거나, 두 곳 이상이거나, 신뢰도가 낮거나, 어두운 막 뒤에 있거나, 획과 바탕의 대비가 3:1 미만이면 `uiautomator dump`(실기 2.30초)로 넘깁니다. 규칙을 정한 뒤 만든 합성 화면 14질의에서 잘못 누름 1회(43% 흰 막 뒤 글자)였습니다 | 끔 (`FAST_DEVICE_USE_ANDROID_TEXT=ocr`로 켬) |
| Android 고정 Q 0.35초 | 0.3초 정각 판정으로 0.2.0보다 대기 상한이 줄었고, 실기 20단계에서 전환 중 화면이 1회 나와 0.35초로 올렸습니다. 합성 장면에서 단계당 약 42ms 늦어집니다(6.1절) | 켬 (`FAST_DEVICE_USE_QUIET_S`로 바꿈) |
| 끊긴 연속 화면 다시 띄우기 | 흐름이 일찍 끝나면 같은 relay가 다시 붙고, 60초 안에 3번을 넘으면 폴링으로 내려갑니다. 끝난 이유를 `last_break`에 남깁니다. 같은 약점이 v0.2.0에도 있습니다(6.5절) | 켬 |
| Android 클릭 뒤 0.05초 쉼 제거 | Android는 창 제목이 일련번호라 쉬어도 얻는 것이 없습니다. 한 act에 단계가 여럿일 때만 줄어듭니다(단계 하나짜리는 멈춤 대기와 겹쳐 효과 없음) | 켬 |

## 2. 한 단계 0.97초의 시간 분해

실기 4단계 이동(측정 폴더의 `ab2-results.jsonl`, 연속 화면, 5회)의 단계 중앙값은 0.97초입니다. 구간마다 근거가 다르므로 출처를 함께 적습니다. "추정"은 직접 잰 값이 아니라 나머지를 계산한 값입니다.

| 구간 | 시간 | 출처 |
|---|---|---|
| act 시작부터 누르기 전까지(창 찾기, 안전 확인) | 0.01\~0.03초 | 실기 구간 측정([TESTING.md](TESTING.md), 폴링 판) |
| 누르기 전달 `adb shell input tap` | 0.07\~0.16초 | 실기 바탕 측정(TESTING.md) |
| └ 호스트에서 adb 클라이언트 띄우기 | 약 0.014초 | 이 Mac에서 `adb version`, 기기 없는 `adb -s … shell true` 15회 중앙값 |
| └ adb 셸 세션 왕복(기기 포함) | 0.04\~0.06초 | 실기 `adb shell true`(TESTING.md) |
| └ 기기 안 주입과 앱 처리 완료 대기 | 나머지 0.03\~0.10초(추정) | `input`은 `cmd input`을 부르고, 모션 이벤트를 `INJECT_INPUT_EVENT_MODE_WAIT_FOR_FINISH`로 넣어 앱이 처리를 마칠 때까지 기다립니다(AOSP 소스, 4.2절) |
| 앱 반응과 화면 전송: 누른 뒤 첫 변화가 보이기까지 | 0.06\~0.18초 | 실기 연속 화면 시제품(TESTING.md). 기기 인코딩, USB, 디코딩이 들어 있습니다 |
| └ 디코딩(VideoToolbox) | 프레임당 약 0.6ms | 시험 패턴 300장(TESTING.md) |
| └ 프레임을 축소 흑백으로 바꾸기 | 프레임당 0.61ms | 이 Mac, 591×1280 합성 화면 15회 중앙값 |
| 전환 애니메이션: 첫 변화부터 마지막 변화까지 | 0.25\~0.4초(추정) | 나머지 계산. 실기 시각표(9절)로 확인합니다 |
| 멈춤 판정 대기 | 0.30초 + 깨어남 지연 0\~0.05초 | 코드(`relay.QUIET_S`, 0.05초 간격 대기) |
| 결과 인코딩과 응답(PNG, 잘라 내기, MCP) | 0.01\~0.02초 | PNG 591×1280: 이 Mac 4.4ms(합성 화면). 실기 잘라 내기 9\~15ms(TESTING.md) |

합하면 0.02 + 0.11 + 0.12 + 0.33 + 0.32 + 0.02 ≈ 0.92초로, 잰 값 0.97초와 비슷합니다. **멈춤 판정 대기가 단계의 약 3분의 1입니다.** 앱 반응과 애니메이션은 앱이 정하므로 줄일 수 없고, 누르기 전달과 멈춤 판정이 줄일 수 있는 몫입니다.

### AI가 쓰는 총시간: 이미지 토큰

에이전트의 실제 단계 시간에는 모델이 화면을 읽고 생각하는 시간이 더해집니다. API 키가 없어 모델 응답 시간은 재지 않았습니다. 대신 Anthropic 공식 문서의 공식(이미지 토큰 = ⌈너비/28⌉ × ⌈높이/28⌉, 4.5절)으로 토큰 수를 계산했습니다.

| 보내는 이미지 | 크기 | 이미지 토큰 | 전체 화면 대비 |
|---|---|---|---|
| 전체 화면(지금 기본, 긴 변 1280) | 591×1280 | 22 × 46 = 1,012 | 100% |
| 긴 변 1024(`FAST_DEVICE_USE_MAX_DIM=1024`) | 473×1024 | 17 × 37 = 629 | 62% |
| 긴 변 768 | 355×768 | 13 × 28 = 364 | 36% |
| 바뀐 영역만(예: 위쪽 절반) | 591×640 | 22 × 23 = 506 | 50% |
| 바뀐 것 없음 | 이미지 없음 | 0 | 0% |

화면 전체가 바뀌는 이동에서는 잘라 보내도 전체 화면과 같습니다. 해상도를 낮추면 토큰은 줄지만 휴대폰 글자가 작아집니다(1080×2340 화면을 긴 변 768로 줄이면 본문 글자 높이가 약 10픽셀). 정확도가 얼마나 떨어지는지는 재지 않았으므로 기본값은 바꾸지 않았습니다. 대화에 남는 지난 이미지도 매 호출의 입력이 되므로, 단계가 많은 작업에서는 지난 화면을 쌓아 보내지 않는 쪽이 토큰을 더 크게 줄입니다.

## 3. 조사 범위와 확인 방법

"직접 확인"은 이번 작업에서 원문(arXiv 초록 페이지의 서지 정보, 공식 저장소의 소스 파일, 공식 문서)을 내려받아 제목·저자·해당 줄을 읽은 자료입니다. 논문은 AdaT와 WaitLens만 공개 PDF 본문을 읽고 인용한 수치를 표와 절에서 찾아 맞췄습니다. 나머지 논문은 초록만 읽었습니다. "보조 조사"는 조사를 돕는 하위 에이전트가 읽었다고 보고한 자료로, 이 문서에서 근거로 인용하지 않고 후보를 고르는 데만 썼습니다. 검색에는 일반 기술 용어만 썼습니다.

## 4. 조사표

### 4.1 멈춤 판정

| 자료 | 링크 | 시기 | 라이선스 | 공개 수치·요지 | 우리 환경 | 확인 |
|---|---|---|---|---|---|---|
| Android `UiAutomation.waitForIdle` | [문서](https://developer.android.com/reference/android/app/UiAutomation) | API 18 이후 | Apache-2.0 | 접근성 이벤트가 `idleTimeoutMillis` 동안 오지 않으면 idle로 봅니다. 총 대기는 `globalTimeoutMillis`로 제한합니다 | 같은 원리(조용한 시간)를 프레임에 적용한 것이 우리 방식입니다 | 직접 확인 |
| AOSP `uiautomator dump` (`DumpCommand.java`) | [소스](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/uiautomator/cmds/uiautomator/src/com/android/commands/uiautomator/DumpCommand.java) | main | Apache-2.0 | 덤프 전에 `waitForIdle(1000, 1000 * 10)`을 부릅니다. `--compressed` 옵션이 있습니다 | 덤프가 최소 1초 걸리는 이유입니다(실기 2.30초) | 직접 확인 |
| Maestro `waitUntilScreenIsStatic` | [ScreenshotUtils.kt](https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/utils/ScreenshotUtils.kt), [Maestro.kt](https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/Maestro.kt) | main | Apache-2.0 | 스크린샷 두 장의 차이가 0.5%(`SCREENSHOT_DIFF_THRESHOLD = 0.005`) 이하가 될 때까지 다시 찍습니다 | 작은 변화를 정지로 보는 기준. 우리는 넓이 비율 대신 바뀐 영역의 외접 사각형을 씁니다 | 직접 확인 |
| AndroidWorld `_get_stable_state` | [interface.py](https://github.com/google-research/android_world/blob/main/android_world/env/interface.py) | main | Apache-2.0 | UI 요소 목록이 연속 3회 같으면 안정. 간격 최소 0.5초, 상한 6초 | 접근성 트리를 쓰므로 한 번에 2초가 넘는 우리 환경에는 느립니다 | 직접 확인 |
| Playwright actionability | [문서](https://playwright.dev/docs/actionability) | 현행 | Apache-2.0 | 요소의 외접 사각형이 연속 두 애니메이션 프레임 동안 같으면 stable | 화면 전체가 아니라 누를 요소 단위로 보는 발상 | 직접 확인 |
| AdaT (Feng, Xie, Chen) | [arXiv 2212.05203](https://arxiv.org/abs/2212.05203) | 2022-12, ICSE 2023 | 논문 | 화면을 MobileNetV2 이진 분류(다 그려짐, 덜 그려짐)로 판정해 다음 이벤트 시점을 정합니다(§III-B). 판정 정밀도 0.999, 재현율 0.996, 추론 43.02ms(Table I). Consecutive Frame 방식보다 시간을 평균 30% 줄였습니다(§IV-B) | 학습 모델이 필요하고, 판정 한 번이 우리 프레임 판정(1ms 안팎)보다 깁니다 | 직접 확인(본문) |
| WeReplay (Feng, Lu, Xiong, Deng, Chen) | [arXiv 2308.06657](https://arxiv.org/abs/2308.06657) | 2023-08 | 논문 | 렌더링 상태 판별 정밀도 92.1%, 재현율 93.3%, 시나리오 23개 | 같음 | 직접 확인(초록) |
| WaitLens (Ikeura 외 8명) | [arXiv 2610.32482](https://arxiv.org/abs/2610.32482) | 2026-10, 프리프린트 | 논문 | 산업 녹화 100건(클릭 468회, 고정 대기 20초)에서 고정 대기가 측정 시간의 42.3%로 모델 호출(54.8%)과 비슷했고, 화면이 Ready가 된 뒤 남은 대기가 클릭당 평균 12.58초로 고정 대기의 62.9%였습니다(§II-B). Ready는 로딩이 완전히 끝난 시점이 아니라 에이전트가 다음 판단을 내리기에 충분한 시점입니다. 경량 VLM으로 Ready를 판정해 상호작용 3,868건에서 평균 대기 20.000초 → 2.222초, 불필요한 대기 94.98% 감소, 조기 반환율 0.13% → 15.64%였습니다(Table II) | 고정 대기가 낭비라는 근거이고, 줄이면 조기 반환이 늘어난다는 근거이기도 합니다. 모델 판정은 프레임 판정보다 느려 쓰지 않습니다 | 직접 확인(본문) |
| H.264 압축 영역 움직임(매크로블록 종류 등) | 보조 조사 | — | — | 움직임 벡터 없이 매크로블록 종류로 움직임을 찾는 연구들 | 디코딩이 이미 프레임당 0.6ms라 속도 이득이 없습니다. VideoToolbox 디코더가 움직임 벡터를 내주는 API는 확인하지 못했습니다 | 보조 조사 |

깜박이는 커서·로딩 표시처럼 주기적이거나 좁은 영역의 움직임만 따로 빼는 방법을 다룬 1차 자료는 찾지 못했습니다.

### 4.2 누르기 전달

| 자료 | 링크 | 시기 | 라이선스 | 요지 | 우리 환경 | 확인 |
|---|---|---|---|---|---|---|
| AOSP `cmds/input/input.sh` | [소스](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/input/input.sh) | main | Apache-2.0 | 본문이 `cmd input "$@"` 한 줄입니다 | `input`은 시스템 서비스에 요청할 뿐이라, 명령마다 남는 비용은 adb 프로세스와 셸 세션입니다 | 직접 확인 |
| AOSP `InputShellCommand.java` | [소스](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/services/core/java/com/android/server/input/InputShellCommand.java) | main | Apache-2.0 | 모션 이벤트는 `INJECT_INPUT_EVENT_MODE_WAIT_FOR_FINISH`로 넣습니다 | 누르기 시간에 앱 처리 완료 대기가 들어 있습니다. 이 부분은 줄이지 않습니다 | 직접 확인 |
| adb 서비스 문서 `services.md` | [문서](https://android.googlesource.com/platform/packages/modules/adb/+/refs/heads/main/docs/dev/services.md) | main | Apache-2.0 | `shell:`은 대화형 셸 세션, `shell,v2:`(API 24 이상)는 표준 오류와 종료 코드를 구분합니다 | 세션 하나를 열어 두고 명령을 흘려보내는 방식의 근거 | 직접 확인 |
| AOSP sepolicy `shell.te` | [소스](https://android.googlesource.com/platform/system/sepolicy/+/refs/heads/main/private/shell.te) | main | Apache-2.0 | `neverallow shell input_device:chr_file no_w_file_perms` | `sendevent`로 `/dev/input`에 직접 쓰는 길은 막혀 있습니다 | 직접 확인 |
| minitouch | [README](https://github.com/DeviceFarmer/minitouch) | — | Apache-2.0 | Android 10부터 기본으로는 동작하지 않고 STFService(APK)가 필요합니다 | 앱 설치가 필요해 쓰지 않습니다 | 직접 확인 |
| scrcpy 개발 문서 | [develop.md](https://github.com/Genymobile/scrcpy/blob/master/doc/develop.md) | master | Apache-2.0 | 서버 파일을 `/data/local/tmp`에 올리고 `app_process`로 실행합니다 | 앱 설치는 아니지만 기기에 파일을 남기고 클라이언트·서버 판을 맞춰야 합니다. 이번에는 쓰지 않았습니다 | 직접 확인 |

`input tap`과 다른 주입 방식의 지연을 비교한 공개 수치는 찾지 못했습니다.

### 4.3 접근성 정보 대체와 화면 글자

| 자료 | 링크 | 시기 | 라이선스 | 요지 | 우리 환경 | 확인 |
|---|---|---|---|---|---|---|
| Apple Vision `VNRecognizeTextRequest` | [문서](https://developer.apple.com/documentation/vision/vnrecognizetextrequest) | macOS 10.15 이후 | OS 내장 | 이미지의 글자를 찾고 읽는 요청. 속도 수치는 문서에 없습니다 | 이 Mac에서 591×1280 합성 화면(한글·영문 22줄)을 정확 모드로 118ms, 22줄 모두 읽었습니다. 빠른 모드는 19ms였으나 14줄만 읽었고 한글을 읽지 못했습니다. `uiautomator dump`(실기 2.30초)보다 약 20배 빠릅니다. macOS의 `click: {text}` 경로가 이미 이 방법을 썼고, 이번에 Android 글자 찾기도 이 방법을 먼저 씁니다(6.4절) | 직접 확인, 직접 측정 |
| Apple Vision `VNRecognizedText.boundingBox(for:)` | [문서](https://developer.apple.com/documentation/vision/vnrecognizedtext/boundingbox(for:)) | macOS 10.15 이후 | OS 내장 | 인식한 줄 안에서 글자 범위의 상자를 돌려줍니다 | Vision이 떨어진 두 요소("사진.jpg"와 "삭제" 버튼)를 한 줄로 묶는 경우가 있어, 줄 가운데가 아니라 찾는 단어의 상자를 누릅니다 | 직접 확인 |
| Material Components 대화상자 막 토큰 | [tokens.xml](https://github.com/material-components/material-components-android/blob/master/lib/java/com/google/android/material/dialog/res/values/tokens.xml) | master | Apache-2.0 | `m3_comp_scrim_container_opacity`가 0.32입니다. 대화상자 문서도 Dim amount를 32%로 적습니다 | 막 뒤 글자는 밝기가 0.68배가 됩니다. 글자 상자의 밝기가 화면 최대 밝기의 0.8배보다 낮으면 막 뒤로 보고 넘기는 기준의 근거입니다 | 직접 확인 |
| OmniParser (Lu, Yang, Shen, Awadallah) | [arXiv 2408.00203](https://arxiv.org/abs/2408.00203), [저장소](https://github.com/microsoft/OmniParser) | 2024-08 | 저장소 LICENSE 파일은 CC-BY-4.0. README는 `icon_detect_v3`와 캡션 모델이 MIT이고 이전 Ultralytics 기반 검출기는 AGPL이라고 적습니다 | 화면을 요소로 나누고 아이콘을 설명합니다 | 라이선스 표기가 파일마다 달라 기본 설치에 넣지 않습니다 | 직접 확인(README, 서지) |

### 4.4 누를 곳 찾기(GUI grounding)와 벤치마크

| 자료 | 링크 | 시기 | 요지 | 우리 환경 | 확인 |
|---|---|---|---|---|---|
| ShowUI (Lin, Li, Gao, Yang 외) | [arXiv 2411.17465](https://arxiv.org/abs/2411.17465) | 2024-11 | UI 구조를 이용해 중복 시각 토큰을 줄이는 시각-언어-행동 모델 | 모델 내부를 고치는 방법이라 Claude API에 쓸 수 없습니다 | 직접 확인(서지) |
| ScreenSpot-Pro (Li, Meng, Lin, Luo 외) | [arXiv 2504.07981](https://arxiv.org/abs/2504.07981) | 2025-04 | 고해상도 전문 프로그램 화면의 위치 찾기 벤치마크 | 데스크톱 벤치마크라 휴대폰과 다릅니다 | 직접 확인(서지) |
| 3B 이하 위치 찾기 모델(GUI-Actor, GUI-AIMA, Ferret-UI Lite, Qwen 계열 등) | 보조 조사 | 2025\~2026 | 보조 조사 보고: Apple Silicon에서 잰 지연을 공개한 자료가 없고, 일부 기반 모델은 비상업 라이선스 | 글자가 있는 대상은 OCR(약 0.1초)이 이미 처리합니다. 모델이 OCR보다 빠르고 정확하다는 근거를 찾지 못해 넣지 않았습니다 | 보조 조사 |

### 4.5 바뀐 영역만 보내기, 토큰 줄이기, 미리 실행

| 자료 | 링크 | 요지 | 우리 환경 | 확인 |
|---|---|---|---|---|
| Anthropic Vision 문서 | [문서](https://platform.claude.com/docs/en/build-with-claude/vision) | 이미지 토큰 = ⌈너비/28⌉ × ⌈높이/28⌉. 모델마다 긴 변과 토큰 상한이 있고, 넘으면 줄입니다 | 2절의 토큰 계산에 썼습니다 | 직접 확인 |
| 미리 실행·기록 재생 연구 | 보조 조사 | 다음 행동을 미리 실행하거나, 성공한 조작을 모델 없이 재생해 모델 호출을 줄임 | 탭은 되돌릴 수 없어 미리 실행하지 않습니다. 기록 재생은 [DESIGN.md](DESIGN.md) 6절의 남은 일(눈+기억)과 같은 방향입니다 | 보조 조사 |

## 5. 후보 순위

효과는 단계 0.97초 기준입니다. 측정하지 않은 값은 추정이라고 적었습니다.

| 순위 | 후보 | 효과 | 위험 | 구현 크기 | 결정 |
|---|---|---|---|---|---|
| 1 | 멈춤 판정을 Q가 끝나는 시각에 다시 보기 | 단계당 11\~27ms(합성 측정) | 없음. 판정 규칙은 그대로입니다 | 10줄 | 적용, 기본 켬 |
| 2 | 상주 adb 셸 입력 | 단계당 0.03\~0.05초(추정: 클라이언트 14ms + 세션 열기) | 셸이 멈추거나 끊김 → 그 셸을 버리고 그 명령만 새 프로세스로 보냅니다 | 80줄 | 적용, 기본 켬. 실기 확인 필요 |
| 3 | 적응형 멈춤 판정(프레임 간격으로 Q, 로딩 표시 뒤는 고정 Q) | 합성: 전환이 끝난 장면에서 단계당 0.15\~0.4초 | 두 단계로 그려지는 화면의 사이에서 덜 그려진 화면을 돌려줌(개발 2/11, 새 장면 2/6) | 110줄 | 구현, 기본 끔. 실기 시각표로 문턱을 정합니다 |
| 4 | Android 글자 찾기를 OCR로 먼저(접근성 트리는 대체 경로) | 글자 찾기 한 번 2.30초 → 약 0.08초(합성 화면, 찾은 경우) | 아이콘·누를 수 있는지 여부를 모릅니다. 막 뒤 글자를 누를 수 있습니다 | 약 260줄(`screen_text.py`, 시험 18개) | 적용, 기본 켬. 확실하지 않으면 uiautomator로 넘깁니다(6.4절) |
| 5 | 이미지 해상도 낮추기 | 토큰 38\~64% 감소(계산) | 작은 글자 인식 저하(미측정) | 설정만 | 넣지 않음. `FAST_DEVICE_USE_MAX_DIM`으로 이미 바꿀 수 있습니다 |

## 6. 적용한 것과 근거

### 6.1 멈춤 판정을 Q가 끝나는 시각에 다시 보기 (`relay.py` `_settled`)

- 방법의 출처: 경험(코드 검토). 고정 Q 판정은 "마지막 프레임 뒤 Q초"라는 정확한 시각이 있는데, 대기 반복이 0.05초 간격이라 평균 25ms, 최대 50ms 늦게 판정했습니다.
- 관련 방법: Android `UiAutomation.waitForIdle`(조용한 시간으로 idle 판정, [문서](https://developer.android.com/reference/android/app/UiAutomation)). 판정 원리가 같으며, 이 항목은 원리가 아니라 다시 보는 시각만 고쳤습니다.
- 우리 수치: 합성 11장면 × 3회 번갈아, 고정 Q 0.3초에서 장면별 중앙값 합 11.619초 → 11.483초, 장면당 0.011\~0.027초 단축, 전환 중 화면 0회 → 0회.
- **Android 고정 Q를 0.3초에서 0.35초로 올렸습니다**(`settle.py` `QUIET_S`, 2026-12-30 실기 측정 뒤). 0.2.0은 0.05초마다 깨어났으므로 실제 대기가 0.30\~0.35초였고, 위 수정으로 0.3초 정각에 판정하면서 상한이 줄었습니다. 실기 act 20단계(0.3.0)에서 전환 중 화면이 1회(menu, 정착 화면과의 차이 0.0446) 나왔습니다.
  - 시각표 정상 12조작에서 전환 중 프레임 사이 간격은 최대 0.13초였습니다. 돌려준 화면은 시각표의 전환 0.12초 지점 프레임과 같아, 그 회차에서는 다음 프레임이 0.3초 넘게 늦게 온 것으로 추정합니다. 프레임 도착 시각을 남기지 않아 확인하지 못했고, 지연이 0.35초 안이었는지도 알 수 없습니다.
  - 비용(합성 11장면, 고정 정책 합계): Q 0.3초 11.47초, 0.35초 11.93초, 0.4초 12.37초. 단계당 약 42ms 늦어지며, 세 값 모두 전환 중 화면은 0회입니다.
  - Mac 연속 화면(`relay.QUIET_S`)은 0.3초 그대로입니다.
  - 적응형 정책의 상한과 안전장치의 고정 대기도 `settle.QUIET_S`를 따르므로 0.35초가 됩니다. 6.3절의 수치는 0.3초일 때 잰 값입니다.

### 6.2 상주 adb 셸 입력 (`android.py` `_input`)

- 근거(공식 소스·문서): AOSP `input.sh`가 `cmd input "$@"` 한 줄이므로 입력 자체는 시스템 서비스 호출입니다. 명령마다 드는 비용은 호스트 adb 프로세스와 기기 셸 세션입니다. adb 문서 `services.md`의 `shell:` 서비스가 세션 하나에 명령을 계속 넣는 방식을 제공합니다.
- 핵심 생각: 세션을 한 번 열고, 명령 뒤에 `echo 표지$?`를 붙여 끝과 종료 코드를 읽습니다.
- 다르게 한 점: scrcpy처럼 기기에 서버 파일을 올리지 않습니다. 셸이 끊기거나 멈추면 그 셸을 버리고 그 명령만 예전 방식(새 adb 프로세스)으로 보냅니다. 실패한 명령(종료 코드가 0이 아님)은 다시 보내지 않고 오류로 돌려줍니다.
- 원문 수치: 공개된 지연 비교를 찾지 못했습니다.
- 우리 수치: 호스트 adb 클라이언트 한 번 약 14ms(이 Mac, 15회 중앙값). 실기 누르기 전달 시간의 전후는 9절의 `tap` 측정으로 잽니다.
- 남는 몫: `INJECT_INPUT_EVENT_MODE_WAIT_FOR_FINISH`로 앱 처리 완료를 기다리는 시간은 그대로입니다.

### 6.3 적응형 멈춤 판정과 안전장치 (`settle.py`, 기본 끔)

- 방법의 출처: 경험. 구현을 먼저 만들고 비슷한 방법을 찾았으므로 아래는 근거가 아니라 관련 방법입니다.
- 관련 방법: Maestro `waitUntilScreenIsStatic`(스크린샷 차이 0.5% 이하를 정지로 봄), Playwright actionability(요소 외접 사각형이 두 프레임 동안 같으면 stable), AndroidWorld `_get_stable_state`(요소 목록 3회 같음). 고정 대기의 낭비와, 대기를 줄이면 조기 반환이 늘어난다는 점은 WaitLens(arXiv 2610.32482, 본문 §II-B, Table II)가 산업 표본으로 보였습니다.
- 우리 방식: ① 이번 전환에서 넓은 변화 프레임 사이 간격의 최대값 × 3을 Q로 쓰되 0.15\~0.3초로 묶습니다. 넓은 변화 프레임이 하나뿐이면 0.3초입니다. ② 프레임마다 직전 프레임과 다른 영역의 외접 사각형이 화면의 2% 미만이면 좁은 움직임으로 봅니다. 넓은 변화가 끝나고 1초 동안 좁은 움직임만 있으면 그 화면을 `changed_moving`과 움직이는 영역(`moving_bbox`)으로 돌려줍니다. Maestro와 달리 넓이 비율이 아니라 사각형을 보는 것은, 넓은 화면의 미세한 변화(전환 끝의 감속 구간)를 좁은 움직임으로 오판하지 않기 위해서입니다.
- 원문 수치와 우리 수치: 관련 방법들은 대기 시간 수치를 내지 않습니다. 합성 11장면(`scripts/settle_bench.py`) 결과는 아래와 같습니다.

| 장면 | 고정 0.3초 | 적응형 |
|---|---|---|
| 60fps 0.3초 전환 | 0.70초 | 0.52초 |
| 프레임 5장 0.25초 전환 | 0.66초 | 0.51초 |
| 30fps 0.4초 + 100ms 빈틈 | 0.81초 | 0.75초 |
| 한 프레임 전환 | 0.41초 | 0.41초 |
| 누름 효과 뒤 80ms 후 전환 | 0.93초 | 0.75초 |
| 두 단계, 사이 0.12초 멈춤 | 0.78초 | 0.47초, **전환 중** |
| 두 단계, 사이 0.25초 멈춤 | 0.91초 | 0.47초, **전환 중** |
| 전환 뒤 커서 깜박임 | 0.95초 | 0.52초 |
| 전환 뒤 끝없는 로딩 표시 | 2.00초(상한) | 1.37초(`changed_moving`) |
| 로딩 0.6초 뒤 내용 | 1.32초 | 1.32초 |
| 로딩 1.3초 뒤 내용 | 2.00초(상한) | 1.37초, **전환 중**(로딩 화면) |
| 합계 / 전환 중 | 11.47초 / 0회 | 8.45초 / 3회 |

위 표는 안전장치를 넣기 전 결과입니다. 실패한 장면 셋 가운데 「로딩 1.3초 뒤 내용」은 로딩 표시가 1초를 넘겨 `changed_moving`이 로딩 화면을 돌려준 경우이고, 나머지 둘은 두 단계 사이의 멈춤을 끝으로 본 경우입니다.

**안전장치(`FAST_DEVICE_USE_SETTLE_SAFE`, 적응형 안에서 기본 켬).** 마지막 넓은 변화 뒤에 좁은 움직임이 한 번이라도 있으면 그 전환에서는 Q를 고정 0.3초로 두고 `changed_moving`을 내지 않습니다. 로딩 표시가 돌면 내용이 올 때까지 기다리거나 상한까지 기다립니다. 결과의 `settle` 정보에 `safe: "minor_motion"`이 붙습니다.

| 장면(개발 11개, 조정에 쓴 장면) | 고정 0.3초 | 적응형 + 안전장치 |
|---|---|---|
| 60fps 0.3초 전환 | 0.71초 | 0.52초 |
| 프레임 5장 0.25초 전환 | 0.65초 | 0.52초 |
| 30fps 0.4초 + 100ms 빈틈 | 0.81초 | 0.75초 |
| 한 프레임 전환 | 0.41초 | 0.41초 |
| 누름 효과 뒤 80ms 후 전환 | 0.93초 | 0.75초 |
| 두 단계, 사이 0.12초 멈춤 | 0.78초 | 0.47초, **전환 중** |
| 두 단계, 사이 0.25초 멈춤 | 0.90초 | 0.47초, **전환 중** |
| 전환 뒤 커서 깜박임 | 0.96초 | 0.52초 |
| 전환 뒤 끝없는 로딩 표시 | 2.00초(상한) | 2.00초(상한) |
| 로딩 0.6초 뒤 내용 | 1.31초 | 1.32초 |
| 로딩 1.3초 뒤 내용 | 2.01초(상한) | 2.00초(상한) |
| 합계 / 전환 중 | 11.47초 / 0회 | 9.72초 / 2회 |

로딩 장면의 실패는 없어졌고, 그 대가로 끝없는 로딩 장면은 1.37초에서 상한 2.00초로 늘었습니다. 3회 반복에서도 같았습니다(고정 11.49초·전환 중 0회, 적응형 9.74초·전환 중 6회 = 두 단계 장면 2개 × 3회).

조정에 쓴 장면으로만 판단하지 않도록, 안전장치를 넣은 뒤 새 장면 6개를 따로 만들어 돌렸습니다(`settle_bench.py --held-out`).

| 장면(확인용 6개) | 고정 0.3초 | 적응형 + 안전장치 |
|---|---|---|
| 30fps 0.2초 페이드 | 0.60초 | 0.46초 |
| 목록을 두 번에 나눠 그림, 사이 0.18초 | 0.79초 | 0.43초, **전환 중** |
| 전환 0.2초 뒤 알림 | 0.91초 | 0.53초, **전환 중** |
| 전환, 진행 막대 0.8초, 내용 | 1.52초 | 1.52초 |
| 자판이 열리고 커서 깜박임 | 0.96초 | 0.95초 |
| 당겨서 새로고침, 로딩 0.5초, 내용 | 1.24초 | 1.23초 |
| 합계 / 전환 중 | 6.01초 / 0회 | 5.12초 / 2회 |

새 장면에서도 전환 중 화면이 0회가 아니므로 **적응형은 기본으로 켜지 않습니다.** 줄어드는 시간은 Q를 0.15초까지 내려서 얻는 것이고, 그만큼 0.15\~0.25초 쉬었다가 다시 그리는 화면을 끝난 화면으로 봅니다. 프레임만으로는 이 둘을 가를 수 없다는 점이 두 장면 묶음에서 같게 나왔습니다. 실제 앱에서 이런 멈춤이 얼마나 자주 생기는지는 모릅니다. 실기 시각표(9절)를 `scripts/settle_replay.py --grid`로 다시 돌려 하한·배수 조합마다 시간과 전환 중 횟수를 보고, 전환 중이 0회인 조합이 있을 때만 기본값으로 켭니다. 재생기는 합성 장면에서 실시간 측정과 같은 결과를 냈습니다(안전장치 전 합계 8.43초 대 8.45초, 전환 중 3회 대 3회).

### 6.4 Android 글자 찾기를 Vision OCR로 먼저 (`screen_text.py`, `actions.android_find`, 기본 끔)

- **0.3.0 기본은 끔입니다.** 대인님이 「기본은 끄고, 원하는 사람만 켜기」로 정하셨습니다(2026-12-30). 아래 확인용 3에서 옅은 흰 막 뒤 글자를 1회 잘못 눌렀기 때문입니다.
  - 켜는 법: `FAST_DEVICE_USE_ANDROID_TEXT=ocr`. MCP는 서버 설정의 `env`에 넣습니다. 기본값은 `uiautomator`이고, 적응형 멈춤 판정(`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`)과 같은 방식입니다.
  - 꺼져 있으면 0.2.0과 같습니다. 이름·글자로 누르기, `wait_for`, 입력 확인 모두 `uiautomator dump`를 씁니다(`tests/test_android_text.py`의 `DefaultOff`). macOS의 글자 찾기는 이 설정과 상관없습니다.
  - 켜면 얻는 시간: 글자 찾기 한 번이 `uiautomator dump` 2.30초(실기)에서, OCR이 확실히 찾으면 약 0.08초(합성 화면)가 됩니다. 넘김까지 넣은 질의당 추정은 945\~1,081ms(합성 화면)입니다. 폰에서 켠 것과 끈 것을 비교한 값은 아직 없습니다(9절 `text`).
  - 켜면 생기는 한계: 확실하다고 본 글자가 안내 창이나 막에 가려져 있을 수 있습니다. 규칙을 정한 뒤 만든 합성 화면 14질의에서 43% 흰 막 뒤 글자를 1회 눌렀습니다.
  - 실기(2026-12-30, 메일 앱 세 화면): 글자만 찾는 시간은 OCR 127\~228ms, uiautomator 2,236\~2,308ms였습니다. 그러나 글자로 누르는 act에서 OCR을 켠 쪽은 menu 단계에서 OCR로 찾지 못하고 uiautomator로 넘어가, 그 단계가 4.5\~4.8초로 끈 쪽(3.1\~3.9초)보다 약 1.3초 느렸습니다. OCR 읽기 시간이 넘김 비용 위에 더해지기 때문입니다. 넘김이 잦은 화면에서는 켜는 쪽이 더 느립니다.

- 바꾼 이유: Android에서 `click: {text}`와 `wait_for`는 매번 `uiautomator dump`를 불렀고, 덤프는 앞에 1초 idle 대기가 있어 실기에서 2.30초가 걸렸습니다(4.1절 `DumpCommand.java`). 연속 화면은 이미 최신 프레임을 들고 있으므로 그 프레임을 읽으면 됩니다.
- 근거(공식 문서·소스): Vision `VNRecognizeTextRequest`(글자 인식), `VNRecognizedText.boundingBox(for:)`(단어 상자), Material 대화상자 막 토큰 0.32(막 뒤 판정), AOSP `DumpCommand.java`(대체 경로가 느린 이유). 링크는 4.3절과 4.1절에 있습니다.
- 방법: 최신 프레임 PNG를 Vision 정확 모드로 읽고 단어 상자를 얻습니다. 같은 프레임이면 결과를 다시 씁니다. 바로 전에 읽은 화면과 달라진 가로 띠가 화면 높이의 절반 이하이면 그 띠만 읽고 나머지는 이전 결과를 씁니다.
- 판정: 찾는 글자가 한 곳에서만 나오고, 신뢰도가 0.5 이상이고, 아래 두 검사를 통과할 때만 OCR 좌표를 누릅니다. 그 밖에는 `uiautomator dump`로 넘깁니다. `role`을 준 찾기도 OCR이 역할을 모르므로 처음부터 넘깁니다.
  - 막 뒤 글자(`dimmed`): 원래 해상도 글자 상자의 밝기 98번째 백분위가 프레임 최대 밝기의 0.8배보다 낮으면 막 뒤로 봅니다. Material 막 0.32를 지나면 밝기가 0.68배가 되므로 그 사이에 기준을 두었습니다.
  - 같은 그림 반복(`repeated`): 같은 열 위아래에서 글자 상자와 같은 그림을 찾으면 넘깁니다. Vision이 같은 버튼 두 개 가운데 하나만 읽는 경우가 있어 넣었습니다.
  - 대비 부족(`faded`): 원래 해상도 단어 상자에서 바탕(화소 중앙값)과 획(바탕에서 가장 먼 3% 화소의 평균)의 WCAG 대비비가 3:1보다 낮으면 넘깁니다. 3:1은 WCAG 2.2가 큰 글자(1.4.3)와 UI 부품(1.4.11)에 요구하는 최소 대비입니다. 반투명 막은 색과 상관없이 획과 바탕을 같은 색 쪽으로 섞어 대비를 줄이고, 흐림은 획 끝을 바탕과 섞습니다. 대인님이 제안한 「화면의 다른 글자와 비교」는 개발 장면에서 재 보고 쓰지 않았습니다. 색 버튼의 흰 글자(5.2\~5.4:1)와 어두운 막 뒤 글자(4.8\~8.3:1)가 겹쳤고, 화면 전체가 흰 막에 덮이면(확인용 2) 비교할 기준 글자가 없어 막 뒤 글자가 기준이 되었습니다.
- 입력 확인: `type`은 입력 전후 프레임에서 그 글자가 나오는 횟수를 세어 늘었으면 확인으로 봅니다. 늘지 않았으면 예전처럼 포커스된 칸의 글자를 한 번 읽습니다.
- 시간(이 Mac, 합성 591×1280): 전체 읽기 76\~91ms, 같은 화면 0ms, 바뀐 띠만 41\~79ms(결과는 전체 읽기와 같음), 빠른 모드 13\~33ms(한글을 놓쳐 쓰지 않음). `uiautomator dump`는 실기 2,300ms입니다. 프로세스를 띄운 뒤 첫 인식은 모델을 올리느라 0.5초가 걸렸고, 부하 평균이 700을 넘은 상태에서는 14초가 걸리거나 아무것도 읽지 못했습니다. 읽지 못하면 모두 넘김이 되어 uiautomator로 갑니다.
- 결과(`scripts/ocr_bench.py`): 맞음은 OCR 좌표가 정답 요소 안에 든 경우, 넘김은 uiautomator로 보낸 경우, 잘못 누름은 OCR이 확실하다고 보고 다른 곳을 고른 경우입니다.

| 장면 묶음 | 질의 | 맞음 | 넘김 | 잘못 누름 |
|---|---|---|---|---|
| 개발 8장면(설정 목록, 대화, 같은 버튼 둘, 아이콘, 비밀번호 칸, 반쯤 가려진 버튼, 어두운 막, 작은 글자) | 25 | 18 | 7 | 0 |
| 확인용 1(다크 모드 막, 밝은 막과 시트, 같은 버튼 셋, 아래 탭 막대, 자판) | 12 | 5\~7 | 5\~7 | 0 |
| 확인용 2(팔로우 버튼 넷, 색 바탕 칩, 다크 모드 40% 막과 시트, 흰 반투명 막) | 9 | 6 | 2 | 1 |

위 표는 대비 검사를 넣기 전 값입니다. 대비 검사를 넣은 뒤에는 확인용 1·2도 이미 본 장면이므로 개발용으로 칩니다.

| 장면 묶음(대비 검사 뒤) | 질의 | 맞음 | 넘김(그중 대비) | 잘못 누름 |
|---|---|---|---|---|
| 개발 8장면 | 25 | 17 | 8 (1: 연한 입력란 안내문 2.3:1) | 0 |
| 확인용 1(이제 개발용) | 12 | 6 | 6 (1: 하늘색 버튼 흰 글자 2.7:1) | 0 |
| 확인용 2(이제 개발용) | 9 | 6 | 3 (1: 흰 막 뒤 글자 2.6:1) | 0 |
| **확인용 3**(규칙을 정한 뒤 만들어 한 번만 잼) | 14 | 7 | 6 (2) | **1** |

- 확인용 3의 장면은 흰 막 43%와 대화상자, 검은 막 59%와 대화상자, 파란 막 47%와 메뉴, 흐림(반지름 3)과 흰 막 24%와 시트, 32% 막 위로 화면 2/3를 덮은 시트, 막 없이 원래 연한 글자(입력란 안내문, 회색 링크, 보라 버튼)입니다. 한 번 잰 출력은 `fdu-bench/ocr_held3_once.txt`에 그대로 있습니다.
- 확인용 3의 잘못 누름 1회는 **흰 막 43% 뒤 글자**(대비 4.0:1)입니다. 흰 막은 밝기를 낮추지 않아 `dimmed`에 걸리지 않고, 43%로는 대비가 3:1 아래로 내려가지 않았습니다. 지시대로 규칙을 더 맞추지 않았습니다. 검은 막·색 막·큰 시트 뒤 글자는 `dimmed`가, 흐림 뒤 글자(1.8:1)는 `faded`가 넘겼습니다.
- 막 없이 원래 연한 글자: 입력란 안내문(2.2:1)은 넘김, 회색 링크(3.3:1)와 보라 버튼(5.0:1)은 맞음이었습니다.
- 느려지는 정도(질의당 추정 = OCR 전체 읽기 약 95ms + 넘김 비율 × uiautomator 2,300ms): 개발용 46질의는 대비 검사 없이 795ms, 대비 검사를 넣고 945ms입니다. 확인용 3은 752ms에서 1,081ms가 되었습니다. 넘김 하나가 2.2초를 더합니다.

OCR 우선을 기본으로 끄는 안과 비교(확인용 3에서도 잘못 누름이 나와 지시대로 비교합니다):

| 안 | 질의당 시간(합성 화면 추정) | 잘못 누름 |
|---|---|---|
| OCR 우선 켬(`FAST_DEVICE_USE_ANDROID_TEXT=ocr`) | 개발용 945ms, 확인용 3 1,081ms | 개발용 0/46, 확인용 3 1/14 |
| OCR 우선 끔(0.3.0 기본) | 언제나 2,300ms(실기 uiautomator) | 이 판정으로는 없음. uiautomator는 앞 창만 돌려주는 경우가 많지만, 막 뒤 행을 돌려주는지는 재지 않았습니다 |

켜 두면 글자 찾기 한 번이 2.3초에서 약 1초로 줄지만 옅은 흰 막(이번에는 43%) 뒤 글자를 누를 수 있습니다. 끄면 0.2.0과 같은 속도와 동작입니다. 이 비교로 대인님이 기본을 끔으로 정하셨습니다.

- 넘김은 비용이 예전과 같고(uiautomator 한 번), 잘못 누름은 다른 화면으로 가 버리므로 잘못 누름 0을 먼저 봅니다. 확인용 1의 맞음 개수는 실행마다 Vision이 아래 탭 이름(20px)을 읽는지에 따라 달랐습니다.
- 확인용 1을 처음 돌렸을 때 다크 모드 32% 막 뒤 글자를 1회 잘못 눌렀습니다. 막 판정의 기준 밝기를 프레임 백분위로 잡아, 어두운 화면에서 기준이 같이 낮아진 결함이었습니다. 기준을 최대 밝기로 고친 뒤 0회가 되었습니다. 확인용 1은 이 수정에 쓰였으므로 확인용 2를 새로 만들었습니다.
- 확인용 2의 잘못 누름 1회는 흰 반투명 「불러오는 중」 막 뒤의 글자입니다. 흰 막은 글자를 어둡게 하지 않고 흐리게 하므로 밝기 검사에 걸리지 않습니다. 이 결과로 대비 검사(`faded`)를 넣었고, 그래서 확인용 2를 개발용으로 돌리고 확인용 3을 새로 만들었습니다.
- 남은 약점
  - 옅은 흰 막(확인용 3에서 43%, 대비 4.0:1) 뒤 글자를 누를 수 있습니다. 흰 막이 약 50%를 넘어 대비가 3:1 아래로 내려가야 넘깁니다.
  - 대비 3:1 미만인 진짜 버튼(하늘색 바탕 흰 글자 2.7:1 등)과 원래 연한 안내문은 OCR로 찾을 수 있어도 넘기므로 그만큼 느립니다.
  - 같은 글자가 두 곳 이상이면 언제나 uiautomator로 넘어가므로 그 경우는 빨라지지 않습니다.
  - 작은 글자(20px 안팎)는 Vision이 놓치면 넘김이 됩니다.
  - 입력 확인의 대체 경로는 칸에 원래 있던 글자와 새로 친 글자를 구분하지 못합니다. 자판 추천 단어 줄에 친 글자가 떠서 개수가 늘 수도 있습니다.
  - 실기 정확도는 아직 재지 않았습니다(9절 `ocr`).

### 6.5 Android 연속 화면이 끊기면 다시 띄우기 (`relay.py` `_run_android_stream`)

- 증상: 2026-12-30 실기 측정에서 0.3.0의 연속 화면이 중간에 끊겨, act 3단계와 시각표 4·5바퀴가 연속 화면 없이 돌았습니다. 끊긴 이유는 결과에 남지 않았습니다(디코더 stderr를 버리고 있었음).
- 원인 후보와 재현: 네이티브 디코더(`native/fast_device_use_h264.swift`)는 프레임 중간에서 입력이 8ms(`STALL_MS`) 넘게 멈춘 뒤 이어지는 바이트가 새 프레임으로 시작하지 않으면 `frame split across reads; restart the stream`으로 코드 2 종료합니다. 실제 디코더에 시험용 H.264(`tests/data/testsrc_320x640.h264`)를 프레임 중간에서 끊어 0.4초 멈춰 넣으면 그대로 재현됩니다(`tests/test_relay.py` `RealDecoder`). USB 전송이나 기기 부하로 screenrecord 출력이 잠깐 멈추면 생길 수 있습니다. 실기에서 끊긴 원인이 이것이었는지는 이유가 남지 않아 확인하지 못했습니다.
- v0.2.0: 디코더 소스와 「끊기면 relay를 닫고 60초 동안 폴링」 동작은 v0.2.0과 같습니다. 같은 약점이 v0.2.0에도 있으며, 0.3.0에서 생긴 문제라고 볼 근거는 없습니다. 이번 측정에서 v0.2.0 쪽에 끊김이 없었던 것은 표본이 작은 탓일 수 있습니다.
- 고친 것
  - 흐름이 시간 제한(170초)보다 일찍 끝나면 같은 relay가 screenrecord와 디코더를 다시 띄웁니다. 60초 안에 3번(`FAST_DEVICE_USE_STREAM_RESTARTS`)을 넘으면 그때 닫고 폴링으로 내려갑니다.
  - 끝난 이유(디코더 종료 코드와 stderr 마지막 줄, adb 종료 코드)를 `last_break`에 남기고, 다시 띄운 횟수를 `restarts`에 셉니다. 둘 다 observe 결과에 나오며, 닫힐 때의 오류 문구에도 들어갑니다.
  - 끊긴 틈에 들어온 조작은 다시 붙은 흐름의 첫 화면을 기다려 판정합니다. 끊기기 전 마지막 화면을 조작 뒤 화면으로 돌려주지 않습니다(`test_action_during_the_gap_waits_for_the_new_stream`).
- 실기 확인: `fdu-bench`에서 `sh ab_perf.sh stream 1`(v0.2.0과 0.3.0을 60초씩, 약 2분)이 relay가 닫힌 횟수, `restarts`, `last_break`를 적습니다. 아직 돌리지 않았습니다.

## 7. 버린 후보와 이유

| 후보 | 근거 자료 | 버린 이유 |
|---|---|---|
| `sendevent`·minitouch로 터치 장치에 직접 쓰기 | AOSP `shell.te`, minitouch README | shell 사용자의 입력 장치 쓰기가 SELinux로 막혀 있고, minitouch는 Android 10부터 APK가 필요합니다 |
| scrcpy 제어 채널 | scrcpy `develop.md` | 기기에 서버 파일을 올려야 하고 판을 맞춰야 합니다. 앱 설치 금지 조건의 취지에 어긋나 이번에는 쓰지 않았습니다 |
| H.264 움직임 벡터·매크로블록 정보 | 보조 조사 | 디코딩이 이미 프레임당 0.6ms라 속도 이득이 없고, 비트스트림 파서를 새로 짜야 합니다 |
| 렌더링 상태를 학습 모델로 판정(AdaT, WeReplay, WaitLens) | arXiv 2212.05203(본문), 2308.06657(초록), 2610.32482(본문) | 모델 추론이 프레임 하나 판정(1ms 안팎)보다 느리고 학습 자료가 필요합니다 |
| OmniParser 등 화면 요소 검출 모델 | OmniParser 저장소 | 라이선스 표기가 파일마다 다르고(CC-BY-4.0, MIT, 이전 판 AGPL), 글자 대상은 OCR이 이미 처리합니다 |
| 소형 위치 찾기 모델 | 보조 조사 | Apple Silicon 지연 공개 자료가 없고, OCR보다 낫다는 근거를 찾지 못했습니다 |
| 다음 화면 미리 실행 | 보조 조사 | 탭은 되돌릴 수 없습니다 |
| `uiautomator dump --compressed` | AOSP `DumpCommand.java` | 덤프 전의 1초 idle 대기는 옵션과 상관없이 남습니다 |
| OCR 찾기에서 정확히 같은 줄을 먼저 고르기 | 개발 장면 「같은 버튼 두 개」 | Vision이 「사진.jpg 삭제」를 한 줄로 묶자 다른 「삭제」 후보가 지워져 잘못 눌렀습니다. 단어 상자와 나오는 자리 수로 바꿨습니다 |
| 막 판정 기준을 프레임 밝기 백분위로 | 확인용 1 「다크 모드 막」 | 어두운 화면에서 기준이 같이 낮아져 막 뒤 글자를 통과시켰습니다. 최대 밝기로 바꿨습니다 |
| 안전장치 아래에서 로딩 표시만 남으면 바로 돌려주기(`changed_moving`) | 개발 장면 「로딩 1.3초 뒤 내용」 | 1초 넘게 도는 로딩에서 로딩 화면을 끝으로 봤습니다. 안전장치를 켜면 내지 않습니다 |

## 8. 재현과 시험

```sh
uv run python scripts/settle_bench.py                 # 합성 11장면, 고정·적응 번갈아 약 25초
uv run python scripts/settle_bench.py --dump | uv run python scripts/settle_replay.py -   # 재생기 확인, 1초
uv run python scripts/settle_bench.py --held-out      # 조정에 쓰지 않은 새 6장면, 약 15초
uv run python scripts/ocr_bench.py                    # OCR 개발 8장면 25질의, 약 5초
uv run python scripts/ocr_bench.py --held-out 1       # 확인용 1(12질의)
uv run python scripts/ocr_bench.py --held-out 2       # 확인용 2(9질의, 이제 개발용)
uv run python scripts/ocr_bench.py --held-out 3       # 확인용 3(14질의, 한 번만 잼)
uv run python -m unittest tests.test_perf             # 적응형 판정·안전장치·상주 셸 14개, 약 5초
uv run python -m unittest tests.test_android_text     # OCR 판정·캐시·대체 경로·입력 확인 19개
uv run python -m unittest discover -s tests           # 전체 155개, 약 60초
```

## 9. 실기 측정(다음 단계)

폰을 USB로 연결하고 화면을 켠 뒤 메일 앱을 열어 둡니다. 측정 폴더는 저장소 밖이며 화면을 파일로 남기지 않습니다. 명령 하나는 1분 안팎이고, 다른 작업과 겹치지 않게 차례로 돌립니다.

```sh
cd fdu-bench
sh ab_perf.sh act 1          # act 4단계를 좌표로 누름: v0.2.0 → 0.3.0 기본, 약 50초. 1부터 5까지
sh ab_perf.sh text 1         # 같은 4단계를 글자로 누름: v0.2.0 → 0.3.0 기본 → 0.3.0 OCR 켬, 약 90초. 1부터 5까지
sh ab_perf.sh ocr <화면이름>  # 지금 화면에서 OCR과 uiautomator 위치 비교(누르지 않음), 약 20초. 화면을 바꿔 3~5번
sh ab_perf.sh stream 1       # 연속 화면 끊김: v0.2.0 → 0.3.0 각 60초, 약 2분(6.5절)
sh ab_perf.sh tap 1          # 누르기 전달: 새 adb 프로세스 ↔ 상주 셸 20쌍, 약 15초
sh ab_perf.sh timeline 1     # 프레임 시각표 5바퀴(조작 20개), 약 70초
sh ab_perf.sh replay         # 시각표에 정책 조합을 다시 돌림, 약 5초
sh ab_perf.sh summary
```

`text`는 2026-12-30 첫 측정에서 세 판 모두 서랍 단계가 실패했습니다. 측정 스크립트가 화면에 둘 있는 일반 이름("icon button")을 골랐기 때문입니다. 지금은 화면에서 하나뿐이고 일반 이름이 아닌 것만 글자로 누르고, 없으면 좌표로 누릅니다(결과 kind `act-text2`). 첫 측정값은 비교에 쓰지 않습니다. `text`는 각 단계에서 누를 글자를 시간 밖에서 uiautomator로 정한 뒤 `{"click": {"element": 글자}}`로 누릅니다. 0.3.0 OCR 켬은 `FAST_DEVICE_USE_ANDROID_TEXT=ocr`로 돌리며, 결과의 `via`가 각 단계를 OCR과 uiautomator 가운데 어느 쪽으로 찾았는지 알려 줍니다.

| 항목 | v0.2.0 | 0.3.0 기본 | 0.3.0 OCR 켬 |
|---|---|---|---|
| act 4단계 중앙값(좌표) | 4.13초(5판) | 3.51초(5판, 그중 3단계는 연속 화면 끊김) | — |
| act 4단계 중앙값(글자) | 다시 재야 함 | 다시 재야 함 | 다시 재야 함 |
| 전환 중 화면 수(좌표 act 20단계) | 0 | 1 (6.1절) | — |
| 누르기 전달 중앙값 | 새 adb 프로세스 0.119초 | 상주 셸 0.077초 | — |
| 글자만 찾는 시간(세 화면) | uiautomator 2,236\~2,308ms | 같음 | OCR 127\~228ms |
