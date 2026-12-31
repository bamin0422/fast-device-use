"""Windows 창 백엔드(ctypes, 추가 패키지 없음). bounds 는 창 내용(client) 영역의 화면 좌표다."""
from __future__ import annotations

import ctypes
from ctypes import wintypes as W
from pathlib import Path

from PIL import Image

# 배율 100% 가 아닐 때 캡처 좌표와 입력 좌표가 어긋나지 않게 한다(pynput 문서 권장).
ctypes.windll.shcore.SetProcessDpiAwareness(2)

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

EnumProc = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                ("biClrImportant", W.DWORD)]


def _sig(fn, restype, *argtypes) -> None:
    fn.restype, fn.argtypes = restype, argtypes  # 64비트 핸들이 잘리지 않게 모두 선언한다


_sig(user32.EnumWindows, W.BOOL, EnumProc, W.LPARAM)
_sig(user32.IsWindowVisible, W.BOOL, W.HWND)
_sig(user32.IsIconic, W.BOOL, W.HWND)
_sig(user32.IsWindow, W.BOOL, W.HWND)
_sig(user32.GetWindowTextW, ctypes.c_int, W.HWND, W.LPWSTR, ctypes.c_int)
_sig(user32.GetClassNameW, ctypes.c_int, W.HWND, W.LPWSTR, ctypes.c_int)
_sig(user32.GetWindowThreadProcessId, W.DWORD, W.HWND, ctypes.POINTER(W.DWORD))
_sig(user32.GetClientRect, W.BOOL, W.HWND, ctypes.POINTER(W.RECT))
_sig(user32.ClientToScreen, W.BOOL, W.HWND, ctypes.POINTER(W.POINT))
_sig(user32.GetForegroundWindow, W.HWND)
_sig(user32.SetForegroundWindow, W.BOOL, W.HWND)
_sig(user32.WindowFromPoint, W.HWND, W.POINT)
_sig(user32.GetAncestor, W.HWND, W.HWND, W.UINT)
_sig(user32.GetDC, W.HDC, W.HWND)
_sig(user32.ReleaseDC, ctypes.c_int, W.HWND, W.HDC)
_sig(user32.PrintWindow, W.BOOL, W.HWND, W.HDC, W.UINT)
_sig(user32.keybd_event, None, W.BYTE, W.BYTE, W.DWORD, ctypes.c_size_t)
_sig(gdi32.CreateCompatibleDC, W.HDC, W.HDC)
_sig(gdi32.CreateCompatibleBitmap, W.HBITMAP, W.HDC, ctypes.c_int, ctypes.c_int)
_sig(gdi32.SelectObject, W.HGDIOBJ, W.HDC, W.HGDIOBJ)
_sig(gdi32.GetDIBits, ctypes.c_int, W.HDC, W.HBITMAP, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT)
_sig(gdi32.DeleteObject, W.BOOL, W.HGDIOBJ)
_sig(gdi32.DeleteDC, W.BOOL, W.HDC)
_sig(kernel32.OpenProcess, W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
_sig(kernel32.QueryFullProcessImageNameW, W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD))
_sig(kernel32.CloseHandle, W.BOOL, W.HANDLE)
_sig(dwmapi.DwmGetWindowAttribute, ctypes.c_long, W.HWND, W.DWORD, ctypes.c_void_p, W.DWORD)


def _title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, len(buf))
    return buf.value


def title_of(window_id: int) -> str:
    """창 하나의 제목. 창이 없으면 빈 문자열."""
    return _title(window_id) if user32.IsWindow(window_id) else ""


def _exe(pid: int) -> str:
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(1024), W.DWORD(1024)
        ok = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        return Path(buf.value).stem if ok else ""
    finally:
        kernel32.CloseHandle(handle)


def _client_rect(hwnd) -> tuple[int, int, int, int]:
    rect, origin = W.RECT(), W.POINT(0, 0)
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    return origin.x, origin.y, rect.right, rect.bottom


def windows() -> list[dict]:
    """앞에서부터의 창 목록(EnumWindows 는 z 순서로 준다)."""
    out: list[dict] = []

    def visit(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        cloaked = W.DWORD(0)  # 다른 가상 데스크톱 등에 있어 실제로는 안 보이는 창
        dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, len(cls))
        title = _title(hwnd)
        if cloaked.value or not title or cls.value == "Progman":
            return True
        pid = W.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        x, y, w, h = _client_rect(hwnd)
        out.append({"window_id": int(hwnd), "pid": pid.value, "app_name": _exe(pid.value), "title": title,
                    "bounds": {"x": float(x), "y": float(y), "width": float(w), "height": float(h)}})
        return True

    user32.EnumWindows(EnumProc(visit), 0)
    return out


def capture(window_id: int) -> tuple[Image.Image, str]:
    """PrintWindow 로 창 내용만 받는다. 가려져 있어도 그 창이 찍힌다."""
    _, _, w, h = _client_rect(window_id)
    if w <= 0 or h <= 0:
        raise OSError("창 크기가 0 입니다")
    screen = user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateCompatibleBitmap(screen, w, h)
    previous = gdi32.SelectObject(memory, bitmap)
    try:
        # PW_CLIENTONLY(1) | PW_RENDERFULLCONTENT(2). 2 가 있어야 GPU 로 그리는 창도 검게 나오지 않는다.
        if not user32.PrintWindow(window_id, memory, 3):
            raise OSError("PrintWindow 실패")
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0)
        pixels = ctypes.create_string_buffer(w * h * 4)
        gdi32.SelectObject(memory, previous)
        if gdi32.GetDIBits(memory, bitmap, 0, h, pixels, ctypes.byref(header), 0) != h:
            raise OSError("GetDIBits 실패")
        return Image.frombytes("RGB", (w, h), pixels.raw, "raw", "BGRX"), _title(window_id)
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)


def active_window() -> int | None:
    hwnd = user32.GetForegroundWindow()
    return int(hwnd) if hwnd else None


def activate(window_id: int) -> None:
    if not user32.SetForegroundWindow(window_id):
        # 뒤에 있는 프로세스는 앞 창을 바꾸지 못한다. Alt 를 한 번 눌렀다 떼면 허용된다.
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(window_id)


def is_top(window_id: int, x: float, y: float) -> bool:
    hwnd = user32.WindowFromPoint(W.POINT(int(x), int(y)))
    return bool(hwnd) and int(user32.GetAncestor(hwnd, 2) or 0) == window_id  # GA_ROOT
