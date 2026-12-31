"""Linux X11 백엔드의 가림 판정과 캡처. python-xlib 와 X 서버 대신 창 나무를 흉내 낸 가짜를 쓴다."""
import importlib
import sys
import types
import unittest
from unittest import mock

from PIL import Image

X = types.SimpleNamespace(LockMask=2, IsViewable=2, IsUnmapped=0, InputOutput=1, InputOnly=2, AnyPropertyType=0, ZPixmap=2,
                          KeyPress=2, KeyRelease=3, CurrentTime=0,
                          SubstructureRedirectMask=1 << 20, SubstructureNotifyMask=1 << 19)


class XError(Exception):
    pass


class Win:
    def __init__(self, d, wid, x, y, w, h, *, props=None, override=False, color=(0, 0, 0), parent=None):
        self.d, self.id, self.x, self.y, self.w, self.h = d, wid, x, y, w, h
        self.props, self.override, self.color, self.children = props or {}, override, color, []
        self.parent = parent
        d.registry[wid] = self
        if parent is not None:
            parent.children.append(self)

    def query_tree(self):
        return types.SimpleNamespace(parent=self.parent, children=list(self.children))

    def get_attributes(self):
        return types.SimpleNamespace(map_state=X.IsViewable, win_class=X.InputOutput, override_redirect=self.override)

    def get_geometry(self):  # 루트 아래 창은 화면 좌표, 그 아래는 부모 기준 좌표
        return types.SimpleNamespace(x=self.x, y=self.y, width=self.w, height=self.h, border_width=0)

    def get_full_property(self, atom, _type):
        return types.SimpleNamespace(value=self.props[atom]) if atom in self.props else None

    def get_wm_class(self):
        return None

    def shape_get_rectangles(self, _kind):  # 입력 영역. 기본은 창 전체
        rects = self.input_rects if hasattr(self, "input_rects") else [(0, 0, self.w, self.h)]
        return types.SimpleNamespace(rectangles=[types.SimpleNamespace(x=a, y=b, width=c, height=e) for a, b, c, e in rects])

    def get_image(self, x, y, w, h, _fmt, _mask):
        # 합성 창 관리자처럼 자기 내용만 돌려준다(위에 뜬 메뉴는 찍히지 않는다)
        return types.SimpleNamespace(data=Image.new("RGB", (w, h), self.color).tobytes("raw", "BGRX"))

    def abs_origin(self):
        x, y, w = 0, 0, self
        while w.parent is not None:
            x, y, w = x + w.x, y + w.y, w.parent
        return x, y

    def query_pointer(self):
        return types.SimpleNamespace(mask=self.d.pointer_mask)

    def translate_coords(self, src, x, y):
        ox, oy = src.abs_origin()
        return types.SimpleNamespace(x=ox + x, y=oy + y)


class Display:
    def __init__(self):
        self.registry, self.pointer_mask = {}, 0
        self.root = Win(self, 1, 0, 0, 1280, 800)
        # keycode 10~19 = 1..9,0 (Shift: !@#...), 38 = a/A, 50 = Shift_L, 36 = Return, 65 = space, 200~255 비어 있음
        self.keymap = {code: (0, 0) for code in range(8, 256)}
        for i, (lo, hi) in enumerate(zip("1234567890", "!@#$%^&*()")):
            self.keymap[10 + i] = (ord(lo), ord(hi))
        self.keymap.update({38: (ord("a"), ord("A")), 50: (0xFFE1, 0), 36: (0xFF0D, 0), 65: (0x20, 0)})
        self.events, self.remaps = [], []
        self.display = types.SimpleNamespace(info=types.SimpleNamespace(min_keycode=8, max_keycode=255))

    def get_keyboard_mapping(self, first, count):
        return [self.keymap[c] for c in range(first, first + count)]

    def keysym_to_keycode(self, sym):
        return next((c for c, syms in self.keymap.items() if sym in syms and sym), 0)

    def change_keyboard_mapping(self, code, rows):
        self.keymap[code] = tuple(rows[0][:2])
        self.remaps.append((code, rows[0][0]))

    def sync(self):
        pass

    def key_typed(self):
        """눌린 keycode 를 그때의 배열로 읽은 글자들(Shift 반영). 앱이 배열을 바로 읽는 경우다."""
        out, shift = [], False
        for kind, code, sym in self.events:
            if code == 50:
                shift = kind == X.KeyPress
            elif kind == X.KeyPress:
                ks = sym[1] if shift else sym[0]
                out.append("\n" if ks == 0xFF0D else chr(ks & 0xFFFFFF if ks >= 0x01000000 else ks))
        return "".join(out)

    def screen(self):
        return types.SimpleNamespace(root=self.root)

    def create_resource_object(self, _kind, wid):
        return self.registry[wid]

    def intern_atom(self, name):
        return name

    def has_extension(self, name):
        return name == "SHAPE"


def app_window(d, frame_id, client_id, x, y, w, h, pid, **props):
    """창 관리자 테두리 창(루트 바로 아래) 안에 프로그램 창을 둔다."""
    frame = Win(d, frame_id, x, y - 30, w, h + 30, parent=d.root)
    return Win(d, client_id, 0, 30, w, h, parent=frame,
               props={"WM_STATE": [1], "_NET_WM_PID": [pid], **props}, color=(240, 240, 240))


class FakeX(unittest.TestCase):
    def setUp(self):
        xlib = types.ModuleType("Xlib")
        xlib.X, xlib.error = X, types.SimpleNamespace(XError=XError)
        xlib.display, xlib.protocol = types.SimpleNamespace(Display=Display), types.SimpleNamespace()
        ext = types.ModuleType("Xlib.ext")
        ext.shape = types.SimpleNamespace(SK=types.SimpleNamespace(Input=2))
        ext.xtest = types.SimpleNamespace(
            fake_input=lambda d, kind, code: d.events.append((kind, code, d.keymap[code])))
        xlib.ext = ext
        patcher = mock.patch.dict(sys.modules, {"Xlib": xlib, "Xlib.ext": ext})
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("fast_device_use._x11", None)
        self.x11 = importlib.import_module("fast_device_use._x11")
        self.addCleanup(sys.modules.pop, "fast_device_use._x11", None)
        self.d = Display()
        self.x11._DISPLAY = self.d
        self.editor = app_window(self.d, 10, 11, 60, 90, 800, 500, pid=100)


class X11Backend(FakeX):
    def test_menu_of_same_program_does_not_block(self):
        # GTK 메뉴: 루트 바로 아래의 override-redirect 창, 같은 pid, WM_STATE 없음
        Win(self.d, 20, 70, 120, 200, 300, parent=self.d.root, override=True, props={"_NET_WM_PID": [100]})
        self.assertTrue(self.x11.is_top(11, 100, 200))

    def test_dialog_of_dialog_found_through_transient_chain(self):
        app_window(self.d, 20, 21, 200, 200, 300, 200, pid=100, WM_TRANSIENT_FOR=[11])
        app_window(self.d, 22, 23, 260, 260, 300, 200, pid=100, WM_TRANSIENT_FOR=[21])  # 대화상자의 대화상자
        self.assertTrue(self.x11.is_top(11, 400, 350))

    def test_dialog_of_target_does_not_block(self):
        app_window(self.d, 30, 31, 200, 200, 300, 200, pid=100, WM_TRANSIENT_FOR=[11])
        self.assertTrue(self.x11.is_top(11, 300, 300))

    def test_other_program_still_blocks(self):
        app_window(self.d, 30, 31, 200, 200, 300, 200, pid=200)
        self.assertFalse(self.x11.is_top(11, 300, 300))
        self.assertTrue(self.x11.is_top(11, 100, 500))  # 가리지 않은 자리

    def test_other_program_claiming_transient_for_target_still_blocks(self):
        app_window(self.d, 30, 31, 200, 200, 300, 200, pid=200, WM_TRANSIENT_FOR=[11])
        self.assertFalse(self.x11.is_top(11, 300, 300))

    def test_closed_window_does_not_hide_open_menu_in_capture(self):
        class Gone(Win):
            def get_attributes(self):
                raise XError("BadWindow")
        Win(self.d, 20, 70, 120, 200, 300, parent=self.d.root, override=True, props={"_NET_WM_PID": [100]},
            color=(10, 20, 200))
        Gone(self.d, 25, 100, 100, 50, 50, parent=self.d.root, override=True)  # 읽는 사이에 닫힌 툴팁
        img, _ = self.x11.capture(11)
        self.assertEqual(img.getpixel((60, 60)), (10, 20, 200))

    def test_click_through_overlay_of_other_tool_does_not_block(self):
        # cua-driver 의 커서 표시 창: override-redirect, pid 없음, 입력 영역이 비어 클릭이 아래로 간다
        cursor = Win(self.d, 40, 449, 356, 52, 58, parent=self.d.root, override=True)
        cursor.input_rects = []
        self.assertTrue(self.x11.is_top(11, 475, 381))
        cursor.input_rects = [(0, 0, 52, 58)]  # 클릭을 받는 창이면 여전히 거절한다
        self.assertFalse(self.x11.is_top(11, 475, 381))

    def test_popup_of_other_program_still_blocks(self):
        Win(self.d, 20, 70, 120, 200, 300, parent=self.d.root, override=True, props={"_NET_WM_PID": [200]})
        self.assertFalse(self.x11.is_top(11, 100, 200))

    def test_unrelated_window_of_same_program_still_blocks(self):
        app_window(self.d, 30, 31, 200, 200, 300, 200, pid=100)  # 같은 프로그램의 두 번째 문서 창
        self.assertFalse(self.x11.is_top(11, 300, 300))

    def test_capture_draws_open_menu_of_same_program(self):
        Win(self.d, 20, 70, 120, 200, 300, parent=self.d.root, override=True, props={"_NET_WM_PID": [100]},
            color=(10, 20, 200))
        app_window(self.d, 30, 31, 700, 200, 300, 200, pid=200)  # 다른 프로그램 창은 그리지 않는다
        img, _ = self.x11.capture(11)
        self.assertEqual(img.size, (800, 500))
        self.assertEqual(img.getpixel((60, 60)), (10, 20, 200))  # 화면 (120,150) = 창 안 (60,60)
        self.assertEqual(img.getpixel((500, 50)), (240, 240, 240))
        self.assertEqual(img.getpixel((700, 200)), (240, 240, 240))


class X11Typing(FakeX):
    def setUp(self):
        super().setUp()
        sleep = mock.patch.object(self.x11.time, "sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def test_layout_characters_do_not_touch_the_keymap(self):
        # 배열을 고쳐 쓰면, 늦게 읽는 앱에서 "123" 이 "133" 으로 들어간다(부하 중 재현 17/25)
        self.x11.type_text("123 aA!\n")
        self.assertEqual(self.d.remaps, [])
        self.assertEqual(self.d.key_typed(), "123 aA!\n")

    def test_caps_lock_falls_back_to_spare_keycodes(self):
        self.d.pointer_mask = X.LockMask  # Caps Lock 이 켜지면 배열의 a 가 A 로 읽힌다
        self.x11.type_text("aA")
        self.assertEqual([sym for _, sym in self.d.remaps if sym], [ord("a"), ord("A")])

    def test_characters_outside_layout_rotate_spare_keycodes(self):
        self.x11.type_text("안녕하세요")
        codes = [code for code, sym in self.d.remaps if sym]
        self.assertEqual(len(codes), 5)
        self.assertEqual(len(set(codes)), 5)  # 바로 앞 글자의 keycode 를 다시 고치지 않는다
        self.assertTrue(all(self.d.keymap[c] == (0, 0) for c in codes))  # 끝나면 비운다
        self.assertEqual(self.d.key_typed(), "안녕하세요")


if __name__ == "__main__":
    unittest.main()
