"""Linux X11 창 백엔드(python-xlib). EWMH 를 지원하는 창 관리자가 필요하다. Wayland 네이티브 창은 보이지 않는다."""
from __future__ import annotations

import threading
import time

from PIL import Image
from Xlib import X, display, error, protocol
from Xlib.ext import shape, xtest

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
    """창 하나를 읽는다. 합성(compositing)이 꺼진 창 관리자에서는 가려진 부분에 위 창이 찍힌다.

    같은 프로그램이 띄운 메뉴·팝업은 합성 창 관리자에서도 보이도록 그 위에 겹쳐 그린다.
    """
    with _LOCK:
        win = _d().create_resource_object("window", window_id)
        geo = win.get_geometry()
        raw = win.get_image(0, 0, geo.width, geo.height, X.ZPixmap, 0xFFFFFFFF)
        img = Image.frombytes("RGB", (geo.width, geo.height), raw.data, "raw", "BGRX")
        try:
            companions = _companions(win)
        except error.XError:
            companions = []
        if companions:
            origin = _d().screen().root.translate_coords(win, 0, 0)
            for other in companions:  # 아래에서 위 순서
                try:
                    g = other.get_geometry()
                    left, top = max(g.x, origin.x), max(g.y, origin.y)
                    right, bottom = min(g.x + g.width, origin.x + geo.width), min(g.y + g.height, origin.y + geo.height)
                    if right <= left or bottom <= top:
                        continue
                    part = other.get_image(left - g.x, top - g.y, right - left, bottom - top, X.ZPixmap, 0xFFFFFFFF)
                    img.paste(Image.frombytes("RGB", (right - left, bottom - top), part.data, "raw", "BGRX"),
                              (left - origin.x, top - origin.y))
                except error.XError:
                    continue  # 읽는 사이에 닫힌 메뉴
        return img, _title(win)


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


SHIFT_L = 0xFFE1
SPARES = 8  # 돌려 쓰는 빈 keycode 수


def type_text(text: str) -> None:
    """글자를 XTest 로 누른다. 자판 배열에 있는 글자는 그 keycode(필요하면 Shift)로 누르고,
    배열에 없는 글자(한글 등)만 비어 있는 keycode 에 얹어 누른다. 그래서 자판 배열과 무관하게 한글도 들어간다.

    pynput 은 배열에 없는 글자를 XSendEvent 로 보내는데 Tk 같은 앱이 받지 않는다.
    빈 keycode 를 하나만 고쳐 쓰면, 앱이 배열을 늦게 읽을 때 앞 글자가 다음 글자로 바뀐다(부하 중 "123" 이
    "133" 으로 들어간 원인). 앱은 MappingNotify 를 받은 뒤 배열을 서버에 다시 물어보는데, 그때는 이미 다음 글자로
    바뀌어 있기 때문이다. 배열에 있는 글자는 배열을 바꾸지 않고, 없는 글자는 빈 keycode 여러 개를 돌려 쓴다.
    배열에 없는 글자가 SPARES 개 넘게 이어지면 앞 keycode 를 다시 쓰므로, 앱이 그만큼 늦으면 같은 경쟁이 남는다.
    """
    with _LOCK:
        d = _d()
        first = d.display.info.min_keycode
        mapping = d.get_keyboard_mapping(first, d.display.info.max_keycode - first + 1)
        width = len(mapping[0])
        known: dict[int, tuple[int, bool]] = {}
        for level in (0, 1):  # 같은 글자가 두 곳에 있으면 Shift 없는 쪽을 쓴다
            for i, syms in enumerate(mapping):
                if len(syms) > level and syms[level]:
                    known.setdefault(syms[level], (first + i, level == 1))
        spares = [first + i for i, syms in reversed(list(enumerate(mapping))) if not any(syms)][:SPARES]
        shift = d.keysym_to_keycode(SHIFT_L)
        state = d.screen().root.query_pointer().mask
        if state & X.LockMask or (state >> 13) & 3:  # Caps Lock 이나 첫째가 아닌 자판 그룹이면 배열대로 읽히지 않는다
            known = {}
        used: list[int] = []
        try:
            for ch in text:
                sym = keysym(ch)
                if sym in known and (not known[sym][1] or shift):
                    code, shifted = known[sym]
                else:
                    if not spares:
                        raise OSError("비어 있는 keycode 가 없습니다")
                    code, shifted = spares[len(used) % len(spares)], False
                    used.append(code)
                    d.change_keyboard_mapping(code, [(sym,) * width])
                    d.sync()
                    time.sleep(0.012)  # 받는 앱이 배열 변경을 읽을 시간
                if shifted:
                    xtest.fake_input(d, X.KeyPress, shift)
                xtest.fake_input(d, X.KeyPress, code)
                xtest.fake_input(d, X.KeyRelease, code)
                if shifted:
                    xtest.fake_input(d, X.KeyRelease, shift)
                d.sync()
                time.sleep(0.012)
        finally:
            if used:
                time.sleep(0.05)  # 마지막 글자를 앱이 읽기 전에 배열을 지우지 않게
                for code in set(used):
                    d.change_keyboard_mapping(code, [(0,) * width])
                d.sync()


def _frame(win):
    """창 관리자가 씌운 테두리 창(루트 바로 아래 창)."""
    root = _d().screen().root
    while (parent := win.query_tree().parent) and parent.id != root.id:
        win = parent
    return win


def _client(win):
    """루트 아래 창에서 실제 프로그램 창(WM_STATE 가 붙은 창)을 찾는다. 테두리 창이면 그 안을 본다."""
    wm_state = _d().intern_atom("WM_STATE")
    queue = [win]
    for _ in range(3):
        nxt = []
        for w in queue:
            if w.get_full_property(wm_state, X.AnyPropertyType) is not None:
                return w
            nxt += w.query_tree().children
        queue = nxt
    return win  # override-redirect 창(메뉴)에는 WM_STATE 가 없다


def _pid(win) -> int:
    value = _prop(win, "_NET_WM_PID")
    return int(value[0]) if value is not None and len(value) else 0


def _transient_root(win, limit: int = 8) -> int:
    """WM_TRANSIENT_FOR 를 따라 올라간 끝 창의 id(하위 메뉴·대화상자의 대화상자)."""
    atom = _d().intern_atom("WM_TRANSIENT_FOR")
    seen = win.id
    for _ in range(limit):
        value = win.get_full_property(atom, X.AnyPropertyType)
        if value is None or not len(value.value) or not value.value[0]:
            return seen
        seen = int(value.value[0])
        win = _d().create_resource_object("window", seen)
    return seen


def _belongs(child, attrs, target, target_pid: int) -> bool:
    """루트 아래 창 child 가 target 창의 일부(같은 프로그램의 메뉴·팝업, target 의 임시 창)인가.

    _NET_WM_PID 가 target 과 같아야 한다. 다른 프로그램의 창은 WM_TRANSIENT_FOR 를 target 으로 달아도 일부로 보지
    않는다. 같은 프로그램이라도 창 관리자가 관리하는 별개의 창(두 번째 문서 창)은 target 에 딸린 임시 창일 때만
    일부로 본다. pid 를 알 수 없는 창은 일부로 보지 않는다.
    """
    if target_pid == 0:
        return False
    client = _client(child)
    if _pid(client) != target_pid:
        return False
    return bool(attrs.override_redirect) or _transient_root(client) == target.id


def _companions(target) -> list:
    """target 보다 위에 쌓인, target 의 일부인 루트 아래 창들(아래에서 위 순서)."""
    root = _d().screen().root
    frame, target_pid = _frame(target), _pid(target)
    children = root.query_tree().children
    ids = [c.id for c in children]
    if frame.id not in ids:
        return []
    fg = frame.get_geometry()
    out = []
    for child in children[ids.index(frame.id) + 1:]:
        try:
            g = child.get_geometry()
            if g.x >= fg.x + fg.width or g.y >= fg.y + fg.height or g.x + g.width <= fg.x or g.y + g.height <= fg.y:
                continue  # 겹치지 않는 창은 속성을 읽지 않는다(프레임마다 불린다)
            attrs = child.get_attributes()
            if attrs.map_state == X.IsViewable and attrs.win_class == X.InputOutput and _belongs(child, attrs, target, target_pid):
                out.append(child)
        except error.XError:
            continue  # 읽는 사이에 닫힌 창
    return out


def _takes_click(win, g, x: float, y: float) -> bool:
    """그 화면 좌표의 클릭을 이 창이 받는가. 입력 영역(SHAPE 확장의 Input)이 비어 클릭을 아래로 흘려보내는
    겹침 창(다른 자동화 도구의 커서 표시 등)은 받지 않는다. SHAPE 를 쓸 수 없으면 받는다고 본다."""
    if not _d().has_extension("SHAPE"):
        return True
    try:
        rects = win.shape_get_rectangles(shape.SK.Input).rectangles
    except error.XError:
        return True
    px, py = x - g.x - g.border_width, y - g.y - g.border_width
    return any(r.x <= px < r.x + r.width and r.y <= py < r.y + r.height for r in rects)


def is_top(window_id: int, x: float, y: float) -> bool:
    """그 좌표에서 맨 위에 있는 최상위 창이 이 창(또는 이 창의 테두리 창)인가. 메뉴·알림 창도 본다.

    같은 프로그램이 띄운 메뉴·팝업(override-redirect)과 이 창에 딸린 임시 창(WM_TRANSIENT_FOR)은 이 창의
    일부로 본다. 열린 메뉴의 항목을 누를 수 있어야 하기 때문이다. 다른 프로그램의 창이 가리면 거절한다.
    입력 영역이 비어 클릭이 통과하는 겹침 창은 가림으로 보지 않는다(클릭은 그 아래 창이 받는다).
    """
    with _LOCK:
        root = _d().screen().root
        try:
            target = _d().create_resource_object("window", window_id)
            frame, target_pid = _frame(target), _pid(target)
            for child in reversed(root.query_tree().children):  # 위에 있는 것부터
                attrs = child.get_attributes()
                if attrs.map_state != X.IsViewable or attrs.win_class != X.InputOutput:
                    continue
                g = child.get_geometry()
                if g.x <= x < g.x + g.width + 2 * g.border_width and g.y <= y < g.y + g.height + 2 * g.border_width:
                    if child.id != frame.id and not _takes_click(child, g, x, y):
                        continue  # 클릭이 통과하는 겹침 창
                    return child.id == frame.id or _belongs(child, attrs, target, target_pid)
        except error.XError:
            return False
        return False


# ---- 클립보드 주인 바뀜(조작 신호) ------------------------------------------------
# Ctrl+C 처럼 화면이 바뀌지 않는 조작도 앱이 받았는지 알 수 있다. XFixes 의 SetSelectionOwnerNotify 를 받는다.

_SEL_THREAD: threading.Thread | None = None


def selection_pid(dpy, owner) -> int | None:
    """클립보드 주인 창의 프로그램. X-Resource 확장으로 그 창을 만든 클라이언트의 pid 를 묻고, 없으면 주인 창이나
    WM_CLIENT_LEADER 의 _NET_WM_PID 를 읽는다. 모르면 None(부르는 쪽이 신호를 버린다)."""
    try:
        if dpy.has_extension("X-Resource"):
            from Xlib.ext import res
            ids = dpy.res_query_client_ids([{"client": owner.id, "mask": res.LocalClientPIDMask}]).ids
            for i in ids:
                if i.spec.mask & res.LocalClientPIDMask and len(i.value):
                    return int(i.value[0])
        pid_atom = dpy.intern_atom("_NET_WM_PID")
        p = owner.get_full_property(pid_atom, X.AnyPropertyType)
        if p is None or not len(p.value):
            lead = owner.get_full_property(dpy.intern_atom("WM_CLIENT_LEADER"), X.AnyPropertyType)
            if not lead or not len(lead.value):
                return None
            p = dpy.create_resource_object("window", int(lead.value[0])).get_full_property(pid_atom, X.AnyPropertyType)
        return int(p.value[0]) if p is not None and len(p.value) else None
    except error.XError:
        return None


_SEL_FAILED = [float("-inf")]  # 듣기를 띄우지 못한 시각. RETRY 동안 다시 띄우지 않는다


def watch_selection(notify) -> threading.Thread:
    """클립보드 주인이 바뀌면 notify(pid 또는 None, 시각, "clipboard"). 한 번만 띄운다."""
    global _SEL_THREAD

    def run():
        dpy = None
        try:
            dpy = display.Display()  # 요청 스레드와 따로 쓰는 연결(next_event 가 막고 기다린다)
            if not dpy.has_extension("XFIXES"):
                _SEL_FAILED[0] = time.monotonic()
                return
            from Xlib.ext import xfixes
            dpy.xfixes_query_version()
            root = dpy.screen().root
            dpy.xfixes_select_selection_input(root, dpy.intern_atom("CLIPBOARD"),
                                              xfixes.XFixesSetSelectionOwnerNotifyMask)
            while True:
                ev = dpy.next_event()
                at = time.perf_counter()
                if isinstance(ev, xfixes.SetSelectionOwnerNotify):
                    owner = ev.owner  # 주인이 없어졌으면 id 0
                    notify(selection_pid(dpy, owner) if getattr(owner, "id", owner) else None, at, "clipboard")
        except Exception:  # noqa: BLE001 - 신호가 없으면 2초 상한으로 기다리는 예전 동작이 된다
            _SEL_FAILED[0] = time.monotonic()
        finally:
            if dpy is not None:
                try:
                    dpy.close()
                except Exception:  # noqa: BLE001
                    pass

    with _LOCK:
        if (_SEL_THREAD is None or not _SEL_THREAD.is_alive()) and time.monotonic() - _SEL_FAILED[0] > 60:
            _SEL_THREAD = threading.Thread(target=run, name="fdu-x11-selection", daemon=True)
            _SEL_THREAD.start()
        return _SEL_THREAD
