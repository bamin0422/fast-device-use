"""relay 공유 계층 시험: 낡은 프레임, 변화 없음, 끊김 뒤 단발 캡처, 유휴 종료, 대상 여럿, 스트림 정리, Android 목록 캐시.

화면·기기 없이 가짜 캡처로 돈다.
"""
import io
import json
import stat
import sys
import tempfile
import threading
import time
import unittest
__import__("os").environ["FAST_DEVICE_USE_FX"] = "0"  # macOS 기본 켬인 조작 효과 창을 시험 중 띄우지 않는다(FxEffects 가 따로 켠다)
from pathlib import Path
from unittest import mock

from PIL import Image

from fast_device_use import actions, android, driver, engine, observe, relay, safety, server

REAL_MODE_FOR = relay._mode_for

WIN = {"window_id": 7, "pid": 3, "app_name": "Editor", "title": "doc", "layer": 0, "z_index": 0,
       "bounds": {"x": 10.0, "y": 20.0, "width": 400.0, "height": 300.0}}
WIN2 = {**WIN, "window_id": 8, "title": "other"}


class Screen:
    """창마다 지금 색을 들고 있는 가짜 화면. change() 는 delay 뒤에 색을 바꾼다(늦게 바뀌는 화면)."""

    def __init__(self):
        self.color = {7: "white", 8: "black"}
        self.calls = 0
        self.fail = False
        self.lock = threading.Lock()

    def shot(self, pid, window_id, out, max_dim=None):
        with self.lock:
            self.calls += 1
            if self.fail:
                raise driver.DriverError("창 캡처 실패(시험)")
            color = self.color[window_id]
        time.sleep(0.01)
        Image.new("RGB", (400, 300), color).save(out, "PNG")
        return {"window_title": "doc"}

    def change(self, window_id, color, delay=0.0):
        def run():
            time.sleep(delay)
            with self.lock:
                self.color[window_id] = color
        threading.Thread(target=run, daemon=True).start()


def color_of(frame):
    return Image.open(io.BytesIO(frame.png)).convert("RGB").getpixel((5, 5))


class Base(unittest.TestCase):
    def patch(self, obj, name, **kw):
        p = mock.patch.object(obj, name, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def setUp(self):
        safety.clear_stop()
        self.screen = Screen()
        self.patch(relay, "ENABLED", new=True)
        self.patch(relay, "_mode_for", return_value=("poll", None))
        self.patch(relay, "ANDROID_STREAM", new=False)  # 진짜 기기에 screenrecord 를 띄우지 않는다
        self.patch(driver, "window_screenshot", side_effect=self.screen.shot)
        self.patch(driver, "window_title", return_value="doc")
        self.patch(driver, "list_windows", return_value=[WIN, WIN2])
        self.patch(safety, "overlay_start")
        self.patch(driver, "watch_changes", create=True, new=None)  # 진짜 접근성 버스·X 서버를 듣지 않는다
        self.addCleanup(relay.stop_all)
        observe.OBSERVER.reported = observe.OBSERVER.latest = None

    def relay_threads(self):
        return [t for t in threading.enumerate() if t.name.startswith("relay-")]


class StaleAndUnchanged(Base):
    def test_result_after_action_is_never_the_frame_from_before(self):
        r, _ = relay.use(WIN)
        first, _ = r.current(float("-inf"))
        self.assertEqual(color_of(first), (255, 255, 255))
        start = relay.begin_action(WIN)
        self.screen.change(7, "red", delay=0.25)  # 조작 뒤 늦게 바뀌는 화면
        end = relay.note_action(WIN)
        f, state = r.settled(start, end, 2.0)
        self.assertEqual(state, "changed")
        self.assertGreaterEqual(f.mono, end)
        self.assertEqual(color_of(f), (255, 0, 0))

    def test_change_during_the_action_counts_as_changed(self):
        r, _ = relay.use(WIN)
        r.current(float("-inf"))
        start = relay.begin_action(WIN)
        self.screen.change(7, "red")  # 버튼처럼 조작이 끝나기 전에 바로 바뀜
        time.sleep(0.15)  # 조작이 끝나기 전에 relay 가 바뀐 화면을 이미 받는다
        end = relay.note_action(WIN)
        f, state = r.settled(start, end, 2.0)
        self.assertEqual(state, "changed")
        self.assertGreaterEqual(f.mono, end)

    def test_small_change_below_the_threshold_still_shows_in_the_frame(self):
        r, _ = relay.use(WIN)
        r.current(float("-inf"))
        def tiny(pid, window_id, out, max_dim=None):
            img = Image.new("RGB", (400, 300), "white")
            img.putpixel((5, 5), (0, 0, 0))  # 문턱(0.1%)보다 작은 변화
            img.save(out, "PNG")
            return {"window_title": "doc"}
        driver.window_screenshot.side_effect = tiny
        end = relay.note_action(WIN)
        f, _ = r.current(end)
        self.assertEqual(color_of(f), (0, 0, 0))  # 마지막 캡처를 돌려준다

    def test_next_step_reads_a_frame_taken_after_the_previous_step(self):
        r, _ = relay.use(WIN)
        r.current(float("-inf"))
        relay.begin_action(WIN)
        with self.screen.lock:
            self.screen.color[7] = "red"  # 1단계가 끝나기 전에 화면이 바뀌었다
        end = relay.note_action(WIN)  # 1단계가 끝남
        f = relay.frame_now(WIN, png_only=True)  # 2단계의 글자 찾기가 쓰는 프레임
        self.assertGreaterEqual(f.mono, end)
        self.assertEqual(color_of(f), (255, 0, 0))

    def test_fresh_relay_without_a_baseline_says_so(self):
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        r, _ = relay.use(WIN)  # 조작 뒤에야 relay 가 떴다
        f, state = r.settled(start, end, 0.5)
        self.assertEqual(state, "no_baseline")

    def test_no_change_is_reported_as_unchanged_after_the_cap(self):
        r, _ = relay.use(WIN)
        r.current(float("-inf"))
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        t0 = time.monotonic()
        f, state = r.settled(start, end, 0.3)
        self.assertEqual(state, "unchanged")
        self.assertGreaterEqual(time.monotonic() - t0, 0.29)
        self.assertGreaterEqual(f.mono, end)  # 조작 뒤에 실제로 다시 찍은 프레임

    def test_change_later_than_the_cap_is_not_waited_for(self):
        r, _ = relay.use(WIN)
        r.current(float("-inf"))
        start = relay.begin_action(WIN)
        self.screen.change(7, "red", delay=1.5)
        end = relay.note_action(WIN)
        f, state = r.settled(start, end, 0.3)
        self.assertEqual((state, color_of(f)), ("unchanged", (255, 255, 255)))

    def test_act_with_observe_uses_the_relay_and_says_nothing_changed(self):
        out = server.act([{"wait": 0}], window_id=7, observe=True, settle_timeout=0.3)
        head = json.loads(out[1])
        self.assertTrue(head["relay"]["used"])
        self.assertFalse(head["changed_after_action"])
        self.assertIn("바뀌지 않았습니다", head["note"])

    def test_act_with_observe_returns_the_changed_screen(self):
        server.observe(window_id=7)
        self.screen.change(7, "blue", delay=0.2)
        out = server.act([{"wait": 0}], window_id=7, observe=True, settle_timeout=2)
        head = json.loads(out[1])
        self.assertTrue(head["changed_after_action"])
        self.assertTrue(head["changed"])
        self.assertEqual(len(out), 3)  # 결과 JSON, 관찰 JSON, 이미지

    def test_observe_does_not_read_the_accessibility_tree_by_default(self):
        tree = self.patch(observe, "ax_summary", return_value="")
        server.observe(window_id=7)
        tree.assert_not_called()
        server.observe(window_id=7, include_ax=True)
        tree.assert_called_once()


class BigScreen:
    """1200x900 창(축소 흑백 300x225칸). 화면 전체 문턱(0.1% = 68칸)보다 작은 변화를 그린다.

    square: 조작 뒤에 나타나는 16x16 검은 칸(축소 흑백 16칸, 글자 하나 크기)
    caret: 0.1초마다 깜빡이는 1x16 세로선(4칸 안팎) · clock: 0.3초마다 바뀌는 16x16 칸(시계 숫자)
    """

    def __init__(self, caret=False, clock=False):
        self.square = False
        self.caret, self.clock = caret, clock

    def shot(self, pid, window_id, out, max_dim=None):
        img = Image.new("RGB", (1200, 900), "white")
        t = time.perf_counter()
        if self.square:
            img.paste((0, 0, 0), (400, 400, 416, 416))
        if self.caret and int(t / 0.1) % 2:
            img.paste((0, 0, 0), (200, 200, 201, 216))
        if self.clock and int(t / 0.3) % 2:
            img.paste((0, 0, 0), (800, 100, 816, 116))
        time.sleep(0.01)
        img.save(out, "PNG")
        return {"window_title": "doc"}


class SmallChange(Base):
    """한 줄 입력처럼 좁은 변화도 조작 뒤 변화로 잡되, 커서 깜빡임과 시계는 잡지 않는다."""

    def use(self, screen):
        driver.window_screenshot.side_effect = screen.shot
        r, _ = relay.use(WIN)
        r.current(float("-inf"))
        return r

    def test_one_character_after_the_action_counts_as_changed(self):
        screen = BigScreen()
        r = self.use(screen)
        time.sleep(0.2)
        start = relay.begin_action(WIN)
        screen.square = True
        end = relay.note_action(WIN)
        f, state = r.settled(start, end, 2.0)
        self.assertEqual(state, "changed")

    def test_blinking_caret_is_not_a_change(self):
        r = self.use(BigScreen(caret=True))
        time.sleep(0.3)
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        _, state = r.settled(start, end, 0.6)
        self.assertEqual(state, "unchanged")

    def test_clock_that_ticked_before_the_action_is_not_a_change(self):
        r = self.use(BigScreen(clock=True))
        time.sleep(1.0)  # 조작 전에 시계가 바뀌는 것을 본다
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        _, state = r.settled(start, end, 1.0)
        self.assertEqual(state, "unchanged")

    def test_character_next_to_a_ticking_clock_still_counts(self):
        screen = BigScreen(clock=True)
        r = self.use(screen)
        time.sleep(1.0)
        start = relay.begin_action(WIN)
        screen.square = True
        end = relay.note_action(WIN)
        _, state = r.settled(start, end, 2.0)
        self.assertEqual(state, "changed")

    def test_act_returns_an_image_of_the_small_change(self):
        screen = BigScreen()
        driver.window_screenshot.side_effect = screen.shot
        server.observe(window_id=7)
        time.sleep(0.2)
        threading.Timer(0.1, lambda: setattr(screen, "square", True)).start()
        out = server.act([{"wait": 0}], window_id=7, observe=True, settle_timeout=2)
        head = json.loads(out[1])
        self.assertTrue(head["changed_after_action"])
        self.assertTrue(head["changed"])
        self.assertEqual(len(out), 3)  # 결과 JSON, 관찰 JSON, 바뀐 곳 이미지
        x0, y0, x1, y1 = head["changed_bbox"]
        self.assertTrue(x0 <= 400 and y0 <= 400 and x1 >= 416 and y1 >= 416 and x1 - x0 <= 64, head["changed_bbox"])


class ActionEvents(Base):
    """앱이 조작을 받았다는 신호(relay.note_app_change)가 오면, 화면이 거의 그대로인 조작도 2초 상한까지 기다리지 않는다.
    신호 뒤에도 화면이 바뀌면 그 화면을 결과로 돌려준다(늦은 변화를 놓치지 않는다)."""

    def ready(self):
        r, _ = relay.use(WIN)
        r.current(float("-inf"))
        return r

    def test_signal_ends_the_wait_for_a_caret_only_action(self):
        r = self.ready()
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        relay.note_app_change(WIN["pid"], time.perf_counter(), "caret")
        _, state = r.settled(start, end, 2.0)
        took = time.perf_counter() - end
        self.assertEqual(state, "changed_event")
        self.assertEqual(r.settle_info, {"event": "caret"})
        self.assertGreaterEqual(took, relay.EVENT_QUIET_S)
        self.assertLess(took, relay.EVENT_QUIET_S + 0.4)
        self.assertLess(took, 1.5)  # 2초 상한까지 기다리지 않는다

    def test_change_soon_after_the_signal_is_returned(self):
        r = self.ready()
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        relay.note_app_change(WIN["pid"], time.perf_counter(), "focus")
        self.screen.change(7, "red", delay=relay.EVENT_QUIET_S / 2)  # 신호 뒤 늦게 그려지는 화면
        f, state = r.settled(start, end, 2.0)
        self.assertEqual(state, "changed")
        self.assertEqual(color_of(f), (255, 0, 0))

    def test_change_a_second_after_a_focus_signal_is_returned(self):
        r = self.ready()
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        relay.note_app_change(WIN["pid"], time.perf_counter(), "focus")
        self.screen.change(7, "red", delay=1.0)  # 입력란을 누르고 1초 뒤에 바뀌는 화면
        f, state = r.settled(start, end, 2.0)
        self.assertEqual(state, "changed")
        self.assertEqual(color_of(f), (255, 0, 0))

    def test_late_change_without_a_signal_is_still_caught(self):
        r = self.ready()
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        self.screen.change(7, "red", delay=0.9)
        f, state = r.settled(start, end, 2.0)
        self.assertEqual(state, "changed")
        self.assertEqual(color_of(f), (255, 0, 0))

    def test_signals_from_before_the_action_or_other_apps_are_ignored(self):
        r = self.ready()
        relay.note_app_change(WIN["pid"], time.perf_counter(), "caret")  # 조작 전
        time.sleep(0.01)
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        relay.note_app_change(WIN["pid"] + 1, time.perf_counter(), "caret")  # 다른 앱(예: 패널 시계)
        _, state = r.settled(start, end, 0.7)
        self.assertEqual(state, "unchanged")

    def test_unknown_owner_is_ignored(self):
        r = self.ready()
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        relay.note_app_change(None, time.perf_counter(), "clipboard")  # 다른 프로그램(클립보드 관리자 등)일 수 있다
        _, state = r.settled(start, end, 0.7)
        self.assertEqual(state, "unchanged")

    def test_clipboard_signal_ends_sooner(self):
        r = self.ready()
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        relay.note_app_change(WIN["pid"], time.perf_counter(), "clipboard")
        _, state = r.settled(start, end, 2.0)
        self.assertEqual(state, "changed_event")
        self.assertLess(time.perf_counter() - end, relay.EVENT_QUIET_CLIPBOARD_S + 0.3)

    def test_signal_long_after_the_action_is_ignored(self):
        r = self.ready()
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        threading.Timer(relay.EVENT_WINDOW_S + 0.2,
                        lambda: relay.note_app_change(WIN["pid"], time.perf_counter(), "text")).start()
        _, state = r.settled(start, end, 1.2)  # 앱이 스스로 입력란을 바꾼 것(자동 저장 등)은 조작 결과가 아니다
        self.assertEqual(state, "unchanged")

    def test_debounced_popup_after_typing_is_caught(self):
        r = self.ready()
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        relay.note_app_change(WIN["pid"], time.perf_counter(), "text")
        self.screen.change(7, "red", delay=0.4)  # 0.3~0.5초 디바운스 뒤에 뜨는 자동완성 목록
        f, state = r.settled(start, end, 2.0)
        self.assertEqual(state, "changed")
        self.assertEqual(color_of(f), (255, 0, 0))

    def test_switch_turns_it_off(self):
        r = self.ready()
        with mock.patch.object(relay, "ACTION_EVENTS", False):
            start = relay.begin_action(WIN)
            end = relay.note_action(WIN)
            relay.note_app_change(WIN["pid"], time.perf_counter(), "caret")
            _, state = r.settled(start, end, 0.7)
        self.assertEqual(state, "unchanged")

    def test_act_reports_the_signal(self):
        server.observe(window_id=7)
        threading.Timer(0.05, lambda: relay.note_app_change(WIN["pid"], time.perf_counter(), "text")).start()
        t = time.perf_counter()
        out = server.act([{"wait": 0}], window_id=7, observe=True, settle_timeout=2)
        head = json.loads(out[1])
        self.assertTrue(head["changed_after_action"])
        self.assertEqual(head["relay"]["state"], "changed_event")
        self.assertIn("신호", head["note"])
        self.assertLess(time.perf_counter() - t, 1.5)

    def test_use_starts_the_platform_watcher(self):
        seen = []
        with mock.patch.object(driver, "watch_changes", create=True, new=lambda *a: seen.append(a)):
            relay.use(WIN)
        self.assertEqual(seen, [(relay.note_app_change, relay.watched_pid)])
        self.assertTrue(relay.watched_pid(WIN["pid"]))
        self.assertFalse(relay.watched_pid(WIN["pid"] + 1))


class Fallback(Base):
    def test_broken_relay_falls_back_to_single_capture_and_says_so(self):
        r, _ = relay.use(WIN)
        r.current(float("-inf"))
        self.screen.fail = True
        deadline = time.monotonic() + 2
        while r.alive and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertFalse(r.alive)
        self.screen.fail = False
        res = observe.OBSERVER.observe(WIN, max_age_s=-1)
        self.assertFalse(res["relay"]["used"])
        self.assertIn("창 캡처 실패", res["relay"]["reason"])
        self.assertIn("image", res)  # 단발 캡처로 화면은 받았다

    def test_after_the_retry_wait_a_new_relay_starts(self):
        r, _ = relay.use(WIN)
        r.close("시험 끊김")
        self.assertIsNone(relay.use(WIN)[0])
        with mock.patch.object(relay, "RETRY_S", 0):
            r2, _ = relay.use(WIN)
        self.assertIsNotNone(r2)
        self.assertIsNot(r2, r)

    def test_disabled_relay_keeps_the_old_path(self):
        with mock.patch.object(relay, "ENABLED", False):
            res = observe.OBSERVER.observe(WIN, max_age_s=-1)
        # 옛 항목(used, reason)은 그대로 두고 받는 방식과 끊긴 횟수를 더한다(읽는 쪽이 깨지지 않게)
        self.assertEqual({k: res["relay"][k] for k in ("used", "reason")},
                         {"used": False, "reason": "relay 를 껐습니다(FAST_DEVICE_USE_RELAY=0)"})
        self.assertEqual(res["relay"]["source"], "single")
        self.assertIsInstance(res["relay"]["breaks"], int)


class Lifecycle(Base):
    def test_idle_relay_stops_and_restarts_quietly(self):
        with mock.patch.object(relay, "IDLE_S", 0.2):
            r, _ = relay.use(WIN)
            deadline = time.monotonic() + 3
            while r.alive and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertEqual(r.reason, relay.IDLE_REASON)
            r.join()
            self.assertEqual(self.relay_threads(), [])
            calls = self.screen.calls
            time.sleep(0.2)
            self.assertEqual(self.screen.calls, calls)  # 멈춘 뒤에는 캡처하지 않는다
            r2, why = relay.use(WIN)  # 유휴 종료는 실패가 아니다
            self.assertIsNotNone(r2)
            self.assertIsNone(why)

    def test_several_targets_have_their_own_relay_and_stop_together(self):
        a, _ = relay.use(WIN)
        b, _ = relay.use(WIN2)
        self.assertIsNot(a, b)
        self.assertIs(relay.use(WIN)[0], a)
        fa, _ = a.current(float("-inf"))
        fb, _ = b.current(float("-inf"))
        self.assertEqual((color_of(fa), color_of(fb)), ((255, 255, 255), (0, 0, 0)))
        self.assertEqual(len(relay.active()), 2)
        relay.stop_all()
        self.assertEqual(self.relay_threads(), [])
        self.assertEqual(relay.active(), [])

    def test_stop_request_ends_relays_and_blocks_new_ones(self):
        r, _ = relay.use(WIN)
        server.stop("시험")
        self.addCleanup(safety.clear_stop)
        self.assertFalse(r.alive)
        self.assertEqual(self.relay_threads(), [])
        self.assertIsNone(relay.use(WIN)[0])

    def test_stop_file_from_another_process_ends_the_relay(self):
        r, _ = relay.use(WIN)
        safety.request_stop("Esc")
        self.addCleanup(safety.clear_stop)
        deadline = time.monotonic() + 2
        while r.alive and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(r.reason, "중지 요청")

    def test_moved_window_gets_current_coordinates(self):
        r, _ = relay.use(WIN)
        r.current(float("-inf"))
        moved = {**WIN, "bounds": {**WIN["bounds"], "x": 500.0}}
        f = relay.frame_now(moved)
        self.assertEqual(f.win["bounds"]["x"], 500.0)
        resized = {**WIN, "bounds": {**WIN["bounds"], "width": 800.0}}
        self.assertIsNone(relay.frame_now(resized))  # 비율이 바뀐 창의 옛 프레임은 쓰지 않는다


@unittest.skipIf(sys.platform == "win32", "가짜 스트림 도우미를 셸 스크립트로 띄운다")
class Stream(Base):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        jpeg = io.BytesIO()
        Image.new("RGB", (400, 300), "green").save(jpeg, "JPEG")
        frame = Path(tmp.name) / "frame.bin"
        frame.write_bytes(json.dumps({"seq": 1, "len": len(jpeg.getvalue())}).encode() + b"\n" + jpeg.getvalue())
        helper = Path(tmp.name) / "stream"
        # 프레임 하나를 쓰고, 진짜 도우미처럼 표준 입력이 닫힐 때까지 기다린다(셸 내장 명령이라 자식 프로세스가 없다)
        helper.write_text(f"#!/bin/sh\ncat '{frame}'\nwhile read -r line; do :; done\n")
        helper.chmod(helper.stat().st_mode | stat.S_IEXEC)
        self.patch(engine, "STREAM_BIN", new=helper)
        relay._mode_for.return_value = ("stream", None)

    def test_stream_frames_and_cleanup(self):
        r, _ = relay.use(WIN)
        f, _ = r.current(float("-inf"))
        self.assertEqual((r.mode, f.fmt), ("stream", "jpeg"))
        self.assertGreater(color_of(f)[1], 100)
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        _, state = r.settled(start, end, 0.3)
        self.assertEqual(state, "unchanged")
        proc = r._proc
        relay.stop_all()
        self.assertIsNotNone(proc.poll())  # 도우미 프로세스가 끝났다
        self.assertEqual(self.relay_threads(), [])

    def test_closed_window_ends_the_stream(self):
        with mock.patch.object(relay, "WINDOW_CHECK_S", 0.1):
            r, _ = relay.use(WIN)
            r.current(float("-inf"))
            driver.list_windows.return_value = [WIN2]
            deadline = time.monotonic() + 3
            while r.alive and time.monotonic() < deadline:
                time.sleep(0.05)
        self.assertEqual(r.reason, "대상 창이 닫혔습니다")
        r.join()
        self.assertIsNotNone(r._proc.poll())


AWIN = {"window_id": -1, "pid": 0, "serial": "S1", "app_name": "Android", "title": "S1", "layer": 0, "z_index": 0,
        "bounds": {"x": 0.0, "y": 0.0, "width": 80, "height": 160}}


def raw_frame(color, seq=1):
    body = Image.new("RGB", (80, 160), color).convert("RGBA").tobytes("raw", "BGRA")
    return json.dumps({"seq": seq, "w": 80, "h": 160, "len": len(body)}).encode() + b"\n" + body


@unittest.skipIf(sys.platform == "win32", "가짜 adb·디코더를 셸 스크립트로 띄운다")
class AndroidStream(Base):
    """Android 연속 화면: 가짜 adb(screenrecord 흐름 대신 잠자기)와 가짜 디코더(원시 프레임을 씀)로 돈다."""

    def setUp(self):
        super().setUp()
        self.screen.color[-1] = "white"
        # 멈추는 중인 가짜 adb 가 마지막 기록을 남길 수 있어, 남은 파일 때문에 시험이 실패하지 않게 한다
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.log = self.dir / "adb.log"
        adb = self.dir / "adb"
        adb.write_text(f"""#!/bin/sh
echo "$*" >> '{self.log}'
case "$1" in devices) printf 'List of devices attached\\nS1\\tdevice\\n'; exit 0;; esac
case "$3" in
  exec-out) echo 4242; exec sleep 30;;
  shell) case "$4" in wm) echo 'Physical size: 80x160';; esac; exit 0;;
esac
""")
        adb.chmod(adb.stat().st_mode | stat.S_IEXEC)
        self.patch(android, "ADB", new=str(adb))
        android.reset_cache()
        self.addCleanup(android.reset_cache)
        (self.dir / "f1").write_bytes(raw_frame("green"))
        (self.dir / "f2").write_bytes(raw_frame("white", 2))  # 흑백으로도 다른 색
        self.patch(relay, "ANDROID_STREAM", new=True)
        self.patch(relay, "IS_MAC", new=True)
        relay._mode_for.side_effect = REAL_MODE_FOR

    def decoder(self, body: str):
        dec = self.dir / "dec"
        dec.write_text("#!/bin/sh\n" + body)
        dec.chmod(dec.stat().st_mode | stat.S_IEXEC)
        self.patch(engine, "H264_BIN", new=dec)

    def calls(self, word):
        return [line for line in self.log.read_text().splitlines() if word in line] if self.log.exists() else []

    def test_frames_without_change_mean_the_screen_is_the_same_and_cleanup_kills_screenrecord(self):
        self.decoder(f"cat '{self.dir / 'f1'}'\nwhile read -r line; do :; done\n")
        r, _ = relay.use(AWIN)
        f, _ = r.current(float("-inf"))
        self.assertEqual((r.mode, f.fmt), ("android_stream", "png"))  # 꺼낼 때 PNG 로 만든다
        self.assertEqual(color_of(f)[1], 128)
        start = relay.begin_action(AWIN)
        end = relay.note_action(AWIN)
        f2, state = r.settled(start, end, 0.4)
        self.assertEqual(state, "unchanged")
        self.assertIs(relay.frame_now(AWIN).png, f2.png)  # 프레임이 없으면 그대로인 것이라 다시 캡처하지 않는다
        self.assertEqual(self.screen.calls, 0)
        self.assertIn("screenrecord --output-format=h264", self.calls("exec-out")[0])
        procs = list(r._procs)
        relay.stop_all()
        self.assertTrue(all(p.poll() is not None for p in procs))
        self.assertEqual(self.calls("shell kill -INT 4242"), ["-s S1 shell kill -INT 4242"])  # 기기 쪽도 끝낸다
        self.assertEqual(self.relay_threads(), [])

    def test_change_after_the_action_is_waited_for(self):
        self.decoder(f"cat '{self.dir / 'f1'}'\nsleep 0.5\ncat '{self.dir / 'f2'}'\nwhile read -r line; do :; done\n")
        r, _ = relay.use(AWIN)
        r.current(float("-inf"))
        start = relay.begin_action(AWIN)
        end = relay.note_action(AWIN)
        f, state = r.settled(start, end, 2.0)
        self.assertEqual(state, "changed")
        self.assertEqual(color_of(f), (255, 255, 255))  # 조작 뒤 늦게 온 화면
        self.assertGreaterEqual(time.perf_counter() - r.latest_at, relay.QUIET_S)  # 멈춘 것을 보고 돌려준다

    def test_failed_stream_falls_back_to_single_capture_then_polling(self):
        self.decoder("exit 3\n")
        res = observe.OBSERVER.observe(AWIN)
        self.assertFalse(res["relay"]["used"])  # 이번 호출은 단발 캡처
        self.assertEqual(self.screen.calls, 1)
        res = observe.OBSERVER.observe(AWIN)
        self.assertTrue(res["relay"]["used"])  # 다음 호출부터 폴링 relay
        self.assertEqual(res["relay"]["mode"], "poll")
        self.assertIn("폴링", res["relay"]["note"])

    def test_no_first_frame_gives_up_and_polls(self):
        self.patch(relay, "FIRST_S", new=0.3)
        self.decoder("while read -r line; do :; done\n")  # 화면이 꺼진 기기처럼 아무것도 보내지 않음
        r, _ = relay.use(AWIN)
        f, why = r.current(float("-inf"), timeout=2)
        self.assertIsNone(f)
        self.assertIn("첫 화면", r.reason)
        r2, _ = relay.use(AWIN)
        self.assertEqual((r2.mode, "폴링" in (r2.note or "")), ("poll", True))

    def test_stream_that_dies_after_a_change_does_not_hand_over_its_last_frame(self):
        self.patch(relay, "MAX_RESTARTS", new=0)  # 다시 띄우지 않을 때(거듭 끊긴 기기)
        self.decoder(f"cat '{self.dir / 'f1'}'\nsleep 0.3\ncat '{self.dir / 'f2'}'\nexit 2\n")
        r, _ = relay.use(AWIN)
        r.current(float("-inf"))
        start = relay.begin_action(AWIN)
        end = relay.note_action(AWIN)
        f, why = r.settled(start, end, 2.0)
        self.assertIsNone(f)  # 끊긴 흐름의 마지막 프레임 대신 단발 캡처로 넘긴다
        self.assertIn("멈췄습니다", why)

    def runs(self, *bodies: str) -> None:
        """디코더가 n 번째로 뜰 때 bodies[n] 을 돈다(마지막 것을 되풀이)."""
        count = self.dir / "count"
        cases = "".join(f"  {i + 1}) {body};;\n" for i, body in enumerate(bodies[:-1]))
        self.decoder(f"n=$(( $(cat '{count}' 2>/dev/null || echo 0) + 1 )); echo $n > '{count}'\n"
                     f"case $n in\n{cases}  *) {bodies[-1]};;\nesac\n")

    def test_stream_that_breaks_is_restarted_and_the_reason_is_kept(self):
        # 실제 디코더는 프레임 중간에서 입력이 멈추면 이 메시지를 남기고 코드 2 로 끝난다(RealDecoder)
        self.runs(f"cat '{self.dir / 'f1'}'; sleep 0.2; echo 'frame split across reads; restart the stream' >&2; exit 2",
                  f"cat '{self.dir / 'f2'}'; while read -r line; do :; done")
        r, _ = relay.use(AWIN)
        r.current(float("-inf"))
        deadline = time.monotonic() + 5
        while r.restarts < 1 or len(self.calls("exec-out")) < 2 or r.live_since == float("inf"):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        self.assertTrue(r.alive)
        self.assertEqual(r.mode, "android_stream")
        self.assertIn("frame split across reads", r.last_break)
        self.assertIn("코드 2", r.last_break)
        res = observe.OBSERVER.observe(AWIN)
        self.assertEqual((res["relay"]["mode"], res["relay"]["restarts"]), ("android_stream", 1))
        self.assertIn("frame split", res["relay"]["last_break"])  # 결과에 끊긴 이유가 남는다
        self.assertEqual(self.screen.calls, 0)  # 폴링·단발 캡처로 떨어지지 않았다

    def test_action_during_the_gap_waits_for_the_new_stream(self):
        # 조작 직후 흐름이 끊기고 0.6초 뒤 다시 붙는다. 끊기기 전 프레임을 조작 결과로 내면 안 된다
        self.runs(f"cat '{self.dir / 'f1'}'; sleep 0.3; exit 2",
                  f"sleep 0.6; cat '{self.dir / 'f2'}'; while read -r line; do :; done")
        r, _ = relay.use(AWIN)
        r.current(float("-inf"))
        start = relay.begin_action(AWIN)
        end = relay.note_action(AWIN)
        f, state = r.settled(start, end, 3.0)
        self.assertEqual(state, "changed")
        self.assertGreaterEqual(f.mono, end)
        self.assertEqual(color_of(f), (255, 255, 255))  # 새 흐름의 화면
        self.assertEqual(r.restarts, 1)

    def test_repeated_breaks_fall_back_to_polling_with_the_reason(self):
        self.patch(relay, "MAX_RESTARTS", new=2)
        self.runs(f"cat '{self.dir / 'f1'}'; sleep 0.1; echo 'stalled inside a start code' >&2; exit 2")
        r, _ = relay.use(AWIN)
        r.current(float("-inf"))
        deadline = time.monotonic() + 8
        while r.alive:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        self.assertIn("3번 끊겼습니다", r.reason)
        self.assertIn("stalled inside a start code", r.reason)
        r2, _ = relay.use(AWIN)
        self.assertEqual(r2.mode, "poll")
        self.assertIn("끊겼습니다", r2.note)

    def test_time_limit_end_is_spliced(self):
        self.patch(relay, "ANDROID_TIME_LIMIT", new=5)  # 끝나면 늘 시간 제한으로 본다
        self.decoder(f"cat '{self.dir / 'f1'}'\nexit 0\n")
        r, _ = relay.use(AWIN)
        r.current(float("-inf"))
        deadline = time.monotonic() + 3
        while len(self.calls("exec-out")) < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertGreaterEqual(len(self.calls("exec-out")), 2)  # 이어 붙였다
        self.assertTrue(r.alive)
        self.assertGreaterEqual(len(self.calls("shell kill -INT 4242")), 1)


H264_SAMPLE = Path(__file__).parent / "data" / "testsrc_320x640.h264"  # ffmpeg testsrc 2초, baseline, Annex-B


@unittest.skipUnless(engine.H264_BIN.exists(), "native/bin 도우미가 없습니다(scripts/build.sh)")
class RealDecoder(unittest.TestCase):
    """실제 디코더 도우미: 프레임 중간에서 입력이 멈추면 반쯤 푼 화면 대신 끝난다(relay 가 다시 띄운다)."""

    def feed(self, pause: float) -> tuple[int, int, str]:
        import subprocess
        data = H264_SAMPLE.read_bytes()
        starts = [i for i in range(len(data) - 3) if data[i:i + 3] == b"\x00\x00\x01"]
        k = max(range(len(starts) // 2, len(starts) - 1), key=lambda i: starts[i + 1] - starts[i])
        cut = (starts[k] + starts[k + 1]) // 2  # 가장 큰 슬라이스의 가운데
        p = subprocess.Popen([str(engine.H264_BIN), "320", "640"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE)
        frames = []
        t = threading.Thread(target=lambda: frames.extend(iter(lambda: engine.read_frame(p.stdout), None)), daemon=True)
        t.start()
        p.stdin.write(data[:cut])
        p.stdin.flush()
        time.sleep(pause)
        try:
            p.stdin.write(data[cut:])
            p.stdin.flush()
            time.sleep(0.3)
            p.stdin.close()
        except BrokenPipeError:
            pass
        p.wait(timeout=10)
        t.join(5)
        err = p.stderr.read().decode()
        p.stdout.close()
        p.stderr.close()
        return p.returncode, len(frames), err

    def test_whole_stream_decodes(self):
        code, n, _ = self.feed(0.0)
        self.assertEqual(code, 0)
        self.assertGreaterEqual(n, 15)

    def test_pause_inside_a_frame_ends_the_decoder(self):
        code, _, err = self.feed(0.4)
        self.assertEqual(code, 2)
        self.assertIn("frame split across reads", err)


class ModeChoice(unittest.TestCase):
    def test_android_uses_the_stream_only_where_it_can(self):
        now = time.perf_counter()
        with mock.patch.object(relay, "IS_MAC", True), mock.patch.object(relay, "ANDROID_STREAM", True), \
                mock.patch.object(engine, "H264_BIN", Path(__file__)):
            self.assertEqual(relay._mode_for(AWIN, now), ("android_stream", None))
            with mock.patch.dict(relay._NO_STREAM, {"S1": (now, "screenrecord 없음")}):
                mode, note = relay._mode_for(AWIN, now)
                self.assertEqual(mode, "poll")
                self.assertIn("screenrecord 없음", note)
                self.assertEqual(relay._mode_for(AWIN, now + relay.STREAM_RETRY_S + 1)[0], "android_stream")
        with mock.patch.object(relay, "IS_MAC", False):
            self.assertEqual(relay._mode_for(AWIN, now)[0], "poll")  # 디코더 도우미는 macOS 만
        with mock.patch.object(relay, "IS_MAC", True), mock.patch.object(relay, "ANDROID_STREAM", False):
            self.assertEqual(relay._mode_for(AWIN, now)[0], "poll")
        with mock.patch.object(relay, "IS_MAC", True), mock.patch.object(engine, "H264_BIN", Path("/nonexistent")):
            self.assertEqual(relay._mode_for(AWIN, now)[0], "poll")


class PollKick(Base):
    def test_capture_starts_right_after_the_action_instead_of_waiting_for_the_old_one(self):
        slow = self.screen.shot

        def shot(*a, **kw):
            time.sleep(0.6)
            return slow(*a, **kw)
        driver.window_screenshot.side_effect = shot
        r, _ = relay.use(WIN)
        r.current(float("-inf"))
        seen = r._inflight
        while r._inflight == seen:  # 폴링 캡처 하나가 막 시작한 때를 고른다
            time.sleep(0.005)
        start = relay.begin_action(WIN)
        end = relay.note_action(WIN)
        t = time.monotonic()
        f, _ = r.current(end, timeout=2)
        self.assertGreaterEqual(f.mono, end)
        self.assertLess(time.monotonic() - t, 1.0)  # 도는 캡처(0.6초)를 기다린 뒤 새로 찍으면 1.2초 넘게 걸린다
        del start


class AndroidListCache(unittest.TestCase):
    def setUp(self):
        android.reset_cache()
        self.addCleanup(android.reset_cache)
        self.serials = ["A1", "B2"]
        self.calls = []

    def fake(self, args, **kw):
        cmd = " ".join(args)
        self.calls.append(cmd)
        out = ("List of devices attached\n" + "".join(f"{s}\tdevice\n" for s in self.serials)) if cmd.endswith("devices") \
            else "Physical size: 1080x2400\n"
        if kw.get("text"):
            return mock.Mock(returncode=0, stdout=out, stderr="")
        return mock.Mock(returncode=0, stdout=out.encode(), stderr=b"")

    def ids(self):
        return {d["serial"]: d["window_id"] for d in android.list_devices()}

    def test_short_cache_and_ids_that_never_move_to_another_device(self):
        with mock.patch.object(android, "ADB", "adb"), mock.patch("subprocess.run", side_effect=self.fake):
            self.assertEqual(self.ids(), {"A1": -1, "B2": -2})
            n = len(self.calls)
            self.ids()
            self.assertEqual(len(self.calls), n)  # CACHE_S 안에서는 adb 를 다시 부르지 않는다
            self.serials = ["B2"]  # 첫 기기를 뺐다
            android.invalidate()
            self.assertEqual(self.ids(), {"B2": -2})  # -1 이 남은 기기로 옮겨 가지 않는다
            self.serials = ["C3", "B2"]
            android.invalidate()
            self.assertEqual(self.ids(), {"C3": -3, "B2": -2})
            self.serials = ["A1"]
            android.invalidate()
            self.assertEqual(self.ids(), {"A1": -1})  # 다시 꽂으면 같은 번호

    def test_window_id_of_a_removed_device_is_not_resolved_to_another(self):
        with mock.patch.object(android, "ADB", "adb"), mock.patch("subprocess.run", side_effect=self.fake), \
                mock.patch.object(driver, "list_windows", side_effect=lambda **kw: android.list_devices()):
            self.ids()
            self.serials = ["B2"]
            android.invalidate()
            with self.assertRaises(actions.ActionError):
                actions.resolve_window({"window_id": -1})

    def test_failed_adb_call_drops_the_cache(self):
        with mock.patch.object(android, "ADB", "adb"), mock.patch("subprocess.run", side_effect=self.fake):
            self.ids()
        with mock.patch.object(android, "ADB", "adb"), \
                mock.patch("subprocess.run", return_value=mock.Mock(returncode=1, stderr=b"device not found")):
            with self.assertRaises(android.AdbError):
                android.screenshot("A1", __import__("io").BytesIO())
        with mock.patch.object(android, "ADB", "adb"), mock.patch("subprocess.run", side_effect=self.fake):
            n = len(self.calls)
            self.ids()
            self.assertGreater(len(self.calls), n)


if __name__ == "__main__":
    unittest.main()
