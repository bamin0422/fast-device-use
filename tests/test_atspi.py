"""Linux AT-SPI 백엔드(_atspi) 시험. 접근성 버스 없이 가짜 버스로 돈다."""
import time
import types
import unittest
from unittest import mock

from fast_device_use import _atspi

APP = ":1.20"
WINDOW = {"x": 100, "y": 50, "width": 800, "height": 600}


class DBusError(Exception):
    pass


FAKE_JEEPNEY = types.SimpleNamespace(wrappers=types.SimpleNamespace(DBusErrorResponse=DBusError))


class FakeBus:
    """앱 하나(pid 42), 창 두 개, 창 안 요소 몇 개를 가진 접근성 버스. collection=False 면 GTK4 처럼 Collection 이 없다."""
    jeepney = FAKE_JEEPNEY

    def __init__(self, nodes=None, frames=None, collection=True):
        self.collection = collection
        self.frames = frames or {"/w1": ("Notes", (100, 50, 800, 600)), "/w2": ("Other", (900, 50, 400, 300))}
        self.nodes = nodes if nodes is not None else {
            "/save": ("Save", "", "push button", (120, 80, 60, 24)),
            "/open": ("Open", "Open a file", "push button", (190, 80, 60, 24)),
            "/box": ("", "", "filler", (100, 50, 800, 600)),
            "/hidden": ("Gone", "", "push button", (0, 0, 0, 0)),
            "/view": ("Line Numbers", "", "check menu item", (300, 120, 150, 22)),
        }
        self.calls = []

    def msg(self, dest, path, iface, member, sig=None, body=()):
        return (dest, path, iface, member, body)

    def pid_of(self, name, timeout=1.0):
        return {APP: 42, ":1.30": 7}.get(name)

    def call(self, dest, path, iface, member, sig=None, body=(), timeout=1.0):
        self.calls.append((path, member))
        if member == "GetChildren" and path == _atspi.ROOT:
            return ([(APP, "/app"), (":1.30", "/app")],)
        if member == "GetChildren" and path == "/app":
            return ([(APP, p) for p in self.frames],)
        if member == "GetMatches":
            if not self.collection:
                raise DBusError("org.freedesktop.DBus.Error.UnknownInterface")
            return ([(APP, p) for p in self.nodes][: body[2] or None],)
        raise AssertionError(member)

    def answer(self, m):
        _dest, path, iface, member, body = m
        if member == "GetChildren":  # /w1 아래에 요소가 한 층으로 있다
            return ([(APP, p) for p in self.nodes] if path == "/w1" else [],)
        if path in self.frames:
            name, ext = self.frames[path]
            return (ext,) if member == "GetExtents" else (("s", name),)
        name, desc, role, ext = self.nodes[path]
        if member == "GetState":
            shown = ext[2] > 0
            return (_atspi._state_words(_atspi.STATE_SHOWING, _atspi.STATE_VISIBLE) if shown else [0, 0],)
        if member == "GetExtents":
            return (ext,)
        if member == "GetRoleName":
            return (role,)
        return (("s", name if body[1] == "Name" else desc),)

    def batch(self, msgs, deadline):
        return [self.answer(m) for m in msgs]


class Elements(unittest.TestCase):
    def run_with(self, bus, **kw):
        with mock.patch.object(_atspi, "_bus", return_value=bus), mock.patch.object(_atspi, "FIND", True):
            return _atspi.elements(42, WINDOW, "Notes", **kw)

    def test_visible_named_elements_with_screen_frames(self):
        els = self.run_with(FakeBus())
        self.assertEqual([e.get("label") for e in els], ["Save", "Open", "Line Numbers"])
        self.assertEqual(els[0], {"role": "push button", "label": "Save", "frame": {"x": 120, "y": 80, "w": 60, "h": 24}})
        self.assertEqual(els[1]["description"], "Open a file")

    def test_query_filters_by_name_and_description(self):
        self.assertEqual([e["label"] for e in self.run_with(FakeBus(), query="line num")], ["Line Numbers"])
        self.assertEqual([e["label"] for e in self.run_with(FakeBus(), query="file")], ["Open"])

    def test_one_matches_call_for_the_whole_window(self):
        bus = FakeBus()
        self.run_with(bus)
        self.assertEqual([c for c in bus.calls if c[1] == "GetMatches"], [("/w1", "GetMatches")])

    def test_picks_the_window_by_title_and_position(self):
        bus = FakeBus(frames={"/w1": ("Other", (900, 50, 400, 300)), "/w2": ("Notes", (102, 48, 800, 600))})
        self.run_with(bus)
        self.assertIn(("/w2", "GetMatches"), bus.calls)

    def test_no_matching_window_gives_nothing(self):
        bus = FakeBus(frames={"/w1": ("Far", (2000, 2000, 300, 200))})
        self.assertEqual(self.run_with(bus), [])
        self.assertNotIn("GetMatches", [c[1] for c in bus.calls])

    def test_app_without_collection_is_walked_and_bus_kept(self):
        bus = FakeBus(collection=False)
        with mock.patch.object(_atspi, "_drop_bus") as drop:
            els = self.run_with(bus)
        self.assertEqual([e["label"] for e in els], ["Save", "Open", "Line Numbers"])
        self.assertIn("walk", _atspi.status)
        drop.assert_not_called()

    def test_app_error_keeps_the_bus(self):
        bus = FakeBus()
        bus.call = mock.Mock(side_effect=TimeoutError)  # 멈춘 앱
        with mock.patch.object(_atspi, "_bus", return_value=bus), mock.patch.object(_atspi, "_drop_bus") as drop, \
             mock.patch.object(_atspi, "FIND", True):
            self.assertEqual(_atspi.elements(42, WINDOW), [])
        drop.assert_not_called()

    def test_max_elements(self):
        self.assertEqual(len(self.run_with(FakeBus(), max_elements=1)), 1)

    def test_switch_and_missing_bus(self):
        with mock.patch.object(_atspi, "FIND", False), mock.patch.object(_atspi, "_bus") as b:
            self.assertEqual(_atspi.elements(42, WINDOW), [])
        b.assert_not_called()
        with mock.patch.object(_atspi, "_bus", side_effect=_atspi.Unavailable("접근성 버스 없음")), \
             mock.patch.object(_atspi, "FIND", True):
            self.assertEqual(_atspi.elements(42, WINDOW), [])
        self.assertEqual(_atspi.status, "접근성 버스 없음")

    def test_broken_bus_is_dropped_and_reopened_next_time(self):
        bus = FakeBus()
        bus.call = mock.Mock(side_effect=OSError("끊김"))
        with mock.patch.object(_atspi, "_bus", return_value=bus), mock.patch.object(_atspi, "_drop_bus") as drop, \
             mock.patch.object(_atspi, "FIND", True):
            self.assertEqual(_atspi.elements(42, WINDOW), [])
        drop.assert_called_once()


class FakeConn:
    """요청을 받으면 답을 쌓아 두는 연결. 동시에 몇 개가 떠 있었는지 센다."""

    def __init__(self):
        import itertools
        self.outgoing_serial = itertools.count(1)
        self.queue, self.peak = [], 0

    def send(self, m, serial):
        self.queue.append(serial)
        self.peak = max(self.peak, len(self.queue))

    def receive(self, timeout=None):
        s = self.queue.pop(0)
        J = FakeJeepney
        if s % 7 == 0:
            return types.SimpleNamespace(header=types.SimpleNamespace(
                fields={J.HeaderFields.reply_serial: s, J.HeaderFields.error_name: "org.x.Error.LimitsExceeded"},
                message_type=J.MessageType.error), body=())
        return types.SimpleNamespace(header=types.SimpleNamespace(fields={J.HeaderFields.reply_serial: s},
                                                                  message_type=J.MessageType.method_return), body=(s,))


class FakeJeepney:
    HeaderFields = types.SimpleNamespace(reply_serial="reply_serial", error_name="error_name")
    MessageType = types.SimpleNamespace(method_return="return", error="error")


class Batch(unittest.TestCase):
    def test_in_flight_is_capped_and_answers_keep_order(self):
        bus = _atspi.Bus.__new__(_atspi.Bus)
        bus.jeepney, bus.conn, bus.lock = FakeJeepney, FakeConn(), __import__("threading").Lock()
        got = bus.batch(list(range(300)), time.perf_counter() + 5)
        self.assertLessEqual(bus.conn.peak, _atspi.IN_FLIGHT)
        self.assertEqual(len(got), 300)
        self.assertEqual(got[0], (1,))
        self.assertIsNone(got[6])  # serial 7 은 오류 답
        self.assertEqual(bus.errors, {"org.x.Error.LimitsExceeded": 300 // 7})


class Wire(unittest.TestCase):
    def test_state_words_are_signed_32bit(self):
        self.assertEqual(_atspi._state_words(_atspi.STATE_SHOWING, _atspi.STATE_VISIBLE), [(1 << 25) | (1 << 30), 0])
        self.assertEqual(_atspi._state_words(31), [-(1 << 31), 0])
        self.assertEqual(_atspi._states([1 << 7, 1]), {7, 32})

    def test_match_rule_shape(self):
        rule = _atspi.match_rule(_atspi.STATE_SHOWING)
        self.assertEqual(len(rule), 9)  # (aiia{ss}iaiiasib)
        self.assertEqual(rule[1:], (1, {}, 1, [], 1, [], 1, False))

    def test_variant(self):
        self.assertEqual(_atspi._variant((("s", "Save"),)), "Save")
        self.assertEqual(_atspi._variant(None), "")


class Signals(unittest.TestCase):
    def watcher(self, editable=True):
        got = []
        w = _atspi.Watcher(lambda pid, at, kind: got.append((pid, kind)))
        w.calls = mock.Mock()
        w.calls.call.return_value = ([1 << _atspi.STATE_EDITABLE if editable else 0, 0],)
        w.calls.pid_of.return_value = 42
        return w, got

    def test_apps_not_being_driven_are_dropped_before_asking_state(self):
        got = []
        w = _atspi.Watcher(lambda pid, at, kind: got.append(pid), wants=lambda pid: pid == 7)
        w.calls = mock.Mock()
        w.calls.pid_of.return_value = 42
        w.handle("TextChanged", APP, "/page", ("insert", 0, 1, ("s", "x"), {}), time.perf_counter())
        self.assertEqual(got, [])
        w.calls.call.assert_not_called()

    def test_kinds(self):
        self.assertEqual(_atspi.event_kind("TextCaretMoved", "", 3), "caret")
        self.assertEqual(_atspi.event_kind("TextChanged", "insert", 0), "text")
        self.assertEqual(_atspi.event_kind("StateChanged", "focused", 1), "focus")
        self.assertIsNone(_atspi.event_kind("StateChanged", "focused", 0))  # 포커스를 잃음
        self.assertIsNone(_atspi.event_kind("StateChanged", "checked", 1))
        self.assertIsNone(_atspi.event_kind("ChildrenChanged", "add", 0))

    def test_editable_source_is_reported_with_its_pid(self):
        w, got = self.watcher()
        w.handle("TextCaretMoved", APP, "/text", ("", 5, 0, ("i", 0), {}), time.perf_counter())
        self.assertEqual(got, [(42, "caret")])

    def test_label_text_changes_are_not_reported(self):
        w, got = self.watcher(editable=False)  # 시계 같은 글자 표시
        w.handle("TextChanged", APP, "/clock", ("insert", 0, 2, ("s", "12"), {}), time.perf_counter())
        self.assertEqual(got, [])

    def test_vanished_source_is_ignored(self):
        w, got = self.watcher()
        w.calls.call.side_effect = TimeoutError
        w.handle("TextCaretMoved", APP, "/text", ("", 5, 0, ("i", 0), {}), time.perf_counter())
        self.assertEqual(got, [])

    def test_watch_switch(self):
        with mock.patch.object(_atspi, "EVENTS", False):
            self.assertIsNone(_atspi.watch(print))


if __name__ == "__main__":
    unittest.main()
