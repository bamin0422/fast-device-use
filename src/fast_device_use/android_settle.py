"""Android: 누른 뒤 화면 전환이 늦게 시작하는 경우를 접근성 이벤트로 알아챈다.

relay.settled 는 화면이 QUIET_S(0.35초) 동안 멈추면 「바뀌고 멈춤」으로 답한다. 그런데 Samsung 설정 앱처럼
누름 효과(ripple)만 먼저 그리고, 0.35초보다 길게 쉰 뒤에 다음 화면을 띄우는 앱이 있다. 그러면 전환 전 화면을
결과로 돌려준다(실기 측정에서 「연결」을 누른 단계의 실패 대부분이 이 경우였다).

기다리는 시간을 늘리면 모든 단계가 느려진다. 그래서 기기 에이전트가 모아 둔 접근성 이벤트를 본다.
입력 뒤 클릭 이벤트(TYPE_VIEW_CLICKED)가 왔는데 그 뒤 창 전환(TYPE_WINDOW_STATE_CHANGED)이 아직 없으면 클릭 뒤
TRANSITION_GRACE_MS 까지, 클릭 이벤트가 아직 없으면 입력 뒤 CLICK_GRACE_MS 까지 기다린다. 기다리는 동안 화면이
바뀌었으면 다시 멈출 때까지 기다린 화면을, 바뀌지 않았으면 첫 답을 쓴다. 판정은 기기 시각으로 하므로, 첫 답이
이 시간보다 늦게 나왔으면 추가 대기는 없다.

한계: 에이전트가 없으면(dump 방식) 이벤트가 없어 이 보정을 하지 않는다. 클릭을 받고도 아무 화면도 띄우지 않는
요소(스위치 등)는 클릭 뒤 TRANSITION_GRACE_MS 까지 기다린다. 앱이 클릭을 0.5초보다 늦게 처리하거나 창 전환을
0.7초보다 늦게 시작하면 이 보정으로도 잡지 못한다.
"""

from __future__ import annotations

import os
import time

VIEW_CLICKED = 0x1
WINDOW_STATE_CHANGED = 0x20
# 실기(SM-S901N 설정 「연결」): 손가락이 닿고 372ms 뒤 클릭 이벤트, 11ms 뒤 WINDOWS_CHANGED(누름 효과에 딸린 것, 전환 아님),
# 532ms 에 WINDOW_STATE_CHANGED(다음 화면). 그래서 전환 신호는 WINDOW_STATE_CHANGED 만 본다.
CLICK_GRACE_MS = 500  # 입력 뒤 이 시간 안에 클릭 이벤트가 아직 없으면 올 수 있다(앱이 누름 효과 뒤에 클릭을 처리)
TRANSITION_GRACE_MS = 700  # 클릭 뒤 이 시간 안에 창 전환이 없으면 전환이 없는 클릭(스위치 등)으로 본다
HINT_MAX_S = float(os.environ.get("FAST_DEVICE_USE_ANDROID_HINT_S", "1.5"))  # 0 이면 보정하지 않는다. 안전 상한
POLL_S = 0.05
FRAME_LAG_S = 0.6  # 창 전환 이벤트 뒤 화면 변화가 relay 에 닿기까지 기다리는 상한


def pending(ev: dict | None) -> bool:
    """events 응답으로 보아 입력 뒤 화면 전환이 아직 남아 있을 수 있는가. 기기 시각(입력 시작 뒤 ms)으로만 판정한다."""
    if not ev or not ev.get("ok", True):
        return False
    events = ev.get("events") or []
    since = ev.get("since_ms", 0)
    clicks = [t for typ, t in events if typ == VIEW_CLICKED]
    if not clicks:
        return since < CLICK_GRACE_MS and not any(typ == WINDOW_STATE_CHANGED for typ, _ in events)
    c = clicks[-1]
    if any(typ == WINDOW_STATE_CHANGED and t >= c for typ, t in events):
        return False
    return since < c + TRANSITION_GRACE_MS


def follow(serial: str, r, f, state: str, events=None, clock=time.perf_counter, sleep=time.sleep):
    """relay 가 「바뀌고 멈춤」으로 답한 뒤 전환이 남아 있으면, 전환 뒤 화면을 기다린다. (프레임, 상태, 정보)

    정보는 보정을 한 경우에만 채운다: hint_wait_ms(더 기다린 시간), hint(transition | timeout).
    """
    if state != "changed" or HINT_MAX_S <= 0:
        return f, state, {}
    if events is None:
        from fast_device_use import android
        events = android.events
    if not pending(events(serial)):
        return f, state, {}
    t0 = clock()
    deadline = t0 + HINT_MAX_S
    ev = None
    while clock() < deadline:  # 전환이 시작되거나 기다릴 이유가 없어질 때까지
        sleep(POLL_S)
        ev = events(serial)
        if ev is None:
            return f, state, {}
        if not pending(ev):
            break
    else:
        return f, state, {"hint": "timeout", "hint_wait_ms": round((clock() - t0) * 1000)}
    if transitioned(ev):
        # 창 전환 이벤트는 화소 변화보다 조금 먼저 온다. 바뀔 때까지 짧게 기다린다
        f2, state2 = r.settled(t0, clock(), min(FRAME_LAG_S, max(0.0, deadline - clock())))
    elif getattr(r, "changed_at", float("-inf")) >= t0:
        f2, state2 = r.settled(t0, clock(), max(0.0, deadline - clock()))
    else:  # 전환도 화면 변화도 없었다. 첫 답을 쓴다
        return f, state, {"hint": "none", "hint_wait_ms": round((clock() - t0) * 1000)}
    info = {"hint": "transition" if transitioned(ev) else "change", "hint_wait_ms": round((clock() - t0) * 1000)}
    if f2 is None or state2 not in ("changed", "changed_moving", "changed_unsettled"):
        return f, state, info
    return f2, state2, info


def transitioned(ev: dict | None) -> bool:
    """마지막 클릭 뒤에 창 전환 이벤트가 왔는가."""
    events = (ev or {}).get("events") or []
    clicks = [t for typ, t in events if typ == VIEW_CLICKED]
    return bool(clicks) and any(typ == WINDOW_STATE_CHANGED and t >= clicks[-1] for typ, t in events)
