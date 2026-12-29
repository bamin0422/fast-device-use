# fast-computer-use 조사: 화면 이해 모델과 스트리밍 기술

조사일은 2026-12-28입니다. 웹 페이지, Hugging Face API, IETF Datatracker, 로컬 macOS SDK 헤더를 직접 읽었습니다. 모델은 내려받지 않았고 실행해 보지도 않았습니다.

이 Mac의 조건은 Apple M1, 메모리 16GB, 여유 디스크 약 10\~11GB입니다. 1.5GB를 남겨야 하므로 모델과 실행 환경에 쓸 수 있는 공간은 약 8.5\~9.5GB입니다. `mlx_vlm`은 현재 설치되어 있지 않습니다.

표를 읽는 법은 다음과 같습니다.

- **크기**는 Hugging Face 저장소의 파일 합계입니다. 실행 환경(Python, MLX, torch) 용량은 빠져 있습니다.
- **성능 수치**는 모두 만든 쪽이 모델 카드나 논문에 적은 값입니다. 따로 재현하지 않았습니다. 평가 조건이 달라 서로 곧바로 비교하기 어렵습니다.
- **M1 지연 시간**은 어느 모델도 확인하지 못했습니다.
- **실행 가능**은 디스크 크기로만 판단한 추정입니다. △는 변환이나 별도 작업이 필요하거나 여유가 적다는 뜻입니다.

## 1. 화면 이해·GUI 위치 찾기 모델 (최신순)

| 모델 (카드 링크) | 공개일 | 크기 | 라이선스 | 이 Mac에서 | 보고된 성능 |
|---|---|---|---|---|---|
| [SmolVLM-256M-GUI-Grounding Core ML](https://huggingface.co/avinash2468/SmolVLM-256M-GUI-Grounding-CoreML) (개인) | 2026-12-27 | 0.52GB | Apache-2.0 | ○ Python 불필요. macOS 15 이상이며 만든 이는 macOS 27에서만 시험 | M4 Pro 중앙값 0.83초, 최대 메모리 0.7GB. 표본 평가: ScreenSpot-v2 데스크톱 97/120, ScreenSpot-Pro macOS 16/90 |
| [LFM3-VL-2B-ComputerUse](https://huggingface.co/Uddipan242/LFM3-VL-2B-ComputerUse) (개인) | 2026-12-17 | 7.54GB | LFM 1.0 | △ 그대로는 여유가 적음 | ScreenSpot-v2 90.0%, ScreenSpot-Pro 16.7% (원본 모델 카드의 55.5%와 크게 다름) |
| [Sico-GUI-0.8B](https://huggingface.co/microsoft/Sico-GUI-0.8B) / [2B](https://huggingface.co/microsoft/Sico-GUI-2B) / [4B](https://huggingface.co/microsoft/Sico-GUI-4B) / [9B](https://huggingface.co/microsoft/Sico-GUI-9B) | 2026-12-04 | 1.73 / 4.45 / 9.10 / 18.84GB. [MLX 4bit 0.8B](https://huggingface.co/Xylolabs/Sico-GUI-0.8B-MLX-4bit)는 0.72GB | MIT | 0.8B, 2B ○. 단 **Android 전용** 에이전트 | AndroidWorld 29.0 / 41.1 / 54.3 / 61.5% |
| [LFM3-VL-2B](https://huggingface.co/LiquidAI/LFM3-VL-2B) | 2026-10-19 | 3.85GB. [MLX 4bit](https://huggingface.co/LiquidAI/LFM3-VL-2B-MLX-4bit)는 1.61GB | LFM 1.0 (연 매출 1천만 달러 이상이면 상업 이용 제한) | ○ | ScreenSpot-Pro 55.5, ScreenSpot-v2 데스크톱 94.6. 4bit 양자화본의 정확도는 미확인 |
| [Holo4-27B](https://huggingface.co/Hcompany/Holo4-27B) | 2026-09-24 | 54.74GB | CC-BY-NC-4.0 | × | OSWorld 85.2% |
| [UI-Venus-2-9B](https://huggingface.co/inclusionAI/UI-Venus-2-9B) | 2026-08-26 | 18.84GB | **미확정** (카드에 "확정 대기"라고 적힘) | × | 수치 미확인 |
| [LFM2.5-VL-3B](https://huggingface.co/LiquidAI/LFM2.5-VL-3B) | 2026-08-11 | 6.27GB | LFM 1.0 | △ 양자화본 필요 | M5 Max 228 tok/s, 메모리 3.3GB 미만. ScreenSpot-Pro 22.8 ([LFM3 카드](https://huggingface.co/LiquidAI/LFM3-VL-2B)의 비교표) |
| [moondream3.1-9B-A2B](https://huggingface.co/moondream/moondream3.1-9B-A2B) | 2026-06-30 | 10.51GB | Moondream Model License | × | GUI 수치 미확인 |
| [Holo-3.1-0.8B](https://huggingface.co/Hcompany/Holo-3.1-0.8B) / [4B](https://huggingface.co/Hcompany/Holo-3.1-4B) | 2026-05-29 | 2.24 / 10.37GB. MLX 4bit [0.8B](https://huggingface.co/mlx-community/Holo-3.1-0.8B-4bit) 0.64GB, [4B](https://huggingface.co/mlx-community/Holo-3.1-4B-4bit) 3.05GB | Apache-2.0 | ○ (MLX 4bit) | 수치가 카드의 그림에만 있어 **미확인** |
| [GoClick-Base](https://huggingface.co/HongxinLi/GoClick-Base) (Florence-2 파생) | 2026-05-09 | 3.00GB | MIT | △ torch 필요 | 카드 표의 GoClick-L(0.8B): ScreenSpot 78.5, v2 81.1, 첫 토큰 91ms (하드웨어 미기재). Base 자체 수치는 따로 확인하지 않음 |
| [Phi-Ground-Any](https://huggingface.co/microsoft/Phi-Ground-Any) | 2026-05-07 | 8.49GB | MIT | × 여유 부족 | 수치 미확인 |
| [ShowUI-π](https://huggingface.co/showlab/ShowUI-pi) (드래그 전용) | 2026-04-19 | 0.90GB | **표기 없음** | △ 예제가 CUDA 기준 | 수치 미확인 |
| [GUI-Owl-1.5-2B](https://huggingface.co/mPLUG/GUI-Owl-1.5-2B-Instruct) (Qwen-VL 계열) | 2026-02-14 | 4.27GB | MIT | △ 변환 필요 | OSWorld-Verified 43.5 |
| [OmniParser v2 Core ML W8](https://huggingface.co/1of2/omniparser-v2-coreml-w8) / [경량판](https://huggingface.co/1of2/omniparser-v2-coreml) (커뮤니티 변환) | 2026-10 | 1.14 / 0.66GB | MIT (`icon_detect_v3` 검출기) | ○ | M4 Max에서 검출 24.1ms, 아이콘 설명은 개당 71\~150ms. 원본 [OmniParser v2](https://huggingface.co/microsoft/omniparser-v2.0)는 1.41GB, ScreenSpot-Pro 39.6, A100에서 0.6초 |
| [UI-TARS-1.5-7B](https://huggingface.co/ByteDance-Seed/UI-TARS-1.5-7B) | 2025-04 | 33.18GB | Apache-2.0 | × 원본 기준. [2B 4bit 커뮤니티판](https://huggingface.co/wi-fi2/ui_tars_2b_mlx_4bit) 2.21GB는 라이선스 표기 없음 | ScreenSpot-Pro 61.6 |
| [ShowUI-2B](https://huggingface.co/showlab/ShowUI-2B) | 2024-11 | 4.43GB. [MLX 4bit](https://huggingface.co/mlx-community/ShowUI-2B-bf16-4bit) 2.22GB | MIT | ○ (MLX 4bit) | ScreenSpot 76.1 ([GoClick 카드](https://huggingface.co/HongxinLi/GoClick-Base)의 비교표) |

참고로 살펴본 것은 다음과 같습니다.

- UI 요소 검출기 [UI-DETR-1](https://huggingface.co/racineai/UI-DETR-1)(0.57GB, MIT)과 [macpaw YOLOv11l](https://huggingface.co/macpaw-research/yolov11l-ui-elements-detection)(0.05GB, **AGPL-3.0**)이 있습니다.
- [LFM2.5-VL-450M](https://huggingface.co/LiquidAI/LFM2.5-VL-450M)(0.90GB, MLX 4bit 0.38GB)은 작지만 GUI 벤치마크 수치를 찾지 못했습니다.
- UI-TARS의 새 오픈 가중치는 `ByteDance-Seed`, `bytedance-research` 계정 조회에서 1.5 이후 것을 찾지 못했습니다. 다른 경로로 배포됐는지는 확인하지 않았습니다.
- 이 목록은 Hugging Face 검색으로 고른 것이라 빠진 모델이 있을 수 있습니다.

## 2. 화면 스트리밍·전송 기술과 2026년 연구

| 항목 (1차 자료) | 상태·날짜 | 요지 | fast-computer-use에서의 의미 |
|---|---|---|---|
| [ScreenCaptureKit `SCStream`](https://developer.apple.com/documentation/screencapturekit/scstream) | macOS 12.3 이상 | 화면, 앱, 창을 프레임 스트림으로 받음 | 핵심 후보 |
| [`SCStreamFrameInfo.status`](https://developer.apple.com/documentation/screencapturekit/scstreamframeinfo/status), [`SCFrameStatus`](https://developer.apple.com/documentation/screencapturekit/scframestatus) | SDK 헤더 확인 | `complete`, `idle`, `blank`, `suspended`, `started`, `stopped`. [`idle`](https://developer.apple.com/documentation/screencapturekit/scframestatus/idle)은 화면이 바뀌지 않아 새 프레임이 없다는 뜻 | 변화 없음을 직접 비교하지 않고 알 수 있음 |
| [`dirtyRects`](https://developer.apple.com/documentation/screencapturekit/scstreamframeinfo/dirtyrects) | SDK 헤더 확인 | 다시 그려졌거나 이동한 사각형 목록. 헤더 기준 단위는 픽셀 | 잘라 보낼 영역을 OS가 알려 줌 |
| [`minimumFrameInterval`](https://developer.apple.com/documentation/screencapturekit/scstreamconfiguration/minimumframeinterval) | SDK 헤더 확인 | 프레임 사이 최소 간격. 헤더의 기본값은 1/60초 | 0.1초 정도로 늘리면 부하를 줄일 수 있음 |
| [`queueDepth`](https://developer.apple.com/documentation/screencapturekit/scstreamconfiguration/queuedepth) | 문서와 헤더가 다름 | 문서는 기본값 3, SDK 헤더는 8이라고 적음. 최대 8은 같음 | 값을 명시해서 설정 |
| [WebRTC](https://www.w3.org/TR/webrtc/), [Screen Capture API](https://www.w3.org/TR/screen-capture/), [content hints](https://www.w3.org/TR/mst-content-hint/) | 권고안 2025-03-13, 작업 초안 2026-08-27, 작업 초안 2025-09-19 | 브라우저 화면 공유와 실시간 전송 | 한 Mac의 한 프로세스에는 필요 없음 |
| [WebTransport (W3C)](https://www.w3.org/TR/webtransport/), [HTTP/3 매핑 (IETF)](https://datatracker.ietf.org/doc/draft-ietf-webtrans-http3/) | W3C 후보 권고 2026-07-30. IETF `-17` (2026-11-02), WG Last Call | HTTP/3 위의 양방향 스트림과 데이터그램. [webstatus API](https://api.webstatus.dev/v1/features/webtransport) 기준 2026-03-24부터 주요 브라우저 지원 | 원격 릴레이를 만들 때 검토 |
| [MoQ Transport](https://datatracker.ietf.org/doc/draft-ietf-moq-transport/) | `-23` (2026-11-02), WG 초안이며 RFC 아님. IESG 제출 목표 2026-12 | QUIC 위의 발행·구독 미디어 전송 | 지금은 대상 아님 |
| [MoQ MSF](https://datatracker.ietf.org/doc/draft-ietf-moq-msf/), [LOC](https://datatracker.ietf.org/doc/draft-ietf-moq-loc/) | `-02` (2026-11-15), `-05` (2026-11-02) | MoQ용 스트리밍 형식과 컨테이너. [WG 마일스톤](https://datatracker.ietf.org/wg/moq/about/)은 2027-03 | 지금은 대상 아님 |
| [OpenAI Skydive](https://openai.com/index/meet-skydive/) | 2026-12-14 발표 | 데스크톱 전체를 실시간 영상으로 모델에 보냄. 자사 발표로 반응 17\~26배, OSWorld 2.1 작업 시간 11분에서 2분 | 업계가 스트림 방식으로 가는 근거. 내부 전송 규격은 확인하지 못함 |
| [Clicking the Past](https://arxiv.org/abs/2612.33907) | 2026-12-21 | 이전 화면을 함께 넣으면 옮겨진 버튼의 옛 위치를 누르는 문제. 무엇을 누를지는 기록으로, 어디를 누를지는 현재 화면만으로 정하면 완화 | **옛 이미지를 쌓아 보내지 말 것** |
| [GUI-Geass](https://arxiv.org/abs/2612.08556) | 2026-12-05 | 저해상도 전체 화면과 고해상도 관심 영역을 함께 전달. 토큰 40%, 비용 39% 감소, 성공률 1.1점 하락 | 조각만 보내지 말고 작은 전체 화면도 함께 보낼 것 |
| [NightWatch](https://arxiv.org/abs/2611.28947) | 2026-11-21 | 0.8B 감시 모델이 화면 흐름을 지켜봄. 추론 외 시간 33% 감소 | 언제 모델을 부를지가 중요 |
| [AOI](https://arxiv.org/abs/2606.29472) | 2026-06-28 | 동작과 분리된 관찰 층. 단계 사이 핵심 프레임을 잡고, 정지 화면에서는 거의 아무것도 만들지 않음 | fast-computer-use와 가장 가까운 구조 |
| [MiniSkydive](https://arxiv.org/abs/2612.35593), [DuplexOne](https://arxiv.org/abs/2612.40869) | 2026-12 | 듣기·보기와 조작을 동시에 하는 full-duplex 에이전트 | 음성까지 합칠 때 참고 |
| [LLaVA-OneVision-2.5](https://arxiv.org/abs/2612.38897) | 2026-12-23 | 영상 코덱의 부호화 비용으로 바뀐 블록을 골라 토큰 감소 | 같은 발상의 모델 쪽 구현. 도입하려면 자체 추론 필요 |

arXiv 논문은 초록만 읽었습니다. 수치는 저자 보고값입니다.

## 3. 권장 시제품: `SCStream` 변화 게이트

**하나만 만든다면, Swift 단일 프로세스로 `SCStream`의 `status`와 `dirtyRects`를 써서 "모델에 무엇을 언제 보낼지" 정하는 부분입니다.** 모델은 넣지 않습니다.

### 동작

1. 주 디스플레이를 `minimumFrameInterval` 0.1초로 받습니다. 커서는 제외합니다(`showsCursor = false`).
2. `idle` 프레임은 버립니다.
3. `complete` 프레임의 `dirtyRects`를 합쳐 둡니다.
4. 약 0.3초 동안 새 변화가 없으면 한 번만 내보냅니다. 화면이 계속 움직이는 경우를 위해 최대 대기 시간도 둡니다. 두 값은 조정할 수 있게 합니다.
5. 내보내는 것은 작게 줄인 현재 전체 화면과 바뀐 영역의 현재 조각입니다. 바뀐 면적이 크면 전체 화면만 보냅니다. 지난 이미지는 다시 보내지 않습니다.

### 이유

- **새로 내려받을 것이 없습니다.** ScreenCaptureKit은 OS에 있고 이 Mac에 Swift 6.3.3과 Xcode SDK가 있습니다.
- **목표에 직접 닿습니다.** 호출 횟수는 4번의 묶기에서, 이미지 토큰은 5번의 자르기에서 줄어듭니다.
- **기존 설계의 약한 곳을 바꿉니다.** 처음 설계는 화면을 찍어 직전 화면과 비교합니다. 이 방식은 찍는 순간 사이의 짧은 변화를 놓치고 비교 비용이 듭니다. 스트림은 두 가지를 OS에서 받습니다.
- **모델은 급하지 않습니다.** 판단은 Claude가 하고 누를 곳은 접근성 정보와 OCR로 찾는 구조이므로, 로컬 모델 없이도 토큰 절감을 잴 수 있습니다.
- **전송 규격이 필요 없습니다.** 한 프로세스 안에서는 WebRTC, WebTransport, MoQ가 복잡도만 늘립니다.

### 먼저 재야 할 것

같은 작업(검색창 클릭, 입력, Enter, 결과 확인)을 현재의 스크린샷 비교 방식과 나란히 실행합니다.

| 지표 | 보는 것 |
|---|---|
| 내보낸 횟수 | 모델 호출 감소 |
| 보낸 총 픽셀 수 | 이미지 토큰 감소 (토큰 환산은 쓰는 모델의 공식 방식으로) |
| 마지막 변화부터 내보내기까지 시간 | 대기 시간이 체감 속도를 해치는지 |
| 놓친 변화 수 | 화면은 바뀌었는데 내보내지 않은 경우 |
| 정지 화면 5분 동안의 오발신 수와 CPU 사용률 | 잡음과 부하 |

### 위험과 미확인 사항

- `dirtyRects`가 실제 앱에서 얼마나 좁게 나오는지는 **확인하지 못했습니다**. 애니메이션, 스크롤, 깜빡이는 입력 커서 때문에 넓거나 잦게 나올 수 있습니다. 시제품의 첫 측정 대상입니다. 넓게 나오면 `idle` 판별만 쓰고 타일 비교를 더합니다.
- 화면 녹화 권한이 필요합니다.
- M1에서의 부하는 재지 않았습니다.

### 그다음 (이번 범위 밖)

게이트가 효과를 내면 로컬 모델을 하나만 시험합니다. 후보는 [LFM3-VL-2B MLX 4bit](https://huggingface.co/LiquidAI/LFM3-VL-2B-MLX-4bit)(1.61GB와 `mlx-vlm` 설치)입니다. 더 작은 것이 필요하면 [SmolVLM-256M Core ML](https://huggingface.co/avinash2468/SmolVLM-256M-GUI-Grounding-CoreML)(0.52GB)이 있지만 작은 대상과 고해상도 화면에서 약하다고 만든 이가 적었습니다.


## 4. 시제품 결과 (2026-12-28, Apple M1)

`native/fast_computer_use_stream.swift`로 3절의 게이트를 만들고, 스크린샷을 반복해 비교하는 방식과 나란히 쟀습니다(`scripts/stream_bench.py`, 화면 변화 20번).

| 방식 | 변화 감지 중앙값 | p90 | 놓친 변화 | 내보낸 프레임 | 전송량 | CPU 시간 |
|---|---|---|---|---|---|---|
| 스크린샷 반복(poll) | 280ms | 372ms | 0 | 40 | 436KB | 23.3초 |
| SCStream 게이트(stream) | 28ms | 45ms | 0 | 40 | 588KB | 2.3초 |

**3절의 가정 하나가 틀렸습니다.** macOS 26에서 창 하나를 대상으로 한 `SCStream`은 화면이 같아도 `complete` 프레임과 창 전체 `dirtyRects`를 보냈습니다. `status`와 `dirtyRects`만 쓴 첫 시제품은 2,017장(28MB, CPU 10.6초)을 내보냈습니다. 4픽셀 간격 화소 비교를 더해 직전에 보낸 프레임과 0.1% 이상 다를 때만 내보내자 40장이 됐습니다. 대신 감지 중앙값은 13ms에서 28ms로 늘었습니다.

묶기(3절 4번)와 바뀐 영역 잘라 보내기(5번)는 스트림에 넣지 않았습니다. 에이전트 관찰 경로(`observe`)가 잘라 보내기를 이미 하고 있습니다. 로컬 모델은 내려받지 않았습니다.
