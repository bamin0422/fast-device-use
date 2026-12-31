"""Windows·Linux(X11) 눈·손. driver_mac 과 같은 함수를 낸다.

창 목록·캡처·앞으로 가져오기·가림 확인은 _win32 / _x11 이, 입력은 pynput(Windows SendInput, X11 XTest)이 맡는다.
Linux 접근성 트리와 조작 신호는 _atspi(AT-SPI2)가 맡는다. Windows 접근성 트리와 OCR 은 아직 없다.
Android(adb) 는 macOS 와 같다.
"""
from __future__ import annotations

import io
import sys
import time
from dataclasses import dataclass

from PIL import Image

from fast_device_use import android

if sys.platform == "win32":
    from fast_device_use import _win32 as backend
else:
    from fast_device_use import _x11 as backend


class DriverError(RuntimeError):
    pass


@dataclass
class Timing:
    calls: int = 0
    ms: float = 0.0


TIMING = Timing()


def permissions(prompt: bool = False) -> dict:
    """따로 켤 권한은 없다. 화면에 접속할 수 있는지만 본다."""
    try:
        backend.windows()
    except Exception:  # noqa: BLE001 - DISPLAY 없음, Wayland 전용 세션 등
        return {"accessibility": False, "screen_recording": False}
    return {"accessibility": True, "screen_recording": True}


def available() -> bool:
    return permissions()["screen_recording"]


def list_windows(app: str | None = None, pid: int | None = None, on_screen_only: bool = True,
                 devices: bool = True) -> list[dict]:
    """앞에서부터의 창 목록. devices=False 면 adb 를 부르지 않는다."""
    out = []
    for w in backend.windows():
        if (pid and w["pid"] != pid) or (app and app.lower() not in w["app_name"].lower()):
            continue
        out.append({**w, "layer": 0, "z_index": len(out)})
    if devices and not pid and (not app or app.lower() in "android"):
        out.extend(android.list_devices())
    return out


APP_WIN_MIN_W, APP_WIN_MIN_H = 100, 60


def is_app_window(w: dict) -> bool:
    """사람이 조작하는 앱 창인가. 창 목록(_win32: 보이고 제목 있는 최상위 창, _x11: 창 관리자가 관리하는 창)이
    보조 창을 이미 거르므로, 여기서는 너무 작은 창만 뺀다. 기기(Android)는 늘 대상이다."""
    if w.get("serial"):
        return True
    b = w["bounds"]
    return w.get("layer", 0) == 0 and b["width"] >= APP_WIN_MIN_W and b["height"] >= APP_WIN_MIN_H


def window_title(window_id: int) -> str:
    if hasattr(backend, "title_of"):  # 그 창만 묻는다(전체 창 목록을 돌지 않음)
        return backend.title_of(window_id)
    return next((w["title"] for w in backend.windows() if w["window_id"] == window_id), "")


def serial_of(window_id: int) -> str:
    dev = next((w for w in android.list_devices() if w["window_id"] == window_id), None)
    if not dev:
        raise DriverError("Android 기기 연결이 끊겼습니다.")
    return dev["serial"]


def window_screenshot(pid: int, window_id: int, out: str | io.BytesIO, max_dim: int | None = None) -> dict:
    t0 = time.perf_counter()
    if window_id < 0:
        raw = io.BytesIO()
        android.screenshot(serial_of(window_id), raw)
        img = Image.open(raw)
        img.load()
        title = ""
    else:
        try:
            img, title = backend.capture(window_id)
        except Exception as e:  # noqa: BLE001 - 창이 닫혔거나 최소화됨
            raise DriverError(f"창 캡처 실패(window {window_id}): {e}") from e
    if max_dim and max(img.size) > max_dim:
        img.thumbnail((max_dim, max_dim), Image.LANCZOS)
    img.save(out, "PNG", compress_level=1)
    TIMING.calls += 1
    TIMING.ms += (time.perf_counter() - t0) * 1000
    return {"window_title": title}


def window_elements(pid: int, window_id: int, query: str | None = None, max_elements: int = 400,
                    **_) -> tuple[str, list[dict], dict]:
    if window_id >= 0:
        if sys.platform == "win32":
            from fast_device_use import _uia
            return "", _uia.elements(window_id, query, max_elements), {}
        return "", _linux_elements(pid, window_id, query, max_elements), {}
    q = (query or "").replace(" ", "").lower()
    els = android.elements(serial_of(window_id))
    return "", [e for e in els if q in (e["label"] + e["description"]).replace(" ", "").lower()], {}


def _linux_elements(pid: int, window_id: int, query: str | None, max_elements: int) -> list[dict]:
    """AT-SPI 로 대상 창의 요소를 찾는다(_atspi). 좌표는 화면 픽셀이다."""
    from fast_device_use import _atspi
    w = next((w for w in backend.windows() if w["window_id"] == window_id), None)
    if w is None:
        return []
    return _atspi.elements(pid or w["pid"], w["bounds"], w["title"], query, max_elements)


def watch_changes(notify, wants=None) -> None:
    """앱이 조작을 받았다는 신호를 notify(pid, 시각, 종류)로 알리게 한다. Linux 만(접근성 신호, 클립보드 주인 바뀜)."""
    if sys.platform == "win32":
        return
    from fast_device_use import _atspi
    _atspi.watch(notify, wants)
    backend.watch_selection(notify)


def window_state(pid: int, window_id: int, **_) -> dict:
    _, els, _ = window_elements(pid, window_id)
    lines = [f'[{i}] {e["role"]} "{(e.get("label") or e.get("description") or "")[:60]}"' for i, e in enumerate(els)]
    return {"tree_markdown": "\n".join(lines)}


def activate(pid: int, window_id: int | None = None, timeout: float = 1.0) -> bool:
    if window_id is None:
        window_id = next((w["window_id"] for w in list_windows(pid=pid, devices=False)), None)
    if window_id is None:
        return False
    end = time.time() + timeout
    if backend.active_window() != window_id:
        backend.activate(window_id)
    while time.time() < end:
        if backend.active_window() == window_id:
            return True
        time.sleep(0.02)
    return False


def frontmost_pid() -> int | None:
    active = backend.active_window()
    return next((w["pid"] for w in list_windows(devices=False) if w["window_id"] == active), None)


def pid_at(x: float, y: float) -> int | None:
    return next((w["pid"] for w in list_windows(devices=False) if backend.is_top(w["window_id"], x, y)), None)


def _mouse():
    from pynput.mouse import Controller  # 화면이 없는 곳에서도 이 모듈은 읽히게 늦게 부른다
    return Controller()


def _keyboard():
    from pynput.keyboard import Controller
    return Controller()


def click_screen_point(win: dict, sx: float, sy: float, *, count: int = 1, glide_ms: int = 0) -> None:
    """대상 창을 앞으로 가져온 뒤 누른다. 다른 창이 가리고 있으면 누르지 않는다."""
    if win.get("serial"):
        for _ in range(count):
            android.tap(win["serial"], sx, sy)
        return
    from pynput.mouse import Button
    activate(win["pid"], win["window_id"])
    if not backend.is_top(win["window_id"], sx, sy):
        raise DriverError(f"누를 자리({round(sx)},{round(sy)})를 다른 창이 가리고 있어 누르지 않았습니다.")
    mouse = _mouse()
    mouse.position = (round(sx), round(sy))
    time.sleep(0.012)
    mouse.click(Button.left, count)


def _require_front(win: dict) -> None:
    if not activate(win["pid"], win["window_id"]):
        raise DriverError("대상 창이 맨 앞이 아니어서 입력하지 않았습니다.")


def type_text(win: dict, text: str, seen=None) -> bool | None:
    if win.get("serial"):
        return android.type_text(win["serial"], text, seen=seen)
    _require_front(win)
    if hasattr(backend, "type_text"):
        return backend.type_text(text)
    keyboard = _keyboard()
    for ch in text:
        keyboard.type(ch)
        time.sleep(0.004)


KEYS = {"return": "enter", "enter": "enter", "escape": "esc", "tab": "tab", "space": "space", "delete": "backspace",
        "left": "left", "right": "right", "down": "down", "up": "up", "home": "home", "end": "end",
        "pageup": "page_up", "pagedown": "page_down"}
# macOS 시나리오의 cmd 는 Windows·Linux 의 ctrl 로 바꾼다.
MODS = {"cmd": "ctrl", "ctrl": "ctrl", "shift": "shift", "alt": "alt", "option": "alt"}


def press_key(win: dict, key: str, modifiers: list[str] | None = None) -> None:
    if win.get("serial"):
        return android.press_key(win["serial"], key)
    name = key.lower()
    if name not in KEYS and len(name) != 1:
        raise DriverError(f"모르는 키: {key}")
    from pynput.keyboard import Key
    _require_front(win)
    keyboard = _keyboard()
    with keyboard.pressed(*[getattr(Key, MODS[m.lower()]) for m in modifiers or []]):
        keyboard.tap(getattr(Key, KEYS[name]) if name in KEYS else name)


def scroll(win: dict, direction: str, amount: int = 3) -> None:
    if win.get("serial"):
        w, h = win["bounds"]["width"], win["bounds"]["height"]
        dx, dy = {"up": (0, 1), "down": (0, -1), "left": (1, 0), "right": (-1, 0)}[direction]
        step = min(0.4, 0.1 * amount)
        return android.swipe(win["serial"], w / 2, h / 2, w / 2 + dx * w * step, h / 2 + dy * h * step)
    _require_front(win)
    b = win["bounds"]
    mouse = _mouse()
    mouse.position = (round(b["x"] + b["width"] / 2), round(b["y"] + b["height"] / 2))
    time.sleep(0.012)
    mouse.scroll({"left": -amount, "right": amount}.get(direction, 0), {"up": amount, "down": -amount}.get(direction, 0))
