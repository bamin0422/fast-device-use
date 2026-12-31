"""Android: 누른 뒤 화면 전환이 늦게 시작하는 경우를 접근성 이벤트로 알아챈다.

relay.settled 는 화면이 QUIET_S(0.35초) 동안 멈추면 「바뀌고 멈춤」으로 답한다. 그런데 Samsung 설정 앱처럼
누름 효과(ripple)만 먼저 그리고, 0.35초보다 길게 쉰 뒤에 다음 화면을 띄우는 앱이 있다. 그러면 전환 전 화면을
결과로 돌려준다(실기 측정에서 「연결」을 누른 단계의 실패 대부분이 이 경우였다).

기다리는 시간을 늘리면 모든 단계가 느려진다. 그래서 기기 에이전트가 모아 둔 접근성 이벤트를 본다.
마지막 입력 뒤에 클릭 이벤트(TYPE_VIEW_CLICKED)가 왔는데 그 뒤로 창이 바뀌었다는 이벤트가 아직 없으면
「전환이 남아 있다」로 보고, 그때만 HINT_MAX_S 까지 다음 변화를 더 기다린다. 클릭 이벤트가 없거나
창 이벤트가 이미 왔으면 첫 답을 그대로 쓴다(추가 대기 0).

한계: 에이전트가 없으면(dump 방식) 이벤트가 없어 이 보정을 하지 않는다. 클릭을 받고도 아무 화면도 띄우지 않는
요소(스위치 등)는 HINT_MAX_S 동안 창 이벤트를 기다린 뒤 첫 답을 쓴다.
"""

from __future__ import annotations

import os
import time

VIEW_CLICKED = 0x1
WINDOW_STATE_CHANGED = 0x20
WINDOWS_CHANGED = 0x400000
TRANSITION = (WINDOW_STATE_CHANGED, WINDOWS_CHANGED)  # 이 이벤트가 클릭 뒤에 왔으면 전환이 시작된 것이다
HINT_MAX_S = float(os.environ.get("FAST_DEVICE_USE_ANDROID_HINT_S", "1.5"))  # 0 이면 보정하지 않는다
POLL_S = 0.05


def pending(ev: dict | None) -> bool:
    """events 응답으로 보아 클릭 뒤 전환이 아직 시작하지 않았는가."""
    if not ev or not ev.get("ok", True):
        return False
    events = ev.get("events") or []
    clicks = [t for typ, t in events if typ == VIEW_CLICKED]
    if not clicks:
        return False
    return not any(typ in TRANSITION and t >= clicks[-1] for typ, t in events)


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
    while clock() < deadline:  # 창 이벤트가 올 때까지(전환이 시작될 때까지)
        sleep(POLL_S)
        ev = events(serial)
        if ev is None:
            return f, state, {}
        if not pending(ev):
            break
    else:
        return f, state, {"hint": "timeout", "hint_wait_ms": round((clock() - t0) * 1000)}
    left = max(0.0, deadline - clock())
    f2, state2 = r.settled(t0, clock(), left)
    info = {"hint": "transition", "hint_wait_ms": round((clock() - t0) * 1000)}
    if f2 is None or state2 not in ("changed", "changed_moving", "changed_unsettled"):
        return f, state, info  # 창 이벤트는 왔지만 화면은 그대로다(같은 화면 안의 창). 첫 답을 쓴다
    return f2, state2, info
