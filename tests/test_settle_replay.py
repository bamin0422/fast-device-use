"""실기에서 기록한 움직임 시각표를 relay 에 그대로 다시 넣어 멈춤 판정을 본다(Android 연속 화면).

시각표는 설정 앱 측정(FAST_DEVICE_USE_SETTLE_TRACE)에서 조작 시작 뒤 움직임이 도착한 시각(ms)만 옮긴 것이다.
화소는 남기지 않았다. 프레임마다 이름표를 붙여, 어느 시각의 화면을 돌려주었는지로 판정한다.
"""
import threading
import time
import unittest

import numpy as np

from fast_device_use import relay, settle
from fast_device_use.observe import Frame

AWIN = {"serial": "S1", "bounds": {"x": 0, "y": 0, "width": 100, "height": 200}}
END_MS = 80          # 누름이 끝난 시각(조작 시작 기준)
TOL_MS = 70          # 스레드 깨어남 오차

# 「데이터 사용」 누름(multi 2회차): 전체 화면 전환이 859ms 에 프레임이 끊기고 흐름을 다시 띄웠다(restarts 2→3).
# 1.5초 뒤 화면과 15% 달랐다(전환 중 화면을 돌려줌).
DATA_USE_BROKEN = [157, 479, 581, 595, 614, 629, 644, 665, 683, 697, 719, 730, 750, 765, 783, 795, 819, 843, 859]

# 맞게 판정한 단계들. 고친 판도 같은 시각에 같은 화면을 돌려주어야 한다(느려지지 않음).
PASSED = {
    "search2_wifi": [80, 173, 193, 293, 312, 326, 342, 361, 374, 391, 410, 427, 442, 464, 478, 493, 509, 524, 558,
                     590, 624, 692],
    "multi1_connect": [253, 272, 722, 851, 876, 897, 911, 935, 948, 978, 995, 1014, 1030, 1047, 1060, 1080, 1100,
                       1117, 1134, 1151, 1164, 1189, 1207, 1230, 1252, 1267, 1289],
    "multi2_back": [344, 362, 402, 428, 447, 459, 477, 495, 511, 529, 548, 561, 578, 598, 616, 628, 644, 662, 684,
                    696, 717],
    # 진행 막대가 2초 넘게 차는 화면: 상한까지 기다려 changed_unsettled 가 맞다
    "multi1_data_use": [517, 623, 642, 654, 674, 687, 701, 720, 741, 771, 783, 801, 822, 840, 854, 878, 892, 915,
                        947, 957, 973, 988, 1010, 1032, 1055, 1066, 1088, 1107, 1125, 1156, 1172, 1188, 1207, 1222,
                        1241, 1258, 1272, 1292, 1305, 1322, 1338, 1356, 1372, 1386, 1407, 1424, 1442, 1454, 1475,
                        1496, 1508, 1521, 1542, 1558, 1571, 1588, 1606, 1624, 1640, 1655, 1674, 1691, 1708, 1724,
                        1740, 1753, 1771, 1789, 1808, 1824, 1841, 1857, 1873, 1893, 1906, 1923, 1942, 1957, 1974,
                        1989],
}


# 「연결」 누름(multi 4회차, 맞게 판정): 578ms 누름 물결, 708ms 부터 전체 화면 전환
CONNECT = [578, 708, 733, 748, 761, 778, 793, 813, 830, 847, 862, 879, 897, 912, 932, 949, 965, 985, 997, 1015, 1028,
           1049, 1065, 1078, 1098, 1116, 1143]


def frame(label: str, mono: float) -> Frame:
    return Frame(png=label.encode(), win=AWIN, scale=1.0, gray=np.zeros((1, 1)), mono=mono, fmt="png")


def expected(ms: list[int], timeout_ms: float) -> tuple[int, str, str]:
    """고정 정책: 마지막 움직임 뒤 QUIET_S 동안 조용하면 그 화면. 상한이 먼저 오면 changed_unsettled."""
    q = settle.QUIET_S * 1000
    deadline = END_MS + timeout_ms
    for i, t in enumerate(ms):
        nxt = ms[i + 1] if i + 1 < len(ms) else float("inf")
        if t + q <= deadline and nxt - t >= q:
            return round(max(t + q, END_MS)), f"m{t}", "changed"
        if nxt > deadline:
            return round(deadline), f"m{t}", "changed_unsettled"
    raise AssertionError("시각표가 비었습니다")


class Replay(unittest.TestCase):
    def setUp(self):
        self.r = r = relay.Relay(AWIN, mode="android_stream")  # 스레드는 띄우지 않고 상태만 직접 넣는다
        self.start = time.perf_counter()
        before = self.start - 1.0
        r.latest, r.latest_at, r.first_at = frame("before", before - r.lag), before, before - r.lag
        r.live_since, r.live_at, r.content_at = before - 2.0, before - 1.0, before

    def tearDown(self):
        self.r.close("시험 끝")

    def feed(self, script):
        """(ms, 'motion' | 'down' | 'up') 를 그 시각에 relay 에 넣는다. 'up' 은 새 흐름의 첫 프레임(직전과 다름)."""
        r, start = self.r, self.start

        def run():
            for ms, kind in script:
                time.sleep(max(0.0, start + ms / 1000 - time.perf_counter()))
                now = time.perf_counter()
                with r._cond:
                    if kind == "down":
                        r.live_since = r.live_at = float("inf")
                    elif kind == "bar":  # 상태 표시줄만 바뀐 프레임: 바뀜으로는 세지만 움직임에는 넣지 않는다(_publish)
                        r.changed_at = now
                        r.latest, r.latest_at = frame(f"bar{ms}", now - r.lag), now
                        r.seq += 1
                    else:
                        if kind == "up":
                            r.live_since, r.live_at = now - r.lag, now
                        r.motions.append(settle.Motion(at=now, major=True, area=0.5, bbox=(0, 0, 10, 10)))
                        r.content_at = r.changed_at = now
                        r.latest, r.latest_at = frame(f"{'up' if kind == 'up' else 'm'}{ms}", now - r.lag), now
                        r.seq += 1
                    r._cond.notify_all()

        t = threading.Thread(target=run, daemon=True)
        t.start()
        return t

    def settle_after_end(self, timeout=relay.SETTLE_MAX_S):
        time.sleep(max(0.0, self.start + END_MS / 1000 - time.perf_counter()))
        f, state = self.r.settled(self.start, self.start + END_MS / 1000, timeout)
        return f.png.decode() if f else None, state, round((time.perf_counter() - self.start) * 1000)

    def test_stream_outage_mid_transition_is_not_counted_as_quiet(self):
        """끊긴 동안은 조용한 시간이 아니다. 다시 이어진 흐름의 화면이 멈출 때까지 기다린다.

        고치기 전에는 859ms 화면을 859+350ms 무렵에 changed 로 돌려주었다(1.5초 뒤 화면과 15% 다름).
        """
        script = [(t, "motion") for t in DATA_USE_BROKEN] + [(875, "down"), (1500, "up")]
        self.feed(script)
        label, state, at = self.settle_after_end()
        self.assertEqual((label, state), ("up1500", "changed"))
        self.assertGreaterEqual(at, 1500 + settle.QUIET_S * 1000 - 5)
        self.assertLessEqual(at, 1500 + settle.QUIET_S * 1000 + TOL_MS)

    def test_outage_longer_than_the_cap_is_reported_unsettled(self):
        self.feed([(t, "motion") for t in DATA_USE_BROKEN] + [(875, "down")])
        label, state, at = self.settle_after_end(timeout=1.2)
        self.assertEqual(state, "changed_unsettled")
        self.assertLessEqual(at, END_MS + 1200 + TOL_MS)

    def test_change_without_motion_does_not_end_the_wait(self):
        """조작 뒤 움직임 없이 바뀜만 적힌 프레임(상태 표시줄 등)으로 끝내지 않는다. 뒤이은 전환이 멈출 때까지 기다린다.

        고치기 전에는 그 프레임을 0.64초 무렵 changed 로 돌려주었다(실기 multi 1회차, 1.5초 뒤 화면과 44% 다름).
        """
        self.feed([(20, "bar")] + [(t, "motion") for t in CONNECT])
        want_at, want_label, want_state = expected(CONNECT, relay.SETTLE_MAX_S * 1000)
        label, state, at = self.settle_after_end()
        self.assertEqual((label, state), (want_label, want_state))
        self.assertLessEqual(abs(at - want_at), TOL_MS, f"{at}ms, 기대 {want_at}ms")

    def _replay_passed(self, name):
        ms = PASSED[name]
        want_at, want_label, want_state = expected(ms, relay.SETTLE_MAX_S * 1000)
        self.feed([(t, "motion") for t in ms])
        label, state, at = self.settle_after_end()
        self.assertEqual((label, state), (want_label, want_state), name)
        self.assertLessEqual(abs(at - want_at), TOL_MS, f"{name}: {at}ms, 기대 {want_at}ms")


for _name in PASSED:
    setattr(Replay, f"test_passed_{_name}_is_not_slower",
            lambda self, n=_name: self._replay_passed(n))


if __name__ == "__main__":
    unittest.main()
