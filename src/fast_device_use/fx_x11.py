"""Linux(X11) 조작 효과 표시 창(python-xlib, pynput 이 이미 쓰는 패키지). fx_host 가 쓴다.

표시 창 하나는 32비트(ARGB) 시각의 override-redirect 창이다.
- 입력 영역(SHAPE 확장의 Input)을 비워 누름이 아래 창으로 간다. _x11.is_top(가림 판정)은 입력 영역이 빈 창을
  가림으로 보지 않는다. 창 관리자를 거치지 않으므로 포커스를 받지 않고 작업 표시줄에도 나오지 않는다.
- 합성기(compositing manager)가 있어야 투명하게 보인다. 없으면 검은 상자가 되므로 창을 만들지 않고 끝낸다
  (_NET_WM_CM_S<화면 번호> 선택의 주인이 없으면 합성기가 없다). 도중에 합성기가 꺼져도 바로 끝낸다.
- 합성기가 있으면 각 창은 자기 버퍼에 그려지므로, observe 가 대상 창 하나를 읽는 XGetImage 에 이 창은 섞이지 않는다.
- Wayland 세션은 다른 창의 위치를 알 수 없어 그리지 않는다(XWayland 위의 창도 마찬가지로 끈다).
"""
from __future__ import annotations

import os
import subprocess
import time

from fast_device_use.fx_host import Unsupported

MAX_REQUEST_BYTES = 200_000  # XPutImage 한 번에 보낼 양(기본 최대 요청 크기 256KB 아래로)


def wayland_session() -> bool:
    return os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland" or (
        bool(os.environ.get("WAYLAND_DISPLAY")) and not os.environ.get("DISPLAY"))


class Surface:
    def __init__(self, backend: "Backend"):
        from Xlib import X
        from Xlib.ext import shape

        self.b = backend
        d, root = backend.d, backend.root
        self.win = root.create_window(
            0, 0, 1, 1, 0, 32, X.InputOutput, backend.visual,
            background_pixel=0, border_pixel=0, colormap=backend.colormap, override_redirect=True,
            event_mask=0)
        self.win.shape_rectangles(shape.SO.Set, shape.SK.Input, X.Unsorted, 0, 0, [])  # 입력 영역을 비운다
        self.win.change_property(backend.atom("_NET_WM_WINDOW_TYPE"), backend.atom("ATOM"), 32,
                                 [backend.atom("_NET_WM_WINDOW_TYPE_DND")])  # 합성기가 그림자를 넣지 않게
        self.win.change_property(backend.atom("_NET_WM_BYPASS_COMPOSITOR"), backend.atom("CARDINAL"), 32, [2])
        self.pixmap = None
        self.gc = None
        self.size = (0, 0)
        self.pos = (0, 0)
        self.shown = False
        self.closed = False
        self.fill_px: int | None = None

    def _ensure(self, w: int, h: int) -> None:
        self.fill_px = None
        if (w, h) == self.size and self.pixmap:
            return
        if self.pixmap:
            self.pixmap.free()
        self.pixmap = self.win.create_pixmap(w, h, 32)
        if self.gc is None:
            self.gc = self.pixmap.create_gc(foreground=0, background=0)
        # 창 바탕을 이 그림으로 두면 가려졌다 드러날 때 X 서버가 다시 그린다
        self.win.change_attributes(background_pixmap=self.pixmap)
        self.size = (w, h)

    def update(self, x: int, y: int, w: int, h: int, bgra: bytes) -> None:
        from Xlib import X

        if w <= 0 or h <= 0 or self.closed:
            return
        self._ensure(w, h)
        rows = max(1, MAX_REQUEST_BYTES // (w * 4))
        for top in range(0, h, rows):
            n = min(rows, h - top)
            self.pixmap.put_image(self.gc, 0, top, w, n, X.ZPixmap, 32, 0, bgra[top * w * 4:(top + n) * w * 4])
        self.win.configure(x=x, y=y, width=w, height=h, stack_mode=X.Above)
        self.pos = (x, y)
        if not self.shown:
            self.win.map()
            self.shown = True
        self.win.clear_area(0, 0, w, h)
        self.b.d.flush()

    def fill(self, x: int, y: int, w: int, h: int, pixel: int) -> None:
        """한 색(미리 곱한 ARGB 32비트)으로 채운 사각형. 그림을 보내지 않고 창 바탕색만 바꾼다."""
        from Xlib import X

        if self.closed:
            return
        if w <= 0 or h <= 0:
            self.hide()
            return
        if self.pixmap:
            self.pixmap.free()
            self.pixmap = None
            self.size = (0, 0)
        if pixel != self.fill_px:
            self.win.change_attributes(background_pixel=pixel)
            self.fill_px = pixel
        self.win.configure(x=x, y=y, width=w, height=h, stack_mode=X.Above)
        self.pos = (x, y)
        if not self.shown:
            self.win.map()
            self.shown = True
        self.win.clear_area(0, 0, w, h)
        self.b.d.flush()

    def move(self, x: int, y: int) -> None:
        from Xlib import X

        if (self.pixmap or self.fill_px is not None) and (x, y) != self.pos and not self.closed:
            self.win.configure(x=x, y=y, stack_mode=X.Above)
            self.pos = (x, y)
            self.b.d.flush()

    def raise_top(self) -> None:
        """다른 효과 창보다 위로 올린다(커서가 조명·테두리 아래에 깔리지 않게)."""
        from Xlib import X

        if self.shown and not self.closed:
            self.win.configure(stack_mode=X.Above)
            self.b.d.flush()

    def hide(self) -> None:
        if self.shown and not self.closed:
            self.win.unmap()
            self.shown = False
            self.b.d.flush()

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.win.destroy()
        if self.pixmap:
            self.pixmap.free()
        self.b.d.flush()


class Backend:
    def __init__(self, dpy=None):
        if wayland_session():
            raise Unsupported("Wayland 세션은 다른 창의 위치를 알 수 없다")
        try:
            from Xlib import X, display, error
            from Xlib.ext import shape  # noqa: F401 - 설치본에 묶이게 이름으로 부른다
        except ImportError as e:
            raise Unsupported(f"python-xlib 가 없다: {e}") from e
        self.X, self.error = X, error
        try:
            self.d = dpy or display.Display()
        except Exception as e:  # noqa: BLE001 - DISPLAY 없음, 접속 거부 등
            raise Unsupported(f"X 서버에 접속하지 못했다: {e}") from e
        if not self.d.has_extension("SHAPE"):
            raise Unsupported("SHAPE 확장이 없어 누름을 통과시킬 수 없다")
        self.screen = self.d.screen()
        self.root = self.screen.root
        self.cm_atom = self.d.intern_atom(f"_NET_WM_CM_S{self.d.get_default_screen()}")
        if not self._composited():
            raise Unsupported("합성기가 없다(투명 창이 검은 상자로 보인다)")
        self.visual = self._argb_visual()
        if self.visual is None:
            raise Unsupported("32비트 ARGB 시각이 없다")
        self.colormap = self.root.create_colormap(self.visual, X.AllocNone)
        self._atoms: dict[str, int] = {}
        self.surfaces: list[Surface] = []
        self._alive, self._checked_at = True, time.monotonic()

    def atom(self, name: str) -> int:
        if name not in self._atoms:
            self._atoms[name] = self.d.intern_atom(name)
        return self._atoms[name]

    def _composited(self) -> bool:
        owner = self.d.get_selection_owner(self.cm_atom)
        return int(getattr(owner, "id", owner) or 0) != 0

    def _argb_visual(self):
        for depth in self.screen.allowed_depths:
            if depth.depth != 32:
                continue
            for v in depth.visuals:
                if v.visual_class == self.X.TrueColor:
                    return v.visual_id
        return None

    def describe(self) -> dict:
        return {"platform": "x11", "composited": True}

    def scale(self) -> float:
        """Xft.dpi(데스크톱이 정한 글자 배율)를 따른다. 없으면 1."""
        try:
            res = self.root.get_full_property(self.d.intern_atom("RESOURCE_MANAGER"), self.X.AnyPropertyType)
            text = res.value.decode("utf-8", "replace") if res and isinstance(res.value, bytes) else ""
            for line in text.splitlines():
                if line.startswith("Xft.dpi:"):
                    return max(1.0, float(line.split(":", 1)[1]) / 96)
        except (self.error.XError, ValueError):
            pass
        return 1.0

    def reduce_motion(self) -> bool:
        """GNOME 계열의 '애니메이션' 설정이 꺼져 있는가. 읽을 수 없으면 켜져 있다고 본다."""
        try:
            out = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "enable-animations"],
                                 capture_output=True, text=True, timeout=2)
        except (OSError, subprocess.SubprocessError):
            return False
        return out.stdout.strip() == "false"

    def radius(self) -> float:
        return 4.0

    def surface(self) -> Surface:
        s = Surface(self)
        self.surfaces.append(s)
        return s

    def window_rect(self, wid: int) -> tuple[int, int, int, int] | None:
        """창 내용 영역의 화면 좌표. 창이 없거나 보이지 않으면 None."""
        try:
            win = self.d.create_resource_object("window", wid)
            if win.get_attributes().map_state != self.X.IsViewable:
                return None
            g = win.get_geometry()
            o = self.root.translate_coords(win, 0, 0)
            return o.x, o.y, g.width, g.height
        except self.error.XError:
            return None

    def is_front(self, wid: int) -> bool:
        try:
            value = self.root.get_full_property(self.atom("_NET_ACTIVE_WINDOW"), self.X.AnyPropertyType)
        except self.error.XError:
            return True
        if not value or not len(value.value):
            return True
        return int(value.value[0]) == int(wid)

    def pump(self) -> None:
        while self.d.pending_events():
            self.d.next_event()

    def alive(self) -> bool:
        """합성기가 아직 있는가(1초에 한 번만 묻는다)."""
        now = time.monotonic()
        if now - self._checked_at < 1.0:
            return self._alive
        self._checked_at = now
        try:
            self._alive = self._composited()
        except self.error.XError:
            self._alive = False
        return self._alive

    def close(self) -> None:
        for s in self.surfaces:
            try:
                s.close()
            except Exception:  # noqa: BLE001 - 끝내는 중이다
                pass
        self.surfaces.clear()
        try:
            self.d.close()
        except Exception:  # noqa: BLE001
            pass
