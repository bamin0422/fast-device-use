"""안전 장치 단위 시험(화면 조작 없음). 실행: uv run python -m unittest discover -s tests"""
import unittest
from unittest import mock

from fast_computer_use import actions, safety

# 가짜 키. 배포 묶음의 비밀값 검사에 걸리지 않게 실행 중에 이어 붙인다.
FAKE_KEY = "sk-" + "ant-abcdefghijklmnop"


class SecretTests(unittest.TestCase):
    def test_tokens_are_secret(self):
        for t in [FAKE_KEY, "ghp_abcdefghijklmnopqrstuv", "P@ssw0rd!Long2026x"]:
            self.assertTrue(safety.looks_secret(t), t)

    def test_plain_text_is_not_secret(self):
        for t in ["Claude computer use", "안녕하세요 회의 자료 보내드립니다", "hello"]:
            self.assertFalse(safety.looks_secret(t), t)

    def test_redact_keeps_length_only(self):
        self.assertEqual(safety.redact(FAKE_KEY), "[가림: 23자]")


class GuardTests(unittest.TestCase):
    WIN = {"pid": 1, "window_id": 2, "app_name": "WorkMessenger"}

    def guard(self, spec, title="개발팀 방", baseline="개발팀 방", found=None):
        with mock.patch.object(actions, "current_title", return_value=title), \
             mock.patch.object(actions, "find_element", return_value=found):
            actions._guard_typing(self.WIN, spec, baseline)

    def test_messenger_requires_confirm_target(self):
        with self.assertRaises(actions.ActionError):
            self.guard({"text": "안녕하세요"})

    def test_messenger_with_matching_room_passes(self):
        self.guard({"text": "안녕하세요", "confirm_target": "개발팀"})

    def test_messenger_with_wrong_room_is_refused(self):
        with self.assertRaises(actions.ActionError):
            self.guard({"text": "안녕하세요", "confirm_target": "사장님"})

    def test_title_changed_after_click_is_refused(self):
        win = {"pid": 1, "window_id": 2, "app_name": "Google Chrome"}
        with mock.patch.object(actions, "current_title", return_value="gemini-bridge"):
            with self.assertRaises(actions.ActionError):
                actions._guard_typing(win, {"text": "검색어"}, "fast-computer-use probe")

    def test_secret_is_refused(self):
        with self.assertRaises(actions.ActionError):
            self.guard({"text": FAKE_KEY, "confirm_target": "개발팀"})


class StopTests(unittest.TestCase):
    def tearDown(self):
        safety.clear_stop()

    def test_checkpoint_raises_when_stopped(self):
        safety.request_stop("시험")
        with self.assertRaises(safety.Stopped):
            safety.checkpoint()

    def test_voice_stop_word(self):
        from fast_computer_use import voice
        with mock.patch.object(voice, "speak"):
            self.assertEqual(voice.handle_text("정지"), "stop")
        self.assertIsNotNone(safety.stop_reason())


if __name__ == "__main__":
    unittest.main()
