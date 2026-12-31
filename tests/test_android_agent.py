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
    def test_no_agent_is_an_error_with_guidance(self):
        with mock.patch.object(android_agent, "get", return_value=None):
            with self.assertRaisesRegex(android.AdbError, "기기 에이전트를 띄우지 못했습니다"):
                android.tap("emu-1", 1, 1)

    def test_broken_agent_is_dropped(self):
        a = mock.Mock()
        a.call.side_effect = android_agent.AgentError("closed")
        with mock.patch.object(android_agent, "get", return_value=a), \
                mock.patch.object(android_agent, "drop") as drop:
            with self.assertRaises(android.AdbError):
                android.elements("emu-1")
        drop.assert_called_once_with("emu-1")

    def test_failed_op_raises(self):
        a = mock.Mock()
        a.call.return_value = {"ok": False, "error": "no node"}
        with mock.patch.object(android_agent, "get", return_value=a):
            with self.assertRaisesRegex(android.AdbError, "tap 실패"):
                android.tap("emu-1", 1, 1)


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
