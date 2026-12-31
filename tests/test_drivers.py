"""플랫폼 드라이버 시험. 실제 입력·캡처는 하지 않는다(창 목록과 이벤트 전송을 가짜로 바꾼다)."""
import importlib
import io
import sys
import tempfile
import types
import unittest
__import__("os").environ["FAST_DEVICE_USE_FX"] = "0"  # macOS 기본 켬인 조작 효과 창을 시험 중 띄우지 않는다(FxEffects 가 따로 켠다)
from pathlib import Path
from unittest import mock

from PIL import Image

WIN = {"window_id": 7, "pid": 3, "app_name": "Editor", "title": "doc",
       "bounds": {"x": 0.0, "y": 0.0, "width": 400.0, "height": 300.0}}


def fake_backend():
    b = types.ModuleType("backend")
    b.windows = mock.Mock(return_value=[dict(WIN)])
    b.capture = mock.Mock(return_value=(Image.new("RGB", (800, 600)), "doc"))
    b.active_window = mock.Mock(return_value=7)
    b.activate = mock.Mock()
    b.is_top = mock.Mock(return_value=True)
    return b


class PcDriver(unittest.TestCase):
    def setUp(self):
        self.backend = fake_backend()
        name = "fast_device_use._win32" if sys.platform == "win32" else "fast_device_use._x11"
        sys.modules.pop("fast_device_use.driver_pc", None)
        self.pynput = types.ModuleType("pynput")
        self.pynput.mouse, self.pynput.keyboard = mock.MagicMock(), mock.MagicMock()
        patches = [mock.patch.dict(sys.modules, {name: self.backend, "pynput": self.pynput,
                                                 "pynput.mouse": self.pynput.mouse,
                                                 "pynput.keyboard": self.pynput.keyboard})]
        import fast_device_use
        patches.append(mock.patch.object(fast_device_use, name.rsplit(".", 1)[1], self.backend, create=True))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.d = importlib.import_module("fast_device_use.driver_pc")

    def test_windows_capture_and_title(self):
        self.assertEqual(self.d.list_windows(devices=False)[0]["z_index"], 0)
        self.assertEqual(self.d.window_title(7), "doc")
        self.assertTrue(self.d.available())
        with tempfile.TemporaryDirectory() as tmp:
            out = str(Path(tmp) / "a.png")
            self.d.window_screenshot(3, 7, out, max_dim=400)
            self.assertEqual(Image.open(out).size, (400, 300))
            self.backend.capture.side_effect = OSError("closed")
            with self.assertRaises(self.d.DriverError):
                self.d.window_screenshot(3, 7, out)

    def test_window_title_asks_only_that_window(self):
        self.backend.title_of = mock.Mock(return_value="one")
        self.assertEqual(self.d.window_title(7), "one")
        self.backend.title_of.assert_called_once_with(7)
        self.backend.windows.assert_not_called()

    def test_input(self):
        self.d.click_screen_point(WIN, 5, 5)
        self.d.type_text(WIN, "ab")
        self.d.press_key(WIN, "l", ["cmd"])
        self.d.scroll(WIN, "down")
        self.pynput.mouse.Controller.return_value.click.assert_called_once()
        self.pynput.mouse.Controller.return_value.scroll.assert_called_once_with(0, -3)
        self.assertEqual(self.pynput.keyboard.Controller.return_value.type.call_count, 2)
        with self.assertRaises(self.d.DriverError):
            self.d.press_key(WIN, "f13")

    def test_covered_or_unfocused_window_gets_no_input(self):
        self.backend.is_top.return_value = False
        with self.assertRaises(self.d.DriverError):
            self.d.click_screen_point(WIN, 5, 5)
        self.backend.active_window.return_value = 99
        with mock.patch.object(self.d.time, "time", side_effect=[0, 2]), self.assertRaises(self.d.DriverError):
            self.d.type_text(WIN, "a")


@unittest.skipUnless(sys.platform == "darwin", "macOS 전용")
class MacDriver(unittest.TestCase):
    def setUp(self):
        from fast_device_use import driver_mac
        self.d = driver_mac
        self.post = self.patch("_post")
        self.patch("activate", return_value=True)
        self.patch("frontmost_pid", return_value=3)
        self.pid_at = self.patch("pid_at", return_value=3)

    def patch(self, name, **kw):
        p = mock.patch.object(self.d, name, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def test_input_posts_events(self):
        self.d.click_screen_point(WIN, 5, 5, glide_ms=0)
        clicks = self.post.call_count
        self.d.type_text(WIN, "한a")
        self.d.press_key(WIN, "return")
        self.d.scroll(WIN, "up")
        self.assertEqual((clicks, self.post.call_count - clicks), (3, 7))

    def test_shortcut_does_not_leave_cmd_held_for_typing(self):
        # cmd+L 뒤 시스템 상태에 cmd 가 남으면 이어서 친 글자가 cmd+글자 단축키가 되어 사라진다(Safari 주소창)
        Q = self.d.Quartz
        with mock.patch.object(Q, "CGEventSetFlags", wraps=Q.CGEventSetFlags) as set_flags:
            self.d.press_key(WIN, "l", ["cmd"])
            after_shortcut = self.post.call_args_list[-1].args[0]
            self.assertEqual(Q.CGEventGetType(after_shortcut), Q.kCGEventFlagsChanged)
            self.assertEqual(Q.CGEventGetFlags(after_shortcut) & Q.kCGEventFlagMaskCommand, 0)
            set_flags.reset_mock()
            self.d.type_text(WIN, "오늘")
        self.assertEqual([c.args[1] for c in set_flags.call_args_list], [0] * 4)

    def test_covered_point_and_unknown_key_send_nothing(self):
        self.pid_at.return_value = 99
        with self.assertRaises(self.d.DriverError):
            self.d.click_screen_point(WIN, 5, 5)
        with self.assertRaises(self.d.DriverError):
            self.d.press_key(WIN, "f13")
        self.post.assert_not_called()

    def test_screenshot_is_shrunk_and_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = str(Path(tmp) / "a.png")
            self.patch("_capture_window", return_value=Image.new("RGB", (800, 600)))
            self.patch("window_title", return_value="doc")
            self.assertEqual(self.d.window_screenshot(3, 7, out, max_dim=400), {"window_title": "doc"})
            self.assertEqual(Image.open(out).size, (400, 300))
            self.d._capture_window.return_value = None
            with mock.patch("subprocess.run", return_value=mock.Mock(returncode=1, stderr="no")):
                with self.assertRaises(self.d.DriverError):
                    self.d.window_screenshot(3, 7, out)


@unittest.skipUnless(sys.platform == "darwin", "macOS 전용")
class MacWindowsAndAccessibility(unittest.TestCase):
    INFO = [{"kCGWindowOwnerName": "Editor", "kCGWindowOwnerPID": 3, "kCGWindowNumber": 7, "kCGWindowName": "doc",
             "kCGWindowLayer": 0, "kCGWindowBounds": {"X": 0, "Y": 0, "Width": 400, "Height": 300}}]

    def setUp(self):
        from fast_device_use import driver_mac
        self.d = driver_mac
        p = mock.patch.object(self.d.Quartz, "CGWindowListCopyWindowInfo", return_value=self.INFO)
        p.start()
        self.addCleanup(p.stop)

    def test_window_queries(self):
        self.assertEqual(self.d.list_windows(devices=False)[0]["title"], "doc")
        self.assertEqual(self.d.list_windows(app="nothing", devices=False), [])
        self.assertEqual(self.d.window_title(7), "doc")
        self.assertEqual(self.d.frontmost_pid(), 3)
        self.assertEqual(self.d.pid_at(5, 5), 3)
        self.assertIsNone(self.d.pid_at(900, 900))

    def test_localized_app_is_found_by_its_bundle_name(self):
        # 한국어 macOS 의 창 주인 이름은 "시스템 설정"이다. 영어 이름 "System Settings" 로도 찾혀야 한다.
        info = [{**self.INFO[0], "kCGWindowOwnerName": "시스템 설정", "kCGWindowOwnerPID": 9, "kCGWindowName": ""}]
        with mock.patch.object(self.d.Quartz, "CGWindowListCopyWindowInfo", return_value=info), \
                mock.patch.object(self.d, "_app_alias", side_effect=lambda pid: "System Settings" if pid == 9 else ""):
            wins = self.d.list_windows(app="System Settings", devices=False)
            self.assertEqual([w["window_id"] for w in wins], [7])
            self.assertEqual(wins[0]["app_alias"], "System Settings")
            self.assertEqual(len(self.d.list_windows(app="시스템 설정", devices=False)), 1)
            self.assertEqual(self.d.list_windows(app="Safari", devices=False), [])

    def test_full_screen_dock_window_does_not_cover_clicks(self):
        dock = {"kCGWindowOwnerName": "Dock", "kCGWindowOwnerPID": 50, "kCGWindowNumber": 76, "kCGWindowName": "Dock",
                "kCGWindowLayer": 20, "kCGWindowBounds": {"X": 0, "Y": 0, "Width": 1512, "Height": 982}}
        banner = {"kCGWindowOwnerName": "알림 센터", "kCGWindowOwnerPID": 51, "kCGWindowNumber": 80,
                  "kCGWindowName": "", "kCGWindowLayer": 23, "kCGWindowBounds": {"X": 0, "Y": 0, "Width": 360, "Height": 90}}
        bundles = {50: "com.apple.dock", 51: "com.apple.notificationcenterui"}
        with mock.patch.object(self.d.Quartz, "CGWindowListCopyWindowInfo", return_value=[banner, dock] + self.INFO), \
                mock.patch.object(self.d, "_bundle_id", side_effect=lambda pid: bundles.get(pid, "")):
            self.assertEqual(self.d.pid_at(200, 200), 3)   # Dock 의 화면 크기 창은 건너뛴다
            self.assertEqual(self.d.pid_at(5, 5), 51)      # 작은 알림 배너는 실제로 가린다

    def test_full_screen_agent_overlay_is_not_frontmost(self):
        overlay = {"kCGWindowOwnerName": "Cua Spacesd", "kCGWindowOwnerPID": 60, "kCGWindowNumber": 90, "kCGWindowName": "",
                   "kCGWindowLayer": 0, "kCGWindowBounds": {"X": 0, "Y": 0, "Width": 1024, "Height": 768}}
        with mock.patch.object(self.d.Quartz, "CGWindowListCopyWindowInfo", return_value=[overlay] + self.INFO), \
                mock.patch.object(self.d, "_is_regular_app", side_effect=lambda pid: pid != 60):
            self.assertEqual(self.d.frontmost_pid(), 3)
            self.assertEqual(self.d.pid_at(5, 5), 3)

    def test_accessibility_tree_is_searched_breadth_first(self):
        tree = {"app": {"AXWindows": [], "AXRole": "AXApplication", "AXChildren": ["menu", "button"]},
                "menu": {"AXRole": "AXMenuBar"}, "button": {"AXRole": "AXButton", "AXTitle": "저장"}}
        frame = {"x": 0, "y": 0, "w": 1, "h": 1}
        with mock.patch.object(self.d.AS, "AXUIElementCreateApplication", return_value="app"), \
                mock.patch.object(self.d.AS, "AXUIElementSetAttributeValue"), \
                mock.patch.object(self.d, "_attr", side_effect=lambda el, n: tree[el].get(n)), \
                mock.patch.object(self.d, "_attrs", side_effect=lambda el, ns: {n: tree[el].get(n) for n in ns}), \
                mock.patch.object(self.d, "_frame_of", return_value=frame), \
                mock.patch.object(self.d, "_window_bounds", return_value=None), \
                mock.patch.object(self.d, "_frame", return_value=frame):
            _, els, _ = self.d.window_elements(3, 7, query="저장")
            text = self.d.window_state(3, 7)["tree_markdown"]
        self.assertEqual([e["label"] for e in els], ["저장"])
        self.assertIn('AXButton "저장"', text)

    def test_ocr_reads_a_rendered_image(self):
        from PIL import ImageDraw, ImageFont
        from fast_device_use import ocr
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "t.png")
            im = Image.new("RGB", (400, 120), "white")
            ImageDraw.Draw(im).text((20, 30), "SAVE FILE", font=ImageFont.load_default(48), fill="black")
            im.save(path)
            hit = ocr.find_text(ocr.read_text(path), "save")
        self.assertIsNotNone(hit)
        self.assertLess(hit["box"][0], 60)


class Launching(unittest.TestCase):
    def test_browser_window_is_found_by_its_profile(self):
        from fast_device_use import scenario
        outputs = {"pgrep": "11\n", "ps": f"/x/Contents/MacOS/{scenario.BROWSER} --user-data-dir={scenario.PROFILE}"}
        run = lambda cmd, **kw: mock.Mock(stdout=outputs.get(cmd[0], ""), returncode=0)
        with mock.patch("subprocess.run", side_effect=run), mock.patch.object(scenario.driver, "list_windows",
                                                                            return_value=[{**WIN, "layer": 0}]), \
                mock.patch.object(scenario.time, "sleep"), mock.patch.object(scenario.os, "kill") as kill, \
                mock.patch.object(scenario, "_browser_pids", side_effect=[[11], [], [11], [11]]):
            self.assertEqual(scenario.launch_browser("about:blank"), {"pid": 11, "window_id": 7})
        with mock.patch("subprocess.run", side_effect=run), mock.patch.object(scenario.os, "kill") as kill:
            self.assertEqual(scenario._browser_pids(), [11])
            scenario.quit_browser(11)
        kill.assert_called_once()

    def test_screen_text_expectations(self):
        from fast_device_use import scenario
        with mock.patch.object(scenario.actions, "current_title", return_value="doc"), \
                mock.patch.object(scenario.actions, "text_visible", side_effect=[None, "ax"]):
            fails = scenario.check_expect(WIN, {"text": "a", "text_absent": "b"})
        self.assertEqual(len(fails), 2)


class Overlay(unittest.TestCase):
    def test_overlay_process_is_started_and_stopped(self):
        from fast_device_use import safety
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(safety, "OVERLAY_PID", Path(tmp) / "o.pid"), \
                mock.patch.object(safety.sys, "platform", "darwin"), \
                mock.patch("subprocess.Popen", return_value=mock.Mock(pid=4242)) as popen, \
                mock.patch.object(safety.os, "kill") as kill:
            safety.overlay_start()
            safety.overlay_stop()
        popen.assert_called_once()
        self.assertEqual(kill.call_args.args, (4242, 15))


@unittest.skipUnless(sys.platform == "darwin", "macOS 드라이버")
class MacCaptureToMemory(unittest.TestCase):
    def test_screencapture_fallback_and_android_shrink_into_a_buffer(self):
        from fast_device_use import android, driver_mac

        def run(cmd, **_):
            Image.new("RGB", (800, 600)).save(cmd[-1], "PNG")
            return mock.Mock(returncode=0)

        def adb(serial, out):
            Image.new("RGB", (800, 600)).save(out, "PNG")

        with mock.patch.object(driver_mac, "_capture_window", return_value=None), \
                mock.patch.object(driver_mac.subprocess, "run", side_effect=run), \
                mock.patch.object(driver_mac, "window_title", return_value="doc"), \
                mock.patch.object(android, "screenshot", side_effect=adb), \
                mock.patch.object(driver_mac, "serial_of", return_value="emu-1"):
            for window_id in (7, -1):
                out = io.BytesIO()
                driver_mac.window_screenshot(3, window_id, out, max_dim=400)
                self.assertEqual(Image.open(io.BytesIO(out.getvalue())).size, (400, 300))


if __name__ == "__main__":
    unittest.main()
