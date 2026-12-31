"""조작 뒤 화면이 '멈췄다'고 보는 판정. relay(Android 연속 화면)와 기록된 프레임 시각표의 오프라인 평가가 함께 쓴다.

연속 화면(H.264)은 화소가 바뀔 때만 프레임이 온다. 그래서 '마지막 프레임 뒤 Q초 동안 새 프레임이 없음'이 멈춤이다.
고정 Q(0.3초)는 두 가지에서 시간을 버린다.

1. 전환이 촘촘한 프레임으로 끝났는데도 0.3초를 다 기다린다.
   → 이번 전환에서 본 프레임 간격의 최대값에 비례해 Q를 줄인다(QUIET_MIN_S~QUIET_S).
     넓은 변화 프레임이 하나뿐이라 간격을 모르면 고정 Q를 쓴다.
2. 로딩 표시·깜박이는 커서·작은 애니메이션처럼 좁은 영역이 계속 바뀌면 Q가 끝나지 않아 상한(2초)까지 기다린다.
   → 프레임마다 직전 프레임과 다른 영역의 외접 사각형을 재어, 화면의 MINOR_AREA 미만이면 '국소 움직임'으로 센다.
     넓은 변화가 끝나고 MINOR_HOLD_S 동안 국소 움직임만 있으면 그 시점의 화면을 'changed_moving' 으로 돌려준다.
     1초 안에 끝나는 로딩(MINOR_HOLD_S)은 그대로 기다려 내용이 찬 화면을 돌려준다.

이 판정은 앱 안을 보지 않는다. 넓은 변화 사이에 Q보다 긴 멈춤(네트워크 응답 대기 등)이 있으면 어느 정책이든 그 사이 화면을 돌려준다.
적응 정책은 기본으로 켜지 않는다. 로딩 표시 뒤 내용이 오는 장면은 안전장치(SAFE)로 막았으나, 두 단계 화면 사이처럼
넓은 변화가 끝난 뒤 Q보다 길게 멈췄다 다시 바뀌는 장면은 프레임만으로 미리 알 수 없다. 합성 장면 11개 중 2개,
조정에 쓰지 않은 확인용 장면 6개 중 2개(두 번에 나눠 그리는 목록, 전환 0.2초 뒤 알림)에서 덜 그려진 화면을 돌려줬다.

방법: 조용한 시간으로 idle 을 보는 UiAutomation.waitForIdle 과 같은 원리, 작은 변화 무시는 Maestro 의 화면 정지 판정과 관련.
근거·측정: docs/PERFORMANCE_RESEARCH.md 6.3절.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np

POLICY = os.environ.get("FAST_DEVICE_USE_SETTLE_POLICY", "fixed")  # "fixed"(기본) | "adaptive"(실기 시각표로 문턱을 정한 뒤 켠다)
# 고정 정책의 Q이자 적응 정책의 상한. 0.2.0 은 0.3초 뒤 0.05초마다 확인해 실제로 0.30~0.35초를 기다렸다. 0.3.0 이 Q 끝에
# 바로 판정하자 실기 20단계 중 1번 전환 중 화면을 돌려줘(마지막 프레임이 0.3초 넘게 늦게 옴), 0.2.0 의 상한으로 맞췄다.
# 합성 11장면에서 단계당 약 42ms 늦어진다. docs/PERFORMANCE_RESEARCH.md 6.1절
QUIET_S = float(os.environ.get("FAST_DEVICE_USE_QUIET_S", "0.35"))
QUIET_MIN_S = float(os.environ.get("FAST_DEVICE_USE_QUIET_MIN_S", "0.15"))  # 적응 정책의 하한
GAP_K = float(os.environ.get("FAST_DEVICE_USE_QUIET_GAP_K", "3"))           # Q = 간격 최대값 × GAP_K
MINOR_AREA = float(os.environ.get("FAST_DEVICE_USE_MINOR_AREA", "0.02"))    # 화면 대비 외접 사각형 넓이
MINOR_HOLD_S = float(os.environ.get("FAST_DEVICE_USE_MINOR_HOLD_S", "1.0"))
# 안전장치: 넓은 변화 뒤에 국소 움직임(로딩 표시 등)이 이어지면 Q를 줄이지 않고 고정 QUIET_S 로 돌아가며,
# changed_moving 으로 일찍 끝내지도 않는다(로딩 뒤에 내용이 올 수 있다). 6.3절.
SAFE = os.environ.get("FAST_DEVICE_USE_SETTLE_SAFE", "1") != "0"
PIX_DELTA = 18
MAJOR_FRAC = 0.001  # 넓은 변화로 세려면 바뀐 칸이 이 비율 이상이어야 한다(먼 곳의 점 두 개는 넓은 변화가 아니다)


@dataclass(frozen=True)
class Motion:
    """프레임 하나가 직전 프레임과 다른 정도. 바뀐 칸이 없으면 만들지 않는다."""
    at: float            # 도착 시각(단조)
    major: bool
    area: float          # 외접 사각형 넓이 / 화면 넓이
    bbox: tuple[int, int, int, int]  # 축소 흑백 좌표 x0, y0, x1, y1


def motion(prev: np.ndarray | None, cur: np.ndarray, at: float) -> Motion | None:
    if prev is None or prev.shape != cur.shape:
        h, w = cur.shape
        return Motion(at, True, 1.0, (0, 0, w, h))
    mask = np.abs(cur - prev) > PIX_DELTA
    if not mask.any():
        return None
    ys = np.flatnonzero(mask.any(axis=1))
    xs = np.flatnonzero(mask.any(axis=0))
    x0, x1, y0, y1 = int(xs[0]), int(xs[-1]) + 1, int(ys[0]), int(ys[-1]) + 1
    h, w = mask.shape
    area = (x1 - x0) * (y1 - y0) / (w * h)
    major = area >= MINOR_AREA and float(mask.mean()) >= MAJOR_FRAC
    return Motion(at, major, round(area, 5), (x0, y0, x1, y1))


STATUS_BAR_FRAC = float(os.environ.get("FAST_DEVICE_USE_STATUS_BAR_FRAC", "0.04"))  # 화면 위쪽 상태 표시줄 높이 비율


def status_bar_only(m: Motion, shape: tuple[int, int]) -> bool:
    """바뀐 곳이 전부 상태 표시줄(화면 위쪽 STATUS_BAR_FRAC) 안인가. 시계·통신 표시는 앱 화면의 변화가 아니다."""
    return m.bbox[3] <= shape[0] * STATUS_BAR_FRAC


def quiet_for(majors: list[float], policy: str | None = None) -> float:
    """이번 전환에서 기다릴 Q."""
    if (policy or POLICY) != "adaptive" or len(majors) < 2:
        return QUIET_S
    gap = max(b - a for a, b in zip(majors, majors[1:]))
    return min(QUIET_S, max(QUIET_MIN_S, GAP_K * gap))


def decide(events: list[Motion], latest_at: float, now: float, policy: str | None = None,
           floor: float = float("-inf")) -> tuple[str | None, dict]:
    """조작으로 화면이 바뀐 뒤 불린다. events 는 조작 시작 뒤의 움직임. ('changed' | 'changed_moving' | None, 정보)

    None 이면 아직 기다리며, info["wait_s"] 는 새 프레임이 없을 때 다시 볼 때까지의 시간이다
    (부른 쪽이 그때 정확히 깨어나야 Q를 넘겨 기다리지 않는다).
    floor 는 조용한 시간을 셀 수 있는 가장 이른 시각이다(연속 화면이 다시 이어진 시각: 끊긴 동안은 세지 않는다).
    """
    policy = policy or POLICY
    if floor > now:
        return None, {"quiet_s": QUIET_S, "gap": "stream_restart", "wait_s": 0.05}
    if policy != "adaptive" or not events:
        left = max(latest_at, floor) + QUIET_S - now
        return ("changed" if left <= 0 else None), {"quiet_s": QUIET_S, "wait_s": max(0.0, left)}
    majors = [e.at for e in events if e.major]
    q = quiet_for(majors, policy)
    minor_after = bool(majors) and any(not e.major and e.at > majors[-1] for e in events)
    if SAFE and minor_after:
        q = QUIET_S
    info = {"quiet_s": round(q, 3)}
    if SAFE and minor_after:
        info["safe"] = "minor_motion"
    left = max(events[-1].at, floor) + q - now
    if left <= 0:
        return "changed", info
    if majors and not (SAFE and minor_after):
        tail = [e for e in events if e.at > majors[-1]]
        hold_left = max(majors[-1], floor) + max(q, MINOR_HOLD_S) - now
        if tail and hold_left <= 0:
            info["moving_bbox_grid"] = (min(e.bbox[0] for e in tail), min(e.bbox[1] for e in tail),
                                        max(e.bbox[2] for e in tail), max(e.bbox[3] for e in tail))
            return "changed_moving", info
        left = min(left, hold_left)
    info["wait_s"] = max(0.0, left)
    return None, info
