"""iPhone(WDA) 백엔드 시험. 기기·Xcode 없이 가짜 WDA 서버와 가짜 usbmuxd 로 돈다."""
import base64
import io
import json
import os
import plistlib
import socket
import socketserver
import struct
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from PIL import Image

from fast_device_use import fx, ios, ios_setup, relay, safety

SCREEN = {"screenSize": {"width": 100, "height": 200}, "scale": 2, "statusBarSize": {"width": 100, "height": 20}}


def png(color, size=(200, 400)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


def jpeg(color, size=(204, 408)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "JPEG", quality=90)
    return out.getvalue()


class FakeWda:
    """WDA 가 쓰는 경로만 흉내 낸다. 받은 요청은 calls 에 남는다."""

    def __init__(self):
        self.calls: list[tuple[str, str, object]] = []
        self.field = {"type": "XCUIElementTypeTextField", "value": ""}
        self.color = "white"
        self.sessions = 0
        self.drop_session_once = False
        self.source = {"type": "XCUIElementTypeApplication", "label": "설정",
                       "rect": {"x": 0, "y": 0, "width": 100, "height": 200},
                       "children": [
                           {"type": "XCUIElementTypeButton", "label": "일반", "name": "com.apple.settings.general",
                            "rect": {"x": 10, "y": 50, "width": 80, "height": 20}},
                           {"type": "XCUIElementTypeOther", "label": None, "name": None,
                            "rect": {"x": 0, "y": 0, "width": 1, "height": 1}},
                           {"type": "XCUIElementTypeSecureTextField", "label": "암호", "value": "hunter2",
                            "rect": {"x": 10, "y": 80, "width": 80, "height": 20}},
                           {"type": "XCUIElementTypeStaticText", "label": "Apple\xa0계정", "name": "Apple\xa0계정",
                            "rect": {"x": 10, "y": 110, "width": 80, "height": 20}},
                       ]}
        wda = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _reply(self, value, sid=None):
                body = json.dumps({"value": value, "sessionId": sid}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

            def _handle(self, method):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else None
                path = self.path
                wda.calls.append((method, path, body))
                if path == "/status":
                    return self._reply({"ready": True, "build": {"version": "16.15.3"}})
                if path == "/wda/screen":
                    return self._reply(SCREEN)
                if path == "/screenshot":
                    return self._reply(base64.b64encode(png(wda.color)).decode())
                if path.startswith("/source"):
                    return self._reply(wda.source)
                if path == "/session":
                    wda.sessions += 1
                    return self._reply({"sessionId": f"S{wda.sessions}"}, f"S{wda.sessions}")
                sid, _, rest = path.removeprefix("/session/").partition("/")
                if wda.drop_session_once:
                    wda.drop_session_once = False
                    return self._reply({"error": "invalid session id", "message": "gone"})
                rest = "/" + rest
                if rest == "/wda/keys":
                    wda.field["value"] += "".join(body["value"])
                elif rest == "/element/active":
                    return self._reply({"ELEMENT": "E1"})
                elif rest == "/element/E1/attribute/type":
                    return self._reply(wda.field["type"])
                elif rest == "/element/E1/attribute/value":
                    return self._reply(wda.field["value"])
                return self._reply(None, sid)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.http.daemon_threads = True
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.mjpeg = socket.socket()
        self.mjpeg.bind(("127.0.0.1", 0))
        self.mjpeg.listen(4)
        self.streaming = True
        self.closed = False
        threading.Thread(target=self._serve_mjpeg, daemon=True).start()

    @property
    def port(self):
        return self.http.server_address[1]

    @property
    def mjpeg_port(self):
        return self.mjpeg.getsockname()[1]

    def _serve_mjpeg(self):
        while True:
            try:
                conn, _ = self.mjpeg.accept()
            except OSError:
                return
            threading.Thread(target=self._stream, args=(conn,), daemon=True).start()

    def _stream(self, conn):
        try:
            conn.recv(4096)
            conn.sendall(b"HTTP/1.0 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary=--BoundaryString\r\n\r\n")
            while self.streaming:
                data = jpeg(self.color)
                conn.sendall(b"--BoundaryString\r\nContent-type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(data)
                             + data + b"\r\n\r\n")
                time.sleep(0.02)
        except OSError:
            pass
        finally:
            conn.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.streaming = False
        self.http.shutdown()
        self.http.server_close()
        self.mjpeg.close()

    def posted(self, suffix):
        return [b for m, p, b in self.calls if m == "POST" and p.endswith(suffix)]


UDID = "00000000-AAAA-BBBB-CCCC-111111111111"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        home = Path(self.tmp.name)
        for name, value in (("HOME", home), ("REGISTRY", home / "targets.json")):
            p = mock.patch.object(ios, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.wda = FakeWda()
        self.addCleanup(self.wda.close)
        ios.reset_cache()
        self.addCleanup(ios.reset_cache)
        ios.write_registry({UDID: {"kind": "sim", "port": self.wda.port, "mjpeg": self.wda.mjpeg_port}})


class Devices(Base):
    def test_listed_as_device_window_and_session_is_tuned(self):
        devs = ios.list_devices(fresh=True)
        self.assertEqual(len(devs), 1)
        d = devs[0]
        self.assertEqual((d["platform"], d["serial"], d["title"], d["pid"]), ("ios", UDID, f"ios:{UDID}", 0))
        self.assertLessEqual(d["window_id"], -1001)
        self.assertEqual(d["bounds"]["width"], 100)
        ios.tap(UDID, 10.4, 20.6)
        caps = self.wda.posted("/session")[0]["capabilities"]["alwaysMatch"]
        self.assertIs(caps["shouldWaitForQuiescence"], False)
        settings = self.wda.posted("/appium/settings")[0]["settings"]
        self.assertEqual(settings["animationCoolOffTimeout"], 0)
        move = self.wda.posted("/actions")[0]["actions"][0]["actions"][0]
        self.assertEqual((move["x"], move["y"]), (10, 21))

    def test_dead_wda_is_not_listed(self):
        self.wda.close()
        self.assertEqual(ios.list_devices(fresh=True), [])

    def test_session_is_recreated_once(self):
        ios.tap(UDID, 1, 1)
        self.wda.drop_session_once = True
        ios.tap(UDID, 1, 1)
        self.assertEqual(self.wda.sessions, 2)
        self.assertEqual(len(self.wda.posted("/actions")), 3)  # 첫 누르기, 세션 오류로 거절된 것, 새 세션으로 다시 보낸 것
        self.assertTrue(self.wda.calls[-1][1].startswith("/session/S2/"))

    def test_screenshot_matches_relay_frame_size(self):
        out = io.BytesIO()
        ios.screenshot(UDID, out, 1280)
        self.assertEqual(Image.open(out).size, ios.frame_size(SCREEN))
        out = io.BytesIO()
        ios.screenshot(UDID, out, 100)
        self.assertEqual(Image.open(out).size, (50, 100))


class Speed(Base):
    def test_swipe_holds_before_lifting(self):
        ios.swipe(UDID, 50, 150, 50, 50)
        steps = self.wda.posted("/actions")[-1]["actions"][0]["actions"]
        self.assertEqual([x["type"] for x in steps], ["pointerMove", "pointerDown", "pointerMove", "pause", "pointerUp"])
        self.assertEqual(steps[3]["duration"], ios.SWIPE_HOLD_MS)
        ios.swipe(UDID, 50, 150, 50, 50, hold_ms=0)
        self.assertNotIn("pause", [x["type"] for x in self.wda.posted("/actions")[-1]["actions"][0]["actions"]])

    def test_prefetched_elements_are_reused_only_while_the_screen_is_unchanged(self):
        state = {"seq": 3, "end": 0.0}
        with mock.patch.object(ios, "_relay_state", lambda u: (state["seq"], state["end"])), \
                mock.patch.object(ios.Wda, "app_info", lambda self: "com.apple.Preferences"):
            ios.prefetch_elements(UDID)
            ios._PREFETCHING[UDID].join(5)
            n = len([c for c in self.wda.calls if c[1].startswith("/source")])
            ios.elements(UDID)
            self.assertEqual(len([c for c in self.wda.calls if c[1].startswith("/source")]), n)  # 미리 읽은 것을 썼다
            state["seq"] = 4  # 화면이 바뀌었다
            ios.elements(UDID)
            self.assertEqual(len([c for c in self.wda.calls if c[1].startswith("/source")]), n + 1)

    def test_minor_change_is_reused_only_when_tolerant_and_away_from_every_element(self):
        import numpy as np
        els = [{"frame": {"x": 0, "y": 100, "w": 200, "h": 40}}]
        before = np.zeros((200, 100), dtype=np.uint8)
        clock = before.copy()
        clock[2:6, 5:15] = 255       # 상태 막대의 작은 변화(포인트 8~24, 20~60): 요소와 떨어져 있다
        on_el = before.copy()
        on_el[26:30, 5:15] = 255     # 요소(y 100~140) 위의 작은 변화
        wide = before.copy()
        wide[60:200, :] = 255        # 넓은 변화
        self.assertTrue(ios.minor_change(els, before, clock, 1.0)[0])
        self.assertEqual(ios.minor_change(els, before, on_el, 1.0)[:3:2], (False, True))
        self.assertFalse(ios.minor_change(els, before, wide, 1.0)[0])
        self.assertFalse(ios.minor_change(els, None, clock, 1.0)[0])  # 비교할 수 없으면 쓰지 않는다

    def test_prefetch_log_and_tolerant_reuse_never_survive_an_action(self):
        import numpy as np
        state = {"seq": 3, "end": 0.0}
        before = np.zeros((200, 100), dtype=np.uint8)
        g = {"gray": before}
        nsrc = lambda: len([c for c in self.wda.calls if c[1].startswith("/source")])
        for tolerant in (False, True):
            ios.reset_cache()
            ios.CACHE_LOG.clear()
            state.update(seq=3, end=0.0)
            g["gray"] = before
            with mock.patch.object(ios, "_relay_state", lambda u: (state["seq"], state["end"])), \
                    mock.patch.object(ios, "_relay_gray", lambda u: (g["gray"], 1.0)), \
                    mock.patch.object(ios, "PREFETCH_TOLERANT", tolerant), \
                    mock.patch.object(ios.Wda, "app_info", lambda self: "com.apple.Preferences"):
                ios.elements(UDID)
                self.assertEqual(ios.CACHE_LOG[UDID][-1]["r"], "none:not_called")
                ios.prefetch_elements(UDID)
                ios._PREFETCHING[UDID].join(5)
                els = ios._EL_CACHE[UDID]["els"]
                # 어느 요소와도 겹치지 않는 맨 아래 한 칸만 바뀐다
                bottom = max(e["frame"]["y"] + e["frame"]["h"] for e in els)
                cur = before.copy()
                row = min(199, int(bottom / 4) + 5)
                cur[row, 0] = 255
                g["gray"], state["seq"] = cur, 4
                n = nsrc()
                ios.elements(UDID)
                self.assertGreater(row * 4, bottom + ios.MINOR_PAD)
                want = "hit_tolerant" if tolerant else "seq"
                self.assertEqual(ios.CACHE_LOG[UDID][-1]["r"], want)
                self.assertEqual(nsrc(), n + (0 if want == "hit_tolerant" else 1))
                # 조작 뒤에는 바뀐 곳이 작아도 반드시 새로 읽는다
                ios.prefetch_elements(UDID)
                ios._PREFETCHING[UDID].join(5)
                state["end"] = time.perf_counter() + 1
                n = nsrc()
                ios.elements(UDID)
                self.assertEqual(ios.CACHE_LOG[UDID][-1]["r"], "action")
                self.assertEqual(nsrc(), n + 1)

    def test_first_action_keeps_the_prefetch_but_a_wda_touch_drops_it(self):
        from fast_device_use import relay as rl
        win = {"serial": UDID, "platform": "ios"}
        fake = mock.Mock(seq=3)
        self.addCleanup(rl._ACTIONS.clear)
        with mock.patch.object(rl, "get", lambda w: fake), \
                mock.patch.object(ios.Wda, "app_info", lambda self: "com.apple.Preferences"):
            ios.prefetch_elements(UDID)
            ios._PREFETCHING[UDID].join(5)
            rl.begin_action(win)  # 이 프로세스의 첫 조작 묶음: 끝난 단계가 아직 없다
            n = len([c for c in self.wda.calls if c[1].startswith("/source")])
            ios.elements(UDID)
            self.assertEqual(ios.CACHE_LOG[UDID][-1]["r"], "hit")
            ios.prefetch_elements(UDID)
            ios._PREFETCHING[UDID].join(5)
            n = len([c for c in self.wda.calls if c[1].startswith("/source")])
            ios.client(UDID).call("POST", "/wda/keys", {"value": ["a"]}, session=True)  # 단계 중간의 조작
            ios.elements(UDID)
            self.assertEqual(ios.CACHE_LOG[UDID][-1]["r"], "action")
            self.assertEqual(len([c for c in self.wda.calls if c[1].startswith("/source")]), n + 1)
            ios.prefetch_elements(UDID)
            ios._PREFETCHING[UDID].join(5)
            ios.client(UDID).call("POST", "/elements", {"using": "id", "value": "x"}, session=True)  # 찾기는 조작이 아니다
            ios.elements(UDID)
            self.assertEqual(ios.CACHE_LOG[UDID][-1]["r"], "hit")

    def test_no_prefetch_on_home_screen(self):
        with mock.patch.object(ios, "_relay_state", lambda u: (1, 0.0)), \
                mock.patch.object(ios.Wda, "app_info", lambda self: "com.apple.springboard"):
            n = len([c for c in self.wda.calls if c[1].startswith("/source")])
            ios.prefetch_elements(UDID)
            ios._PREFETCHING[UDID].join(5)
            self.assertEqual(len([c for c in self.wda.calls if c[1].startswith("/source")]), n)
            self.assertFalse(ios.prefetch_ok(UDID))

    def test_h264_is_used_only_when_asked_and_falls_back_to_mjpeg(self):
        win = ios.list_devices(fresh=True)[0]
        self.assertEqual(ios.make_relay(win).source, "ios_mjpeg")  # 기본값
        ios.write_registry({UDID: {"kind": "usb", "port": self.wda.port, "mjpeg": self.wda.mjpeg_port}})
        with mock.patch.object(ios, "SCREEN", "h264"):
            self.assertEqual(ios.make_relay(win).source, "ios_h264")
            ios._H264_FAILED[UDID] = (time.monotonic(), "시험")
            self.addCleanup(ios._H264_FAILED.clear)
            r = ios.make_relay(win)
            self.assertEqual(r.source, "ios_mjpeg")
            self.assertIn("MJPEG", r.note)

    def _fake_helper(self, size):
        """도우미 앱 대신 소켓에 붙어 정보 줄 하나와 프레임 하나를 보낸다. 받은 실행 인자를 돌려준다."""
        argv: list[list[str]] = []

        def run(cmd, **_):
            argv.append(cmd)
            path = cmd[cmd.index("--socket") + 1]

            def go():
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect(path)
                info = {"info": {"src_w": 1242, "src_h": 2688, "exact": "--exact" in cmd}, "len": 0}
                body = jpeg("white", size)
                s.sendall(json.dumps(info).encode() + b"\n" + json.dumps({"seq": 1, "len": len(body)}).encode()
                          + b"\n" + body)
                time.sleep(2)
                s.close()
            threading.Thread(target=go, daemon=True).start()
        return argv, run

    def test_h264_exact_asks_helper_for_the_relay_size(self):
        win = ios.list_devices(fresh=True)[0]
        ios.write_registry({UDID: {"kind": "usb", "port": self.wda.port, "mjpeg": self.wda.mjpeg_port}})
        want = ios.frame_size(SCREEN)
        self.addCleanup(ios._H264_FAILED.clear)
        for exact in (False, True):
            argv, run = self._fake_helper(want)
            with mock.patch.object(ios, "SCREEN", "h264"), mock.patch.object(ios, "H264_EXACT", exact), \
                    mock.patch.object(ios, "SCREEN_APP", Path(self.tmp.name)), \
                    mock.patch.object(ios, "usb_devices", lambda *a, **k: [{"udid": UDID, "device_id": 1}]), \
                    mock.patch.object(ios, "usb_connect",
                                      lambda u, port, timeout=5.0: socket.create_connection(("127.0.0.1", port), timeout)), \
                    mock.patch("subprocess.run", side_effect=run):
                r = ios.make_relay(win)
                r.start()
                f, st = r.current(float("-inf"), timeout=5)
                r.close("시험")
            self.assertIsNotNone(f, st)
            self.assertEqual(f.size, want)
            self.assertEqual(r.info.get("exact"), exact)  # 첫 프레임 정보 줄을 받아 둔다
            if exact:
                i = argv[0].index("--exact")
                self.assertEqual(argv[0][i + 1:i + 5], ["--width", str(want[0]), "--height", str(want[1])])
            else:
                self.assertNotIn("--exact", argv[0])


class Elements(Base):
    def test_source_is_flattened_without_secret_values(self):
        els = ios.elements(UDID)
        labels = {e["label"]: e for e in els}
        self.assertIn("일반", labels)
        self.assertEqual(labels["일반"]["description"], "com.apple.settings.general")
        self.assertNotIn("value", labels["암호"])  # 비밀번호 칸의 값은 읽지 않는다
        self.assertIn("Apple 계정", labels)       # 줄바꿈 없는 공백(\xa0)을 보통 공백으로
        self.assertNotIn("설정", labels)          # 앱 전체(Application)는 누를 대상이 아니다
        self.assertFalse(any("hunter2" in json.dumps(e, ensure_ascii=False) for e in els))

    def test_source_failure_returns_empty_for_ocr_fallback(self):
        self.wda.close()
        self.assertEqual(ios.elements(UDID), [])


class Input(Base):
    def test_type_is_verified(self):
        self.assertIs(ios.type_text(UDID, "hello"), True)
        self.assertEqual(self.wda.field["value"], "hello")

    def test_password_field_is_refused_before_typing(self):
        self.wda.field = {"type": ios.SECURE, "value": "x"}
        with self.assertRaises(ios.IosError):
            ios.type_text(UDID, "hello")
        self.assertEqual(self.wda.posted("/wda/keys"), [])

    def test_unreadable_focus_refuses_typing(self):
        with mock.patch.object(ios.Wda, "call", side_effect=ios.IosError("WDA 와 통신하지 못했습니다(timeout)")):
            with self.assertRaises(ios.IosError):
                ios.focused(UDID)  # 통신 실패는 '입력란 없음'으로 바꾸지 않는다
        with mock.patch.object(ios.Wda, "call", side_effect=ios.IosError("WDA 오류: no such element: x")):
            self.assertIsNone(ios.focused(UDID))
        with mock.patch.object(ios, "focused", side_effect=ios.IosError("timeout")):
            with self.assertRaises(ios.IosError):
                ios.type_text(UDID, "hello")
        self.assertEqual(self.wda.posted("/wda/keys"), [])

    def test_stale_connection_is_detected(self):
        a, b = socket.socketpair()
        self.assertFalse(ios._peer_closed(a))
        b.close()
        self.assertTrue(ios._peer_closed(a))
        a.close()

    def test_mismatch_raises(self):
        answers = [{"type": "t", "value": ""}] + [{"type": "t", "value": "HELL"}] * 3
        with mock.patch.object(ios.time, "sleep"), mock.patch.object(ios, "focused", side_effect=answers):
            with self.assertRaises(ios.IosError):
                ios.type_text(UDID, "hello")

    def test_same_text_over_selection_is_not_an_error(self):
        with mock.patch.object(ios.time, "sleep"), \
                mock.patch.object(ios, "focused", return_value={"type": "t", "value": "hello"}):
            self.assertIs(ios.type_text(UDID, "hello"), False)

    def test_keys(self):
        ios.press_key(UDID, "home")
        ios.press_key(UDID, "Enter")
        ios.press_key(UDID, "back")
        self.assertEqual(self.wda.posted("/wda/pressButton"), [{"name": "home"}])
        self.assertEqual(self.wda.posted("/wda/keys"), [{"value": ["\n"]}])
        drag = self.wda.posted("/wda/dragfromtoforduration")[0]  # 실기는 W3C 밀기를 뒤로 가기로 받지 않는다
        self.assertEqual(drag["fromX"], 0)  # 왼쪽 끝에서 민다
        self.assertGreaterEqual(drag["toX"], 80)  # 가짜 화면 폭 100
        with self.assertRaises(ios.IosError):
            ios.press_key(UDID, "f13")


@unittest.skipUnless(sys.platform == "darwin", "macOS 드라이버")
class DriverRouting(Base):
    def test_driver_routes_ios_windows(self):
        from fast_device_use import driver
        with mock.patch.object(driver.android, "list_devices", return_value=[]):
            wins = [w for w in driver.list_windows(app="ios") if w.get("platform") == "ios"]
            self.assertEqual(len(wins), 1)
            win = wins[0]
            driver.click_screen_point(win, 30, 40)
            driver.scroll(win, "down", 3)
            out = io.BytesIO()
            driver.window_screenshot(0, win["window_id"], out, max_dim=1280)
            _, els, _ = driver.window_elements(0, win["window_id"], query="일반")
        self.assertEqual(len(self.wda.posted("/actions")), 2)
        self.assertEqual([e["label"] for e in els], ["일반"])
        with mock.patch.object(driver.android, "list_devices", return_value=[]):
            self.assertFalse([w for w in driver.list_windows(app="Simulator") if w.get("platform") == "ios"])
            self.assertFalse([w for w in driver.list_windows(app="iPhone") if w.get("platform") == "ios"])
        self.wda.close()
        ios.close_all()
        with self.assertRaises(driver.DriverError):
            driver.click_screen_point(win, 1, 1)


class Relay(Base):
    def setUp(self):
        super().setUp()
        safety.clear_stop()
        p = mock.patch.object(relay, "ENABLED", True)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(relay.stop_all)
        self.win = ios.list_devices(fresh=True)[0]

    def test_mjpeg_frames_and_settle(self):
        r, why = relay.use(self.win)
        self.assertIsNone(why)
        self.assertEqual(relay.active()[0]["mode"], "ios_mjpeg")
        time.sleep(0.5)
        st = r.stats()
        self.assertEqual(st["source"], "ios_mjpeg")
        self.assertGreater(st["fps"], 0)
        self.assertIsNotNone(st["last_frame_ms"])
        self.assertEqual(st["breaks"], 0)
        self.assertEqual(fx.relay_state(f"ios:{UDID}")["label"], "연속 화면(WDA)")
        f, _ = r.current(float("-inf"), timeout=5)
        self.assertEqual(f.fmt, "jpeg")
        self.assertEqual(f.size, ios.frame_size(SCREEN))
        start = time.perf_counter()
        time.sleep(0.3)  # WDA 누르기는 0.3초 넘게 걸리고 화면은 그 뒤에 바뀐다
        self.wda.color = "black"
        end = time.perf_counter()
        f, state = r.settled(start, end, timeout=3)
        self.assertEqual(state, "changed")
        self.assertLess(Image.open(io.BytesIO(f.png)).convert("L").getpixel((5, 5)), 50)
        start = end = time.perf_counter()
        f, state = r.settled(start, end, timeout=0.5)
        self.assertEqual(state, "unchanged")

    def test_stream_end_falls_back_with_reason(self):
        r, _ = relay.use(self.win)
        r.current(float("-inf"), timeout=5)
        self.wda.streaming = False
        deadline = time.time() + 5
        while r.alive and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse(r.alive)
        self.assertTrue(r.reason)
        r2, why = relay.use(self.win)
        self.assertIsNone(r2)
        self.assertIn("relay 가 끊겨 단발 캡처로 바꿨습니다", why)

    def test_stop_request_ends_relay(self):
        r, _ = relay.use(self.win)
        r.current(float("-inf"), timeout=5)
        safety.request_stop("시험")
        self.addCleanup(safety.clear_stop)
        deadline = time.time() + 3
        while r.alive and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(r.reason, "중지 요청")


@unittest.skipIf(sys.platform == "win32", "케이블 iPhone 은 macOS 만 지원한다")
class Usbmux(unittest.TestCase):
    """가짜 usbmuxd: ListDevices 에 케이블 기기와 Wi-Fi 기기를 하나씩 돌려주고, Connect 뒤에는 받은 것을 되돌려 준다."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mux", dir="/tmp")
        self.path = os.path.join(self.tmp, "m.sock")
        self.connects = []
        test = self

        class H(socketserver.BaseRequestHandler):
            def handle(self):
                s = self.request
                length = struct.unpack("<IIII", s.recv(16))[0]
                body = b""
                while len(body) < length - 16:
                    body += s.recv(length - 16 - len(body))
                msg = plistlib.loads(body)
                if msg["MessageType"] == "ListDevices":
                    reply = {"DeviceList": [
                        {"DeviceID": 3, "Properties": {"SerialNumber": "USB-1", "ConnectionType": "USB"}},
                        {"DeviceID": 4, "Properties": {"SerialNumber": "WIFI-1", "ConnectionType": "Network"}}]}
                elif msg["MessageType"] == "Connect":
                    port = socket.ntohs(msg["PortNumber"])
                    test.connects.append((msg["DeviceID"], port))
                    reply = {"MessageType": "Result", "Number": 0 if port == 8100 else 3}
                else:
                    reply = {"MessageType": "Result", "Number": 2}
                data = plistlib.dumps(reply)
                s.sendall(struct.pack("<IIII", 16 + len(data), 1, 8, 1) + data)
                if reply.get("Number") == 0:
                    s.sendall(s.recv(100))

        self.server = socketserver.ThreadingUnixStreamServer(self.path, H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        p = mock.patch.object(ios, "USBMUXD", self.path)
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        os.unlink(self.path)
        os.rmdir(self.tmp)

    def test_only_cable_devices_and_port_in_network_order(self):
        self.assertEqual([d["udid"] for d in ios.usb_devices()], ["USB-1"])
        s = ios.usb_connect("USB-1", 8100)
        s.sendall(b"ping")
        self.assertEqual(s.recv(4), b"ping")
        s.close()
        self.assertEqual(self.connects, [(3, 8100)])
        self.assertFalse(ios.paired("USB-1"))
        with self.assertRaises(ios.IosError):
            ios.usb_connect("USB-1", 9999)  # 폰에서 아무도 듣지 않는 포트
        with self.assertRaises(ios.IosError):
            ios.usb_connect("WIFI-1", 8100)  # Wi-Fi 로만 보이는 기기는 쓰지 않는다


@unittest.skipIf(sys.platform == "win32", "케이블 iPhone 은 macOS 만 지원한다")
class Setup(unittest.TestCase):
    def test_signing_details_are_hidden(self):
        team = "AB12CD34EF"
        out = ios_setup.redact(f'Signing Identity: "Apple Development: Hong Gil (ZZ99ZZ99ZZ)"\n'
                               f"DEVELOPMENT_TEAM = {team}\nerror: team {team} has no device\nuser@example.com", (team,))
        for leak in (team, "Hong Gil", "ZZ99ZZ99ZZ", "user@example.com"):
            self.assertNotIn(leak, out)

    def test_hints_are_one_sentence(self):
        cases = {"Developer Mode disabled": "개발자 모드", "The profile has not been explicitly trusted": "신뢰",
                 "provisioning profile has expired": "7일", "Could not pair: InvalidHostID": "이 컴퓨터를 신뢰",
                 "No Account for Team": "Xcode > 설정 > 계정"}
        for text, want in cases.items():
            self.assertIn(want, ios_setup.hint(text))
        self.assertIsNone(ios_setup.hint("all good"))

    def test_identities_and_build_command(self):
        text = '  1) ' + "A" * 40 + ' "Apple Development: X (Y)"\n  2) ' + "B" * 40 + ' "Developer ID Application: Z"\n'
        self.assertEqual(ios_setup.parse_identities(text), ["Apple Development: X (Y)", "Developer ID Application: Z"])
        with self.assertRaises(ios_setup.SetupError):
            ios_setup.build_command(sim=False, team=None, derived=Path("/tmp/x"))  # 팀을 자동으로 고르지 않는다
        sim = ios_setup.build_command(sim=True, team=None, derived=Path("/tmp/x"))
        self.assertEqual(sim[:3], ["nice", "-n", "15"])
        self.assertIn("CODE_SIGNING_ALLOWED=NO", sim)
        self.assertEqual(sim[sim.index("-jobs") + 1], "4")
        dev = ios_setup.build_command(sim=False, team="T1", derived=Path("/tmp/x"), prefix="io.x")
        self.assertIn("DEVELOPMENT_TEAM=T1", dev)
        self.assertIn("PRODUCT_BUNDLE_IDENTIFIER=io.x.WebDriverAgentRunner", dev)
        one = ios_setup.build_command(sim=False, team="T1", derived=Path("/tmp/x"), prefix="io.x", udid=UDID)
        self.assertEqual(one[one.index("-destination") + 1], f"id={UDID}")  # generic 이면 새 기기에 설치되지 않는다
        self.assertIn("-allowProvisioningDeviceRegistration", one)

    def test_device_build_needs_exactly_one_iphone(self):
        for usb in ([], [{"udid": "a"}, {"udid": "b"}]):
            with mock.patch.object(ios_setup.shutil, "which", return_value="/x"), \
                    mock.patch.object(ios_setup, "setup_source"), \
                    mock.patch.object(ios_setup.ios, "usb_devices", return_value=usb):
                with self.assertRaises(ios_setup.SetupError):
                    ios_setup.build(sim=False, team="T1")

    def test_build_waits_for_load(self):
        with mock.patch.object(ios_setup.os, "getloadavg", return_value=(80.0, 80.0, 80.0)):
            with self.assertRaises(ios_setup.SetupError):
                ios_setup.wait_for_load(limit=40, max_wait_s=0)

    def test_simulator_wda_listens_on_loopback_only(self):
        seen = []

        def run(cmd, **kw):
            seen.append((cmd, kw.get("env") or {}))
            return mock.Mock(returncode=0, stdout="", stderr="")
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(ios_setup, "resolve", return_value=("SIM-1", "sim")), \
                mock.patch.object(ios_setup, "setup_sim", return_value=Path(tmp) / "W.app"), \
                mock.patch.object(ios_setup, "BUILD", Path(tmp) / "build"), \
                mock.patch.object(ios_setup, "_wait_ready", return_value={"ready": True}), \
                mock.patch.object(ios_setup.subprocess, "run", side_effect=run), \
                mock.patch.object(ios, "HOME", Path(tmp)), mock.patch.object(ios, "REGISTRY", Path(tmp) / "t.json"):
            entry = ios_setup.start("SIM-1")
            self.assertEqual(json.loads((Path(tmp) / "t.json").read_text())["SIM-1"]["port"], entry["port"])
            self.assertEqual(os.stat(Path(tmp) / "t.json").st_mode & 0o777, 0o600)
        launch_env = next(env for cmd, env in seen if "launch" in cmd)
        self.assertEqual(launch_env["SIMCTL_CHILD_USE_IP"], "127.0.0.1")

    def test_device_runner_binds_loopback_and_keeps_typed_text_out_of_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = mock.Mock()
            fake.stdout = iter(["Signing Identity: Apple Development: Someone (X)\n", "t = 3s Type 'secret words' into\n",
                                "error: could not launch 'quoted words'\n",
                                "ServerURLHere->http://127.0.0.1:8100<-ServerURLHere\n", "Testing failed: denied\n",
                                "Failed to type 'after ready' into field\n"])
            fake.wait.return_value = 0
            with mock.patch.object(ios_setup.subprocess, "Popen", return_value=fake) as popen, \
                    mock.patch.object(ios_setup.signal, "signal"):
                ios_setup.run_runner("UDID-0000-0000-1234", "/x.xctestrun", os.path.join(tmp, "log"))
            env = popen.call_args.kwargs["env"]
            self.assertEqual(env["TEST_RUNNER_USE_IP"], "127.0.0.1")
            log = Path(tmp, "log").read_text()
            self.assertNotIn("Someone", log)
            self.assertNotIn("secret words", log)  # 입력한 글자가 담긴 활동 기록 줄은 남기지 않는다
            self.assertIn("WDA ready", log)
            for leak in ("quoted words", "after ready", "denied"):  # 시작된 뒤 오류는 분류만 남긴다
                self.assertNotIn(leak, log)
            self.assertIn("could not launch", log)
            self.assertIn("오류: ", log)


if __name__ == "__main__":
    unittest.main()
