"""작은 구역 변화 판정(engine.small_change, observe.diff). 화면 없이 축소 흑백 배열로 시험한다."""
import unittest

import numpy as np

from fast_device_use import engine, observe


def gray(*marks):
    """300x225 칸 흰 화면에 (x, y, w, h) 칸을 검게 칠한다."""
    g = np.full((225, 300), 255, dtype=np.int16)
    for x, y, w, h in marks:
        g[y:y + h, x:x + w] = 0
    return g


def frame(g):
    return observe.Frame(png=b"", win={"window_id": 1}, scale=1.0, gray=g)


CHAR = (100, 100, 4, 4)     # 글자 하나: 16칸(화면의 0.024%)
CARET = (50, 50, 1, 4)      # 1픽셀 커서: 4칸


class SmallChange(unittest.TestCase):
    def test_one_character_is_below_the_whole_screen_threshold(self):
        self.assertFalse(engine.changed(gray(), gray(CHAR)))  # 그래서 예전에는 놓쳤다

    def test_one_character_is_a_small_change(self):
        self.assertTrue(engine.small_change(gray(), gray(CHAR)))

    def test_caret_is_not_a_small_change(self):
        self.assertFalse(engine.small_change(gray(), gray(CARET)))

    def test_character_across_tile_corners_is_found(self):
        # 8칸 타일 넷에 4칸씩 걸친 글자(겹치지 않는 타일로 세면 어느 타일도 10칸이 안 된다)
        self.assertTrue(engine.small_change(gray(), gray((198, 150, 4, 4))))

    def test_busy_tile_is_left_out(self):
        busy = np.zeros(engine.tile_counts(gray(), gray()).shape, dtype=bool)
        busy[23:26, 23:26] = True  # 칸 (92~107, 92~107) 을 덮는 창들
        self.assertFalse(engine.small_change(gray(), gray(CHAR), busy))
        self.assertTrue(engine.small_change(gray(), gray(CHAR, (200, 150, 4, 4)), busy))


class ObserveDiff(unittest.TestCase):
    def test_small_change_is_reported_with_a_tight_box(self):
        d = observe.diff(frame(gray()), frame(gray(CHAR)))
        self.assertTrue(d["changed"])
        self.assertEqual(d["bbox"], [400, 400, 416, 416])  # 이미지 픽셀 = 칸 x 4

    def test_caret_alone_is_unchanged(self):
        self.assertFalse(observe.diff(frame(gray()), frame(gray(CARET)))["changed"])

    def test_change_in_busy_tile_is_unchanged_and_caret_does_not_widen_the_box(self):
        busy = np.zeros(engine.tile_counts(gray(), gray()).shape, dtype=bool)
        busy[23:26, 23:26] = True
        self.assertFalse(observe.diff(frame(gray()), frame(gray(CHAR)), busy)["changed"])
        d = observe.diff(frame(gray()), frame(gray(CHAR, CARET)))
        self.assertEqual(d["bbox"], [400, 400, 416, 416])

    def test_large_change_is_unaffected(self):
        d = observe.diff(frame(gray()), frame(gray((0, 0, 100, 100))))
        self.assertEqual(d["bbox"], [0, 0, 400, 400])


if __name__ == "__main__":
    unittest.main()
