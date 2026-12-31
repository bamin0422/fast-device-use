"""Android 글자 찾기: OCR 먼저, 확실하지 않으면 uiautomator (screen_text, actions.android_*, android.type_text)."""
import io
import unittest
__import__("os").environ["FAST_DEVICE_USE_FX"] = "0"  # macOS 기본 켬인 조작 효과 창을 시험 중 띄우지 않는다(FxEffects 가 따로 켠다)
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

from fast_device_use import actions, android, screen_text

PHONE = {"window_id": -1, "pid": 0, "serial": "emu-1", "app_name": "Android", "title": "emu-1", "layer": 0,
         "z_index": 0, "bounds": {"x": 0, "y": 0, "width": 1080, "height": 2340}}


def line(text, box, conf=1.0, words=None):
    return {"text": text, "conf": conf, "box": list(box), "words": words or []}


class Frame:
    def __init__(self, img: Image.Image, mono=1.0):
        out = io.BytesIO()
        img.save(out, "PNG")
        self.png, self.size, self.mono, self.fmt = out.getvalue(), img.size, mono, "png"
        self.gray = np.asarray(img.convert("L").reduce(4), dtype=np.int16)
        self.win, self.scale = PHONE, img.size[0] / PHONE["bounds"]["width"]


def white(w=540, h=1170):
    return Image.new("RGB", (w, h), (255, 255, 255))


class Locate(unittest.TestCase):
    def test_unique(self):
        st, hit, _ = screen_text.locate([line("블루투스", (10, 10, 100, 40)), line("배터리", (10, 60, 100, 90))], "블루투스")
        self.assertEqual((st, hit["box"]), ("unique", [10, 10, 100, 40]))

    def test_same_text_in_a_sentence_is_ambiguous(self):
        items = [line("보내기 버튼을 눌러 주세요", (10, 10, 300, 40)), line("보내기", (400, 900, 500, 940))]
        self.assertEqual(screen_text.locate(items, "보내기")[0], "ambiguous")

    def test_merged_line_uses_the_word_box(self):
        # Vision 이 떨어진 파일 이름과 버튼을 한 줄로 묶어도 버튼 단어 상자를 누른다
        words = [{"text": "사진.jpg", "start": 0, "box": [30, 300, 124, 330]},
                 {"text": "삭제", "start": 7, "box": [467, 308, 521, 338]}]
        st, hit, _ = screen_text.locate([line("사진.jpg 삭제", (30, 300, 521, 338), words=words)], "삭제")
        self.assertEqual((st, hit["box"]), ("unique", [467, 308, 521, 338]))

    def test_not_found_and_low_confidence(self):
        self.assertEqual(screen_text.locate([line("홈", (0, 0, 10, 10))], "설정")[0], "none")  # 아이콘뿐
        self.assertEqual(screen_text.locate([line("설정", (0, 0, 10, 10), conf=0.3)], "설정")[0], "low_conf")

    def test_dimmed_behind_scrim(self):
        img = white()
        img.paste((128, 128, 128), (0, 0, 540, 600))          # 막 뒤(밝기 0.5배)
        f = Frame(img)
        self.assertTrue(screen_text.dimmed(f.gray, (20, 100, 200, 140), f.png))
        self.assertFalse(screen_text.dimmed(f.gray, (20, 700, 200, 740), f.png))

    def test_faded_behind_white_veil(self):
        # 흰 막 59% 뒤의 검은 글자(대비 약 2.6:1)는 넘기고, 막 없는 같은 글자(약 17:1)는 쓴다
        img = white()
        d = ImageDraw.Draw(img)
        d.rectangle((20, 100, 200, 140), fill=(28, 28, 28))
        d.rectangle((20, 700, 200, 740), fill=(28, 28, 28))
        veiled = Image.new("RGB", (540, 600), (255, 255, 255))
        img.paste(Image.blend(img.crop((0, 0, 540, 600)), veiled, 0.59), (0, 0))
        rgb = np.asarray(img)
        self.assertTrue(screen_text.faded(rgb, (10, 90, 210, 150)))
        self.assertFalse(screen_text.faded(rgb, (10, 690, 210, 750)))
        f = Frame(img)
        items = [line("거래 내역", (10, 90, 210, 150)), line("카드 관리", (10, 690, 210, 750))]
        self.assertEqual(screen_text.locate(items, "거래 내역", gray=f.gray, png=f.png)[0], "faded")
        self.assertEqual(screen_text.locate(items, "카드 관리", gray=f.gray, png=f.png)[0], "unique")

    def test_repeated_button_drawn_twice(self):
        img = white()
        d = ImageDraw.Draw(img)
        for y in (200, 400):
            d.rectangle((400, y, 520, y + 60), fill=(200, 50, 50))
            d.rectangle((430, y + 20, 490, y + 40), fill=(255, 255, 255))
        d.rectangle((40, 220, 200, 250), fill=(0, 0, 0))
        d.rectangle((60, 230, 120, 240), fill=(255, 255, 255))
        f = Frame(img)
        self.assertTrue(screen_text.repeated(f.gray, (400, 200, 520, 260)))
        self.assertFalse(screen_text.repeated(f.gray, (40, 220, 200, 250)))

    def test_count(self):
        self.assertEqual(screen_text.count([line("abc abc", (0, 0, 9, 9)), line("abc", (0, 0, 9, 9), conf=0.2)], "abc"), 2)


class ReadCache(unittest.TestCase):
    def setUp(self):
        screen_text.forget()

    def test_same_frame_is_not_read_again(self):
        f = Frame(white())
        with mock.patch.object(screen_text.ocr, "read_text", return_value=[line("a", (0, 0, 9, 9))]) as rt:
            self.assertEqual(screen_text.read("k", f).how, "full")
            self.assertEqual(screen_text.read("k", f).how, "cached")
        self.assertEqual(rt.call_count, 1)

    def test_only_changed_band_is_read(self):
        a = white()
        b = a.copy()
        b.paste((0, 0, 0), (40, 600, 300, 640))
        old = [line("위", (40, 100, 200, 140)), line("가운데", (40, 590, 200, 630))]
        new_band = [line("새 글자", (40, 30, 300, 70))]
        with mock.patch.object(screen_text.ocr, "read_text", side_effect=[old, new_band]) as rt:
            screen_text.read("k", Frame(a, 1.0))
            r = screen_text.read("k", Frame(b, 2.0))
        self.assertEqual(r.how, "partial")
        self.assertLessEqual(r.band[0], 590)                      # 걸친 줄까지 넓혔다
        self.assertEqual([it["text"] for it in r.items], ["위", "새 글자"])
        self.assertEqual(rt.call_count, 2)


class AndroidFind(unittest.TestCase):
    def setUp(self):
        screen_text.forget()
        img = white()
        ImageDraw.Draw(img).rectangle((110, 210, 190, 230), fill=(30, 30, 30))   # 「배터리」 자리의 글자 획
        self.f = Frame(img)
        self.p = [mock.patch.object(actions, "_android_frame", return_value=self.f),
                  mock.patch.object(actions.sys, "platform", "darwin"),
                  mock.patch.object(actions, "ANDROID_OCR", True)]   # FAST_DEVICE_USE_ANDROID_TEXT=ocr
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def test_unique_ocr_skips_uiautomator(self):
        with mock.patch.object(screen_text.ocr, "read_text", return_value=[line("배터리", (100, 200, 200, 240))]), \
             mock.patch.object(actions.driver, "window_elements") as we:
            pt, info = actions.android_find(PHONE, "배터리")
        we.assert_not_called()
        self.assertEqual(info["via"], "ocr")
        self.assertAlmostEqual(pt[0], 150 / self.f.scale)

    def test_ambiguous_falls_back_once_per_frame(self):
        els = [{"role": "Button", "label": "삭제", "frame": {"x": 900, "y": 400, "w": 100, "h": 60}}]
        two = [line("삭제", (400, 100, 450, 130)), line("삭제", (400, 300, 450, 330))]
        with mock.patch.object(screen_text.ocr, "read_text", return_value=two), \
             mock.patch.object(actions.driver, "window_elements", return_value=(None, els, None)) as we:
            pt, info = actions.android_find(PHONE, "삭제")
            actions.android_find(PHONE, "삭제")
        self.assertEqual((info["via"], info["ocr"], pt), ("tree", "ambiguous", (950, 430)))
        self.assertEqual(we.call_count, 1)                       # 같은 화면이면 덤프를 다시 하지 않는다

    def test_role_goes_straight_to_uiautomator(self):
        with mock.patch.object(screen_text.ocr, "read_text") as rt, \
             mock.patch.object(actions.driver, "window_elements", return_value=(None, [], None)):
            pt, _ = actions.android_find(PHONE, "검색", role="EditText")
        rt.assert_not_called()
        self.assertIsNone(pt)

    def test_visible_counts_ambiguous_as_seen(self):
        two = [line("결과", (0, 0, 50, 30)), line("결과 없음", (0, 100, 90, 130))]
        with mock.patch.object(screen_text.ocr, "read_text", return_value=two), \
             mock.patch.object(actions.driver, "window_elements") as we:
            self.assertEqual(actions.text_visible(PHONE, "결과"), "ocr")
        we.assert_not_called()

    def test_disabled_by_env(self):
        with mock.patch.object(actions, "ANDROID_OCR", False):
            self.assertFalse(actions.android_ocr(PHONE))


class NonAsciiPaste(unittest.TestCase):
    """기기 에이전트가 입력란을 찾지 못하거나 SET_TEXT 를 거절하면 붙여넣기 도우미(fdu_paste.dex)로 한 번 넣는다. 폰 없이 돈다."""

    def setUp(self):
        android._PUSHED.clear()
        self.addCleanup(android._PUSHED.clear)

    def _agent(self, set_text):
        a = mock.Mock()
        a.call.side_effect = lambda op, sock_timeout=10, **kw: set_text if op == "set_text" else {"ok": True}
        return mock.patch.object(android.android_agent, "get", return_value=a)

    def test_helper_dex_ships_in_the_package(self):
        self.assertEqual(android.PASTE_DEX.read_bytes()[:4], b"dex\n")

    def test_command_hides_text_from_the_device_shell(self):
        import base64
        import re
        text = "따옴표 \"큰\" '작은' $(rm -rf /) `x` ;&|<>*?\\ 😀\n둘째 줄"
        cmd = android.paste_command("/data/local/tmp/fdu_paste_x.dex", text)
        self.assertTrue(cmd.startswith("CLASSPATH=/data/local/tmp/fdu_paste_x.dex app_process / FduPaste "))
        b64 = cmd.rsplit(" ", 1)[1]
        self.assertRegex(b64, r"^[A-Za-z0-9+/=]+$")   # 셸이 해석할 글자가 없다
        self.assertEqual(base64.b64decode(b64).decode("utf-8"), text)
        self.assertIsNone(re.search(r"[\"'`$;&|<>\n]", cmd))

    def test_set_text_success_does_not_paste(self):
        with self._agent({"ok": True}), mock.patch.object(android, "_paste") as paste, \
             mock.patch.object(android, "focused_text", return_value="블루투스"), mock.patch.object(android.time, "sleep"):
            self.assertTrue(android.type_text("emu-1", "블루투스"))
        paste.assert_not_called()

    def test_no_focused_field_pastes_once(self):
        for err in ({"ok": False, "error": "no focused field"}, {"ok": False}):  # 뒤는 앱이 SET_TEXT 를 거절한 경우
            with self._agent(err), mock.patch.object(android, "_paste") as paste, \
                 mock.patch.object(android, "focused_text", return_value=None), mock.patch.object(android.time, "sleep"):
                self.assertIs(android.type_text("emu-1", "배터리 😀"), False)  # 트리로 확인할 수 없다
            paste.assert_called_once_with("emu-1", "배터리 😀")

    def test_pasted_text_is_checked_when_the_field_is_readable(self):
        with self._agent({"ok": False, "error": "no focused field"}), mock.patch.object(android, "_paste"), \
             mock.patch.object(android, "focused_text", return_value="첫줄 둘째줄"), mock.patch.object(android.time, "sleep"):
            self.assertTrue(android.type_text("emu-1", "첫줄\n둘째줄"))  # 한 줄 입력란은 줄바꿈을 공백으로 바꾼다
        with self._agent({"ok": False, "error": "no focused field"}), mock.patch.object(android, "_paste"), \
             mock.patch.object(android, "focused_text", return_value="다른 글자"), mock.patch.object(android.time, "sleep"):
            with self.assertRaises(android.AdbError) as cm:
                android.type_text("emu-1", "블루투스")
        self.assertIn("붙여넣은", str(cm.exception))

    def test_agent_errors_do_not_paste(self):
        with self._agent({"ok": False, "error": "socket closed"}), mock.patch.object(android, "_paste") as paste:
            with self.assertRaises(android.AdbError):
                android.type_text("emu-1", "블루투스")
        paste.assert_not_called()

    def test_missing_helper_sends_nothing(self):
        with self._agent({"ok": False, "error": "no focused field"}), \
             mock.patch.object(android, "PASTE_DEX", android.PASTE_DEX.with_name("missing.dex")), \
             mock.patch.object(android, "_paste") as paste, mock.patch.object(android, "focused_text") as ft:
            with self.assertRaises(android.AdbError):
                android.type_text("emu-1", "블루투스")
        paste.assert_not_called()
        ft.assert_not_called()

    def test_paste_is_never_sent_twice(self):
        # 명령이 시간 안에 끝나지 않아도 다시 보내지 않는다(같은 글자가 두 번 들어가므로).
        with mock.patch.object(android, "_adb", side_effect=[None, android.AdbError("timeout")]) as adb:
            with self.assertRaises(android.AdbError):
                android._paste("emu-1", "블루투스")
        self.assertEqual([c.args[1] for c in adb.call_args_list], ["push", "shell"])

    def test_paste_status(self):
        for out, ok in (("ok restored\n", True), ("ok cleared\n", True), ("ok cleared:unread SecurityException\n", True),
                        ("ok kept:SecurityException\n", True), ("error:paste SecurityException\n", False), ("", False)):
            with mock.patch.object(android, "_adb", return_value=out):
                if ok:
                    self.assertEqual(android._paste("emu-1", "가"), out.strip())
                else:
                    with self.assertRaises(android.AdbError) as cm:
                        android._paste("emu-1", "가")
                    self.assertNotIn("가", str(cm.exception).replace("가 응답", ""))

    def test_helper_is_pushed_once_per_device(self):
        with mock.patch.object(android, "_adb", return_value="ok restored\n") as adb:
            android._paste("emu-1", "가")
            android._paste("emu-1", "나")
            android._paste("emu-2", "다")
        pushes = [c.args for c in adb.call_args_list if c.args[1] == "push"]
        self.assertEqual([a[0] for a in pushes], ["emu-1", "emu-2"])
        self.assertRegex(pushes[0][3], r"^/data/local/tmp/fdu_paste_[0-9a-f]{12}\.dex$")
        self.assertTrue(adb.call_args.args[2].startswith("CLASSPATH=") and "app_process" in adb.call_args.args[2])

    def test_pushed_helper_is_removed_at_exit(self):
        android._PUSHED["emu-1"] = "/data/local/tmp/fdu_paste_abc.dex"
        with mock.patch.object(android, "_run") as run:
            android._remove_pushed()
        run.assert_called_once_with(["-s", "emu-1", "shell", "rm", "-f", "/data/local/tmp/fdu_paste_abc.dex"], timeout=3)
        self.assertEqual(android._PUSHED, {})


if __name__ == "__main__":
    unittest.main()
