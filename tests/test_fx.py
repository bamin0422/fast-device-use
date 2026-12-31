"""조작 효과(테두리·조명·커서)의 그림과 도우미 프로세스 동작. 화면에 아무것도 띄우지 않는다."""
import json
import os
import subprocess
import sys
import time
import types
import unittest
from unittest import mock

import numpy as np

from fast_device_use import fx, fx_host, fx_paint as P


def _unmul(px):
    """미리 곱한 RGBA → (RGB 0~255, 진하기)."""
    a = float(px[3])
    return (np.asarray(px[:3]) / max(a, 1e-6) * 255).round().astype(int), a


class Paint(unittest.TestCase):
    def test_default_colors_are_mint_and_bad_settings_fall_back(self):
        cols, shade = P.palette({})
        self.assertEqual([tuple(round(v * 255) for v in c) for c in cols],
                         [(0x08, 0xa7, 0xbf), (0x4f, 0xe3, 0xcf), (0xa5, 0xf0, 0xe2), (0x3a, 0xa8, 0xf0)])
        self.assertEqual(tuple(round(v * 255) for v in shade), (6, 40, 50))
        cols, shade = P.palette({"FAST_DEVICE_USE_FX_COLORS": "zz,1", "FAST_DEVICE_USE_FX_SHADE": "a,b"})
        self.assertEqual(len(cols), 4)
        self.assertEqual(tuple(round(v * 255) for v in shade), (6, 40, 50))
        cols, shade = P.palette({"FAST_DEVICE_USE_FX_COLORS": "#-1-1-1,#zzzzzz", "FAST_DEVICE_USE_FX_SHADE": "nan,40,50"})
        self.assertEqual(len(cols), 4)
        self.assertEqual(tuple(round(v * 255) for v in shade), (6, 40, 50))
        cols, shade = P.palette({"FAST_DEVICE_USE_FX_COLORS": "#ff0000, #0000ff", "FAST_DEVICE_USE_FX_SHADE": "0,0,0"})
        self.assertEqual(cols.tolist(), [[1, 0, 0], [0, 0, 1]])
        self.assertEqual(shade.tolist(), [0, 0, 0])

    def test_press_rises_quickly_holds_and_ends(self):
        self.assertEqual(P.press_level(0), 0)
        self.assertAlmostEqual(P.press_level(0.07), 0.5)
        self.assertEqual(P.press_level(0.5), 1)
        self.assertLess(P.press_level(1.0), 0.5)
        self.assertEqual(P.press_level(P.PRESS_S), 0)
        self.assertEqual(P.press_level(-1), 0)

    def test_border_glows_around_the_window_and_leaves_the_inside_clear(self):
        b = P.Border(300, 200, radius=8, k=1)
        img = b.canvas(0.0)
        m = b.margin
        self.assertLess(img[m + 100, m + 150, 3], 0.01)       # 창 가운데
        self.assertGreater(img[m + 100, m - 1, 3], 0.9)       # 창 왼쪽 가장자리 바로 바깥
        self.assertLess(img[0, 0, 3], 0.02)                   # 캔버스 모서리
        area = sum(w * h for (_, _, w, h) in b.strips())
        self.assertLess(area, b.cw * b.ch)                    # 가운데는 표시 창을 두지 않는다
        pressed = b.canvas(0.0, q=1.0)
        self.assertGreater(pressed[m + 100, m - 20, 3], img[m + 100, m - 20, 3])  # 누르면 넓게 번진다

    def test_border_colors_turn_clockwise_from_the_right(self):
        cols, _ = P.palette({})
        b = P.Border(300, 300, radius=8, k=1, colors=cols)
        m = b.margin
        img = b.canvas(0.0)
        right, _ = _unmul(img[m + 150, m + 301])
        below, _ = _unmul(img[m + 301, m + 150])
        self.assertLess(np.abs(right - cols[0] * 255).max(), 12)   # +x 가 첫 색
        self.assertLess(np.abs(below - cols[1] * 255).max(), 12)   # 시계 방향으로 둘째 색
        quarter = (np.pi / 2) / P.BORDER_TURN                      # 1/4 바퀴 돈 뒤
        below2, _ = _unmul(b.canvas(quarter)[m + 301, m + 150])
        self.assertLess(np.abs(below2 - cols[0] * 255).max(), 12)
        slow = P.Border(300, 300, k=1, reduce_motion=True)
        self.assertAlmostEqual(slow.turn(1.0), P.BORDER_TURN * P.REDUCE_TURN)

    def test_border_bgra_bytes_match_and_opacity_scales(self):
        b = P.Border(120, 80, k=2)
        raw = b.render_bgra(0.3, 0.5)
        for (_, _, w, h), part, data in zip(b.strips(), b.render(0.3, 0.5), raw):
            self.assertEqual(len(data), w * h * 4)
            bgra = np.frombuffer(data, np.uint8).reshape(h, w, 4)
            self.assertTrue(np.array_equal(bgra[..., [2, 1, 0, 3]], np.round(part * 255).astype(np.uint8)))
            self.assertTrue((bgra[..., :3].max(-1) <= bgra[..., 3]).all())  # 미리 곱했다
        half = b.render(0.3, 0.5, opacity=0.5)
        full = b.render(0.3, 0.5)
        self.assertAlmostEqual(float(half[0][..., 3].max()), float(full[0][..., 3].max()) / 2, delta=0.02)

    def test_spot_is_clear_around_the_light_and_dark_outside(self):
        s = P.Spot(k=1)
        img = s.patch(0.0, 0.0)
        c = s.half
        self.assertEqual(img.shape[0], s.size())
        self.assertLess(img[c, c, 3], 0.001)                        # 빛 가운데는 그대로
        self.assertAlmostEqual(float(img[0, c, 3]), s.shade_alpha(0), places=2)  # 가장자리는 바깥 띠와 같은 진하기
        self.assertAlmostEqual(float(img[0, 0, 3]), s.shade_alpha(0), places=2)
        rgb, _ = _unmul(img[0, 0])
        self.assertEqual(rgb.tolist(), [6, 40, 50])
        self.assertIs(s.patch(1.0, 0.0), img)                       # 누르지 않으면 다시 그리지 않는다

    def test_press_darkens_more_shrinks_the_light_and_draws_a_ring(self):
        s = P.Spot(k=1)
        self.assertGreater(s.shade_alpha(1), s.shade_alpha(0))
        self.assertEqual(s.radius(1), P.SPOT_R - P.SPOT_PRESS_R)
        img = s.patch(0.0, 1.0)
        c, R = s.half, int(s.radius(1))
        self.assertGreater(img[c, c + R, 3], 0.6)                   # 고리
        self.assertLess(img[c, c + R // 2, 3], 0.3)                 # 고리 안은 밝다
        rgb, _ = _unmul(img[c, c + R])
        self.assertLess(np.abs(rgb - P.palette({})[0][0] * 255).max(), 25)  # 오른쪽은 첫 색
        self.assertEqual(P.Spot(k=1, reduce_motion=True).radius(1), P.SPOT_R)

    def test_cursor_is_black_with_a_white_edge_and_tip_at_the_point(self):
        for k in (1, 2):
            img = P.cursor(k)
            t = P.CURSOR_TIP * k
            self.assertEqual(img.shape[0], int(np.ceil(P.CURSOR_BOX * k)))
            inside = img[int(t + 12 * k), int(t + 3 * k)]
            self.assertGreater(inside[3], 0.99)
            self.assertLess(inside[:3].max(), 0.05)                 # 검은 몸통
            edge = img[int(t + 10 * k), int(t - 1 * k)]
            self.assertGreater(edge[:3].min(), 0.8)                 # 흰 테두리
            self.assertLess(img[0, -1, 3], 0.01)
        small = P.cursor(1, 1 - P.CURSOR_PRESS)
        self.assertLess(small[..., 3].sum(), P.cursor(1)[..., 3].sum())

    def test_pixel_is_premultiplied_bgra(self):
        self.assertEqual(P.pixel((1, 0, 0), 1.0), 0xFFFF0000)
        self.assertEqual(P.pixel((0, 0, 1), 0.5), (128 << 24) | 128)
        self.assertEqual(P.pixel((1, 1, 1), 0), 0)


class FakeSurface:
    def __init__(self, log):
        self.log, self.shown, self.at, self.size, self.px = log, False, None, None, None

    def update(self, x, y, w, h, data):
        assert len(data) == w * h * 4
        if self.size not in (None, (w, h)):
            self.log.append(("resize", self))
        self.shown, self.at, self.size, self.px = True, (x, y), (w, h), None
        self.log.append(("update", self, x, y, w, h))

    def fill(self, x, y, w, h, pixel):
        if w <= 0 or h <= 0:
            self.shown = False
        else:
            self.shown, self.at, self.size, self.px = True, (x, y), (w, h), pixel
        self.log.append(("fill", self, x, y, w, h, pixel))

    def move(self, x, y):
        self.at = (x, y)
        self.log.append(("move", self, x, y))

    def raise_top(self):
        self.log.append(("raise", self))

    def hide(self):
        self.shown = False

    def close(self):
        self.shown = False


class FakeBackend:
    def __init__(self, reduce=False):
        self.reduce, self.log, self.surfaces = reduce, [], []
        self.rects, self.front = {}, True

    def scale(self):
        return 1.0

    def reduce_motion(self):
        return self.reduce

    def radius(self):
        return 8.0

    def surface(self):
        s = FakeSurface(self.log)
        self.surfaces.append(s)
        return s

    def window_rect(self, wid):
        return self.rects.get(wid)

    def is_front(self, wid):
        return self.front

    def pump(self):
        pass

    def alive(self):
        return True


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class Host(unittest.TestCase):
    def setUp(self):
        self.b, self.clock = FakeBackend(), Clock()
        self.h = fx_host.Host(self.b, clock=self.clock)

    def run_for(self, secs, step=1 / 30):
        end = self.clock.t + secs
        while self.clock.t < end:
            self.clock.t += step
            self.h.tick()

    def test_a_click_during_the_glide_presses_when_the_cursor_arrives(self):
        self.h.handle({"k": "move", "x": 10, "y": 10, "ms": 0})
        self.h.handle({"k": "move", "x": 300, "y": 200, "ms": 220})
        self.h.handle({"k": "click", "x": 300, "y": 200})  # 바로 돌아온다(부르는 쪽은 기다리지 않는다)
        self.run_for(0.15)
        self.assertIsNone(self.h.press_at)  # 커서가 가는 중에는 아직 누르지 않는다
        self.run_for(0.12)
        self.assertIsNotNone(self.h.press_at)
        self.assertGreater(self.h.press(self.clock.t), 0)
        self.run_for(P.PRESS_S + 0.1)
        self.assertEqual(self.h.press(self.clock.t), 0)  # 누름 효과는 끝난다
        self.assertEqual(self.h.cursor_key, 0)            # 커서도 원래 크기로 돌아온다

    def test_cursor_tip_lands_on_the_point(self):
        self.h.handle({"k": "click", "x": 50, "y": 60})
        self.h.tick()
        self.assertEqual(self.h.cursor_surf.at, (50 - P.CURSOR_TIP, 60 - P.CURSOR_TIP))

    def test_border_follows_the_window_hides_behind_others_and_turns_off(self):
        self.b.rects[7] = (100, 100, 400, 300)
        self.h.handle({"k": "frame", "wid": 7, "x0": 0, "y0": 0, "x1": 1, "y1": 1})
        self.run_for(0.3)
        strips = self.h.border_surfs
        self.assertEqual(len(strips), 4)
        self.assertTrue(all(s.shown for s in strips))
        m = self.h.border.margin
        self.assertEqual(strips[0].at, (100 - m, 100 - m))
        self.b.rects[7] = (150, 120, 400, 300)  # 창이 움직였다
        self.run_for(0.2)
        self.assertEqual(strips[0].at, (150 - m, 120 - m))
        self.b.front = False  # 다른 창이 앞으로 왔다
        self.run_for(0.5)
        self.assertFalse(any(s.shown for s in strips))
        self.b.front = True
        self.run_for(0.3)
        self.assertTrue(all(s.shown for s in strips))
        self.h.handle({"k": "unframe", "after": 1.0})
        self.run_for(0.5)
        self.assertTrue(all(s.shown for s in strips))  # 이어지는 act 사이에 깜박이지 않게 남겨 둔다
        self.run_for(1.0)
        self.assertFalse(any(s.shown for s in strips))

    def test_border_is_drawn_at_its_own_rate(self):
        self.b.rects[7] = (0, 0, 300, 200)
        self.h.handle({"k": "frame", "wid": 7})
        self.run_for(1.0)
        draws = sum(1 for e in self.b.log if e[0] == "update" and e[1] is self.h.border_surfs[0])
        self.assertLessEqual(draws, fx_host.GLOW_FPS + 1)
        self.assertGreaterEqual(draws, fx_host.GLOW_FPS - 3)

    def test_border_goes_off_when_the_window_closes_or_nobody_calls(self):
        self.b.rects[7] = (0, 0, 200, 200)
        self.h.handle({"k": "frame", "wid": 7})
        self.run_for(0.3)
        del self.b.rects[7]
        self.run_for(0.6)
        self.assertFalse(any(s.shown for s in self.h.border_surfs))
        self.b.rects[8] = (0, 0, 200, 200)
        self.h.handle({"k": "frame", "wid": 8})
        self.run_for(fx_host.FRAME_TIMEOUT_S + 1, step=0.5)
        self.assertFalse(any(s.shown for s in self.h.border_surfs))
        self.assertFalse(any(s.shown for s in [self.h.spot_surf, *self.h.band_surfs]))

    def test_spot_stays_inside_the_window_and_darkens_the_rest(self):
        self.b.rects[7] = (100, 100, 600, 400)
        self.h.handle({"k": "frame", "wid": 7})
        self.h.handle({"k": "click", "x": 130, "y": 140})  # 창 왼쪽 위 가까이
        self.run_for(0.4)
        sx, sy = self.h.spot_surf.at
        sw, sh = self.h.spot_surf.size
        self.assertGreaterEqual(sx, 100)
        self.assertGreaterEqual(sy, 100)
        self.assertLessEqual(sx + sw, 700)
        self.assertLessEqual(sy + sh, 500)
        bands = [s for s in self.h.band_surfs if s.shown]
        self.assertTrue(bands)
        covered = sw * sh + sum(s.size[0] * s.size[1] for s in bands)
        self.assertEqual(covered, 600 * 400)                   # 빛 정사각과 띠가 창을 겹치지 않게 덮는다
        for s in bands:
            self.assertEqual(s.px >> 24, round(P.Spot.shade_alpha(self.h.press(self.clock.t)) * 255))

    def test_light_trails_the_cursor_and_unchanged_spot_is_not_redrawn(self):
        self.b.rects[7] = (0, 0, 800, 600)
        self.h.handle({"k": "frame", "wid": 7})
        self.h.handle({"k": "move", "x": 100, "y": 100, "ms": 0})
        self.run_for(0.5)
        self.h.handle({"k": "move", "x": 600, "y": 100, "ms": 0})
        self.run_for(0.05)
        self.assertLess(self.h.light[0], 400)                   # 빛은 늦게 따라온다
        self.run_for(1.0)
        self.assertEqual(self.h.light, (600, 100))
        n = len(self.b.log)
        self.run_for(0.5)
        spot_draws = [e for e in self.b.log[n:] if e[1] is self.h.spot_surf or e[1] in self.h.band_surfs]
        self.assertEqual(spot_draws, [])

    def test_reduce_motion_draws_the_border_once(self):
        b = FakeBackend(reduce=True)
        h = fx_host.Host(b, clock=self.clock)
        b.rects[7] = (0, 0, 300, 200)
        h.handle({"k": "frame", "wid": 7})
        busy = [h.tick() for _ in range(10)]
        self.assertFalse(any(busy))  # 움직이는 것이 없으니 쉬게 한다
        self.assertEqual(sum(1 for e in b.log if e[0] == "update" and e[1] in h.border_surfs), 4)

    def test_ring_keeps_turning_while_the_press_is_held(self):
        self.b.rects[7] = (0, 0, 800, 600)
        self.h.handle({"k": "frame", "wid": 7})
        self.h.handle({"k": "click", "x": 400, "y": 300})
        self.run_for(0.3)  # 빛이 커서에 닿고 누름 세기가 1 이 된다
        n = len(self.b.log)
        self.run_for(0.2)
        self.assertTrue(any(e[0] == "update" and e[1] is self.h.spot_surf for e in self.b.log[n:]))

    def test_cursor_stays_above_the_border_and_light(self):
        self.b.rects[7] = (0, 0, 400, 300)
        self.h.handle({"k": "frame", "wid": 7})
        self.h.handle({"k": "click", "x": 100, "y": 100})
        self.run_for(0.3)
        last_draw = max(i for i, e in enumerate(self.b.log)
                        if e[0] in ("update", "fill") and e[1] is not self.h.cursor_surf)
        raised = [i for i, e in enumerate(self.b.log) if e[0] == "raise" and e[1] is self.h.cursor_surf]
        self.assertTrue(raised and raised[-1] > last_draw)

    def test_bad_numbers_in_a_command_do_not_stop_the_helper(self):
        for m in ({"k": "move", "x": "a", "y": None, "ms": None}, {"k": "click", "x": float("nan"), "y": 1},
                  {"k": "frame", "wid": "x", "x0": "1", "y0": 0, "x1": float("inf"), "y1": 5},
                  {"k": "unframe", "after": "soon"}):
            self.assertTrue(self.h.handle(m))
            self.h.tick()

    def test_huge_or_odd_window_numbers_are_clipped(self):
        # 틀린 좌표로 큰 그림을 만들어 메모리를 다 쓰지 않는다. 32비트 밖 창 번호는 쓰지 않는다
        self.h.handle({"k": "frame", "wid": 2**70, "x0": -1e12, "y0": 0, "x1": 1e12, "y1": 1e9})
        self.assertEqual(self.h.wid, 0)
        x, y, w, h = self.h.rect
        self.assertEqual((x, y), (-fx_host.MAX_COORD, 0))
        self.assertLessEqual(max(w, h), fx_host.MAX_SIDE)
        self.h.handle({"k": "frame", "wid": -5, "x0": 10, "y0": 10, "x1": 5, "y1": 50})  # 뒤집힌 사각형은 버린다
        self.assertEqual(self.h.wid, 0)
        self.assertEqual(self.h.rect, (x, y, w, h))

    def test_mac_only_commands_are_ignored_and_quit_stops(self):
        for m in ({"k": "focus", "x0": 0, "y0": 0, "x1": 5, "y1": 5}, {"k": "unfocus"}, {"k": "step", "text": "a"}):
            self.assertTrue(self.h.handle(m))
        self.assertEqual(self.b.surfaces, [])
        self.assertFalse(self.h.handle({"k": "quit"}))

    def test_idle_cursor_hides(self):
        self.h.handle({"k": "click", "x": 5, "y": 5})
        self.run_for(fx_host.IDLE_HIDE_S + 0.5, step=0.25)
        self.assertFalse(self.h.cursor_surf.shown)


class Sender(unittest.TestCase):
    """조작하는 프로세스 쪽: 한 줄을 넣고 곧바로 돌아가며, 도우미가 없거나 멈추거나 실패해도 조작은 그대로 된다."""

    def setUp(self):
        self.addCleanup(self.reset)
        self.reset()

    def reset(self):
        fx.stop()
        fx.flush()
        if fx._proc is not None and fx._proc.poll() is None:
            fx._proc.kill()
        fx._proc = None
        fx._dead = False
        fx._restarts = 0

    def helper(self, code: str):
        return mock.patch.object(fx, "_command", return_value=[sys.executable, "-c", code])

    def test_send_does_not_wait_for_a_stuck_helper(self):
        # 읽지 않고 멈춰 있는 도우미: 파이프가 차도 send 는 기다리지 않는다
        with self.helper("import time; time.sleep(30)"), mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "1"}):
            t0 = time.perf_counter()
            for i in range(3000):
                fx.click(i, i)
            took = time.perf_counter() - t0
        self.assertLess(took, 0.5)

    def test_a_helper_that_cannot_draw_is_not_started_again(self):
        with self.helper(f"import sys; sys.stdin.readline(); sys.exit({fx.UNSUPPORTED})"), \
                mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "1"}):
            fx.move(1, 1)
            deadline = time.monotonic() + 10
            while fx._proc is None or fx._proc.poll() is None:  # 도우미가 끝나기를 기다린다
                if time.monotonic() > deadline:
                    self.fail("도우미가 끝나지 않았다")
                time.sleep(0.02)
            fx.move(2, 2)
            fx.flush()
            time.sleep(0.2)
            self.assertTrue(fx._dead)
            self.assertFalse(fx.enabled())
            fx.move(3, 3)  # 이후 명령은 버린다(조작은 그대로 된다)

    def test_off_with_zero_starts_nothing(self):
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "0"}), mock.patch("subprocess.Popen") as popen:
            fx.move(1, 1)
            fx.click(1, 1)
            fx.flush()
        popen.assert_not_called()

    def test_wayland_and_missing_display_have_no_helper(self):
        with mock.patch.object(fx.sys, "platform", "linux"), \
                mock.patch.dict(os.environ, {"XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"}):
            self.assertIsNone(fx._command())
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_SESSION_TYPE")}
        with mock.patch.object(fx.sys, "platform", "linux"), mock.patch.dict(os.environ, env, clear=True):
            self.assertIsNone(fx._command())
        with mock.patch.object(fx.sys, "platform", "linux"), \
                mock.patch.dict(os.environ, {**env, "DISPLAY": ":0"}, clear=True):
            cmd = fx._command()
            self.assertEqual(cmd[-1], "fx")
            self.assertIn("-P", cmd[:cmd.index("-m")])  # 현재 폴더의 같은 이름 패키지가 대신 실행되지 않게

    def test_helper_entry_answers_probe(self):
        # 그릴 수 있든 없든 --probe 는 JSON 한 줄로 답한다(macOS 는 scu_fx 가 그리므로 못 한다고 답한다)
        r = subprocess.run([sys.executable, "-m", "fast_device_use", "fx", "--probe"], capture_output=True, text=True,
                           timeout=60, env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})
        info = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertIn("ok", info)
        self.assertEqual(r.returncode, 0 if info["ok"] else fx_host.UNSUPPORTED)


class X11Backend(unittest.TestCase):
    """X11 표시 창은 합성기가 없으면 만들지 않는다(검은 상자 방지)."""

    def fake_xlib(self, owner):
        X = types.SimpleNamespace(NONE=0, TrueColor=4, AllocNone=0, AnyPropertyType=0, IsViewable=2)
        xlib = types.ModuleType("Xlib")
        xlib.X = X
        xlib.error = types.SimpleNamespace(XError=Exception)
        disp = types.SimpleNamespace(
            has_extension=lambda name: True, intern_atom=lambda name: name, get_default_screen=lambda: 0,
            get_selection_owner=lambda atom: owner,
            screen=lambda: types.SimpleNamespace(
                root=types.SimpleNamespace(create_colormap=lambda v, a: "cmap"),
                allowed_depths=[types.SimpleNamespace(depth=32, visuals=[types.SimpleNamespace(
                    visual_class=4, visual_id=99)])]))
        xlib.display = types.SimpleNamespace(Display=lambda: disp)
        ext = types.ModuleType("Xlib.ext")
        ext.shape = types.SimpleNamespace()
        xlib.ext = ext
        return {"Xlib": xlib, "Xlib.ext": ext, "Xlib.ext.shape": ext.shape}

    def test_no_compositor_means_no_windows(self):
        from fast_device_use import fx_x11
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "XDG_SESSION_TYPE")}
        with mock.patch.dict(sys.modules, self.fake_xlib(owner=0)), mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(fx_host.Unsupported):
                fx_x11.Backend()
        with mock.patch.dict(sys.modules, self.fake_xlib(owner=types.SimpleNamespace(id=5))), \
                mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(fx_x11.Backend().visual, 99)

    def test_wayland_session_is_refused(self):
        from fast_device_use import fx_x11
        with mock.patch.dict(os.environ, {"XDG_SESSION_TYPE": "wayland"}), self.assertRaises(fx_host.Unsupported):
            fx_x11.Backend()


if __name__ == "__main__":
    unittest.main()
