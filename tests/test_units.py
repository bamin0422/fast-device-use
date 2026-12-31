"""장치 목록·조작·실행기·서버·음성의 단위 시험. 화면·장치·권한 없이 모든 OS 에서 돈다."""
import io
import json
import os
import sys
import tempfile
import types
import time
import unittest
__import__("os").environ["FAST_DEVICE_USE_FX"] = "0"  # macOS 기본 켬인 조작 효과 창을 시험 중 띄우지 않는다(FxEffects 가 따로 켠다)
import urllib.error
import urllib.request
import threading
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from fast_device_use import (__main__ as entry, actions, android, claude_loop, cli, engine, fx, observe, ocr,
                             recorder, relay, safety, scenario, server, voice, web)
from fast_device_use import driver

WIN = {"window_id": 7, "pid": 3, "app_name": "Editor", "title": "doc", "layer": 0, "z_index": 0,
       "bounds": {"x": 10.0, "y": 20.0, "width": 400.0, "height": 300.0}}
PHONE = {**WIN, "window_id": -1, "pid": 0, "serial": "emu-1", "app_name": "Android", "title": "emu-1"}
IPHONE = {**WIN, "window_id": -1000, "pid": 0, "serial": "SIM-1", "platform": "ios", "app_name": "iOS Simulator",
          "title": "ios:SIM-1", "bounds": {"x": 0.0, "y": 0.0, "width": 400.0, "height": 800.0}}


def shot(pid, window_id, out, max_dim=None):
    Image.new("RGB", (400, 300), "white").save(out, "PNG")
    return {"window_title": "doc"}


class Patched(unittest.TestCase):
    def patch(self, obj, name, **kw):
        p = mock.patch.object(obj, name, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def setUp(self):
        safety.clear_stop()
        android.reset_cache()
        self.patch(relay, "ENABLED", new=False)  # relay 경로는 test_relay.py 에서 따로 본다
        self.patch(safety, "overlay_start")
        self.list_windows = self.patch(driver, "list_windows", return_value=[WIN])
        self.patch(driver, "window_title", return_value="doc")
        self.patch(driver, "window_screenshot", side_effect=shot)
        self.click = self.patch(driver, "click_screen_point")
        self.type = self.patch(driver, "type_text")
        self.press = self.patch(driver, "press_key")
        self.wheel = self.patch(driver, "scroll")
        self.elements = self.patch(driver, "window_elements", return_value=("", [], {}))
        actions._LAST_HIT.clear()
        observe.OBSERVER.reported = observe.OBSERVER.latest = None


class SmallWindows(Patched):
    """폭 300pt 이하라도 일반 앱 창은 대상이 된다(기본 계산기 창은 폭 230pt). 보조 창은 계속 뺀다."""
    CALC = {**WIN, "window_id": 9, "pid": 4, "app_name": "Calculator", "title": "계산기", "z_index": 0,
            "bounds": {"x": 10, "y": 10, "width": 230, "height": 408}}
    HELPERS = [
        {**WIN, "window_id": 21, "app_name": "Helper", "title": "", "pid": 999999, "z_index": 1,
         "bounds": {"x": 0, "y": 0, "width": 240, "height": 300}},                              # 제목 없는 백그라운드 앱 창
        {**WIN, "window_id": 22, "title": "tip", "z_index": 2, "bounds": {"x": 0, "y": 0, "width": 60, "height": 20}},  # 아주 작은 창
        {**WIN, "window_id": 23, "title": "glass", "alpha": 0.0, "z_index": 3,
         "bounds": {"x": 0, "y": 0, "width": 400, "height": 400}},                              # 투명 창
        {**WIN, "window_id": 24, "title": "palette", "layer": 3, "z_index": 4},                 # 떠 있는 도구 창
    ]

    def test_small_app_window_is_listed_and_resolved(self):
        self.list_windows.return_value = [self.CALC]
        self.assertEqual([w["window_id"] for w in json.loads(server.list_targets())], [9])
        self.assertEqual(actions.resolve_window({"app": "Calculator"})["window_id"], 9)

    def test_helper_windows_stay_out(self):
        # 제목 없는 창·투명 창은 macOS 에서만 여기서 거른다. Windows·Linux 는 창 목록(_win32·_x11)이 이미 거르므로
        # driver_pc.is_app_window 는 크기와 층만 본다.
        helpers = self.HELPERS if sys.platform == "darwin" else [w for w in self.HELPERS if w["window_id"] not in (21, 23)]
        self.list_windows.return_value = [*helpers, WIN]
        self.assertEqual([w["window_id"] for w in json.loads(server.list_targets())], [7])
        self.assertEqual(actions.resolve_window(None)["window_id"], 7)


class LocalizedAppNames(Patched):
    """macOS 앱 이름은 시스템 언어로 바뀐다(System Settings → 시스템 설정). 영어 이름으로도 대상을 고른다."""
    SETTINGS = {**WIN, "window_id": 71, "pid": 12, "app_name": "시스템 설정", "app_alias": "System Settings", "title": ""}

    def test_english_name_resolves_localized_window(self):
        self.list_windows.return_value = [self.SETTINGS]
        self.patch(driver, "is_app_window", return_value=True)  # 제목 없는 창의 일반 앱 판정은 SmallWindows 가 본다
        self.assertEqual(actions.resolve_window({"app": "System Settings"})["window_id"], 71)
        self.assertEqual(actions.resolve_window({"app": "시스템 설정"})["window_id"], 71)
        with self.assertRaises(actions.ActionError):
            actions.resolve_window({"app": "Safari"})


class EngineApi(Patched):
    def test_devices_name_kind_and_size(self):
        self.list_windows.return_value = [WIN, PHONE, {**WIN, "window_id": 8, "layer": 3}]
        got = engine.devices_json()
        self.assertEqual([d["id"] for d in got], ["window:7", "android:emu-1"])
        self.assertEqual(got[0]["name"], "Editor · doc")
        self.assertEqual(got[1]["kind"], "android")

    def test_input_goes_to_the_driver(self):
        engine.tap("window:7", 0.5, 0.5)
        self.assertEqual(self.click.call_args.args[1:], (210.0, 170.0))
        engine.type_text("window:7", "hi")
        engine.key("window:7", "return")
        engine.scroll("window:7", "down", 99)
        self.type.assert_called_once_with(WIN, "hi")
        self.press.assert_called_once_with(WIN, "return")
        self.wheel.assert_called_once_with(WIN, "down", 20)

    def test_bad_device_direction_and_stop(self):
        with self.assertRaises(LookupError):
            engine.tap("window:404", 0, 0)
        with self.assertRaises(ValueError):
            engine.scroll("window:7", "sideways")
        safety.request_stop("시험")
        with self.assertRaises(safety.Stopped):
            engine.key("window:7", "return")

    def test_polled_frames_are_jpeg(self):
        frames = engine._poll_frames(WIN, 400, 0)
        self.assertTrue(next(frames).startswith(b"\xff\xd8"))
        frames.close()


class Actions(Patched):
    def run_steps(self, *steps, **target):
        return actions.run_actions(target or None, list(steps), prefetch=False)

    def titles(self, *seq):
        """창 제목 조회가 차례로 돌려줄 값. 다 쓰면 마지막 값을 계속 돌려준다."""
        it = iter(seq)
        last = [seq[-1]]

        def nxt(_wid):
            last[0] = next(it, last[0])
            return last[0]
        self.patch(driver, "window_title", side_effect=nxt)

    def test_title_change_after_click_in_same_call_blocks_typing(self):
        # 조작 전 "doc", 두 클릭 직후 "doc", 입력 직전 "other": 클릭 뒤 바뀐 창에 글자를 넣지 않는다
        self.titles("doc", "doc", "doc", "other")
        res = self.run_steps({"click": {"x": 4, "y": 6}}, {"click": {"x": 5, "y": 6}}, {"type": "hi"})
        self.assertFalse(res["ok"], res)
        self.assertIn("창 제목이 바뀌었습니다", res["error"])
        self.type.assert_not_called()

    def test_title_change_caused_by_the_click_itself_is_accepted(self):
        # 클릭이 제목을 바꾸고(doc → new) 입력 직전까지 그대로면 입력한다
        self.titles("doc", "new")
        res = self.run_steps({"click": {"x": 4, "y": 6}}, {"type": "hi"})
        self.assertTrue(res["ok"], res)
        self.type.assert_called_once()

    def test_title_change_before_typing_in_next_call_blocks_typing(self):
        self.titles("doc")
        self.assertTrue(self.run_steps({"click": {"x": 4, "y": 6}})["ok"])  # 뒤에 입력이 없는 클릭만 한 호출
        self.titles("doc", "other")  # 다음 호출: 조작 전 "doc", 입력 직전 "other"
        res = self.run_steps({"type": "hi"})
        self.assertFalse(res["ok"], res)
        self.assertIn("창 제목이 바뀌었습니다", res["error"])
        self.titles("doc", "other")
        res = self.run_steps({"key": "return"})
        self.assertFalse(res["ok"], res)  # return 키도 같은 확인을 거친다
        self.press.assert_not_called()
        self.type.assert_not_called()

    def test_expect_title_still_checked_in_next_call(self):
        self.titles("doc")
        self.assertTrue(self.run_steps({"click": {"x": 4, "y": 6}})["ok"])
        res = self.run_steps({"type": {"text": "hi", "expect_title": "메모"}})
        self.assertFalse(res["ok"], res)
        self.assertIn("예상과 다릅니다", res["error"])
        self.type.assert_not_called()

    def test_click_by_xy_text_and_element(self):
        self.patch(ocr, "read_text", return_value=[{"text": "확인", "box": [0, 0, 20, 10]}])
        el = {"role": "AXButton", "label": "저장", "frame": {"x": 1, "y": 2, "w": 10, "h": 10}}
        self.elements.return_value = ("", [el], {})
        res = self.run_steps({"click": {"x": 4, "y": 6}}, {"click": {"text": "확인"}}, {"click": {"element": "저장"}})
        self.assertTrue(res["ok"], res)
        self.assertEqual([d["via"] for d in res["done"]], ["xy", "ocr", "ax"])
        self.assertEqual(self.click.call_args.args[1:], (6, 7))

    def test_type_key_scroll_wait(self):
        res = self.run_steps({"type": "hello"}, {"key": "return"}, {"key": {"key": "l", "modifiers": ["cmd"]}},
                             {"scroll": {"direction": "up"}}, {"wait": 0}, {"wait_title": "do"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.press.call_count, 2)
        self.wheel.assert_called_once_with(WIN, "up", 3)

    def test_failure_stops_the_batch(self):
        self.patch(ocr, "read_text", return_value=[])
        res = self.run_steps({"click": {"text": "없는 글자"}}, {"type": "never"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["failed_index"], 0)
        self.type.assert_not_called()

    def test_errors_are_reported(self):
        for step in ({"nope": 1}, {"click": {"element": "x", "fallback_ocr": False}},
                     {"wait_title": {"contains": "zzz", "timeout": 0}}, {"wait_for": {"text": "zzz", "timeout": 0}},
                     {"type": {"text": "a", "expect_title": "other"}}):
            self.assertFalse(self.run_steps(step)["ok"], step)

    def test_missing_window(self):
        self.list_windows.return_value = []
        self.assertIn("창", self.run_steps({"wait": 0})["error"])
        with self.assertRaises(actions.ActionError):
            actions.resolve_window({"pid": 3, "window_id": 7})

    def test_wait_for_uses_accessibility_first(self):
        self.elements.return_value = ("", [{"role": "AXStaticText", "value": "완료"}], {})
        res = self.run_steps({"wait_for": "완료"})
        self.assertEqual(res["done"][0]["via"], "ax")

    def test_wait_for_does_not_block_on_slow_ocr(self):
        """페이지가 뜨는 동안 OCR 이 몇 초씩 걸려도 접근성 트리에 글자가 나오면 바로 끝낸다(Safari 검색 결과 대기)."""
        import threading
        release = threading.Event()
        self.addCleanup(release.set)
        self.patch(actions, "find_text_on_screen", side_effect=lambda *a: release.wait(5) and None)
        self.elements.side_effect = [("", [], {}), ("", [], {}), ("", [{"role": "AXLink", "label": "https://a.example"}], {})]
        t0 = time.monotonic()
        res = self.run_steps({"wait_for": {"text": "https://", "timeout": 4}})
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["done"][0]["via"], "ax")
        self.assertLess(time.monotonic() - t0, 2.0)

    def test_wait_for_falls_back_to_ocr(self):
        self.patch(actions, "find_text_on_screen", return_value=(10.0, 10.0))
        res = self.run_steps({"wait_for": {"text": "그림 속 글자", "timeout": 3}})
        self.assertEqual(res["done"][0]["via"], "ocr")


class RememberedPosition(Patched):
    def test_second_search_reads_only_the_old_place(self):
        hit = {"text": "확인", "box": [100, 100, 140, 120]}
        near = {"text": "확인", "box": [40, 20, 80, 40]}
        read = self.patch(ocr, "read_text", side_effect=lambda p, fast=False: [near] if Image.open(io.BytesIO(p)).width < 400 else [hit])
        first = actions.find_text_on_screen(WIN, "확인")
        second = actions.find_text_on_screen(WIN, "확인")
        self.assertEqual(first, second)
        self.assertLess(Image.open(io.BytesIO(read.call_args.args[0])).width, 400)
        self.assertEqual(read.call_count, 2)

    def test_changed_place_reads_the_whole_window_again(self):
        hit = {"text": "확인", "box": [100, 100, 140, 120]}
        read = self.patch(ocr, "read_text", side_effect=lambda p, fast=False: [] if Image.open(io.BytesIO(p)).width < 400 else [hit])
        actions.find_text_on_screen(WIN, "확인")
        self.assertIsNotNone(actions.find_text_on_screen(WIN, "확인"))
        self.assertEqual(read.call_count, 3)


class ObserveAndServer(Patched):
    def test_second_observation_without_change_has_no_image(self):
        first = observe.OBSERVER.observe(WIN, include_ax=False, max_age_s=-1)  # Windows 시계는 눈금이 커서 0초는 캐시로 보인다
        second = observe.OBSERVER.observe(WIN, include_ax=False, max_age_s=-1)
        self.assertTrue(first["changed"])
        self.assertFalse(second["changed"])
        self.assertNotIn("image", second)

    def test_changed_region_is_cropped(self):
        observe.OBSERVER.observe(WIN, include_ax=False, max_age_s=-1)

        def changed(pid, window_id, out, max_dim=None):
            im = Image.new("RGB", (400, 300), "white")
            im.paste((0, 0, 0), (100, 100, 200, 200))
            im.save(out, "PNG")
            return {"window_title": "doc"}

        driver.window_screenshot.side_effect = changed
        res = observe.OBSERVER.observe(WIN, include_ax=False, max_age_s=-1)
        self.assertEqual(res["image_offset"], [76, 76])
        self.assertLess(Image.open(io.BytesIO(res["image"])).width, 400)

    def test_tools(self):
        self.assertIn("Editor", server.list_targets())
        self.assertEqual(len(server.observe(app="Editor", include_ax=False)), 2)
        self.assertTrue(json.loads(server.act([{"wait": 0}]))["ok"])
        self.assertTrue(json.loads(server.stop("시험"))["stopped"])
        self.assertFalse(json.loads(server.act([{"wait": 0}]))["ok"])
        self.assertFalse(json.loads(server.resume())["stopped"])

    def test_act_with_observe_returns_the_result_screen(self):
        self.patch(server, "SETTLE_S", new=0)
        out = server.act([{"wait": 0}], observe=True)
        self.assertTrue(json.loads(out[0])["ok"])
        self.assertEqual(len(out), 3)

    def test_act_reports_a_closed_window(self):
        self.patch(server, "SETTLE_S", new=0)
        self.patch(actions, "resolve_window", side_effect=[WIN, actions.ActionError("닫힘")])
        self.assertIn("관찰 실패", server.act([{"wait": 0}], observe=True)[1])

    def test_status_and_agent_task_without_credentials(self):
        self.patch(claude_loop, "has_credentials", return_value=False)
        self.patch(android, "list_devices", return_value=[])
        self.patch(driver, "available", return_value=True)
        self.patch(driver, "permissions", return_value={"accessibility": False, "screen_recording": True})
        self.assertIn("ask_user", json.loads(server.status()))
        self.assertIn("error", json.loads(server.agent_task("x")))


class Http(Patched):
    def setUp(self):
        super().setUp()
        self.server, url = web.serve(token="t")
        self.base = url.split("/#")[0]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def get(self, path, token="t"):
        req = urllib.request.Request(self.base + path, headers={"X-Fast-Device-Use-Token": token})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_server_listens_on_loopback_only(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_pages_and_errors(self):
        self.assertIn(b"<html", self.get("/")[1].lower())
        self.assertEqual(self.get("/api/stats?device=x")[0], 200)
        self.assertEqual(self.get("/nope")[0], 404)
        self.assertEqual(self.get("/api/stream?device=window:404")[0], 404)
        self.assertEqual(self.get("/api/devices", token="")[0], 403)

    def test_every_input_kind_is_dispatched(self):
        for req in ({"type": "text", "text": "a"}, {"type": "key", "key": "tab"},
                    {"type": "scroll", "direction": "up"}, {"type": "tap", "x": 0, "y": 0}):
            web.handle_input({"device": "window:7", **req})
        self.assertEqual((self.type.call_count, self.press.call_count, self.wheel.call_count, self.click.call_count),
                         (1, 1, 1, 1))


class FewerCalls(Patched):
    """모델 호출을 줄이는 observe·act 규칙: 대상 없는 observe 는 목록만, app 은 제목으로도 맞춤, 변화가 없으면 화면과 그 사실을 함께."""
    CALC = {**WIN, "window_id": 11, "pid": 5, "app_name": "ApplicationFrameHost", "title": "계산기", "z_index": 1}

    def test_observe_without_target_sends_only_the_list(self):
        out = server.observe()
        self.assertIsInstance(out, str)
        head = json.loads(out)
        self.assertEqual([w["window_id"] for w in head["targets"]], [7])
        self.assertIn("화면은 보내지 않았습니다", head["note"])

    def test_app_matches_a_window_title_and_sends_list_with_screen(self):
        self.list_windows.return_value = [WIN, self.CALC]
        out = server.observe(app="계산기")
        self.assertEqual(len(out), 2)
        head = json.loads(out[0])
        self.assertEqual(head["window"]["window_id"], 11)
        self.assertEqual({w["window_id"] for w in head["targets"]}, {7, 11})

    def test_several_matching_windows_return_the_list_only(self):
        self.list_windows.return_value = [WIN, {**WIN, "window_id": 8, "z_index": 1}]
        head = json.loads(server.observe(app="Editor"))
        self.assertEqual([w["window_id"] for w in head["targets"]], [7, 8])
        self.assertIn("2개 창", head["note"])

    def test_no_match_returns_an_error_with_the_list(self):
        head = json.loads(server.observe(app="없는앱"))
        self.assertFalse(head["ok"])
        self.assertEqual([w["window_id"] for w in head["targets"]], [7])

    def test_act_reaches_a_window_found_by_title(self):
        self.list_windows.return_value = [WIN, self.CALC]
        res = json.loads(server.act([{"wait": 0}], app="계산기"))
        self.assertTrue(res["ok"])
        self.assertEqual(res["window"]["window_id"], 11)

    def test_act_without_change_sends_the_full_screen_and_says_so(self):
        self.patch(server, "SETTLE_S", new=0)
        server.observe(window_id=7)
        out = server.act([{"wait": 0}], window_id=7, observe=True)
        self.assertEqual(len(out), 3)
        head = json.loads(out[1])
        self.assertFalse(head["changed_after_action"])
        self.assertIn("변화를 확인하지 못했습니다", head["note"])
        self.assertTrue(head["image_is_full_window"])


class AndroidCommands(unittest.TestCase):
    def setUp(self):
        android.reset_cache()

    def fake(self, args, **kw):
        cmd = " ".join(args)
        out = "List of devices attached\nemu-1\tdevice\n" if cmd.endswith("devices") else \
            "Physical size: 1080x2400\n" if "wm size" in cmd else \
            '<?xml version="1.0"?><hierarchy><node text="A" bounds="[0,0][2,2]"/></hierarchy>' if "uiautomator" in cmd else ""
        if kw.get("text"):
            return mock.Mock(returncode=0, stdout=out, stderr="")
        return mock.Mock(returncode=0, stdout=out.encode(), stderr=b"")

    def test_commands(self):
        agent = mock.Mock()
        agent.call.side_effect = lambda op, **kw: {"ok": True, "nodes": [{"text": "A", "b": [0, 0, 2, 2]}]} \
            if op == "dump" else {"ok": True}
        with mock.patch.object(android, "ADB", "adb"), mock.patch("subprocess.run", side_effect=self.fake), \
                mock.patch.object(android.android_agent, "get", return_value=agent):
            self.assertEqual(android.list_devices()[0]["bounds"]["height"], 2400)
            self.assertEqual(android.elements("emu-1")[0]["label"], "A")
            android.tap("emu-1", 1.4, 2.6)
            self.assertEqual(agent.call.call_args.kwargs | {}, {"sock_timeout": 10, "x": 1.4, "y": 2.6})
            android.swipe("emu-1", 0, 0, 1, 1)
            android.press_key("emu-1", "back")
            self.assertEqual(agent.call.call_args.kwargs["code"], 4)
            with self.assertRaises(RuntimeError):
                android.press_key("emu-1", "f13")
            with tempfile.TemporaryDirectory() as tmp:
                android.screenshot("emu-1", str(Path(tmp) / "a.png"))

    def test_adb_failure_and_absence(self):
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=1, stderr=b"offline")):
            with self.assertRaises(RuntimeError):
                android.tap("emu-1", 0, 0)
        with mock.patch.object(android, "ADB", ""):
            self.assertEqual(android.list_devices(), [])


class Scenario(Patched):
    def write(self, tmp, body):
        path = Path(tmp) / "s.yaml"
        path.write_text(body, encoding="utf-8")
        return str(path)

    def test_pass_fail_and_skip(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(scenario, "RUNS", Path(tmp) / "runs"):
            ok = scenario.run(self.write(tmp, "name: a\nsteps:\n - do: [{wait: 0}]\n   expect: {title_contains: doc}\n"),
                              record=False)
            self.assertEqual((ok["status"], ok["passed"]), ("passed", 1))
            self.assertTrue((Path(ok["run_dir"]) / "report.md").exists())
            bad = scenario.run(self.write(tmp, "name: b\nsteps:\n - do: [{wait: 0}]\n   expect: {title_contains: zz}\n"),
                               record=False)
            self.assertEqual(bad["status"], "failed")
            skip = scenario.run(self.write(tmp, "name: c\nmanual_preconditions: [login]\nsteps: []\n"), record=False)
            self.assertEqual(skip["status"], "skipped")

    def test_cli(self):
        with mock.patch.object(sys, "argv", ["run", "stop"]), mock.patch("builtins.print"):
            cli.main()
        self.assertIsNotNone(safety.stop_reason())
        with mock.patch.object(sys, "argv", ["run", "resume"]), mock.patch("builtins.print"):
            cli.main()
        self.assertIsNone(safety.stop_reason())


class Entry(unittest.TestCase):
    def test_version_and_subcommands(self):
        with mock.patch("builtins.print") as out:
            entry.main(["--version"])
        out.assert_called_once_with("0.4.1")
        with mock.patch.object(sys, "argv", ["x"]), mock.patch.object(web, "main") as serve:
            entry.main(["devices"])
            self.assertEqual(sys.argv[1:], ["devices"])
        serve.assert_called_once()
        with mock.patch.object(sys, "argv", ["x"]), mock.patch.object(server, "main") as mcp:
            entry.main(["mcp"])
        mcp.assert_called_once()

    def test_child_process_command(self):
        self.assertEqual(safety.self_command("voice")[1:], ["-m", "fast_device_use.voice"])
        with mock.patch.object(safety, "FROZEN", True):
            self.assertEqual(safety.self_command("voice")[1:], ["voice"])


class Voice(unittest.TestCase):
    def tearDown(self):
        safety.clear_stop()

    def test_resume_command_and_inbox(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(voice, "INBOX", Path(tmp) / "i.jsonl"), \
                mock.patch.object(voice, "speak"):
            self.assertEqual(voice.read_inbox(), {"items": [], "next": 0})
            self.assertEqual(voice.handle_text("재개"), "resume")
            self.assertEqual(voice.handle_text("저장해 줘"), "command")
            self.assertEqual(voice.read_inbox()["items"][0]["text"], "저장해 줘")

    def test_listen_loop_turns_speech_into_a_command(self):
        loud = (np.ones(voice.FRAME, dtype=np.int16) * 9000).tobytes()
        quiet = np.zeros(voice.FRAME, dtype=np.int16).tobytes()
        proc = mock.Mock(stdout=io.BytesIO(loud * 10 + quiet * 40))
        with mock.patch("subprocess.Popen", return_value=proc), mock.patch.object(voice, "mic_index", return_value="0"), \
                mock.patch.object(voice, "transcribe", return_value={"text": "정지"}), \
                mock.patch.object(voice, "speak"), mock.patch.object(voice, "hush"):
            voice.listen_loop(lambda m: None)
        self.assertIsNotNone(safety.stop_reason())

    def test_daemon_controls(self):
        with mock.patch.object(voice, "voice_running", return_value=True):
            self.assertEqual(voice.start_daemon(), {"running": True})
        with mock.patch.object(voice, "voice_running", return_value=False):
            self.assertEqual(voice.stop_daemon(), {"running": False})


class Helpers(unittest.TestCase):
    def test_recorder_needs_a_screen_device(self):
        with mock.patch("subprocess.run", return_value=mock.Mock(stderr="[3] Capture screen 0")):
            self.assertEqual(recorder._device_index(0), "3")
            with self.assertRaises(RuntimeError):
                recorder._device_index(9)
        self.assertEqual(recorder.ScreenRecorder("x.mp4").stop(), {})

    def test_effects_are_off_with_zero(self):
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "0"}), mock.patch("subprocess.Popen") as popen:
            fx.move(1, 1)
            fx.click(1, 1)
            fx.step("a")
            fx.stop()
        popen.assert_not_called()


class FxEffects(Patched):
    """조작 효과(커서·창 빛·폰 틀 표시)는 보이기만 하고, 누르는 자리와 멈춤 판정을 바꾸지 않는다."""

    def setUp(self):
        super().setUp()
        self.sent = []
        self.patch(fx, "_available", return_value=True)  # 도우미가 있다고 본다. 실제로 띄우지는 않는다
        self.patch(fx, "send", side_effect=lambda **m: self.sent.append(m))
        self.patch(actions, "FX_GLIDE_MS", new=0)
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.patch(safety, "STATE", new=Path(state.name))

    def act(self, fx_on, steps, target=None):
        """act(observe=true) 의 조작 결과와 관찰 결과에서 시간 값을 뺀 것."""
        def strip(v):
            if isinstance(v, dict):
                return {k: strip(x) for k, x in v.items() if not k.endswith("ms") and k not in ("timing", "age_s")}
            if isinstance(v, list):
                return [strip(x) for x in v]
            return v
        observe.OBSERVER.reported = observe.OBSERVER.latest = None
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "1" if fx_on else "0"}):
            res = server.act(steps, **(target or {}), observe=True)
        return [strip(json.loads(x)) for x in res if isinstance(x, str)]

    def test_on_by_default_on_every_desktop_os(self):
        env = {k: v for k, v in os.environ.items() if k != "FAST_DEVICE_USE_FX"}
        with mock.patch.dict(os.environ, env, clear=True):
            for platform in ("darwin", "win32", "linux"):
                with mock.patch.object(fx.sys, "platform", platform):
                    self.assertTrue(fx.wanted(), platform)
                    with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "0"}):
                        self.assertFalse(fx.wanted(), platform)

    def test_effects_do_not_change_where_it_clicks_or_the_result(self):
        steps = [{"click": {"x": 40, "y": 60}}, {"type": "hi"}]
        off = self.act(False, steps)
        clicks_off = [c.args[1:] for c in self.click.call_args_list]
        self.assertEqual(self.sent, [])
        self.click.reset_mock()
        on = self.act(True, steps)
        clicks_on = [c.args[1:] for c in self.click.call_args_list]
        self.assertEqual(clicks_on, clicks_off)
        self.assertEqual(on, off)  # 조작 결과와 관찰(바뀜·멈춤 판정)이 같다
        self.assertTrue(on[1]["changed"])
        kinds = [m["k"] for m in self.sent]
        self.assertEqual(kinds[0], "frame")  # 창 빛이 먼저 켜지고
        self.assertEqual(self.sent[0]["wid"], WIN["window_id"])
        self.assertEqual(kinds[-1], "unframe")  # 끝나면 꺼진다
        self.assertEqual(self.sent[-1]["after"], actions.FX_LINGER_S)
        cursor = next(m for m in self.sent if m["k"] == "click")
        self.assertEqual((cursor["x"], cursor["y"]), clicks_on[0])  # 커서는 실제로 누른 자리에 그린다

    def test_a_stopped_act_turns_the_glow_off_at_once(self):
        self.click.side_effect = safety.Stopped("Esc")
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "1"}):
            res = actions.run_actions(None, [{"click": {"x": 4, "y": 6}}], prefetch=False)
        self.assertFalse(res["ok"])
        self.assertEqual(self.sent[-1], {"k": "unframe", "after": 0.0})

    def test_an_unexpected_error_still_turns_the_glow_off(self):
        self.click.side_effect = KeyError("x")
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "1"}), self.assertRaises(KeyError):
            actions.run_actions(None, [{"click": {"x": 4, "y": 6}}], prefetch=False)
        self.assertEqual(self.sent[-1], {"k": "unframe", "after": 0.0})
        self.list_windows.return_value = [PHONE]
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "1"}), self.assertRaises(KeyError):
            actions.run_actions({"window_id": -1}, [{"click": {"x": 4, "y": 6}}], prefetch=False)
        self.assertFalse(fx.phone_state("emu-1")["active"])

    def test_phone_mark_survives_a_bad_file_and_keeps_serials_apart(self):
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "1"}):
            fx._phone_file("emu-1").write_text("[]")
            self.assertEqual(fx.phone_state("emu-1"), {"active": False})
            fx.phone_mark("emu-1", active=True, x=0.5, y=0.5)
            self.assertNotEqual(fx._phone_file("emu-1"), fx._phone_file("emu_1"))
            self.assertFalse(fx.phone_state("emu_1")["active"])
            self.assertTrue(fx.phone_state("emu-1")["active"])
        self.assertEqual([p.name for p in safety.STATE.iterdir() if p.suffix == ".tmp"], [])

    def test_phone_is_marked_for_the_viewer_not_drawn_on_the_mac(self):
        self.list_windows.return_value = [PHONE]
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "1"}):
            res = actions.run_actions({"window_id": -1}, [{"click": {"x": 100, "y": 150}}, {"type": "a"}],
                                      prefetch=False)
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.sent, [])  # Mac 화면에는 아무것도 그리지 않는다
        pt = self.click.call_args.args[1:]
        m = fx.phone_state("emu-1")
        self.assertFalse(m["active"])  # 조작이 끝났다
        self.assertEqual((m["tap"]["x"], m["tap"]["y"]),
                         (round((pt[0] - 10) / 400, 4), round((pt[1] - 20) / 300, 4)))
        self.assertLess(m["tap"]["age"], 5)
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "0"}):
            fx.phone_mark("emu-1", active=True, x=0.1, y=0.1)  # 끄면 남기지 않는다
        self.assertFalse(fx.phone_state("emu-1")["active"])

    def test_ios_is_marked_for_the_viewer_like_android(self):
        self.list_windows.return_value = [IPHONE]
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "1"}):
            res = actions.run_actions({"window_id": -1000}, [{"click": {"x": 100, "y": 200}}], prefetch=False)
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.sent, [])  # Mac 화면에는 아무것도 그리지 않는다
        pt = self.click.call_args.args[1:]
        m = fx.phone_state("SIM-1")
        self.assertFalse(m["active"])
        self.assertEqual((m["tap"]["x"], m["tap"]["y"]), (round(pt[0] / 400, 4), round(pt[1] / 800, 4)))

    def test_viewer_reads_the_phone_mark(self):
        server_, url = web.serve(token="t")
        threading.Thread(target=server_.serve_forever, daemon=True).start()
        self.addCleanup(server_.server_close)
        self.addCleanup(server_.shutdown)
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "1"}):
            fx.phone_mark("emu-1", active=True, x=0.25, y=0.5)

        def get(dev, token="t"):
            req = urllib.request.Request(url.split("/#")[0] + "/api/fx?device=" + dev,
                                         headers={"X-Fast-Device-Use-Token": token})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, None
        code, m = get("android:emu-1")
        self.assertEqual(code, 200)
        self.assertTrue(m["active"])
        self.assertEqual((m["tap"]["x"], m["tap"]["y"]), (0.25, 0.5))
        self.assertLess(m["age"], 5)
        self.assertEqual(get("window:7")[1], {"active": False})
        self.assertEqual(get("android:emu-1", token="x")[0], 403)
        with mock.patch.dict(os.environ, {"FAST_DEVICE_USE_FX": "1"}):
            fx.phone_mark("SIM-1", active=True, x=0.5, y=0.75)
        code, m = get("ios:SIM-1")
        self.assertEqual(code, 200)
        self.assertTrue(m["active"])
        self.assertEqual((m["tap"]["x"], m["tap"]["y"]), (0.5, 0.75))


class ModelLoop(Patched):
    def test_model_tool_calls_drive_the_window(self):
        s = claude_loop.Session({})
        s.screenshot_block()
        for name, inp in (("left_click", {"coordinate": [4, 6]}), ("type", {"text": "a"}), ("key", {"text": "cmd+l"}),
                          ("scroll", {"scroll_direction": "down"}), ("wait", {"duration": 0}),
                          ("mouse_move", {}), ("zoom", {"region": [0, 0, 10, 10]})):
            s.execute(name, inp)
        self.assertEqual((self.click.call_count, self.type.call_count, self.press.call_count), (1, 1, 1))
        with self.assertRaises(ValueError):
            s.execute("left_click", {})
        with self.assertRaises(ValueError):
            s.execute("fly", {})

    def test_run_task_stops_when_the_model_stops(self):
        msg = types.SimpleNamespace(stop_reason="end_turn", content=[types.SimpleNamespace(type="text", text="끝")],
                                    usage=types.SimpleNamespace(input_tokens=1, output_tokens=2,
                                                                cache_read_input_tokens=0))
        stream = mock.MagicMock()
        stream.__enter__.return_value = stream
        stream.__iter__.return_value = iter([])
        stream.get_final_message.return_value = msg
        fake = types.ModuleType("anthropic")
        fake.Anthropic = mock.Mock()
        fake.Anthropic.return_value.beta.messages.stream.return_value = stream
        with mock.patch.dict(sys.modules, {"anthropic": fake}):
            res = claude_loop.run_task("목표", {})
        self.assertEqual((res["done"], res["text"]), (True, "끝"))




class ScenarioWithBrowser(Patched):
    def test_launched_browser_is_recorded_and_closed(self):
        self.patch(scenario, "launch_browser", return_value={"pid": 3, "window_id": 7})
        quit_browser = self.patch(scenario, "quit_browser")
        rec = self.patch(scenario, "ScreenRecorder").return_value
        rec.stop.return_value = {"path": "r.mp4"}
        self.patch(scenario.time, "sleep")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(scenario, "RUNS", Path(tmp)):
            path = Path(tmp) / "s.yaml"
            path.write_text("name: w\nsetup:\n  launch_browser: {url: 'about:blank'}\nteardown: {quit_launched: true}\n"
                            "steps:\n - do: [{wait: 0}]\n", encoding="utf-8")
            res = scenario.run(str(path))
        self.assertEqual((res["status"], res["video"]["path"]), ("passed", "r.mp4"))
        quit_browser.assert_called_once_with(3)

    def test_server_runs_a_scenario_file(self):
        run = self.patch(scenario, "run", return_value={"status": "passed", "steps": []})
        self.assertEqual(json.loads(server.run_scenario("scenarios/demo-ddg-search.yaml", record=False))["status"],
                         "passed")
        self.assertTrue(run.call_args.args[0].endswith("demo-ddg-search.yaml"))


if __name__ == "__main__":
    unittest.main()


class UiaFallback(unittest.TestCase):
    """UIA 를 쓸 수 없는 곳(comtypes 없음)에서는 바로 빈 목록을 돌려주고, 조회를 다시 시도하지 않는다."""

    def test_unavailable_uia_returns_empty_quickly(self):
        if sys.platform == "win32":
            self.skipTest("Windows 에서는 실제 UIA 를 쓴다")
        from fast_device_use import _uia
        t = time.perf_counter()
        self.assertEqual(_uia.elements(1, "x"), [])
        self.assertEqual(_uia.elements(1), [])
        self.assertLess(time.perf_counter() - t, 3)
        self.assertTrue(_uia._failed)


class FakeUia(unittest.TestCase):
    """_uia 를 가짜 UIA 객체로 시험한다(comtypes·Windows 없이). 형식·거르기·시간 상한·막힘 처리를 본다."""

    @staticmethod
    def el(name, ctype=50000, rect=(10, 20, 110, 60), value=None, autoid="", enabled=True):
        r = types.SimpleNamespace(left=rect[0], top=rect[1], right=rect[2], bottom=rect[3])
        e = types.SimpleNamespace(CachedName=name, CachedControlType=ctype, CachedBoundingRectangle=r,
                                  CachedAutomationId=autoid, CachedIsEnabled=enabled)
        e.GetCachedPropertyValue = lambda pid: value
        return e

    def fake_uia(self, els, delay=0.0):
        found = types.SimpleNamespace(Length=len(els), GetElement=lambda i: els[i])

        delays = [delay]

        def find(scope, cond, cache):
            time.sleep(delays.pop() if delays else 0.0)  # 첫 조회만 늦다
            return found
        root = types.SimpleNamespace(FindAllBuildCache=find)
        return types.SimpleNamespace(ElementFromHandle=lambda hwnd: root)

    def start(self, uia):
        """실제 _serve 대신 가짜 uia 로 같은 처리 고리를 돌리는 작업 스레드를 붙인다."""
        from fast_device_use import _uia
        self.u = _uia
        for name, value in (("_jobs", __import__("queue").Queue()), ("_busy", threading.Event()),
                            ("_ready", threading.Event()), ("_failed", []), ("ENABLED", True), ("TIMEOUT_S", 0.3)):
            p = mock.patch.object(_uia, name, value)
            p.start()
            self.addCleanup(p.stop)

        def serve():
            _uia._ready.set()
            while True:
                hwnd, reply = _uia._jobs.get()
                if hwnd is None:
                    return
                try:
                    reply.put(("ok", _uia._read(uia, None, None, hwnd)))
                except Exception as e:  # noqa: BLE001
                    reply.put(("err", repr(e)))
                finally:
                    _uia._busy.clear()
        worker = threading.Thread(target=serve, daemon=True)
        worker.start()
        p = mock.patch.object(_uia, "_worker", worker)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(lambda: _uia._jobs.put((None, None)))

    def test_reads_cached_properties_in_driver_format(self):
        self.start(self.fake_uia([self.el("Click", value="v", autoid="btn1"),
                                  self.el("계산기", ctype=50032),               # 창 틀은 뺀다
                                  self.el("zero", rect=(0, 0, 0, 0)),          # 크기 0 은 뺀다
                                  self.el("", ctype=50004, value="hello")]))
        els = self.u.elements(7)
        self.assertEqual(els[0], {"role": "Button", "label": "Click", "value": "v", "description": "btn1",
                                  "frame": {"x": 10.0, "y": 20.0, "w": 100.0, "h": 40.0}})
        self.assertEqual([e["role"] for e in els], ["Button", "Edit"])

    def test_query_filters_on_name_value_and_automation_id(self):
        self.start(self.fake_uia([self.el("Seven", autoid="num7Button"), self.el("Eight"), self.el("", ctype=50004, value="7 8")]))
        self.assertEqual([e.get("label") for e in self.u.elements(7, "num7")], ["Seven"])
        self.assertEqual(len(self.u.elements(7, "78")), 1)  # 공백을 무시한다
        self.assertEqual(len(self.u.elements(7, "seven", max_elements=0)), 0)

    def test_a_hung_app_times_out_and_does_not_pile_up(self):
        self.start(self.fake_uia([self.el("Click")], delay=0.8))
        t = time.perf_counter()
        self.assertEqual(self.u.elements(7), [])           # 0.3초 상한
        self.assertEqual(self.u.elements(7), [])           # 앞 조회가 막혀 있으면 기다리지 않는다
        self.assertLess(time.perf_counter() - t, 0.6)
        time.sleep(0.7)
        self.assertEqual([e["label"] for e in self.u.elements(7)], ["Click"])  # 풀리면 다시 쓴다

    def test_disabled_flag_and_actions_match_element(self):
        self.start(self.fake_uia([self.el("저장", enabled=False), self.el("저장하지 않음")]))
        els = self.u.elements(7, "저장")
        self.assertFalse(els[0]["enabled"])
        self.assertEqual(actions.match_element(els, "저장")["label"], "저장")  # 가장 짧은 이름을 고른다
