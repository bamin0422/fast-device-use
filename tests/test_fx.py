"""조작 효과(커서·물결·창 빛)의 그림과 도우미 프로세스 동작. 화면에 아무것도 띄우지 않는다."""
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


class Paint(unittest.TestCase):
    def test_glow_lights_the_band_and_leaves_the_window_clear(self):
        g = P.Glow(300, 200, radius=8, k=1, seed=1)
        img = g.canvas(0.5)
        m = g.margin
        self.assertEqual(img.shape[:2], (200 + 2 * m, 300 + 2 * m))
        self.assertEqual(img[m + 100, m + 150, 3], 0)  # 창 가운데는 비어 있다(누름·글자를 가리지 않는다)
        self.assertGreater(img[m - 3:m + 1, m + 20:m + 280, 3].max(), 0.3)  # 창 경계 바로 바깥의 띠
        self.assertTrue((img[..., :3] <= img[..., 3:4] + 1e-6).all())  # 미리 곱한 값의 규칙

    def test_glow_strips_cover_only_the_edges(self):
        g = P.Glow(1920, 1080, radius=8, k=1)
        covered = sum(w * h for _, _, w, h in g.strips())
        self.assertLess(covered, 0.15 * g.cw * g.ch)  # 화면 전체가 아니라 네 변만 그린다

    def test_glow_light_moves_clockwise_at_an_uneven_pace(self):
        g = P.Glow(400, 300, seed=3)
        self.assertGreater(np.abs(g.canvas(0.0) - g.canvas(1.0)).max(), 0.1)  # 빛이 돈다
        steps = [(g.head(t + 0.1) - g.head(t)) % 1.0 for t in np.arange(0, 6, 0.1)]
        self.assertTrue(all(0 < s < 0.1 for s in steps))  # 늘 시계 방향으로
        self.assertGreater(max(steps) / min(steps), 1.2)  # 속도가 일정하지 않다

    def test_only_icon_blue_and_white(self):
        g = P.Glow(300, 200, seed=1)
        imgs = [g.canvas(0.7), P.Ripple(2, "glint", seed=4).render(0.2), P.cursor(2),
                P.motion_lines(2, 1, 0.3, 1.0)[0]]
        for img in imgs:
            a = img[..., 3]
            col = img[a > 0.2][:, :3] / a[a > 0.2][:, None]
            self.assertTrue((col[:, 2] >= col[:, 0] - 0.02).all())  # 파랑이 빨강보다 약하지 않다(보라·분홍 없음)
            self.assertTrue((col[:, 2] >= col[:, 1] - 0.02).all())

    def test_ripple_ends_in_time_and_reduce_motion_keeps_one_ring_still(self):
        self.assertLess(P.RIPPLE_LIFE, 0.7)  # 누른 자리의 글자는 0.7초 안에 다시 보인다
        for look in P.LOOKS:
            r = P.Ripple(look=look, seed=1)
            self.assertIsNone(r.render(P.RIPPLE_LIFE + 0.01))
        r = P.Ripple(reduce_motion=True)
        early, late = r.render(0.01), r.render(0.3)
        self.assertGreater(early[..., 3].max(), late[..., 3].max())  # 옅어진다
        c = r.size() // 2
        ring = lambda img: np.argmax(img[c, c:, 3])  # noqa: E731 - 물결 반지름(화소)
        self.assertEqual(ring(early), ring(late))  # 크기는 그대로
        self.assertIsNone(r.render(r.duration))

    def test_ripple_rings_spread_outward_in_layers(self):
        r = P.Ripple(seed=2)
        c = r.size() // 2
        row = r.render(0.3)[c, c:, 3]
        peaks = [i for i in range(1, len(row) - 1) if row[i] > 0.25 and row[i] >= row[i - 1] and row[i] > row[i + 1]]
        self.assertGreaterEqual(len(peaks), 2)  # 겹 물결
        first = lambda t: int(np.argmax(r.render(t)[c, c:, 3]))  # noqa: E731
        self.assertLess(first(0.05), first(0.2))  # 번져 나간다
        self.assertGreater(r.render(0.45)[..., 3].max(), 0.3)  # 사라지기 전까지 진하게 남는다

    def test_glint_brightens_one_side_of_the_ring(self):
        plain, glint = P.Ripple(look="icon", seed=5), P.Ripple(look="glint", seed=5)
        a, b = plain.render(0.2), glint.render(0.2)
        diff = np.abs(a - b)[..., 3]
        self.assertGreater(diff.max(), 0.3)  # 멈춘 장면에서도 보인다
        self.assertLess((diff > 0.1).mean(), 0.05)  # 고리 한쪽만

    def test_cursor_is_white_with_a_blue_edge_and_sharp_at_any_scale(self):
        for k in (1, 1.5, 2, 3):
            c = P.cursor(k)
            tip = int(round(P.CURSOR_TIP * k))
            self.assertEqual(c.shape[0], int(np.ceil(P.CURSOR_BOX * k)))
            body = c[..., 3] > 0.98
            col = c[body][:, :3]
            self.assertGreater(np.median(col), 0.95)  # 면은 흰색에 가깝다
            self.assertGreater(c[tip + int(4 * k), tip + int(3 * k), 3], 0.9)  # 끝 바로 아래가 몸통
            self.assertLess(c[tip - int(2 * k), tip - int(2 * k), 3], 0.2)     # 끝 바깥은 비어 있다
        # 윤곽이 매끈하다: 알파가 반쯤인 화소는 가장자리 한 줄뿐이다
        c = P.cursor(2)
        half = ((c[..., 3] > 0.3) & (c[..., 3] < 0.7)).sum()
        self.assertLess(half, 400)

    def test_motion_lines_trail_behind_the_cursor(self):
        img, ox, oy = P.motion_lines(1, 1.0, 0.0, 1.0)  # 오른쪽으로 움직인다
        n = img.shape[0]
        cx = int(-ox)
        a = img[..., 3]
        self.assertGreater(a[:, :cx].sum(), 20 * a[:, cx:].sum())  # 곡선은 뒤쪽(왼쪽)에 있다
        self.assertEqual(n, img.shape[1])
        faint, _, _ = P.motion_lines(1, 1.0, 0.0, 0.3)
        self.assertLess(faint[..., 3].max(), a.max())

    def test_bgra_order_and_fast_path_match(self):
        px = np.array([[[0.2, 0.4, 0.6, 0.8]]], np.float32)
        self.assertEqual(P.to_bgra8(px), bytes([153, 102, 51, 204]))
        g = P.Glow(200, 120, seed=2)
        raw = g.render_bgra(0.4)[0]
        self.assertEqual(len(raw), g.strips()[0][2] * g.strips()[0][3] * 4)
        part = g.render(0.4)[0]
        self.assertTrue((part[..., :3] <= part[..., 3:4] + 1e-6).all())


class FakeSurface:
    def __init__(self, log):
        self.log, self.shown, self.at, self.size = log, False, None, None

    def update(self, x, y, w, h, data):
        assert len(data) == w * h * 4
        if self.size not in (None, (w, h)):
            self.log.append(("resize", self))
        self.shown, self.at, self.size = True, (x, y), (w, h)
        self.log.append(("update", self, x, y, w, h))

    def move(self, x, y):
        self.at = (x, y)
        self.log.append(("move", self, x, y))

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

    def test_a_click_during_the_glide_rings_when_the_cursor_arrives(self):
        self.h.handle({"k": "move", "x": 10, "y": 10, "ms": 0})
        self.h.handle({"k": "move", "x": 300, "y": 200, "ms": 220})
        self.h.handle({"k": "click", "x": 300, "y": 200})  # 바로 도착한다(부르는 쪽은 기다리지 않는다)
        self.run_for(0.15)
        self.assertEqual(self.h.ripples, [])  # 커서가 가는 중에는 아직 그리지 않는다
        self.assertTrue(self.h.lines_surf.shown)  # 움직이는 동안 커서 뒤에 곡선을 그린다
        self.run_for(0.12)
        self.assertEqual(len(self.h.ripples), 1)
        self.assertEqual(self.h.ripples[0][1:3], [300, 200])
        self.run_for(1.0)
        self.assertEqual(self.h.ripples, [])  # 끝나면 지운다
        self.assertFalse(self.h.lines_surf.shown)
        self.assertEqual(len(self.h.pool), 1)  # 창은 다음 고리에 다시 쓴다
        self.assertFalse(any(e[0] == "resize" for e in self.b.log))  # 표시 창 크기는 그대로 둔다

    def test_cursor_tip_lands_on_the_point(self):
        self.h.handle({"k": "click", "x": 50, "y": 60})
        self.h.tick()
        self.assertEqual(self.h.cursor_surf.at, (50 - P.CURSOR_TIP, 60 - P.CURSOR_TIP))

    def test_glow_follows_the_window_hides_behind_others_and_turns_off(self):
        self.b.rects[7] = (100, 100, 400, 300)
        self.h.handle({"k": "frame", "wid": 7, "x0": 0, "y0": 0, "x1": 1, "y1": 1})
        self.run_for(0.3)
        strips = self.h.glow_surfs
        self.assertEqual(len(strips), 4)
        self.assertTrue(all(s.shown for s in strips))
        m = self.h.glow.margin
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

    def test_glow_is_drawn_twenty_times_a_second(self):
        self.b.rects[7] = (0, 0, 300, 200)
        self.h.handle({"k": "frame", "wid": 7})
        self.run_for(1.0)
        draws = sum(1 for e in self.b.log if e[0] == "update" and e[1] is self.h.glow_surfs[0])
        self.assertLessEqual(draws, fx_host.GLOW_FPS + 1)
        self.assertGreaterEqual(draws, fx_host.GLOW_FPS - 3)

    def test_glow_goes_off_when_the_window_closes_or_nobody_calls(self):
        self.b.rects[7] = (0, 0, 200, 200)
        self.h.handle({"k": "frame", "wid": 7})
        self.run_for(0.3)
        del self.b.rects[7]
        self.run_for(0.6)
        self.assertFalse(any(s.shown for s in self.h.glow_surfs))
        self.b.rects[8] = (0, 0, 200, 200)
        self.h.handle({"k": "frame", "wid": 8})
        self.run_for(fx_host.FRAME_TIMEOUT_S + 1, step=0.5)
        self.assertFalse(any(s.shown for s in self.h.glow_surfs))

    def test_reduce_motion_draws_the_glow_once_and_no_motion_lines(self):
        b = FakeBackend(reduce=True)
        h = fx_host.Host(b, clock=self.clock)
        b.rects[7] = (0, 0, 300, 200)
        h.handle({"k": "frame", "wid": 7})
        busy = [h.tick() for _ in range(10)]
        self.assertFalse(any(busy))  # 움직이는 것이 없으니 쉬게 한다
        self.assertEqual(sum(1 for e in b.log if e[0] == "update"), 4)
        h.handle({"k": "move", "x": 0, "y": 0, "ms": 0})
        h.handle({"k": "move", "x": 300, "y": 300, "ms": 220})
        for _ in range(5):
            self.clock.t += 1 / 30
            h.tick()
        self.assertIsNone(h.lines_surf)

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
            self.assertEqual(fx._command()[-1], "fx")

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
