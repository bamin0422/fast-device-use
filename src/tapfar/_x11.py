"""Linux X11 창 백엔드(python-xlib). EWMH 를 지원하는 창 관리자가 필요하다. Wayland 네이티브 창은 보이지 않는다."""
from __future__ import annotations

import threading
import time

from PIL import Image
from Xlib import X, display, error, protocol
from Xlib.ext import xtest

_LOCK = threading.RLock()  # Display 하나를 여러 요청 스레드가 함께 쓴다
_DISPLAY = None


def _d():
    global _DISPLAY
    if _DISPLAY is None:
        _DISPLAY = display.Display()
    return _DISPLAY


def _prop(win, name: str):
    value = win.get_full_property(_d().intern_atom(name), X.AnyPropertyType)
    return value.value if value else None


def _title(win) -> str:
    value = _prop(win, "_NET_WM_NAME") or _prop(win, "WM_NAME") or ""
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)


def windows() -> list[dict]:
    """앞에서부터의 창 목록. bounds 는 창 내용 영역의 화면 좌표다."""
    with _LOCK:
        root = _d().screen().root
        ids = _prop(root, "_NET_CLIENT_LIST_STACKING")
        out = []
        for wid in reversed(list(ids) if ids is not None else []):
            try:
                win = _d().create_resource_object("window", int(wid))
                if win.get_attributes().map_state != X.IsViewable:
                    continue
                geo, origin = win.get_geometry(), root.translate_coords(win, 0, 0)
                pid, cls = _prop(win, "_NET_WM_PID"), win.get_wm_class()
                out.append({"window_id": int(wid), "pid": int(pid[0]) if pid is not None else 0,
                            "app_name": cls[1] if cls else "", "title": _title(win),
                            "bounds": {"x": float(origin.x), "y": float(origin.y),
                                       "width": float(geo.width), "height": float(geo.height)}})
            except error.XError:
                continue  # 읽는 사이에 닫힌 창
        return out


def capture(window_id: int) -> tuple[Image.Image, str]:
    """창 하나를 읽는다. 합성(compositing)이 꺼진 창 관리자에서는 가려진 부분에 위 창이 찍힌다."""
    with _LOCK:
        win = _d().create_resource_object("window", window_id)
        geo = win.get_geometry()
        raw = win.get_image(0, 0, geo.width, geo.height, X.ZPixmap, 0xFFFFFFFF)
        return Image.frombytes("RGB", (geo.width, geo.height), raw.data, "raw", "BGRX"), _title(win)


def active_window() -> int | None:
    with _LOCK:
        value = _prop(_d().screen().root, "_NET_ACTIVE_WINDOW")
        return int(value[0]) if value is not None and len(value) else None


def activate(window_id: int) -> None:
    with _LOCK:
        d = _d()
        root = d.screen().root
        event = protocol.event.ClientMessage(window=d.create_resource_object("window", window_id),
                                             client_type=d.intern_atom("_NET_ACTIVE_WINDOW"),
                                             data=(32, [2, X.CurrentTime, 0, 0, 0]))
        root.send_event(event, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
        d.sync()


def keysym(ch: str) -> int:
    special = {"\n": 0xFF0D, "\t": 0xFF09}
    if ch in special:
        return special[ch]
    code = ord(ch)
    return code if 0x20 <= code <= 0x7E or 0xA0 <= code <= 0xFF else 0x01000000 | code  # X11 keysym 규칙


def type_text(text: str) -> None:
    """비어 있는 keycode 하나에 글자를 차례로 얹어 XTest 로 누른다. 자판 배열과 무관하게 한글도 들어간다.

    pynput 은 배열에 없는 글자를 XSendEvent 로 보내는데 Tk 같은 앱이 받지 않는다.
    """
    with _LOCK:
        d = _d()
        first = d.display.info.min_keycode
        mapping = d.get_keyboard_mapping(first, d.display.info.max_keycode - first + 1)
        spare = next((first + i for i, syms in reversed(list(enumerate(mapping))) if not any(syms)), None)
        if spare is None:
            raise OSError("비어 있는 keycode 가 없습니다")
        width = len(mapping[0])
        try:
            for ch in text:
                d.change_keyboard_mapping(spare, [(keysym(ch),) * width])
                d.sync()
                time.sleep(0.012)  # 받는 앱이 배열 변경을 읽을 시간
                xtest.fake_input(d, X.KeyPress, spare)
                xtest.fake_input(d, X.KeyRelease, spare)
                d.sync()
                time.sleep(0.012)
        finally:
            d.change_keyboard_mapping(spare, [(0,) * width])
            d.sync()


def is_top(window_id: int, x: float, y: float) -> bool:
    """그 좌표에서 맨 위에 있는 최상위 창이 이 창(또는 이 창의 테두리 창)인가. 메뉴·알림 창도 본다."""
    with _LOCK:
        root = _d().screen().root
        try:
            frame = _d().create_resource_object("window", window_id)
            while (parent := frame.query_tree().parent) and parent.id != root.id:
                frame = parent
            for child in reversed(root.query_tree().children):  # 위에 있는 것부터
                attrs = child.get_attributes()
                if attrs.map_state != X.IsViewable or attrs.win_class != X.InputOutput:
                    continue
                g = child.get_geometry()
                if g.x <= x < g.x + g.width + 2 * g.border_width and g.y <= y < g.y + g.height + 2 * g.border_width:
                    return child.id == frame.id
        except error.XError:
            return False
        return False
