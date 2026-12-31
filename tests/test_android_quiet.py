"""멈춘 화면 뒤에도 프레임이 계속 올 때의 멈춤 판정(relay.content_at, settle.status_bar_only).

실기 기록(SM-S901N 설정, 5회씩): fdu 40단계 중 28단계가 2초 상한(changed_unsettled)까지 기다렸고, 그중 다수는
1.5초 뒤 화면과 차이가 0이었다. 화면이 멈춘 뒤에도 프레임이 계속 오면 마지막 프레임 시각으로 세는 조용한 시간이
끝나지 않는다. 가짜 adb·디코더로 그 흐름을 만든다.
"""
import json
import sys
import time
import unittest

from PIL import Image

import test_relay as tr
from fast_device_use import relay, settle


def frame(color, seq, bar=None):
    """80x160 원시 프레임. bar 를 주면 맨 위 4줄(상태 표시줄)만 그 색으로 칠한다."""
    img = Image.new("RGB", (80, 160), color)
    if bar:
        img.paste(Image.new("RGB", (80, 4), bar), (0, 0))
    body = img.convert("RGBA").tobytes("raw", "BGRA")
    return json.dumps({"seq": seq, "w": 80, "h": 160, "len": len(body)}).encode() + b"\n" + body


class StatusBar(unittest.TestCase):
    def test_change_inside_the_top_band_is_status_bar_only(self):
        m = settle.Motion(0.0, False, 0.01, (10, 0, 30, 2))
        self.assertTrue(settle.status_bar_only(m, (100, 50)))

    def test_change_reaching_below_the_band_is_content(self):
        m = settle.Motion(0.0, True, 0.2, (0, 0, 50, 30))
        self.assertFalse(settle.status_bar_only(m, (100, 50)))


@unittest.skipIf(sys.platform == "win32", "가짜 adb·디코더를 셸 스크립트로 띄운다")
class FramesAfterTheScreenStopped(tr.AndroidStream):
    """AndroidStream 의 가짜 adb·디코더 준비만 빌려 쓴다(그 시험들은 test_relay 에서 돈다)."""

    def run_timeline(self, tail: bytes):
        """첫 화면(green) → 0.2초 뒤 다음 화면(white) → 0.05초마다 tail 프레임을 5초 동안."""
        (self.dir / "next").write_bytes(frame("white", 2))
        (self.dir / "tail").write_bytes(tail)
        self.decoder(f"cat '{self.dir / 'f1'}'\nsleep 0.2\ncat '{self.dir / 'next'}'\n"
                     f"i=0; while [ $i -lt 100 ]; do sleep 0.05; cat '{self.dir / 'tail'}'; i=$((i+1)); done\n"
                     "while read -r line; do :; done\n")
        r, _ = relay.use(tr.AWIN)
        r.current(float("-inf"))
        start = relay.begin_action(tr.AWIN)
        end = relay.note_action(tr.AWIN)
        t = time.perf_counter()
        f, state = r.settled(start, end, 2.0)
        return f, state, time.perf_counter() - t

    def test_repeated_identical_frames_do_not_keep_it_moving(self):
        f, state, took = self.run_timeline(frame("white", 3))
        self.assertEqual(state, "changed")
        self.assertEqual(tr.color_of(f), (255, 255, 255))
        self.assertLess(took, 1.2)  # 고치기 전에는 2초 상한(changed_unsettled)

    def test_status_bar_ticks_do_not_keep_it_moving(self):
        bars = b"".join(frame("white", 3 + i, bar="black" if i % 2 else "red") for i in range(2))
        f, state, took = self.run_timeline(bars)
        self.assertEqual(state, "changed")
        self.assertLess(took, 1.2)

    def test_content_that_keeps_changing_still_waits(self):
        moving = b"".join(frame(c, 3 + i) for i, c in enumerate(("gray", "white")))
        f, state, took = self.run_timeline(moving)
        self.assertEqual(state, "changed_unsettled")


for _name in dir(tr.AndroidStream):
    if _name.startswith("test_"):
        setattr(FramesAfterTheScreenStopped, _name, None)


if __name__ == "__main__":
    unittest.main()
