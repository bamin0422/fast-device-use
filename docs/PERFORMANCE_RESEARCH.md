# Android 조작 한 단계의 시간: 분해, 조사, 적용 (2026-12-30)

[English](../README.md) | [한국어](../README.ko.md) | [日本語](../README.ja.md) | [简体中文](../README.zh-CN.md)

*English summary: one Android step (tap and get the settled result screen) takes 0.97 s on a real Android 15 phone. About a third of it is the 0.3 s quiet window used to decide that the screen has stopped changing. This round wakes the settle check exactly when the quiet window ends instead of every 50 ms, sends input through one persistent `adb shell` per device instead of a new adb process per command, and adds an opt-in adaptive quiet window that ignores small persistent motion (spinners, cursors). The adaptive window is off by default because synthetic two-phase screens showed it can return a screen between phases; real-device frame timelines decide its threshold.*

측정한 Mac은 Apple Silicon이며, 측정하는 동안 1분 부하 평균이 12\~140으로 높았습니다. 그래서 전후 비교는 같은 장면을 번갈아 잰 값으로 하고, 절대값보다 차이를 봅니다. 폰 실기 측정은 이번에 하지 않았습니다(9절의 명령으로 합니다). 이 문서는 [PERFORMANCE.md](PERFORMANCE.md)(macOS 개선 기록)와 [RESEARCH.md](RESEARCH.md)(모델·스트리밍 조사)에 이어 Android 단계 시간만 다룹니다.

## 1. 요약

| 항목 | 내용 | 기본값 |
|---|---|---|
| 멈춤 판정을 정확한 시각에 다시 보기 | 0.05초마다 깨어나 보던 것을, 조용한 시간(Q)이 끝나는 그 시각에 깨어나 보게 했습니다. 합성 장면 11개에서 장면당 11\~27ms 줄었고 전환 중 화면은 0회 그대로입니다 | 켬 |
| 상주 adb 셸 입력 | tap·swipe·text·keyevent를 기기마다 열어 둔 `adb shell` 하나로 보냅니다. 호스트 adb 클라이언트 한 번이 약 14ms이고, `adb shell true` 왕복이 0.04\~0.06초입니다. 실기 효과는 아직 재지 않았습니다 | 켬 (`FAST_DEVICE_USE_ADB_PERSIST=0`으로 끔) |
| 적응형 멈춤 판정 | 이번 전환의 프레임 간격으로 Q를 0.15\~0.3초에서 고르고, 넓은 변화가 멈춘 뒤 1초 동안 좁은 영역만 움직이면(로딩 표시·커서) 그 화면을 돌려줍니다. 합성 11장면 합계 11.47초 → 8.45초였으나 위험 장면 3개에서 전환 중 화면을 돌려줬습니다 | 끔 (`FAST_DEVICE_USE_SETTLE_POLICY=adaptive`로 켬) |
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

"직접 확인"은 이번 작업에서 원문(arXiv 초록 페이지의 서지 정보, 공식 저장소의 소스 파일, 공식 문서)을 내려받아 제목·저자·해당 줄을 읽은 자료입니다. 논문은 **초록만** 읽었고 본문 표는 확인하지 않았습니다. "보조 조사"는 조사를 돕는 하위 에이전트가 읽었다고 보고한 자료로, 이 문서에서 근거로 인용하지 않고 후보를 고르는 데만 썼습니다. 검색에는 일반 기술 용어만 썼습니다.

## 4. 조사표

### 4.1 멈춤 판정

| 자료 | 링크 | 시기 | 라이선스 | 공개 수치·요지 | 우리 환경 | 확인 |
|---|---|---|---|---|---|---|
| Android `UiAutomation.waitForIdle` | [문서](https://developer.android.com/reference/android/app/UiAutomation) | API 18 이후 | Apache-2.0 | 접근성 이벤트가 `idleTimeoutMillis` 동안 오지 않으면 idle로 봅니다. 총 대기는 `globalTimeoutMillis`로 제한합니다 | 같은 원리(조용한 시간)를 프레임에 적용한 것이 우리 방식입니다 | 직접 확인 |
| AOSP `uiautomator dump` (`DumpCommand.java`) | [소스](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/main/cmds/uiautomator/cmds/uiautomator/src/com/android/commands/uiautomator/DumpCommand.java) | main | Apache-2.0 | 덤프 전에 `waitForIdle(1000, 1000 * 10)`을 부릅니다. `--compressed` 옵션이 있습니다 | 덤프가 최소 1초 걸리는 이유입니다(실기 2.30초) | 직접 확인 |
| Maestro `waitUntilScreenIsStatic` | [ScreenshotUtils.kt](https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/utils/ScreenshotUtils.kt), [Maestro.kt](https://github.com/mobile-dev-inc/maestro/blob/main/maestro-client/src/main/java/maestro/Maestro.kt) | main | Apache-2.0 | 스크린샷 두 장의 차이가 0.5%(`SCREENSHOT_DIFF_THRESHOLD = 0.005`) 이하가 될 때까지 다시 찍습니다 | 작은 변화를 정지로 보는 기준. 우리는 넓이 비율 대신 바뀐 영역의 외접 사각형을 씁니다 | 직접 확인 |
| AndroidWorld `_get_stable_state` | [interface.py](https://github.com/google-research/android_world/blob/main/android_world/env/interface.py) | main | Apache-2.0 | UI 요소 목록이 연속 3회 같으면 안정. 간격 최소 0.5초, 상한 6초 | 접근성 트리를 쓰므로 한 번에 2초가 넘는 우리 환경에는 느립니다 | 직접 확인 |
| Playwright actionability | [문서](https://playwright.dev/docs/actionability) | 현행 | Apache-2.0 | 요소의 외접 사각형이 연속 두 애니메이션 프레임 동안 같으면 stable | 화면 전체가 아니라 누를 요소 단위로 보는 발상 | 직접 확인 |
| AdaT (Feng, Xie, Chen) | [arXiv 2212.05203](https://arxiv.org/abs/2212.05203) | 2022-12, ICSE 2023 | 논문 | 화면 흐름에서 렌더링 상태를 딥러닝으로 추론해 다음 이벤트 시점을 정합니다 | 학습 모델이 필요합니다 | 직접 확인(초록) |
| WeReplay (Feng, Lu, Xiong, Deng, Chen) | [arXiv 2308.06657](https://arxiv.org/abs/2308.06657) | 2023-08 | 논문 | 렌더링 상태 판별 정밀도 92.1%, 재현율 93.3%, 시나리오 23개 | 같음 | 직접 확인(초록) |
| WaitLens (Ikeura 외 8명) | [arXiv 2610.32482](https://arxiv.org/abs/2610.32482) | 2026-10 | 논문 | 산업 표본에서 고정 대기가 시간의 42.3%, 그중 62.9%는 화면 로딩이 끝난 뒤. 경량 VLM으로 대기 종료를 판정해 20초 고정 대기 대비 초과 대기 94.98% 감소 | 고정 대기가 낭비라는 근거. 모델 판정은 프레임 판정보다 느려 쓰지 않습니다 | 직접 확인(초록) |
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
| Apple Vision `VNRecognizeTextRequest` | [문서](https://developer.apple.com/documentation/vision/vnrecognizetextrequest) | macOS 10.15 이후 | OS 내장 | 이미지의 글자를 찾고 읽는 요청. 속도 수치는 문서에 없습니다 | 이 Mac에서 591×1280 합성 화면(한글·영문 22줄)을 정확 모드로 118ms, 22줄 모두 읽었습니다. 빠른 모드는 19ms였으나 14줄만 읽었고 한글을 읽지 못했습니다. `uiautomator dump`(실기 2.30초)보다 약 20배 빠릅니다. `click: {text}` 경로가 이미 이 방법을 씁니다 | 직접 확인, 직접 측정 |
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
| 3 | 적응형 멈춤 판정(프레임 간격으로 Q, 좁은 움직임 무시) | 합성: 전환이 끝난 장면에서 단계당 0.15\~0.4초, 끝없는 로딩 표시에서 0.63초 | 두 단계로 그려지는 화면의 사이(0.12\~0.25초 멈춤)와 1초 넘는 로딩에서 덜 그려진 화면을 돌려줌(합성 3/11) | 90줄 | 구현, 기본 끔. 실기 시각표로 문턱을 정합니다 |
| 4 | Android 화면 글자를 OCR로 요약(접근성 트리 대체) | 2.30초 → 약 0.12초(합성 화면 측정) | 아이콘·누를 수 있는지 여부를 모릅니다 | 30줄 | 다음 후보. 이번에는 넣지 않았습니다 |
| 5 | 이미지 해상도 낮추기 | 토큰 38\~64% 감소(계산) | 작은 글자 인식 저하(미측정) | 설정만 | 넣지 않음. `FAST_DEVICE_USE_MAX_DIM`으로 이미 바꿀 수 있습니다 |

## 6. 적용한 것과 근거

### 6.1 멈춤 판정을 Q가 끝나는 시각에 다시 보기 (`relay.py` `_settled`)

- 방법의 출처: 경험(코드 검토). 고정 Q 판정은 "마지막 프레임 뒤 Q초"라는 정확한 시각이 있는데, 대기 반복이 0.05초 간격이라 평균 25ms, 최대 50ms 늦게 판정했습니다.
- 관련 방법: Android `UiAutomation.waitForIdle`(조용한 시간으로 idle 판정, [문서](https://developer.android.com/reference/android/app/UiAutomation)). 판정 원리가 같으며, 이 항목은 원리가 아니라 다시 보는 시각만 고쳤습니다.
- 우리 수치: 합성 11장면 × 3회 번갈아, 고정 Q 0.3초에서 장면별 중앙값 합 11.619초 → 11.483초, 장면당 0.011\~0.027초 단축, 전환 중 화면 0회 → 0회.

### 6.2 상주 adb 셸 입력 (`android.py` `_input`)

- 근거(공식 소스·문서): AOSP `input.sh`가 `cmd input "$@"` 한 줄이므로 입력 자체는 시스템 서비스 호출입니다. 명령마다 드는 비용은 호스트 adb 프로세스와 기기 셸 세션입니다. adb 문서 `services.md`의 `shell:` 서비스가 세션 하나에 명령을 계속 넣는 방식을 제공합니다.
- 핵심 생각: 세션을 한 번 열고, 명령 뒤에 `echo 표지$?`를 붙여 끝과 종료 코드를 읽습니다.
- 다르게 한 점: scrcpy처럼 기기에 서버 파일을 올리지 않습니다. 셸이 끊기거나 멈추면 그 셸을 버리고 그 명령만 예전 방식(새 adb 프로세스)으로 보냅니다. 실패한 명령(종료 코드가 0이 아님)은 다시 보내지 않고 오류로 돌려줍니다.
- 원문 수치: 공개된 지연 비교를 찾지 못했습니다.
- 우리 수치: 호스트 adb 클라이언트 한 번 약 14ms(이 Mac, 15회 중앙값). 실기 누르기 전달 시간의 전후는 9절의 `tap` 측정으로 잽니다.
- 남는 몫: `INJECT_INPUT_EVENT_MODE_WAIT_FOR_FINISH`로 앱 처리 완료를 기다리는 시간은 그대로입니다.

### 6.3 적응형 멈춤 판정 (`settle.py`, 기본 끔)

- 방법의 출처: 경험. 구현을 먼저 만들고 비슷한 방법을 찾았으므로 아래는 근거가 아니라 관련 방법입니다.
- 관련 방법: Maestro `waitUntilScreenIsStatic`(스크린샷 차이 0.5% 이하를 정지로 봄), Playwright actionability(요소 외접 사각형이 두 프레임 동안 같으면 stable), AndroidWorld `_get_stable_state`(요소 목록 3회 같음). 고정 대기의 낭비는 WaitLens(arXiv 2610.32482, 초록)가 산업 표본으로 보였습니다.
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

전환 중 화면이 늘었으므로 기본으로 켜지 않았습니다. 실제 앱에서 두 단계 사이 멈춤이 얼마나 자주, 얼마나 길게 생기는지는 모릅니다. 실기 시각표(9절)를 `scripts/settle_replay.py --grid`로 다시 돌려 하한·배수 조합마다 시간과 전환 중 횟수를 보고, 전환 중이 0회인 조합이 있을 때만 기본값으로 켭니다. 재생기는 합성 장면에서 실시간 측정과 같은 결과를 냈습니다(합계 8.43초 대 8.45초, 전환 중 3회 대 3회).

## 7. 버린 후보와 이유

| 후보 | 근거 자료 | 버린 이유 |
|---|---|---|
| `sendevent`·minitouch로 터치 장치에 직접 쓰기 | AOSP `shell.te`, minitouch README | shell 사용자의 입력 장치 쓰기가 SELinux로 막혀 있고, minitouch는 Android 10부터 APK가 필요합니다 |
| scrcpy 제어 채널 | scrcpy `develop.md` | 기기에 서버 파일을 올려야 하고 판을 맞춰야 합니다. 앱 설치 금지 조건의 취지에 어긋나 이번에는 쓰지 않았습니다 |
| H.264 움직임 벡터·매크로블록 정보 | 보조 조사 | 디코딩이 이미 프레임당 0.6ms라 속도 이득이 없고, 비트스트림 파서를 새로 짜야 합니다 |
| 렌더링 상태를 학습 모델로 판정(AdaT, WeReplay, WaitLens) | arXiv 2212.05203, 2308.06657, 2610.32482(초록) | 모델 추론이 프레임 하나 판정(1ms 안팎)보다 느리고 학습 자료가 필요합니다 |
| OmniParser 등 화면 요소 검출 모델 | OmniParser 저장소 | 라이선스 표기가 파일마다 다르고(CC-BY-4.0, MIT, 이전 판 AGPL), 글자 대상은 OCR이 이미 처리합니다 |
| 소형 위치 찾기 모델 | 보조 조사 | Apple Silicon 지연 공개 자료가 없고, OCR보다 낫다는 근거를 찾지 못했습니다 |
| 다음 화면 미리 실행 | 보조 조사 | 탭은 되돌릴 수 없습니다 |
| `uiautomator dump --compressed` | AOSP `DumpCommand.java` | 덤프 전의 1초 idle 대기는 옵션과 상관없이 남습니다 |

## 8. 재현과 시험

```sh
uv run python scripts/settle_bench.py                 # 합성 11장면, 고정·적응 번갈아 약 25초
uv run python scripts/settle_bench.py --dump | uv run python scripts/settle_replay.py -   # 재생기 확인, 1초
uv run python -m unittest tests.test_perf             # 적응형 판정·상주 셸 13개, 약 5초
uv run python -m unittest discover -s tests           # 전체
```

## 9. 실기 측정(다음 단계)

폰을 USB로 연결하고 화면을 켠 뒤 메일 앱을 열어 둡니다. 측정 폴더는 저장소 밖이며 화면을 파일로 남기지 않습니다. 명령 하나는 1분 안팎이고, 다른 작업과 겹치지 않게 차례로 돌립니다.

```sh
cd fdu-bench
sh ab_perf.sh tap 1          # 누르기 전달: 새 adb 프로세스 ↔ 상주 셸 20쌍, 약 15초
sh ab_perf.sh timeline 1     # 프레임 시각표 5바퀴(조작 20개), 약 70초
sh ab_perf.sh act 1          # act 4단계: 기준(v0.2.0, 49947a5) → 고친 판(고정) → 고친 판(적응형), 약 75초. 1부터 5까지
sh ab_perf.sh replay         # 시각표에 정책 조합을 다시 돌림, 약 5초
sh ab_perf.sh summary
```

| 항목 | 기준(v0.2.0, 49947a5) | 고친 판(고정 Q) | 고친 판(적응형) |
|---|---|---|---|
| act 4단계 중앙값 | 아직 재지 않음 | 아직 재지 않음 | 아직 재지 않음 |
| 전환 중 화면 수 | 아직 재지 않음 | 아직 재지 않음 | 아직 재지 않음 |
| 누르기 전달 중앙값 | 아직 재지 않음 | 아직 재지 않음 | — |
