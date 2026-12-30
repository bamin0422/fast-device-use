"""엔진·서버·Android 백엔드 단위 시험(화면 조작 없음)."""
import io
import json
import threading
import unittest
__import__("os").environ["FAST_DEVICE_USE_FX"] = "0"  # macOS 기본 켬인 조작 효과 창을 시험 중 띄우지 않는다(FxEffects 가 따로 켠다)
import urllib.error
import urllib.request
from unittest import mock

import numpy as np

from fast_device_use import actions, android, engine, web

UI_XML = """<?xml version="1.0" encoding="UTF-8"?>
<hierarchy rotation="0">
  <node class="android.widget.FrameLayout" text="" content-desc="" clickable="false" bounds="[0,0][1080,2400]">
    <node class="android.widget.Button" text="확인" content-desc="" clickable="true" bounds="[100,200][300,280]"/>
  </node>
</hierarchy>"""


class AndroidTests(unittest.TestCase):
    def test_only_ready_devices_are_listed(self):
        out = "List of devices attached\nemulator-5554\tdevice\nabc123\tunauthorized\n\n"
        self.assertEqual(android.parse_devices(out), ["emulator-5554"])

    def test_ui_dump_becomes_elements(self):
        els = android.parse_ui(UI_XML)
        self.assertEqual([(e["role"], e["label"]) for e in els], [("Button", "확인")])
        self.assertEqual(els[0]["frame"], {"x": 100, "y": 200, "w": 200, "h": 80})

    def test_input_text_is_quoted_for_device_shell(self):
        self.assertEqual(android.input_text_args("a b;rm"), "'a%sb;rm'")

    def test_non_ascii_text_is_refused(self):
        with self.assertRaises(RuntimeError):
            android.input_text_args("안녕")


class FindTextTests(unittest.TestCase):
    def _modes(self, needle, fast_items, accurate_items):
        frame = mock.Mock(png=b"png", win={"bounds": {"x": 0, "y": 0}}, scale=1.0)
        read = mock.Mock(side_effect=lambda path, fast=False: fast_items if fast else accurate_items)
        actions._LAST_HIT.clear()
        with mock.patch.object(actions, "capture", return_value=frame), mock.patch.object(actions.ocr, "read_text", read):
            point = actions.find_text_on_screen({}, needle)
        return point, [c.kwargs.get("fast", False) for c in read.call_args_list]

    def test_ascii_target_stops_at_fast_pass(self):
        hit = [{"text": "OK", "box": [0, 0, 10, 10]}]
        self.assertEqual(self._modes("ok", hit, []), ((5.0, 5.0), [True]))

    def test_ascii_miss_and_korean_use_accurate_pass(self):
        hit = [{"text": "OK 확인", "box": [0, 0, 10, 10]}]
        self.assertEqual(self._modes("ok", [], hit)[1], [True, False])
        self.assertEqual(self._modes("확인", [], hit)[1], [False])


class EngineTests(unittest.TestCase):
    def test_unchanged_frame_is_not_sent(self):
        a = np.zeros((100, 100), dtype=np.int16)
        self.assertTrue(engine.changed(None, a))
        self.assertFalse(engine.changed(a, a.copy()))
        b = a.copy()
        b[:10, :10] = 255
        self.assertTrue(engine.changed(a, b))

    def test_read_frame_protocol(self):
        head = json.dumps({"seq": 1, "len": 3}).encode() + b"\n"
        self.assertEqual(engine.read_frame(io.BytesIO(head + b"abc"))[1], b"abc")
        self.assertIsNone(engine.read_frame(io.BytesIO(head + b"a")))  # 잘린 프레임
        self.assertIsNone(engine.read_frame(io.BytesIO(b"")))

    def test_tap_outside_screen_is_refused(self):
        win = {"bounds": {"x": 10, "y": 20, "width": 100, "height": 50}}
        self.assertEqual(engine._point(win, 0.5, 1), (60, 70))
        with self.assertRaises(ValueError):
            engine._point(win, 1.2, 0)


class WebTests(unittest.TestCase):
    def setUp(self):
        self.server, url = web.serve(token="t0ken")
        self.base = url.split("/#")[0]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def status(self, path, token="t0ken", host=None, body=None):
        headers = {"X-Fast-Device-Use-Token": token} | ({"Host": host} if host else {})
        req = urllib.request.Request(self.base + path, headers=headers, data=body)
        try:
            return urllib.request.urlopen(req, timeout=5).status
        except urllib.error.HTTPError as e:
            return e.code

    def test_next_part_header_follows_each_stream_frame(self):
        # WebKit 은 다음 파트의 헤더가 와야 앞 프레임을 그린다. 뒤에 붙이지 않으면 마지막 화면이 안 보인다.
        url = f"http://127.0.0.1:{self.server.server_address[1]}/api/stream?device=x&token=t0ken"
        with mock.patch.object(engine, "frames", return_value=(j for j in [b"jpeg"])):
            body = urllib.request.urlopen(url, timeout=5).read()
        self.assertTrue(body.endswith(b"jpeg\r\n--frame\r\nContent-Type: image/jpeg\r\n\r\n"), body)

    def test_token_and_host_are_required(self):
        with mock.patch.object(engine, "devices_json", return_value=[]):
            self.assertEqual(self.status("/api/devices"), 200)
            self.assertEqual(self.status("/api/devices", token="x"), 403)
            self.assertEqual(self.status("/api/devices", host="evil.example"), 403)

    def test_input_is_validated_and_dispatched(self):
        with mock.patch.object(engine, "tap") as tap:
            ok = json.dumps({"device": "window:1", "type": "tap", "x": 0.1, "y": 0.2}).encode()
            self.assertEqual(self.status("/api/input", body=ok), 200)
            tap.assert_called_once_with("window:1", 0.1, 0.2)
        self.assertEqual(self.status("/api/input", body=b'{"device":"d","type":"nope"}'), 400)
        self.assertEqual(self.status("/api/input", body=b"x" * 5000), 400)
        self.assertEqual(self.status("/api/input", token="x", body=b"{}"), 403)


if __name__ == "__main__":
    unittest.main()
