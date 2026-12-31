"""macOS 네이티브 눈·손: 창 목록(CGWindowList), 창 캡처(CGWindowList), 접근성 트리(AX), 입력(CGEvent).

외부 드라이버 없이 동작한다. 터미널(또는 이 서버를 띄운 앱)에 '화면 기록'과 '손쉬운 사용' 권한이 필요하다.
좌표는 모두 화면 포인트(주 화면 왼쪽 위 원점)다.
"""
from __future__ import annotations

import io
import os
import subprocess
import tempfile
import time
from collections import deque
from dataclasses import dataclass

import ApplicationServices as AS
import Quartz
from AppKit import NSApplicationActivateIgnoringOtherApps, NSRunningApplication
from PIL import Image

from fast_device_use import android, ios


class DriverError(RuntimeError):
    pass


@dataclass
class Timing:
    calls: int = 0
    ms: float = 0.0


TIMING = Timing()


def permissions(prompt: bool = False) -> dict:
    """권한을 읽기만 한다(prompt=False 면 시스템 창을 띄우지 않는다)."""
    return {"accessibility": bool(AS.AXIsProcessTrusted()),
            "screen_recording": bool(Quartz.CGPreflightScreenCaptureAccess())}


def available() -> bool:
    p = permissions()
    return p["accessibility"] and p["screen_recording"]


# ---- 창 -----------------------------------------------------------------------

def list_windows(app: str | None = None, pid: int | None = None, on_screen_only: bool = True,
                 devices: bool = True) -> list[dict]:
    """앞에서부터의 창 목록. z_index 0 이 가장 앞. 연결된 Android 기기도 창 하나로 넣는다.

    devices=False 면 Android 를 찾지 않는다. `adb devices` 는 150ms 넘게 걸려 조작·캡처 경로에서는 끈다.
    """
    opt = Quartz.kCGWindowListExcludeDesktopElements
    opt |= Quartz.kCGWindowListOptionOnScreenOnly if on_screen_only else Quartz.kCGWindowListOptionAll
    out = []
    for w in Quartz.CGWindowListCopyWindowInfo(opt, Quartz.kCGNullWindowID) or []:
        owner, wpid = str(w.get("kCGWindowOwnerName") or ""), int(w.get("kCGWindowOwnerPID"))
        if pid and wpid != pid:
            continue
        alias = _app_alias(wpid)
        if app and app.lower() not in owner.lower() and app.lower() not in alias.lower():
            continue
        b = w.get("kCGWindowBounds")
        out.append({"window_id": int(w.get("kCGWindowNumber")), "pid": wpid, "app_name": owner, "app_alias": alias,
                    "title": str(w.get("kCGWindowName") or ""), "layer": int(w.get("kCGWindowLayer")),
                    "alpha": float(w.get("kCGWindowAlpha", 1.0)),
                    "z_index": len(out),
                    "bounds": {"x": float(b["X"]), "y": float(b["Y"]),
                               "width": float(b["Width"]), "height": float(b["Height"])}})
    if devices and not pid:
        if not app or app.lower() in "android":
            out.extend(android.list_devices())
        if not app or app.lower() in ("ios", "ios simulator"):  # 케이블 iPhone·시뮬레이터(WDA, ios.py). Mac 의 Simulator·iPhone 미러링 창과 겹치지 않게 정확히 맞춘다
            out.extend(ios.list_devices())
    elif devices and pid == 0:
        out = android.list_devices() + ios.list_devices()
    return out


def device_module(win: dict):
    """기기 창의 백엔드: iPhone 이면 ios, 아니면 android."""
    return ios if win.get("platform") == "ios" else android


def window_title(window_id: int) -> str:
    """창 하나의 제목. 전체 창 목록을 읽지 않고 그 창만 물어본다."""
    info = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionIncludingWindow, window_id)
    return str(info[0].get("kCGWindowName") or "") if info else ""


def device_of(window_id: int) -> tuple:
    """(백엔드 모듈, 일련번호·UDID). iPhone 은 -1001 아래 번호를 쓴다."""
    if window_id <= -1000:
        dev = next((w for w in ios.list_devices() if w["window_id"] == window_id), None)
        if not dev:
            raise DriverError("iPhone 연결이 끊겼거나 WDA 가 멈췄습니다. fast-device-use ios check 로 확인하십시오.")
        return ios, dev["serial"]
    return android, serial_of(window_id)


def serial_of(window_id: int) -> str:
    """Android 기기의 일련번호."""
    dev = next((w for w in android.list_devices() if w["window_id"] == window_id), None)
    if not dev:
        raise DriverError("Android 기기 연결이 끊겼습니다.")
    return dev["serial"]


def window_screenshot(pid: int, window_id: int, out: str | io.BytesIO, max_dim: int | None = None) -> dict:
    """창 하나를 PNG 로 out(경로 또는 BytesIO)에 쓴다(가려져 있어도 그 창만). max_dim 은 긴 변 픽셀 상한."""
    t0 = time.perf_counter()
    if window_id < 0:
        mod, serial = device_of(window_id)
        try:
            if mod is ios:
                ios.screenshot(serial, out, max_dim)
            else:
                android.screenshot(serial, out)
        except ios.IosError as e:
            raise DriverError(str(e)) from e
        _shrink(out, max_dim)
        return {"window_title": serial}
    img = _capture_window(window_id)
    if img is not None:
        if max_dim and max(img.size) > max_dim:
            img.thumbnail((max_dim, max_dim), Image.LANCZOS)
        img.save(out, "PNG", compress_level=1)
    else:
        with tempfile.TemporaryDirectory() as tmp:  # screencapture 는 파일에만 쓴다
            shot = os.path.join(tmp, "w.png") if isinstance(out, io.BytesIO) else out
            r = subprocess.run(["screencapture", "-x", "-o", "-t", "png", "-l", str(window_id), shot],
                               capture_output=True, text=True, timeout=15)
            if r.returncode != 0:
                raise DriverError(f"창 캡처 실패(window {window_id}): {r.stderr.strip()}")
            _shrink(shot, max_dim)
            if isinstance(out, io.BytesIO):
                with open(shot, "rb") as f:
                    out.write(f.read())
    TIMING.calls += 1
    TIMING.ms += (time.perf_counter() - t0) * 1000
    return {"window_title": window_title(window_id)}


def _capture_window(window_id: int) -> Image.Image | None:
    """창 하나를 프로세스 안에서 찍는다. screencapture 를 새로 띄우는 것보다 10배쯤 빠르고 화소는 같다.

    ponytail: CGWindowListCreateImage 는 폐기 예정 API 다(macOS 26 까지 동작 확인).
    사라지면 None 이 되어 screencapture 로 넘어가고, 그때는 ScreenCaptureKit 로 옮긴다.
    """
    create = getattr(Quartz, "CGWindowListCreateImage", None)
    cg = create and create(Quartz.CGRectNull, Quartz.kCGWindowListOptionIncludingWindow, window_id,
                           Quartz.kCGWindowImageBoundsIgnoreFraming)
    if cg is None or Quartz.CGImageGetWidth(cg) < 2 or Quartz.CGImageGetBitsPerPixel(cg) != 32:
        return None
    size = (Quartz.CGImageGetWidth(cg), Quartz.CGImageGetHeight(cg))
    data = bytes(Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(cg)))
    return Image.frombuffer("RGB", size, data, "raw", "BGRX", Quartz.CGImageGetBytesPerRow(cg), 1)


def _shrink(target: str | io.BytesIO, max_dim: int | None) -> None:
    if not max_dim:
        return
    if isinstance(target, io.BytesIO):
        target.seek(0)
    with Image.open(target) as im:
        if max(im.size) > max_dim:
            im.thumbnail((max_dim, max_dim), Image.LANCZOS)  # 화소를 다 읽은 뒤라 덮어써도 된다
            if isinstance(target, io.BytesIO):
                target.seek(0)
                target.truncate()
            im.save(target, "PNG", compress_level=1)


# ---- 접근성 --------------------------------------------------------------------

def _attr(el, name: str):
    err, val = AS.AXUIElementCopyAttributeValue(el, name, None)
    return val if err == 0 else None


# 요소 하나의 속성을 한 번의 프로세스 간 호출로 함께 읽는다(AXUIElementCopyMultipleAttributeValues, macOS 10.4 이후).
# 하나씩 읽으면 요소마다 8번 왕복한다. FAST_DEVICE_USE_AX_BATCH=0 이면 예전처럼 하나씩 읽는다(전후 비교용).
AX_BATCH = os.environ.get("FAST_DEVICE_USE_AX_BATCH", "1") != "0"
_WALK_ATTRS = ("AXRole", "AXTitle", "AXValue", "AXDescription", "AXPlaceholderValue", "AXPosition", "AXSize", "AXChildren")
_AX_ERROR_TYPE = getattr(AS, "kAXValueTypeAXError", getattr(AS, "kAXValueAXErrorType", 5))


def _is_ax_error(v) -> bool:
    try:
        return AS.AXValueGetTypeID() == AS.CFGetTypeID(v) and AS.AXValueGetType(v) == _AX_ERROR_TYPE
    except Exception:  # noqa: BLE001 - 문자열·배열 등 AXValue 가 아닌 값
        return False


def _attrs(el, names: tuple[str, ...]) -> dict:
    """names 의 값을 한 번에 읽는다. 없는 속성은 None. 한꺼번에 읽기가 실패하면 하나씩 읽는다."""
    if AX_BATCH:
        err, vals = AS.AXUIElementCopyMultipleAttributeValues(el, names, 0, None)
        if err == 0 and vals is not None and len(vals) == len(names):
            return {n: (None if v is None or _is_ax_error(v) or v == AS.kCFNull else v) for n, v in zip(names, vals)}
    return {n: _attr(el, n) for n in names}


def _frame_of(pos, size) -> dict | None:
    if pos is None or size is None:
        return None
    ok1, p = AS.AXValueGetValue(pos, AS.kAXValueCGPointType, None)
    ok2, s = AS.AXValueGetValue(size, AS.kAXValueCGSizeType, None)
    return {"x": p.x, "y": p.y, "w": s.width, "h": s.height} if ok1 and ok2 else None


def _frame(el) -> dict | None:
    a = _attrs(el, ("AXPosition", "AXSize"))
    return _frame_of(a["AXPosition"], a["AXSize"])


def _window_bounds(window_id: int) -> dict | None:
    """창 하나의 위치·크기. 전체 창 목록을 읽지 않는다(부하가 높을 때 목록 한 번이 수백 ms)."""
    info = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionIncludingWindow, window_id)
    if not info:
        return None
    b = info[0].get("kCGWindowBounds")
    return {"x": float(b["X"]), "y": float(b["Y"]), "width": float(b["Width"]), "height": float(b["Height"])}


def _ax_window(pid: int, window_id: int):
    """CGWindow 와 위치·크기가 같은 AX 창을 고른다. 없으면 앱 요소 전체."""
    app = AS.AXUIElementCreateApplication(pid)
    # 크롬·일렉트론은 이 속성을 켜야 웹 본문을 접근성 트리에 올린다.
    AS.AXUIElementSetAttributeValue(app, "AXManualAccessibility", True)
    if AX_BATCH:
        b = _window_bounds(window_id)
    else:
        target = next((w for w in list_windows(pid=pid, on_screen_only=False, devices=False) if w["window_id"] == window_id), None)
        b = target and target["bounds"]
    for win in _attr(app, "AXWindows") or []:
        f = _frame(win)
        if f and b and abs(f["x"] - b["x"]) < 3 and abs(f["y"] - b["y"]) < 3 and abs(f["w"] - b["width"]) < 3:
            return win
    return app


def window_elements(pid: int, window_id: int, query: str | None = None,
                    max_elements: int = 400, max_depth: int = 30,
                    max_seen: int | None = None) -> tuple[str, list[dict], dict]:
    """접근성 요소를 너비 우선으로 읽는다. query 가 있으면 그 글자를 담은 요소만 돌려준다.

    max_elements 개를 모으면 멈춘다. 둘러보는 요소 수의 상한은 max_seen(기본 max_elements*8)이다.
    있는지만 볼 때는 max_elements=1, max_seen 을 넉넉히 주면 첫 요소에서 멈춘다.
    """
    q = (query or "").replace(" ", "").lower()
    out: list[dict] = []
    if window_id < 0:
        mod, serial = device_of(window_id)
        for e in (mod.elements(serial, query=query) if mod is ios else mod.elements(serial)):
            if q in (e["label"] + e["description"]).replace(" ", "").lower():
                out.append(e)
        return "", out[:max_elements], {}
    limit = max_elements * 8 if max_seen is None else max_seen
    queue = deque([(_ax_window(pid, window_id), 0)])
    seen = 0
    while queue and len(out) < max_elements and seen < limit:
        el, depth = queue.popleft()
        seen += 1
        a = _attrs(el, _WALK_ATTRS)
        role = str(a["AXRole"] or "")
        if role.startswith("AXMenu"):
            continue
        item = {"role": role}
        for key, name in (("label", "AXTitle"), ("value", "AXValue"), ("description", "AXDescription"),
                          ("placeholder", "AXPlaceholderValue")):
            v = a[name]
            if isinstance(v, str) and v.strip():
                item[key] = v.strip()[:200]
        hay = "".join(str(v) for k, v in item.items() if k != "role").replace(" ", "").lower()
        if not q or q in hay:
            frame = _frame_of(a["AXPosition"], a["AXSize"])
            if frame:
                out.append({**item, "frame": frame})
        if depth < max_depth:
            queue.extend((c, depth + 1) for c in (a["AXChildren"] or []))
    return "", out, {}


def window_state(pid: int, window_id: int, max_elements: int = 120, max_depth: int = 30, **_) -> dict:
    """접근성 트리를 한 줄에 요소 하나인 글로 돌려준다."""
    _, els, _ = window_elements(pid, window_id, max_elements=max_elements, max_depth=max_depth)
    lines = []
    for i, e in enumerate(els):
        text = e.get("label") or e.get("description") or e.get("value") or e.get("placeholder") or ""
        lines.append(f'[{i}] {e["role"]} "{text[:60]}"')
    return {"tree_markdown": "\n".join(lines)}


# ---- 입력 ----------------------------------------------------------------------

def _post(event) -> None:
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


def activate(pid: int, timeout: float = 1.0) -> bool:
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if app is None:
        return False
    if frontmost_pid() == pid:
        return True
    app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
    ax = AS.AXUIElementCreateApplication(pid)
    AS.AXUIElementSetAttributeValue(ax, "AXFrontmost", True)
    end = time.time() + timeout
    while time.time() < end:
        if frontmost_pid() == pid:
            return True
        time.sleep(0.02)
    return False


# 화면 전체를 덮는 투명 창을 늘 띄워 두는 시스템 프로세스. 이 창은 클릭을 가로채지 않는다.
# macOS 27 에서는 Dock(layer 20)과 알림 센터(layer 23)가 주 화면 크기의 창을 띄운다.
_PASS_THROUGH_BUNDLES = {"com.apple.dock", "com.apple.notificationcenterui"}


_ALIASES: dict[int, str] = {}


def _app_alias(pid: int) -> str:
    """시스템 언어와 무관한 앱 이름(번들 파일 이름, 예: System Settings). 창 주인 이름은 "시스템 설정"처럼 번역된다."""
    if pid not in _ALIASES:
        app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        url = app.bundleURL() if app is not None else None
        name = str(url.lastPathComponent() or "") if url is not None else ""
        _ALIASES[pid] = name[:-4] if name.endswith(".app") else ""
    return _ALIASES[pid]


def _bundle_id(pid: int) -> str:
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return str(app.bundleIdentifier() or "") if app is not None else ""


def _is_regular_app(pid: int) -> bool:
    """Dock 에 아이콘이 있는 보통 앱인가. 표시창만 띄우는 에이전트(LSUIElement)·배경 프로세스는 아니다."""
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return app is not None and int(app.activationPolicy()) == 0  # NSApplicationActivationPolicyRegular


def _is_pass_through(w: dict) -> bool:
    """클릭을 받지 않는 화면 크기 표시창.

    Dock·알림 센터의 화면 크기 창(layer 1 이상), 그리고 보통 앱이 아닌 프로세스가 띄운 제목 없는 화면 크기 창
    (cua Space 의 cua-spacesd 가 layer 0 에 늘 띄워 두는 참가자 커서 표시창 등)이다.
    배너처럼 작은 창은 실제로 가리므로 그대로 본다.
    """
    b = w["bounds"]
    if b["width"] < 800 or b["height"] < 600:
        return False
    if w["layer"] > 0 and _bundle_id(w["pid"]) in _PASS_THROUGH_BUNDLES:
        return True
    return not w.get("title") and not _is_regular_app(w["pid"])


# 조작 대상이 될 창의 최소 크기(포인트). 기본 계산기 창(폭 230)은 들고, 툴팁·작은 떠 있는 표시는 뺀다.
APP_WIN_MIN_W, APP_WIN_MIN_H = 100, 60


def is_app_window(w: dict) -> bool:
    """사람이 조작하는 앱 창인가. 보통 층(layer 0)이고, 보이며(투명 아님), 너무 작지 않고,
    제목이 있거나 Dock 에 뜨는 일반 앱의 창이어야 한다. 기기(Android·iPhone)는 늘 대상이다."""
    if w.get("serial"):
        return True
    b = w["bounds"]
    if w.get("layer", 0) != 0 or w.get("alpha", 1.0) <= 0.01:
        return False
    if b["width"] < APP_WIN_MIN_W or b["height"] < APP_WIN_MIN_H or _is_pass_through(w):
        return False
    return bool(w.get("title")) or _is_regular_app(w["pid"])


def frontmost_pid() -> int | None:
    for w in list_windows(devices=False):
        if w["layer"] == 0 and w["bounds"]["width"] > 100 and not _is_pass_through(w):
            return w["pid"]
    return None


def pid_at(x: float, y: float) -> int | None:
    """그 좌표에서 클릭을 받을 창의 pid. 시스템 권한 창처럼 위에 뜬 창(layer 1~24)도 본다.

    layer 25 이상(메뉴 막대 항목, 배너 같은 통과 표시창)과 화면 크기 표시창(_is_pass_through)은 건너뛴다.
    """
    for w in list_windows(devices=False):
        b = w["bounds"]
        if 0 <= w["layer"] < 25 and b["x"] <= x < b["x"] + b["width"] and b["y"] <= y < b["y"] + b["height"]:
            if _is_pass_through(w):
                continue
            return w["pid"]
    return None


def click_screen_point(win: dict, sx: float, sy: float, *, count: int = 1, glide_ms: int = 80) -> None:
    """대상 앱을 앞으로 가져온 뒤 포인터를 옮겨 누른다. 다른 앱 창이 가리고 있으면 누르지 않는다."""
    if win.get("serial"):
        for _ in range(count):
            _device_call(win, "tap", sx, sy)
        return
    activate(win["pid"])
    top = pid_at(sx, sy)
    if top != win["pid"]:
        raise DriverError(f"누를 자리({round(sx)},{round(sy)})를 다른 앱 창이 가리고 있어 누르지 않았습니다.")
    start = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    # 가까운 자리로 옮길 때는 짧게 미끄러진다(1000px 이상이면 glide_ms 전부, 최소 16ms). 마지막 이동 뒤 한 칸 쉬는 것은 그대로다
    dist = ((sx - start.x) ** 2 + (sy - start.y) ** 2) ** 0.5
    glide_ms = max(min(glide_ms, 16), round(glide_ms * min(1.0, dist / 1000)))
    steps = max(1, glide_ms // 8)
    for i in range(1, steps + 1):
        t = i / steps
        e = 2 * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 2 / 2
        p = (start.x + (sx - start.x) * e, start.y + (sy - start.y) * e)
        _post(Quartz.CGEventCreateMouseEvent(None, Quartz.kCGEventMouseMoved, p, Quartz.kCGMouseButtonLeft))
        time.sleep(glide_ms / 1000 / steps)
    for n in range(1, count + 1):
        for kind in (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp):
            ev = Quartz.CGEventCreateMouseEvent(None, kind, (sx, sy), Quartz.kCGMouseButtonLeft)
            Quartz.CGEventSetIntegerValueField(ev, Quartz.kCGMouseEventClickState, n)
            _post(ev)
            time.sleep(0.012)


def _device_call(win: dict, name: str, *args, **kw):
    """Android·iPhone 조작. iPhone 오류는 DriverError 로 바꿔 act 가 실패로 보고하게 한다."""
    try:
        return getattr(device_module(win), name)(win["serial"], *args, **kw)
    except ios.IosError as e:
        raise DriverError(str(e)) from e


def _require_front(win: dict) -> None:
    if frontmost_pid() != win["pid"] and not activate(win["pid"]):
        raise DriverError("대상 앱이 맨 앞이 아니어서 입력하지 않았습니다.")


def type_text(win: dict, text: str, seen=None) -> bool | None:
    if win.get("serial"):
        return _device_call(win, "type_text", text, seen=seen)
    _require_front(win)
    for ch in text:
        for down in (True, False):
            ev = Quartz.CGEventCreateKeyboardEvent(None, 0, down)
            Quartz.CGEventSetFlags(ev, 0)   # 새 이벤트는 시스템에 남은 수정 키를 물려받는다. cmd 가 남으면 글자가 단축키가 된다
            Quartz.CGEventKeyboardSetUnicodeString(ev, len(ch.encode("utf-16-le")) // 2, ch)
            _post(ev)
        time.sleep(0.004)


KEYS = {"return": 36, "enter": 36, "escape": 53, "tab": 48, "space": 49, "delete": 51, "left": 123,
        "right": 124, "down": 125, "up": 126, "home": 115, "end": 119, "pageup": 116, "pagedown": 121,
        "a": 0, "c": 8, "v": 9, "x": 7, "z": 6, "l": 37, "f": 3, "t": 17, "w": 13, "r": 15, "n": 45}
MODS = {"cmd": Quartz.kCGEventFlagMaskCommand, "shift": Quartz.kCGEventFlagMaskShift,
        "alt": Quartz.kCGEventFlagMaskAlternate, "option": Quartz.kCGEventFlagMaskAlternate,
        "ctrl": Quartz.kCGEventFlagMaskControl}


def press_key(win: dict, key: str, modifiers: list[str] | None = None) -> None:
    if win.get("serial"):
        return _device_call(win, "press_key", key)
    code = KEYS.get(key.lower())
    if code is None:
        raise DriverError(f"모르는 키: {key}")
    _require_front(win)
    flags = 0
    for m in modifiers or []:
        flags |= MODS[m.lower()]
    for down in (True, False):
        ev = Quartz.CGEventCreateKeyboardEvent(None, code, down)
        Quartz.CGEventSetFlags(ev, flags)
        _post(ev)
    if flags:
        _release_modifiers()


def _release_modifiers() -> None:
    """수정 키를 실은 키 이벤트를 보내면 시스템 상태에 그 수정 키가 눌린 채 남는다(cmd+L 뒤 글자가 cmd+글자로 바뀌어 사라진다).
    수정 키를 모두 뗀 flagsChanged 이벤트로 상태를 비운다."""
    ev = Quartz.CGEventCreate(None)
    Quartz.CGEventSetType(ev, Quartz.kCGEventFlagsChanged)
    Quartz.CGEventSetFlags(ev, 0)
    _post(ev)


def scroll(win: dict, direction: str, amount: int = 3) -> None:
    if win.get("serial"):
        w, h = win["bounds"]["width"], win["bounds"]["height"]
        dx, dy = {"up": (0, 1), "down": (0, -1), "left": (1, 0), "right": (-1, 0)}[direction]
        step = min(0.4, 0.1 * amount)
        return _device_call(win, "swipe", w / 2, h / 2, w / 2 + dx * w * step, h / 2 + dy * h * step)
    _require_front(win)
    dy = {"up": amount, "down": -amount}.get(direction, 0)
    dx = {"left": amount, "right": -amount}.get(direction, 0)
    b = win["bounds"]
    ev = Quartz.CGEventCreateScrollWheelEvent(None, Quartz.kCGScrollEventUnitLine, 2, dy, dx)
    Quartz.CGEventSetLocation(ev, (b["x"] + b["width"] / 2, b["y"] + b["height"] / 2))
    _post(ev)
