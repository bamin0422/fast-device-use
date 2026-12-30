"""성능 개선 시험: 적응형 멈춤 판정(settle.py), 상주 adb 셸 입력(android._input). 기기 없이 돈다."""
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from fast_device_use import android, relay, settle
from fast_device_use.observe import Frame

H, W = 320, 148


def ev(t, major=True, area=0.5, bbox=(0, 0, 148, 160)):
    return settle.Motion(t, major, area, bbox)


class Decide(unittest.TestCase):
    def setUp(self):
        for name, val in (("POLICY", "adaptive"), ("QUIET_S", 0.3), ("QUIET_MIN_S", 0.15), ("GAP_K", 3.0),
                          ("MINOR_HOLD_S", 1.0)):
            p = mock.patch.object(settle, name, val)
            p.start()
            self.addCleanup(p.stop)

    def test_dense_frames_shorten_the_quiet_window(self):
        events = [ev(0.1 + i / 60) for i in range(18)]
        self.assertAlmostEqual(settle.quiet_for([e.at for e in events]), 0.15, places=3)
        last = events[-1].at
        self.assertIsNone(settle.decide(events, last, last + 0.14)[0])
        self.assertEqual(settle.decide(events, last, last + 0.15)[0], "changed")

    def test_wide_gaps_keep_the_fixed_window(self):
        events = [ev(0.1), ev(0.2), ev(0.35)]  # 간격 0.15 × 3 = 0.45 → 상한 0.3
        self.assertEqual(settle.quiet_for([e.at for e in events]), 0.3)

    def test_single_frame_uses_the_fixed_window(self):
        self.assertEqual(settle.quiet_for([0.1]), 0.3)
        self.assertIsNone(settle.decide([ev(0.1)], 0.1, 0.39)[0])

    def test_fixed_policy_is_the_old_behaviour(self):
        events = [ev(0.1 + i / 60) for i in range(18)]
        last = events[-1].at
        self.assertIsNone(settle.decide(events, last, last + 0.2, policy="fixed")[0])
        self.assertEqual(settle.decide(events, last, last + 0.3, policy="fixed")[0], "changed")

    def test_small_motion_after_the_transition_falls_back_to_the_fixed_window(self):
        # 안전장치(기본): 로딩 표시가 이어지면 Q를 줄이지 않고 changed_moving 으로 일찍 끝내지도 않는다
        events = [ev(0.1 + i / 60) for i in range(18)]
        last_major = events[-1].at
        spin = [ev(last_major + 0.02 + i / 60, major=False, area=0.003, bbox=(70, 150, 78, 158)) for i in range(120)]
        now = last_major + 1.5
        seen = events + [s for s in spin if s.at <= now]
        state, info = settle.decide(seen, seen[-1].at, now)
        self.assertIsNone(state)
        self.assertEqual((info["quiet_s"], info["safe"]), (0.3, "minor_motion"))
        # 로딩이 끝나 새 프레임이 0.3초 오지 않으면 그때 멈춤
        self.assertEqual(settle.decide(seen, seen[-1].at, seen[-1].at + 0.3)[0], "changed")
        self.assertIsNone(settle.decide(seen, seen[-1].at, seen[-1].at + 0.2)[0])

    @mock.patch.object(settle, "SAFE", False)
    def test_small_motion_after_the_transition_ends_after_the_hold(self):
        events = [ev(0.1 + i / 60) for i in range(18)]
        last_major = events[-1].at
        spin = [ev(last_major + 0.02 + i / 60, major=False, area=0.003, bbox=(70, 150, 78, 158)) for i in range(120)]
        now = last_major + 0.5
        state, _ = settle.decide(events + [s for s in spin if s.at <= now], now, now)
        self.assertIsNone(state)  # 1초 안에 끝나는 로딩은 기다린다
        now = last_major + 1.0
        state, info = settle.decide(events + [s for s in spin if s.at <= now], now, now)
        self.assertEqual(state, "changed_moving")
        self.assertEqual(info["moving_bbox_grid"], (70, 150, 78, 158))

    def test_motion_classifies_small_and_wide_changes(self):
        a = np.full((H, W), 250, np.int16)
        b = a.copy()
        b[40:46, 20:21] = 20  # 커서
        self.assertFalse(settle.motion(a, b, 1.0).major)
        c = a.copy()
        c[:, 70:] = 30  # 화면 절반
        self.assertTrue(settle.motion(a, c, 1.0).major)
        d = a.copy()
        d[0, 0] = d[-1, -1] = 0  # 먼 곳의 점 두 개: 사각형은 넓지만 바뀐 칸이 적다
        self.assertFalse(settle.motion(a, d, 1.0).major)
        self.assertIsNone(settle.motion(a, a.copy(), 1.0))


class RelaySettle(unittest.TestCase):
    """Relay(android_stream) 에 프레임을 직접 넣어 _settled 를 본다."""

    def setUp(self):
        p = mock.patch.object(settle, "POLICY", "adaptive")
        p.start()
        self.addCleanup(p.stop)
        self.win = {"window_id": -1, "serial": "SIM", "title": "SIM",
                    "bounds": {"x": 0, "y": 0, "width": 1080, "height": 2340}}
        self.r = relay.Relay(self.win, mode="android_stream")

    def put(self, g, at):
        self.r._publish(Frame(png=b"", win=self.win, scale=1, gray=g, mono=at - self.r.lag, fmt="png",
                              size=(W * 4, H * 4)), None, at)

    @mock.patch.object(settle, "SAFE", False)
    def test_spinner_after_transition_returns_changed_moving_with_the_box(self):
        a = np.full((H, W), 250, np.int16)
        b = a.copy()
        b[:, :] = 120
        now = time.perf_counter()
        self.put(a, now - 3)
        start, end = now - 2.0, now - 1.9
        for i in range(10):  # 넓은 전환
            g = a.copy()
            g[:, : (i + 1) * 15] = 120
            self.put(g, now - 1.8 + i / 60)
        for i in range(130):  # 그 뒤 계속 도는 작은 표시(시각이 부르는 시점 뒤까지 이어짐)
            g = b.copy()
            g[150:158, 70 + i % 2:78] = 30
            self.put(g, now - 1.6 + i / 60)
        f, state = self.r._settled(start, end, 5.0)
        self.assertEqual(state, "changed_moving")
        self.assertIn("moving_bbox_grid", self.r.settle_info)

    def test_dense_transition_settles_before_the_fixed_window(self):
        a = np.full((H, W), 250, np.int16)
        now = time.perf_counter()
        self.put(a, now - 3)
        for i in range(10):
            g = a.copy()
            g[:, : (i + 1) * 15] = 120
            self.put(g, now - 0.17 + i / 60)  # 마지막 프레임이 0.02초 전
        t0 = time.perf_counter()
        f, state = self.r._settled(now - 1, now - 0.9, 5.0)
        waited = time.perf_counter() - t0
        self.assertEqual(state, "changed")
        self.assertLess(waited, 0.25)  # 고정 0.3초라면 0.28초쯤 기다린다
        self.assertEqual(self.r.settle_info["quiet_s"], 0.15)


@unittest.skipIf(sys.platform == "win32", "가짜 adb 가 sh 스크립트다. Windows 는 ShellAnyOS 가 본다")
class PersistentShell(unittest.TestCase):
    """가짜 adb: 인자가 `-s S1 shell` 뿐이면 sh 를 띄우고, PATH 의 가짜 input 이 인자를 기록한다."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        self.log = d / "log"
        (d / "bin").mkdir()
        inp = d / "bin" / "input"
        inp.write_text(f"#!/bin/sh\necho \"input $*\" >> '{self.log}'\n"
                       "[ \"$1\" = bad ] && { echo 'Error: bad'; exit 2; }\nexit 0\n")
        adb = d / "adb"
        adb.write_text(f"""#!/bin/sh
echo "adb $*" >> '{self.log}'
export PATH='{d / "bin"}':$PATH
if [ "$3" = shell ] && [ $# -eq 3 ]; then exec /bin/sh; fi
if [ "$3" = shell ]; then shift 3; exec /bin/sh -c "$*"; fi
exit 0
""")
        for f in (inp, adb):
            f.chmod(f.stat().st_mode | stat.S_IEXEC)
        for name, val in (("ADB", str(adb)), ("PERSIST", True)):
            p = mock.patch.object(android, name, val)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(android.close_shells)

    def lines(self, word):
        return [x for x in self.log.read_text().splitlines() if x.startswith(word)]

    def test_inputs_share_one_adb_process(self):
        android.tap("S1", 10.4, 20.6)
        android.press_key("S1", "back")
        android.swipe("S1", 1, 2, 3, 4, 100)
        self.assertEqual(self.lines("adb"), ["adb -s S1 shell"])
        self.assertEqual(self.lines("input"), ["input tap 10 21", "input keyevent 4", "input swipe 1 2 3 4 100"])

    def test_failed_command_raises_and_keeps_the_session(self):
        with self.assertRaises(android.AdbError):
            android._input("S1", "bad")
        android.tap("S1", 1, 1)
        self.assertEqual(self.lines("adb"), ["adb -s S1 shell"])

    def test_dead_session_is_reopened(self):
        android.tap("S1", 1, 1)
        android._SHELLS["S1"].p.kill()
        android._SHELLS["S1"].p.wait()
        android.tap("S1", 2, 2)
        self.assertEqual(self.lines("input")[-1], "input tap 2 2")
        self.assertEqual(len(self.lines("adb -s S1 shell")), 2)

    def test_hung_session_is_dropped_and_the_command_sent_once_by_a_new_process(self):
        android.tap("S1", 1, 1)
        sh = android._SHELLS["S1"]
        with mock.patch.object(sh, "run", side_effect=TimeoutError):
            android.tap("S1", 3, 3)
        self.assertNotIn("S1", android._SHELLS)
        self.assertIn("adb -s S1 shell input tap 3 3", self.lines("adb"))

    def test_disabled_uses_one_process_per_command(self):
        with mock.patch.object(android, "PERSIST", False):
            android.tap("S1", 1, 1)
            android.tap("S1", 2, 2)
        self.assertEqual(self.lines("adb"), ["adb -s S1 shell input tap 1 1", "adb -s S1 shell input tap 2 2"])


class ShellAnyOS(unittest.TestCase):
    """열어 둔 셸로 보낸 입력이 한 번만 나가는지 모든 OS 에서 본다(가짜 adb 는 Python)."""

    FAKE = """
import re, sys
log = open(sys.argv[1], "a")
for line in sys.stdin:
    cmd, mark = re.match(r"(.*) 2>&1; echo (\\S+)\\$\\?", line).groups()
    log.write(cmd + "\\n"); log.flush()
    if "hang" in cmd: continue
    print(mark + ("2" if "bad" in cmd else "0"), flush=True)
"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.log, fake = Path(tmp.name) / "log", Path(tmp.name) / "fake_adb.py"
        fake.write_text(self.FAKE, encoding="utf-8")
        real = subprocess.Popen
        self.single = mock.Mock()
        for t, n, v in ((android, "ADB", "adb"), (android, "PERSIST", True), (android, "_adb", self.single),
                        (android.subprocess, "Popen", lambda cmd, **k: real([sys.executable, str(fake), str(self.log)], **k))):
            p = mock.patch.object(t, n, v)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(android.close_shells)

    def test_each_input_is_sent_exactly_once(self):
        android.tap("S1", 1, 1)
        with self.assertRaises(android.AdbError):
            android._input("S1", "bad")
        android.tap("S1", 2, 2)
        self.assertEqual(self.log.read_text().splitlines(), ["input tap 1 1", "input bad", "input tap 2 2"])
        self.single.assert_not_called()  # 새 프로세스로 한 번 더 보내지 않았다

    def test_hang_times_out(self):
        with self.assertRaises(TimeoutError):
            android._Shell("S1").run("input hang", 0.3)


if __name__ == "__main__":
    unittest.main()
