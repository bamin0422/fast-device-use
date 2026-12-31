"""누른 뒤 늦게 시작하는 Android 화면 전환(android_settle).

실기 기록(설정 앱 「연결」 누름): 누름 효과만 그린 화면이 0.35초 넘게 멈춘 뒤 다음 화면이 떴고,
relay 는 그 사이에 「바뀌고 멈춤」으로 답해 전환 전 화면을 돌려주었다. 가짜 adb·디코더로 같은 시간 흐름을 만든다.
"""
import sys
import time
import unittest
from unittest import mock

import test_relay as tr
from fast_device_use import android_settle, observe, relay

CLICK, WIN_STATE = android_settle.VIEW_CLICKED, android_settle.WINDOW_STATE_CHANGED


class Pending(unittest.TestCase):
    """실기 보정값: 클릭 372ms, WINDOWS_CHANGED 383ms(전환 아님), WINDOW_STATE_CHANGED 532ms."""

    @staticmethod
    def ev(since, *events):
        return {"ok": True, "since_ms": since, "events": [list(e) for e in events]}

    def test_click_without_window_state_is_pending(self):
        self.assertTrue(android_settle.pending(self.ev(450, (CLICK, 372), (0x400000, 383))))

    def test_window_state_after_click_ends_the_wait(self):
        self.assertFalse(android_settle.pending(self.ev(560, (CLICK, 372), (0x400000, 383), (WIN_STATE, 532))))

    def test_click_that_opens_nothing_stops_waiting_after_the_grace(self):
        self.assertFalse(android_settle.pending(self.ev(372 + android_settle.TRANSITION_GRACE_MS, (CLICK, 372))))

    def test_window_state_before_the_click_does_not_count(self):
        self.assertTrue(android_settle.pending(self.ev(400, (WIN_STATE, 10), (CLICK, 300))))

    def test_click_may_still_come_early_after_the_touch(self):
        self.assertTrue(android_settle.pending(self.ev(200)))
        self.assertFalse(android_settle.pending(self.ev(android_settle.CLICK_GRACE_MS)))

    def test_no_agent_is_not_pending(self):
        self.assertFalse(android_settle.pending(None))


class Follow(unittest.TestCase):
    def test_settled_answer_is_kept_without_a_pending_click(self):
        r = mock.Mock()
        r.content_at = float("inf")  # 전환 이벤트 뒤 화면이 이미 relay 에 있다
        out = android_settle.follow("S1", r, "frame", "changed", events=lambda s: {"since_ms": 900, "events": [[CLICK, 5], [WIN_STATE, 50]]})
        self.assertEqual(out, ("frame", "changed", {}))
        r.settled.assert_not_called()

    def test_other_states_are_not_touched(self):
        events = mock.Mock()
        self.assertEqual(android_settle.follow("S1", mock.Mock(), "f", "unchanged", events=events), ("f", "unchanged", {}))
        events.assert_not_called()

    def test_click_that_opens_nothing_waits_at_most_the_cap(self):
        t = [0.0]
        out = android_settle.follow("S1", mock.Mock(), "f", "changed", events=lambda s: {"since_ms": 100, "events": [[CLICK, 5]]},
                                    clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
        self.assertEqual(out[:2], ("f", "changed"))
        self.assertEqual(out[2]["hint"], "timeout")
        self.assertLessEqual(out[2]["hint_wait_ms"], android_settle.HINT_MAX_S * 1000 + 60)

    def test_transition_still_moving_after_the_frame_lag_waits_until_it_stops(self):
        """실기 「연결」: FRAME_LAG_S 안에 변화는 왔으나 아직 움직여 changed_unsettled. 상한 안에서 멈출 때까지 더 본다."""
        t = [0.0]
        r = mock.Mock()
        r.content_at = -1.0  # 전환 이벤트 뒤 화면이 아직 없다
        calls = []

        def settled(start, end, timeout):
            calls.append((start, end, timeout))
            t[0] = end + min(timeout, 0.6 if len(calls) == 1 else 0.2)
            return ("moving", "changed_unsettled") if len(calls) == 1 else ("stopped", "changed")

        r.settled.side_effect = settled
        out = android_settle.follow("S1", r, "f", "changed", events=lambda s: {"since_ms": 900, "events": [[CLICK, 5], [WIN_STATE, 800]]},
                                    clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
        self.assertEqual(out[:2], ("stopped", "changed"))
        self.assertEqual(len(calls), 2)
        self.assertLessEqual(calls[1][1] + calls[1][2], android_settle.HINT_MAX_S + 1e-9)  # 상한은 그대로


@unittest.skipIf(sys.platform == "win32", "가짜 adb·디코더를 셸 스크립트로 띄운다")
class LateTransition(tr.AndroidStream):
    """AndroidStream 의 가짜 adb·디코더 준비만 빌려 쓴다(그 시험들은 test_relay 에서 돈다)."""

    def setup_timeline(self):
        """첫 화면(green) → 0.3초 뒤 누름 효과(gray) → 0.7초 쉼 → 다음 화면(white)."""
        (self.dir / "ripple").write_bytes(tr.raw_frame("gray", 2))
        (self.dir / "next").write_bytes(tr.raw_frame("white", 3))
        self.decoder(f"cat '{self.dir / 'f1'}'\nsleep 0.3\ncat '{self.dir / 'ripple'}'\nsleep 0.7\n"
                     f"cat '{self.dir / 'next'}'\nwhile read -r line; do :; done\n")
        r, _ = relay.use(tr.AWIN)
        r.current(float("-inf"))
        start = relay.begin_action(tr.AWIN)
        end = relay.note_action(tr.AWIN)
        return r, start, end

    def test_without_the_hint_the_screen_before_the_transition_is_returned(self):
        r, start, end = self.setup_timeline()
        f, state = r.settled(start, end, 2.0)
        self.assertEqual(state, "changed")
        self.assertNotEqual(tr.color_of(f), (255, 255, 255))  # 결함 재현: 다음 화면이 아니라 누름 효과 화면

    def test_click_event_makes_it_wait_for_the_next_screen(self):
        r, start, end = self.setup_timeline()
        t_next = start + 1.0  # 이 시각부터 기기가 창 전환 이벤트를 보낸다

        def events(serial):
            since = round((time.perf_counter() - start) * 1000)
            ev = [[CLICK, 300]]
            if time.perf_counter() >= t_next:
                ev.append([WIN_STATE, 1000])
            return {"ok": True, "since_ms": since, "events": ev}  # 클릭 뒤 0.7초 안에 전환이 시작된다

        f, state = r.settled(start, end, 2.0)
        f, state, info = android_settle.follow("S1", r, f, state, events=events)
        self.assertEqual((state, info["hint"]), ("changed", "transition"))
        self.assertEqual(tr.color_of(f), (255, 255, 255))

    def test_transition_event_before_the_pixels_still_waits_for_them(self):
        """실기 15:48: 첫 확인 때 창 전환 이벤트가 이미 와 있었으나 화면은 전환 전이었다(1.5초 뒤와 48% 다름)."""
        r, start, end = self.setup_timeline()

        def events(serial):
            since = round((time.perf_counter() - start) * 1000)
            return {"ok": True, "since_ms": since, "events": [[CLICK, 300], [WIN_STATE, 600]] if since >= 600 else [[CLICK, 300]]}

        f, state = r.settled(start, end, 2.0)
        while time.perf_counter() - start < 0.65:  # 첫 답이 전환 이벤트 뒤에 나온 경우를 만든다
            time.sleep(0.01)
        f, state, info = android_settle.follow("S1", r, f, state, events=events)
        self.assertEqual(info["hint"], "transition")
        self.assertEqual(tr.color_of(f), (255, 255, 255))

    def test_scroll_that_pauses_is_followed_to_the_end(self):
        (self.dir / "s1").write_bytes(tr.raw_frame("gray", 2))
        (self.dir / "s2").write_bytes(tr.raw_frame("white", 3))
        self.decoder(f"cat '{self.dir / 'f1'}'\nsleep 0.2\ncat '{self.dir / 's1'}'\nsleep 0.5\n"
                     f"cat '{self.dir / 's2'}'\nwhile read -r line; do :; done\n")
        r, _ = relay.use(tr.AWIN)
        r.current(float("-inf"))
        start = relay.begin_action(tr.AWIN)
        end = relay.note_action(tr.AWIN)

        def events(serial):
            since = round((time.perf_counter() - start) * 1000)
            return {"ok": True, "since_ms": since, "events": [[0x1000, t] for t in range(100, min(since, 750), 100)]}

        f, state = r.settled(start, end, 2.0)
        f, state, info = android_settle.follow("S1", r, f, state, events=events)
        self.assertEqual(tr.color_of(f), (255, 255, 255))

    def test_observe_reports_the_hint(self):
        r, start, end = self.setup_timeline()
        calls = []

        def events(serial):
            calls.append(serial)
            return {"ok": True, "since_ms": 800, "events": [[CLICK, 300]] + ([[WIN_STATE, 900]] if len(calls) > 8 else [])}

        with mock.patch("fast_device_use.android.events", side_effect=events):
            res = observe.OBSERVER.observe(tr.AWIN, settle_s=2.0)
        self.assertEqual(res["relay"]["hint"], "transition")
        self.assertIn("hint_wait_ms", res["relay"])


for _name in dir(tr.AndroidStream):
    if _name.startswith("test_"):
        setattr(LateTransition, _name, None)


if __name__ == "__main__":
    unittest.main()
