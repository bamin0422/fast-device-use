"""Windows 조작 효과 표시 창(ctypes, 추가 패키지 없음). fx_host 가 쓴다.

표시 창 하나는 화소마다 투명도를 가진 layered 창이다.
- WS_EX_TRANSPARENT + WS_DISABLED: 누름이 아래 창으로 간다. WindowFromPoint 는 비활성 창을 돌려주지 않으므로
  _win32.is_top(가림 판정)도 이 창을 보지 않는다.
- WS_EX_NOACTIVATE: 포커스를 뺏지 않는다. WS_EX_TOOLWINDOW: 작업 표시줄과 Alt+Tab 에 나오지 않는다.
- 제목이 없어 _win32.windows()(창 목록)에 나오지 않는다.
- SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE): 화면 캡처와 녹화에서 빠진다. Windows 10 2004(빌드 19041)부터
  지원하고, 그 전 판은 같은 값을 WDA_MONITOR 로 다뤄 캡처에 검은 상자가 생기므로 부르지 않는다.
  observe 는 PrintWindow 로 대상 창 하나만 찍으므로 어느 판이든 AI 가 받는 화면에는 들어가지 않는다.
"""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes as W

from fast_device_use.fx_host import Unsupported

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

WS_POPUP, WS_DISABLED = 0x80000000, 0x08000000
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = 0x00080000, 0x00000020, 0x00000080
WS_EX_TOPMOST, WS_EX_NOACTIVATE = 0x00000008, 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x11
EXCLUDE_FROM_CAPTURE_BUILD = 19041  # Windows 10 2004
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x2, 0x10, 0x40
HWND_TOPMOST = W.HWND(-1)
ULW_ALPHA, AC_SRC_OVER, AC_SRC_ALPHA = 2, 0, 1
SPI_GETCLIENTAREAANIMATION = 0x1042
DWMWA_EXTENDED_FRAME_BOUNDS = 9
GA_ROOT = 2
PM_REMOVE = 1

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR),
                ("lpszClassName", W.LPCWSTR), ("hIconSm", W.HICON)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                ("biClrImportant", W.DWORD)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_byte), ("BlendFlags", ctypes.c_byte), ("SourceConstantAlpha", ctypes.c_ubyte),
                ("AlphaFormat", ctypes.c_byte)]


def _sig(fn, restype, *argtypes) -> None:
    fn.restype, fn.argtypes = restype, argtypes  # 64비트 핸들이 잘리지 않게 모두 선언한다


_sig(user32.DefWindowProcW, LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(user32.RegisterClassExW, W.ATOM, ctypes.POINTER(WNDCLASSEXW))
_sig(user32.CreateWindowExW, W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int,
     ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
_sig(user32.DestroyWindow, W.BOOL, W.HWND)
_sig(user32.ShowWindow, W.BOOL, W.HWND, ctypes.c_int)
_sig(user32.SetWindowPos, W.BOOL, W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT)
_sig(user32.UpdateLayeredWindow, W.BOOL, W.HWND, W.HDC, ctypes.POINTER(W.POINT), ctypes.POINTER(W.SIZE), W.HDC,
     ctypes.POINTER(W.POINT), W.COLORREF, ctypes.POINTER(BLENDFUNCTION), W.DWORD)
_sig(user32.SetWindowDisplayAffinity, W.BOOL, W.HWND, W.DWORD)
_sig(user32.GetDC, W.HDC, W.HWND)
_sig(user32.ReleaseDC, ctypes.c_int, W.HWND, W.HDC)
_sig(user32.PeekMessageW, W.BOOL, ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT, W.UINT)
_sig(user32.TranslateMessage, W.BOOL, ctypes.POINTER(W.MSG))
_sig(user32.DispatchMessageW, LRESULT, ctypes.POINTER(W.MSG))
_sig(user32.SystemParametersInfoW, W.BOOL, W.UINT, W.UINT, W.LPVOID, W.UINT)
_sig(user32.GetForegroundWindow, W.HWND)
_sig(user32.GetAncestor, W.HWND, W.HWND, W.UINT)
_sig(user32.IsWindow, W.BOOL, W.HWND)
_sig(user32.IsWindowVisible, W.BOOL, W.HWND)
_sig(user32.IsIconic, W.BOOL, W.HWND)
_sig(user32.GetWindowRect, W.BOOL, W.HWND, ctypes.POINTER(W.RECT))
_sig(user32.GetDpiForSystem, W.UINT)
_sig(gdi32.CreateCompatibleDC, W.HDC, W.HDC)
_sig(gdi32.CreateDIBSection, W.HBITMAP, W.HDC, ctypes.c_void_p, W.UINT, ctypes.POINTER(ctypes.c_void_p), W.HANDLE,
     W.DWORD)
_sig(gdi32.SelectObject, W.HGDIOBJ, W.HDC, W.HGDIOBJ)
_sig(gdi32.DeleteObject, W.BOOL, W.HGDIOBJ)
_sig(gdi32.DeleteDC, W.BOOL, W.HDC)
_sig(kernel32.GetModuleHandleW, W.HMODULE, W.LPCWSTR)
_sig(dwmapi.DwmGetWindowAttribute, ctypes.c_long, W.HWND, W.DWORD, ctypes.c_void_p, W.DWORD)
_sig(dwmapi.DwmIsCompositionEnabled, ctypes.c_long, ctypes.POINTER(W.BOOL))

CLASS_NAME = "FastDeviceUseFx"
_WNDPROC = WNDPROC(lambda h, m, w, l: user32.DefWindowProcW(h, m, w, l))  # 지우지 않게 모듈에 붙잡아 둔다


def _build() -> int:
    return sys.getwindowsversion().build


class Surface:
    """화면 위 투명 창 하나. update 로 그림과 자리를 함께 바꾼다."""

    def __init__(self, backend: "Backend"):
        self.b = backend
        self.hwnd = user32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_NOACTIVATE,
            CLASS_NAME, None, WS_POPUP | WS_DISABLED, 0, 0, 1, 1, None, None, backend.hinst, None)
        if not self.hwnd:
            raise OSError(ctypes.get_last_error(), "CreateWindowExW 실패")
        self.excluded = False
        if _build() >= EXCLUDE_FROM_CAPTURE_BUILD:
            self.excluded = bool(user32.SetWindowDisplayAffinity(self.hwnd, WDA_EXCLUDEFROMCAPTURE))
        self.dc = gdi32.CreateCompatibleDC(backend.screen)
        self.bitmap = None
        self.bits = ctypes.c_void_p()
        self.size = (0, 0)      # 그림 크기(창 크기)
        self.cap = (0, 0)       # 비트맵 크기. fill 은 이보다 작은 창에 같은 비트맵을 쓴다
        self.fill_px: int | None = None
        self.filled = (0, 0)    # fill_px 로 채운 왼쪽 위 영역
        self.pos = (0, 0)
        self.shown = False

    def _ensure(self, w: int, h: int) -> None:
        self.fill_px = None
        if (w, h) == self.cap and self.bitmap:
            self.size = (w, h)
            return
        if self.bitmap:
            gdi32.DeleteObject(self.bitmap)
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0)  # 위에서 아래로
        self.bitmap = gdi32.CreateDIBSection(self.dc, ctypes.byref(header), 0, ctypes.byref(self.bits), None, 0)
        if not self.bitmap:
            raise OSError(ctypes.get_last_error(), "CreateDIBSection 실패")
        gdi32.SelectObject(self.dc, self.bitmap)
        self.size = self.cap = (w, h)

    def _push(self, x: int, y: int) -> None:
        w, h = self.size
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
        user32.UpdateLayeredWindow(self.hwnd, self.b.screen, ctypes.byref(W.POINT(x, y)), ctypes.byref(W.SIZE(w, h)),
                                   self.dc, ctypes.byref(W.POINT(0, 0)), 0, ctypes.byref(blend), ULW_ALPHA)
        self.pos = (x, y)
        if not self.shown:
            user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW)
            self.shown = True

    def update(self, x: int, y: int, w: int, h: int, bgra: bytes) -> None:
        if w <= 0 or h <= 0:
            return
        self._ensure(w, h)
        ctypes.memmove(self.bits, bgra, w * h * 4)
        self._push(x, y)

    def fill(self, x: int, y: int, w: int, h: int, pixel: int) -> None:
        """한 색(미리 곱한 BGRA 를 32비트 하나로)으로 채운 사각형. 크기가 바뀌어도 비트맵을 다시 만들지 않는다.

        비트맵 왼쪽 위 (w, h) 만 보내므로 그 영역만 채운다. 이미 같은 색으로 채운 영역은 다시 채우지 않는다.
        """
        if w <= 0 or h <= 0:
            self.hide()
            return
        cw, ch = self.cap
        if self.fill_px is None or w > cw or h > ch or not self.bitmap:
            keep = self.fill_px is not None
            self._ensure(max(w, cw if keep else 0), max(h, ch if keep else 0))
            self.fill_px, self.filled = -1, (0, 0)
        fw, fh = self.filled
        if pixel != self.fill_px or w > fw or h > fh:
            import numpy as np
            cw, ch = self.cap
            if pixel != self.fill_px:
                fw = fh = 0
            fw, fh = max(fw, w), max(fh, h)
            buf = np.ctypeslib.as_array(ctypes.cast(self.bits, ctypes.POINTER(ctypes.c_uint32)), (ch, cw))
            buf[:fh, :fw] = pixel
            self.fill_px, self.filled = pixel, (fw, fh)
        self.size = (w, h)
        self._push(x, y)

    def raise_top(self) -> None:
        """다른 효과 창보다 위로 올린다(커서가 조명·테두리 아래에 깔리지 않게)."""
        if self.shown:
            user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

    def move(self, x: int, y: int) -> None:
        if self.bitmap and (x, y) != self.pos:
            self._push(x, y)

    def hide(self) -> None:
        if self.shown:
            user32.ShowWindow(self.hwnd, SW_HIDE)
            self.shown = False

    def close(self) -> None:
        if not self.hwnd:
            return
        user32.DestroyWindow(self.hwnd)
        self.hwnd = None
        if self.bitmap:
            gdi32.DeleteObject(self.bitmap)
            self.bitmap = None
        gdi32.DeleteDC(self.dc)


class Backend:
    def __init__(self):
        enabled = W.BOOL(0)
        if dwmapi.DwmIsCompositionEnabled(ctypes.byref(enabled)) != 0 or not enabled.value:
            raise Unsupported("데스크톱 창 관리자(DWM)가 합성하지 않는다")
        try:  # _win32 와 같은 좌표(실제 화소)를 쓴다
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (OSError, AttributeError):
            pass
        self.hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSEXW(ctypes.sizeof(WNDCLASSEXW), 0, _WNDPROC, 0, 0, self.hinst, None, None, None, None,
                         CLASS_NAME, None)
        if not user32.RegisterClassExW(ctypes.byref(wc)) and ctypes.get_last_error() != 1410:  # 이미 있음
            raise Unsupported("창 종류를 등록하지 못했다")
        self.screen = user32.GetDC(None)
        self.surfaces: list[Surface] = []

    def describe(self) -> dict:
        return {"platform": "windows", "build": _build(),
                "exclude_from_capture": _build() >= EXCLUDE_FROM_CAPTURE_BUILD}

    def scale(self) -> float:
        try:
            return max(1.0, user32.GetDpiForSystem() / 96)
        except (OSError, AttributeError):
            return 1.0

    def reduce_motion(self) -> bool:
        """설정 > 접근성 > 시각 효과 > 애니메이션 효과가 꺼져 있는가."""
        on = W.BOOL(1)
        if not user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(on), 0):
            return False
        return not on.value

    def radius(self) -> float:
        return 8.0 if _build() >= 22000 else 0.0  # Windows 11 은 창 모서리가 둥글다

    def surface(self) -> Surface:
        s = Surface(self)
        self.surfaces.append(s)
        return s

    def window_rect(self, wid: int) -> tuple[int, int, int, int] | None:
        """창 테두리(그림자 제외)의 화면 좌표. 창이 없거나 최소화·숨김이면 None."""
        if not wid or not user32.IsWindow(wid) or not user32.IsWindowVisible(wid) or user32.IsIconic(wid):
            return None
        r = W.RECT()
        if dwmapi.DwmGetWindowAttribute(wid, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)) != 0:
            if not user32.GetWindowRect(wid, ctypes.byref(r)):
                return None
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def is_front(self, wid: int) -> bool:
        """대상 창이 맨 앞인가. 다른 창이 위를 덮고 있으면 빛이 그 위에 떠 보이지 않게 숨긴다."""
        fg = user32.GetForegroundWindow()
        if not fg:
            return True
        return int(user32.GetAncestor(fg, GA_ROOT) or fg) == int(wid)

    def pump(self) -> None:
        msg = W.MSG()
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def alive(self) -> bool:
        return True

    def close(self) -> None:
        for s in self.surfaces:
            try:
                s.close()
            except OSError:
                pass
        self.surfaces.clear()
        user32.ReleaseDC(None, self.screen)
