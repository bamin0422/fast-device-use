"""Android 기기 에이전트 경로: 입력 확인, 이름으로 누르기, 앱 확인, 에이전트 실패 처리."""
import unittest
from unittest import mock

from fast_device_use import actions, android, android_agent

PHONE = {"window_id": -1, "pid": 0, "serial": "emu-1", "app_name": "Android", "title": "emu-1", "layer": 0,
         "z_index": 10000, "bounds": {"x": 0.0, "y": 0.0, "width": 1080, "height": 2340}}


class FakeAgent:
    """입력란 하나를 가진 기기. set_text 는 입력란 전체를 바꾼다(ACTION_SET_TEXT 와 같다)."""

    def __init__(self, field="", lag=0, rewrite=None, focused=True):
        self.field, self.lag, self.rewrite, self.focused = field, lag, rewrite, focused
        self.ops = []

    def call(self, op, sock_timeout=10, **kw):
        self.ops.append((op, kw))
        if op == "set_text":
            self.pending = self.rewrite(kw["text"]) if self.rewrite else kw["text"]
            return {"ok": True}
        if op == "dump":
            if self.lag:
                self.lag -= 1
            elif hasattr(self, "pending"):
                self.field = self.pending
            node = {"text": self.field, "b": [0, 0, 100, 50], "cls": "android.widget.EditText",
                    "focus": self.focused, "edit": True}
            return {"ok": True, "nodes": [node]}
        return {"ok": True}


def typed(agent, text):
    with mock.patch.object(android_agent, "get", return_value=agent), mock.patch.object(android.time, "sleep"):
        return android.type_text("emu-1", text)


class TypeText(unittest.TestCase):
    def test_old_text_is_replaced_not_appended(self):
        a = FakeAgent(field="카카오맵")
        self.assertTrue(typed(a, "카카오맵"))
        self.assertEqual(a.field, "카카오맵")
        self.assertEqual(a.ops[0], ("set_text", {"text": "카카오맵", "timeout": 1500}))

    def test_late_field_update_is_read_again(self):
        self.assertTrue(typed(FakeAgent(lag=2), "날씨"))

    def test_too_late_fails(self):
        with self.assertRaises(android.AdbError):
            typed(FakeAgent(lag=android.VERIFY_READS), "날씨")

    def test_changed_text_fails_without_echoing_the_value(self):
        with self.assertRaises(android.AdbError) as cm:
            typed(FakeAgent(rewrite=lambda t: t + t), "가나다라마바사아")
        self.assertNotIn("가나다라마바사아", str(cm.exception))
        self.assertIn("8자", str(cm.exception))

    def test_no_focused_field_fails(self):
        with self.assertRaisesRegex(android.AdbError, "입력란을 찾지 못했습니다"):
            typed(FakeAgent(focused=False), "a")

    def test_percent_s_is_typed_as_is(self):
        a = FakeAgent()
        self.assertTrue(typed(a, "100%s"))
        self.assertEqual(a.field, "100%s")


class AgentFailure(unittest.TestCase):
    """에이전트가 뜨지 않거나 도중에 끊기면 dump 방식(android_dump)으로 돌아간다."""

    def test_no_agent_falls_back_to_input(self):
        with mock.patch.object(android_agent, "get", return_value=None), \
                mock.patch.object(android.android_dump, "_input") as inp:
            android.tap("emu-1", 10.4, 20.6)
        inp.assert_called_once_with("emu-1", "tap", "10", "21")
        self.assertEqual(android.VIA["emu-1"], "dump")

    def test_korean_without_agent_uses_the_paste_helper(self):
        with mock.patch.object(android_agent, "get", return_value=None), \
                mock.patch.object(android, "_paste_fallback", return_value=True) as paste, \
                mock.patch.object(android.android_dump, "type_text") as dump_type:
            self.assertTrue(android.type_text("emu-1", "와이파이"))
        paste.assert_called_once_with("emu-1", "와이파이")
        dump_type.assert_not_called()

    def test_agent_can_be_turned_off(self):
        with mock.patch.object(android, "AGENT", False), mock.patch.object(android_agent, "get") as get, \
                mock.patch.object(android.android_dump, "_input"):
            android.press_key("emu-1", "back")
        get.assert_not_called()

    def test_read_that_drops_midway_falls_back_to_dump(self):
        a = mock.Mock()
        a.call.side_effect = android_agent.AgentError("closed")
        xml = '<?xml version="1.0"?><hierarchy><node text="배터리" bounds="[0,0][10,10]"/></hierarchy>'
        with mock.patch.object(android_agent, "get", return_value=a), \
                mock.patch.object(android_agent, "failed") as failed, \
                mock.patch.object(android, "_adb", return_value=xml):
            els = android.elements("emu-1")
        failed.assert_called_once_with("emu-1")
        self.assertEqual(els[0]["label"], "배터리")
        self.assertEqual(android.VIA["emu-1"], "dump")

    def test_input_that_drops_midway_is_not_resent(self):
        a = mock.Mock()
        a.call.side_effect = android_agent.AgentError("closed")
        with mock.patch.object(android_agent, "get", return_value=a), \
                mock.patch.object(android_agent, "failed") as failed, \
                mock.patch.object(android.android_dump, "_input") as inp:
            with self.assertRaisesRegex(android.AdbError, "tap 도중 끊겼습니다"):
                android.tap("emu-1", 1, 1)
        inp.assert_not_called()  # 이미 들어갔을 수 있어 두 번 누르지 않는다
        failed.assert_called_once_with("emu-1")

    def test_failed_op_raises(self):
        a = mock.Mock()
        a.call.return_value = {"ok": False, "error": "no node"}
        with mock.patch.object(android_agent, "get", return_value=a):
            with self.assertRaisesRegex(android.AdbError, "tap 실패"):
                android.tap("emu-1", 1, 1)

    def test_click_without_agent_uses_the_screen_tree(self):
        el = {"role": "TextView", "label": "배터리", "description": "", "frame": {"x": 100, "y": 200, "w": 100, "h": 40}}
        with mock.patch.object(android_agent, "get", return_value=None), \
                mock.patch.object(actions, "android_ocr", return_value=False), \
                mock.patch.object(actions, "find_element", return_value=el), \
                mock.patch.object(actions.driver, "click_screen_point") as click:
            info = actions.run_one(PHONE, {"click": {"element": "배터리"}}, "")
        self.assertEqual(info["via"], "ax")
        click.assert_called_once()

    def test_wait_for_without_agent_polls_the_screen(self):
        with mock.patch.object(android_agent, "get", return_value=None), \
                mock.patch.object(actions, "android_ocr", return_value=False), \
                mock.patch.object(actions.relay, "use", return_value=(None, None)), \
                mock.patch.object(actions, "text_visible", side_effect=[None, "ax"]):
            info = actions.run_one(PHONE, {"wait_for": {"text": "배터리", "timeout": 3}}, "")
        self.assertEqual(info["via"], "ax")


class NoResend(unittest.TestCase):
    """Agent.call: 연결이 끊기면 읽기만 다시 보내고 입력은 다시 보내지 않는다."""

    def make(self):
        a = android_agent.Agent.__new__(android_agent.Agent)
        a.serial, a.lock, a.used, a.name, a.port = "emu-1", __import__("threading").Lock(), 0.0, "x", 0
        a.sock = mock.Mock()
        a.f = mock.Mock()
        a.f.readline.return_value = b""  # 끊긴 연결
        a._connect = mock.Mock()
        return a

    def test_input_is_sent_once(self):
        a = self.make()
        with self.assertRaises(android_agent.AgentError):
            a.call("tap", x=1, y=1)
        self.assertEqual(a.f.write.call_count, 1)
        a._connect.assert_not_called()

    def test_read_is_retried_once_on_a_new_connection(self):
        a = self.make()
        with self.assertRaises(android_agent.AgentError):
            a.call("dump")
        a._connect.assert_called_once()
        self.assertEqual(a.f.write.call_count, 2)


class DumpTyping(unittest.TestCase):
    """dump 방식 입력 확인: 입력 전에는 읽지 않고, 입력 뒤 필요한 만큼만 읽는다."""

    @staticmethod
    def xml(text):
        return ('<?xml version="1.0"?><hierarchy><node class="android.widget.EditText" focused="true" '
                f'text="{text}" bounds="[0,0][10,10]"/></hierarchy>')

    def test_one_read_when_the_field_shows_the_text(self):
        with mock.patch.object(android.android_dump, "_input") as inp, \
                mock.patch.object(android.android_dump, "dump_xml", return_value=self.xml("hello wifi")) as dump:
            self.assertTrue(android.android_dump.type_text("emu-1", "wifi"))
        inp.assert_called_once()
        self.assertEqual(dump.call_count, 1)

    def test_late_field_is_read_again(self):
        with mock.patch.object(android.android_dump, "_input"), mock.patch.object(android.android_dump.time, "sleep"), \
                mock.patch.object(android.android_dump, "dump_xml", side_effect=[self.xml(""), self.xml("wifi")]) as dump:
            self.assertTrue(android.android_dump.type_text("emu-1", "wifi"))
        self.assertEqual(dump.call_count, 2)

    def test_wrong_text_raises(self):
        with mock.patch.object(android.android_dump, "_input"), mock.patch.object(android.android_dump.time, "sleep"), \
                mock.patch.object(android.android_dump, "dump_xml", return_value=self.xml("ㅈㅑㄹㅑ")):
            with self.assertRaises(android.AdbError):
                android.android_dump.type_text("emu-1", "wifi")

    def test_korean_needs_the_agent(self):
        with self.assertRaisesRegex(android.AdbError, "한글 입력 미지원"):
            android.android_dump.type_text("emu-1", "와이파이")


class Lifetime(unittest.TestCase):
    """쓰지 않으면 놓고, 오래 쉰 연결은 새로 띄운다."""

    def tearDown(self):
        android_agent._CLIENTS.clear()
        android_agent._FAILED.clear()

    @staticmethod
    def agent(idle):
        a = mock.Mock()
        a.idle_for.return_value = idle
        a.lock.locked.return_value = False
        return a

    def test_idle_agent_is_released(self):
        idle = self.agent(999)
        android_agent._CLIENTS.update({"busy": self.agent(1), "idle": idle})
        idle.lock = __import__("threading").Lock()
        with mock.patch.object(android_agent, "IDLE_S", 30), mock.patch.object(android_agent, "_kill") as kill:
            self.assertEqual(android_agent.reap_once(), ["idle"])
        kill.assert_called_once_with("idle")
        idle.close.assert_called_once()
        self.assertEqual(list(android_agent._CLIENTS), ["busy"])

    def test_agent_in_a_call_is_not_released(self):
        a = self.agent(999)
        a.lock = __import__("threading").Lock()
        android_agent._CLIENTS["emu-1"] = a
        with a.lock, mock.patch.object(android_agent, "IDLE_S", 30), mock.patch.object(android_agent, "_kill") as kill:
            self.assertEqual(android_agent.reap_once(), [])
        kill.assert_not_called()

    def test_get_marks_the_agent_used_so_the_reaper_keeps_it(self):
        a = android_agent.Agent.__new__(android_agent.Agent)
        a.lock, a.used = __import__("threading").Lock(), 0.0  # 오래 쉰 에이전트
        android_agent._CLIENTS["emu-1"] = a
        with mock.patch.object(android_agent, "WATCHDOG_S", 1e12):
            self.assertIs(android_agent.get("emu-1"), a)
        with mock.patch.object(android_agent, "IDLE_S", 30), mock.patch.object(android_agent, "_kill") as kill:
            self.assertEqual(android_agent.reap_once(), [])
        kill.assert_not_called()

    def test_zero_idle_keeps_the_agent(self):
        android_agent._CLIENTS["idle"] = self.agent(999)
        with mock.patch.object(android_agent, "IDLE_S", 0), mock.patch.object(android_agent, "_kill") as kill:
            self.assertEqual(android_agent.reap_once(), [])
        kill.assert_not_called()

    def test_stale_agent_is_restarted(self):
        android_agent._CLIENTS["emu-1"] = old = self.agent(android_agent.WATCHDOG_S)
        fresh = mock.Mock()
        with mock.patch.object(android_agent, "_kill") as kill, \
                mock.patch.object(android_agent, "Agent", return_value=fresh), \
                mock.patch.object(android_agent, "_REAPER", [object()]):
            self.assertIs(android_agent.get("emu-1"), fresh)
        kill.assert_called_once_with("emu-1")  # 새로 띄우기 전에, 같은 잠금 안에서 끈다
        old.close.assert_called_once()

    def test_events_never_start_an_agent(self):
        with mock.patch.object(android_agent, "Agent") as cls:
            self.assertIsNone(android.events("emu-1"))
        cls.assert_not_called()

    def test_failed_agent_is_not_retried_for_a_while(self):
        with mock.patch.object(android_agent, "stop"):
            android_agent.failed("emu-1")
        with mock.patch.object(android_agent, "Agent") as cls:
            self.assertIsNone(android_agent.get("emu-1"))
        cls.assert_not_called()


class ClickByName(unittest.TestCase):
    NODE = {"text": "배터리", "desc": "", "cls": "android.widget.TextView", "b": [100, 200, 200, 240]}

    def run_click(self, reply, spec):
        a = mock.Mock()
        a.call.return_value = reply
        with mock.patch.object(android_agent, "get", return_value=a), \
                mock.patch.object(actions.driver, "click_screen_point") as click:
            info = actions.run_one(PHONE, {"click": spec}, "")
        return a, click, info

    def test_click_happens_on_the_device(self):
        a, click, info = self.run_click({"ok": True, "node": self.NODE, "agent_ms": 3},
                                        {"element": "배터리", "app_package": "com.android.settings"})
        click.assert_not_called()
        self.assertEqual(info["via"], "agent")
        kw = a.call.call_args.kwargs
        self.assertEqual((a.call.call_args.args[0], kw["text"], kw["pkg"], kw["timeout"]),
                         ("click", "배터리", "com.android.settings", 2000))

    def test_wrong_app_is_not_clicked(self):
        with self.assertRaisesRegex(actions.ActionError, "누르지 않았습니다"):
            self.run_click({"ok": False, "error": "wrong_pkg", "pkg": "com.sec.android.soagent"},
                           {"text": "배터리", "app_package": "com.android.settings"})

    def test_missing_target_fails(self):
        with self.assertRaisesRegex(actions.ActionError, "찾지 못했습니다"):
            self.run_click({"ok": False, "error": "not found", "pkg": "com.android.settings"}, {"text": "없음"})

    def test_wait_for_uses_the_agent(self):
        a = mock.Mock()
        a.call.return_value = {"ok": True, "node": self.NODE}
        with mock.patch.object(android_agent, "get", return_value=a):
            actions.run_one(PHONE, {"wait_for": {"text": "배터리", "timeout": 3}}, "")
        self.assertEqual((a.call.call_args.args[0], a.call.call_args.kwargs["timeout"]), ("find", 3000))


class Elements(unittest.TestCase):
    def test_dump_becomes_elements(self):
        els = android_agent.to_elements([{"text": "확인 ", "desc": "", "cls": "android.widget.Button",
                                          "b": [100, 200, 300, 280]}])
        self.assertEqual(els, [{"role": "Button", "label": "확인", "description": "",
                                "frame": {"x": 100, "y": 200, "w": 200, "h": 80}}])


class Forwarding(unittest.TestCase):
    def test_drop_removes_the_port_forward(self):
        a = android_agent.Agent.__new__(android_agent.Agent)
        a.serial, a.sock, a.port, a.name = "emu-1", None, 50123, "fdu-agent-x"
        with mock.patch.object(android_agent, "_adb") as adb:
            android_agent._CLIENTS["emu-1"] = a
            android_agent.drop("emu-1")
        adb.assert_called_once_with("emu-1", "forward", "--remove", "tcp:50123", timeout=5)
        self.assertEqual(a.port, 0)

    def test_new_forward_replaces_the_old_one(self):
        a = android_agent.Agent.__new__(android_agent.Agent)
        a.serial, a.port, a.name = "emu-1", 50123, "fdu-agent-x"
        with mock.patch.object(android_agent, "_adb", side_effect=["", "50999\n"]) as adb:
            self.assertEqual(a._forward(), 50999)
        self.assertEqual(adb.call_args_list[0].args[1:3], ("forward", "--remove"))


if __name__ == "__main__":
    unittest.main()
