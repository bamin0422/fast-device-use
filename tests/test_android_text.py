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
        self.assertEqual((info["via"], info["ocr"], pt), ("uiautomator", "ambiguous", (950, 430)))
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


class DefaultOff(unittest.TestCase):
    """0.3.0 기본(OCR 우선 끔)에서는 이름·글자 찾기, wait_for, 입력 확인이 0.2.0 과 같은 길(uiautomator)로 간다."""
    BATTERY = {"role": "TextView", "label": "배터리", "frame": {"x": 100, "y": 200, "w": 100, "h": 40}}

    def setUp(self):
        self.p = [mock.patch.object(actions.sys, "platform", "darwin"),
                  mock.patch.object(actions, "ANDROID_OCR", False),
                  mock.patch.object(screen_text, "read", side_effect=AssertionError("OCR 을 읽으면 안 됩니다")),
                  mock.patch.object(actions, "android_find", side_effect=AssertionError("OCR 우선 경로")),
                  mock.patch.object(actions, "android_seen", side_effect=AssertionError("OCR 입력 확인"))]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    @unittest.skipIf("FAST_DEVICE_USE_ANDROID_TEXT" in __import__("os").environ, "환경 변수로 바꿔 둔 실행")
    def test_default_value(self):
        self.assertEqual(actions.ANDROID_TEXT, "uiautomator")

    def test_click_by_name_uses_uiautomator(self):
        for spec in ({"element": "배터리"}, {"element": "배터리", "role": "TextView"}):
            with mock.patch.object(actions.driver, "window_elements", return_value=(None, [self.BATTERY], None)) as we, \
                 mock.patch.object(actions.driver, "click_screen_point") as click:
                info = actions.run_one(PHONE, {"click": spec}, "")
            we.assert_called_once()
            click.assert_called_once()
            self.assertEqual((info["via"], click.call_args.args[1:]), ("ax", (150.0, 220.0)))

    def test_wait_for_reads_the_tree(self):
        with mock.patch.object(actions.driver, "window_elements", return_value=(None, [self.BATTERY], None)) as we:
            self.assertEqual(actions.text_visible(PHONE, "배터리"), "ax")
        we.assert_called_once()

    def test_type_check_uses_the_focused_field(self):
        with mock.patch.object(actions.driver, "type_text", return_value=True) as tt, \
             mock.patch.object(actions, "_guard_typing"):
            actions.run_one(PHONE, {"type": {"text": "hello"}}, "")
        self.assertIsNone(tt.call_args.kwargs.get("seen"))   # seen 없음 = 0.2.0 의 입력란 앞뒤 비교
        with mock.patch.object(android, "_input"), \
             mock.patch.object(android, "focused_text", side_effect=["", "hello"]) as ft, \
             mock.patch.object(android.time, "sleep"):
            self.assertTrue(android.type_text("emu-1", "hello"))
        self.assertEqual(ft.call_count, 2)


class TypeCheck(unittest.TestCase):
    def run_type(self, counts, focused):
        seen = mock.Mock(side_effect=counts)
        with mock.patch.object(android, "_input"), \
             mock.patch.object(android, "focused_text", return_value=focused) as ft:
            try:
                return android.type_text("emu-1", "hello", seen=seen), ft.call_count
            except android.AdbError:
                return "error", ft.call_count

    def test_ocr_confirms_without_uiautomator(self):
        self.assertEqual(self.run_type([0, 1], "x"), (True, 0))

    def test_password_field_is_unverified(self):
        self.assertEqual(self.run_type([0, 0], None), (False, 1))   # 점만 보이고 트리도 못 읽음

    def test_wrong_keyboard_raises(self):
        self.assertEqual(self.run_type([0, 0], "ㅗ디ㅣㅐ"), ("error", 1))

    def test_no_frame_uses_old_path(self):
        seen = mock.Mock(return_value=None)
        with mock.patch.object(android, "_input"), \
             mock.patch.object(android, "focused_text", side_effect=["", "hello"]), \
             mock.patch.object(android.time, "sleep"):
            self.assertTrue(android.type_text("emu-1", "hello", seen=seen))


if __name__ == "__main__":
    unittest.main()
