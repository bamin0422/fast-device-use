"""실기기 E2E 에서 나온 버그의 재현 시험. 화면·기기 없이 돈다."""
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
__import__("os").environ["FAST_DEVICE_USE_FX"] = "0"  # macOS 기본 켬인 조작 효과 창을 시험 중 띄우지 않는다(FxEffects 가 따로 켠다)
import urllib.request
from pathlib import Path
from unittest import mock

from PIL import Image

# 띄우는 mcp·serve 가 시험 중에 GitHub 에 새 버전을 묻지 않게 한다
os.environ.setdefault("FAST_DEVICE_USE_AUTO_UPDATE", "0")

from fast_device_use import __main__ as entry, actions, android, driver, engine, observe, safety, server, web

MAC = {"window_id": 7, "pid": 3, "app_name": "Orca", "title": "Orca", "layer": 0, "z_index": 0,
       "bounds": {"x": 0.0, "y": 0.0, "width": 800.0, "height": 600.0}}
ANDROID_APP = {**MAC, "window_id": 8, "pid": 4, "app_name": "Android Studio", "z_index": 1}
PHONE = {"window_id": -1, "pid": 0, "serial": "emu-1", "app_name": "Android", "title": "emu-1", "layer": 0,
         "z_index": 10_000, "bounds": {"x": 0.0, "y": 0.0, "width": 1080.0, "height": 2400.0}}


def field(text, **attrs):
    extra = " ".join(f'{k}="{v}"' for k, v in attrs.items())
    return (f'<?xml version="1.0"?><hierarchy><node class="android.widget.EditText" focused="true" text="{text}" '
            f'{extra}/></hierarchy>').encode()


class TargetResolution(unittest.TestCase):
    """1. window_id=-1 이 Mac 맨 앞 창으로 바뀌면 안 된다."""

    def setUp(self):
        self.windows = [MAC, PHONE]

        def list_windows(app=None, pid=None, on_screen_only=True, devices=True):
            return [w for w in self.windows if (devices or not w.get("serial"))
                    and (not app or app.lower() in w["app_name"].lower()) and (not pid or w["pid"] == pid)]

        for obj, name, value in ((driver, "list_windows", list_windows), (safety, "overlay_start", lambda: None),
                                 (driver, "window_title", lambda _: "Orca")):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def resolve(self, **target):
        return actions.resolve_window(server._target(*(target.get(k) for k in ("app", "pid", "window_id", "title_contains"))))

    def test_android_ids_select_the_device(self):
        for target in ({"window_id": -1}, {"pid": 0}, {"pid": 0, "window_id": -1}, {"app": "Android"}):
            self.assertEqual(self.resolve(**target).get("serial"), "emu-1", target)

    def test_missing_or_ambiguous_target_never_falls_back_to_the_mac(self):
        for target in ({"window_id": -2}, {"window_id": 0}, {"window_id": -1, "pid": 3}, {"pid": 99}, {}):
            with self.assertRaises(actions.ActionError, msg=target):
                self.resolve(**target)
        self.windows = [MAC, ANDROID_APP, PHONE]
        with self.assertRaises(actions.ActionError):
            self.resolve(app="android")

    def test_act_sends_nothing_to_the_mac(self):
        self.windows = [MAC]  # 기기가 뽑힌 뒤
        with mock.patch.object(driver, "type_text") as typed:
            result = json.loads(server.act([{"type": "rm -rf"}], window_id=-1))
        self.assertFalse(result["ok"])
        typed.assert_not_called()


class AdbHang(unittest.TestCase):
    """2. adb 가 멈춰도 예외가 새지 않고 화면에 오류가 보인다."""

    def setUp(self):
        android.reset_cache()
        hang = subprocess.TimeoutExpired("adb", 20)
        for p in (mock.patch.object(android, "ADB", "adb"), mock.patch("subprocess.run", side_effect=hang)):
            p.start()
            self.addCleanup(p.stop)

    def test_timeout_is_a_handled_error(self):
        with self.assertRaises(android.AdbError):
            android.tap("emu-1", 1, 1)
        self.assertEqual(android.list_devices(), [])

    def test_stream_failure_is_reported_in_stats(self):
        def frames(device, stop=None):
            yield b"jpeg"
            android.screenshot("emu-1", os.devnull)

        server_, url = web.serve(token="t")
        threading.Thread(target=server_.serve_forever, daemon=True).start()
        self.addCleanup(server_.server_close)
        self.addCleanup(server_.shutdown)
        base = url.split("/#")[0]
        with mock.patch.object(engine, "frames", frames):
            urllib.request.urlopen(f"{base}/api/stream?device=android:emu-1&token=t", timeout=10).read()
        req = urllib.request.Request(f"{base}/api/stats?device=android:emu-1", headers={"X-Fast-Device-Use-Token": "t"})
        self.assertIn("adb", json.load(urllib.request.urlopen(req, timeout=10))["error"])
        self.assertIn(b"if (error)", web.PAGE.read_bytes())  # 화면은 이 값을 보고 "연결 끊김"으로 바꾼다


class DumpWithoutXml(unittest.TestCase):
    """uiautomator dump 에 XML 이 없으면 ValueError 가 아니라 AdbError 여야 한다(비교 측정 중 부하가 높을 때 발생)."""

    def elements_with(self, raw):
        with mock.patch.object(android, "_adb", lambda serial, *a, **kw: raw):
            return android.elements("emu-1")

    def test_missing_xml_is_adb_error(self):
        for raw in ("ERROR: null root node returned by UiTestAutomationBridge.", "", "<?xml version=\"1.0\"?><hierarchy>"):
            with self.subTest(raw=raw), self.assertRaises(android.AdbError):
                self.elements_with(raw)

    def test_broken_xml_is_adb_error(self):
        with self.assertRaises(android.AdbError):
            self.elements_with('<?xml version="1.0"?><hierarchy><node </hierarchy>')

    def test_xml_after_noise_still_parses(self):
        raw = ('UI hierchary dumped to: /dev/tty\n<?xml version="1.0"?><hierarchy>'
               '<node class="android.widget.TextView" text="Battery" bounds="[0,0][10,10]"/></hierarchy>')
        self.assertEqual([e["label"] for e in self.elements_with(raw)], ["Battery"])


class TypedTextCheck(unittest.TestCase):
    """3. 한글 자판이 영문을 바꿔 넣으면 실패여야 한다."""

    def type_with(self, dumps, text="test"):
        dumps = iter(dumps)

        def adb(serial, *args, **kw):
            return next(dumps).decode() if "uiautomator" in args else ""

        with mock.patch.object(android, "_adb", adb), mock.patch.object(android.time, "sleep"):
            return android.type_text("emu-1", text)

    def test_converted_text_fails_with_a_hint(self):
        with self.assertRaisesRegex(android.AdbError, "ADBKeyboard"):
            self.type_with([field(""), *[field("ㅅㄷㄴㅅ")] * 3])

    def test_matching_text_passes_even_with_auto_capital(self):
        self.assertTrue(self.type_with([field("a "), field("a Test")]))

    def test_old_text_does_not_count(self):
        with self.assertRaises(android.AdbError):
            self.type_with([field("test")] * 4)

    def test_unreadable_field_is_marked_unverified(self):
        self.assertFalse(self.type_with([b"ERROR: null root node"]))
        self.assertFalse(self.type_with([field("", password="true")]))


class StreamDisconnect(unittest.TestCase):
    """4. 클라이언트가 끊기면 화면이 안 바뀌어도 폴링이 바로 멈춘다."""

    def test_polling_stops_soon_after_disconnect(self):
        stopped = threading.Event()

        def frames(device, stop=None):
            stop = stop or threading.Event()  # 고치기 전 서버는 stop 을 넘기지 않았다
            try:
                yield b"jpeg"
                while not stop.wait(0.05):  # 정지 화면: 새 프레임이 없다
                    pass
            finally:
                stopped.set()

        server_, url = web.serve(token="t")
        threading.Thread(target=server_.serve_forever, daemon=True).start()
        self.addCleanup(server_.server_close)
        self.addCleanup(server_.shutdown)
        with mock.patch.object(engine, "frames", frames):
            client = socket.create_connection(server_.server_address, timeout=10)
            client.sendall(b"GET /api/stream?device=d&token=t HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            data = b""
            while b"jpeg" not in data:
                data += client.recv(4096)
            client.close()
            self.assertTrue(stopped.wait(3))

    def test_poll_frames_honours_the_stop_event(self):
        stop = threading.Event()
        stop.set()
        self.assertEqual(list(engine._poll_frames({}, 100, 10, stop)), [])


class ChildCleanup(unittest.TestCase):
    """5. 도우미 프로세스가 남지 않는다."""

    def test_tracked_children_are_stopped(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        safety.track(child)
        safety.stop_children()
        self.assertIsNotNone(child.poll())

    @unittest.skipUnless(sys.platform == "darwin", "표시창은 macOS 전용")
    def test_overlay_notices_a_dead_parent(self):
        from fast_device_use import overlay
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_PARENT": str(dead.pid)}):
            self.assertTrue(overlay.orphaned())
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_PARENT": str(os.getpid())}):
            self.assertFalse(overlay.orphaned())


class FrameFiles(unittest.TestCase):
    """6. 캡처는 메모리에만 있고, 이전 버전이 남긴 죽은 프로세스의 폴더는 시작할 때 지운다."""

    def test_capture_writes_no_file(self):
        def shot(pid, window_id, out, max_dim=None):
            self.assertIsInstance(out, io.BytesIO)
            Image.new("RGB", (400, 300), "white").save(out, "PNG")
            return {}

        win = {"window_id": 7, "pid": 3, "bounds": {"x": 0, "y": 0, "width": 400, "height": 300}}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(tempfile, "tempdir", tmp), \
                mock.patch.object(driver, "window_screenshot", side_effect=shot):
            frame = observe.capture(win)
            part = observe.crop(frame, [10, 10, 50, 50])
            self.assertEqual(os.listdir(tmp), [])
        self.assertTrue(frame.png.startswith(b"\x89PNG"))
        self.assertTrue(part.startswith(b"\x89PNG"))

    def test_sweep_removes_dead_process_folders_only(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(observe, "BASE", Path(tmp)):
            for name in (str(dead.pid), str(os.getpid())):
                (Path(tmp) / name).mkdir()
                (Path(tmp) / name / "w.png").write_bytes(b"x")
            observe.sweep_stale()
            self.assertEqual(os.listdir(tmp), [str(os.getpid())])


HELLO = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}


class CommandLine(unittest.TestCase):
    """7. --help 와 MCP 종료."""

    def test_every_subcommand_help_prints_and_exits(self):
        names = ["serve", "devices", "mcp", "run", "voice"] + (["overlay"] if sys.platform == "darwin" else [])
        for name in names:
            with self.subTest(name):
                # 표준 입력을 열어 둔다: 서버가 떠 버리면 끝나지 않고 시간 초과가 난다.
                p = subprocess.Popen([sys.executable, "-m", "fast_device_use", name, "--help"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                try:
                    self.assertEqual(p.wait(timeout=60), 0)
                    self.assertIn(b"usage:", p.stdout.read())
                finally:
                    p.kill()
                    p.communicate()

    def test_serve_help_lists_every_subcommand(self):
        out = subprocess.run([sys.executable, "-m", "fast_device_use", "serve", "--help"], capture_output=True,
                             text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=60)
        for word in ("fast-device-use mcp", "fast-device-use run", "fast-device-use voice"):
            self.assertIn(word, out.stdout)

    @unittest.skipUnless(hasattr(signal, "SIGHUP"), "POSIX 전용")
    def test_mcp_cleans_up_on_sighup(self):
        p = subprocess.Popen([sys.executable, "-m", "fast_device_use", "mcp"], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            p.stdin.write(json.dumps(HELLO) + "\n")
            p.stdin.flush()
            self.assertIn('"result"', p.stdout.readline())  # 처리기를 건 뒤다
            p.send_signal(signal.SIGHUP)
            self.assertEqual(p.wait(timeout=30), 0)  # 처리기가 없으면 -SIGHUP
        finally:
            p.kill()
            p.communicate()

    def test_help_lists_every_subcommand(self):
        with mock.patch("builtins.print") as out:
            entry.main(["--help"])
        for word in ("serve", "mcp", "run", "voice"):
            self.assertIn(f"fast-device-use {word}" if word != "serve" else word, out.call_args.args[0])

    def test_mcp_exit_is_quiet_and_leaves_no_frames(self):
        # 실행 파일의 부트로더처럼, 끝난 뒤 sys.stdout 을 flush 한다.
        code = "import sys; from fast_device_use.__main__ import main; main(['mcp']); sys.stdout.flush()"
        done = subprocess.run([sys.executable, "-c", code], input=json.dumps(HELLO) + "\n", capture_output=True,
                              text=True, encoding="utf-8", timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("Traceback", done.stderr)


if __name__ == "__main__":
    unittest.main()
