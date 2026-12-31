"""Windows UI Automation 조회(comtypes). 창 하나의 자손을 CacheRequest 로 한 번에 읽는다.

- 속성은 FindAllBuildCache 한 번으로 받는다. 요소마다 프로세스 사이 호출을 하지 않는다.
- 응답 없는 앱에서 UIA 가 오래 막힐 수 있어 전용 MTA 스레드에서 돌리고 시간 상한을 둔다.
  상한을 넘기면 빈 목록을 돌려주고, 그 조회가 끝날 때까지 다음 조회도 기다리지 않고 빈 목록을 준다.
- 결과 수에도 상한을 둔다(자손이 수천 개인 창).
끄려면 FAST_DEVICE_USE_UIA=0.
"""
from __future__ import annotations

import os
import queue
import threading
import time

ENABLED = os.environ.get("FAST_DEVICE_USE_UIA", "1") != "0"
TIMEOUT_S = float(os.environ.get("FAST_DEVICE_USE_UIA_TIMEOUT", "1.5"))
MAX_SCAN = 2000  # 한 번에 읽는 자손 수 상한
READY_S = 10.0  # 첫 조회 때 comtypes 가 UIAutomationCore 형식 정보를 만드는 시간까지 기다리는 상한

# UIA 속성 id(UIAutomationClient.h)
P_RECT, P_CTYPE, P_NAME, P_ENABLED, P_AUTOID, P_OFFSCREEN, P_VALUE = 30001, 30003, 30005, 30010, 30011, 30022, 30045
TREE_SCOPE_ELEMENT, TREE_SCOPE_DESCENDANTS = 1, 4

ROLES = {50000: "Button", 50001: "Calendar", 50002: "CheckBox", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink",
         50006: "Image", 50007: "ListItem", 50008: "List", 50009: "Menu", 50010: "MenuBar", 50011: "MenuItem",
         50012: "ProgressBar", 50013: "RadioButton", 50014: "ScrollBar", 50015: "Slider", 50016: "Spinner",
         50017: "StatusBar", 50018: "Tab", 50019: "TabItem", 50020: "Text", 50021: "ToolBar", 50022: "ToolTip",
         50023: "Tree", 50024: "TreeItem", 50025: "Custom", 50026: "Group", 50027: "Thumb", 50028: "DataGrid",
         50029: "DataItem", 50030: "Document", 50031: "SplitButton", 50032: "Window", 50033: "Pane",
         50034: "Header", 50035: "HeaderItem", 50036: "Table", 50037: "TitleBar", 50038: "Separator",
         50039: "SemanticZoom", 50040: "AppBar"}
# 누를 대상이 아닌 틀: 창 제목과 같은 이름을 가져 엉뚱하게 맞는 일을 막는다(Mac 의 AXWindow 제외와 같은 뜻)
SKIP_ROLES = {"Window", "Pane", "TitleBar", "MenuBar", "ScrollBar", "Thumb", "Separator", "ToolTip"}

STATS = {"calls": 0, "timeouts": 0, "errors": 0, "last_ms": 0.0, "last_scanned": 0}

_jobs: queue.Queue = queue.Queue()
_worker: threading.Thread | None = None
_busy = threading.Event()
_ready = threading.Event()
_lock = threading.Lock()
_failed: list[str] = []


def _serve() -> None:
    try:
        import sys
        if "comtypes" not in sys.modules:
            sys.coinit_flags = 0  # comtypes 는 가져오는 스레드를 초기화한다. 이 스레드를 MTA 로 둔다
        import comtypes
        import comtypes.client
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)  # 다른 곳에서 comtypes 를 먼저 가져온 경우
        except OSError as e:
            if e.winerror != -2147417850:  # RPC_E_CHANGED_MODE: 이미 초기화된 스레드
                raise
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U
        uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
        cache = uia.CreateCacheRequest()
        for p in (P_RECT, P_CTYPE, P_NAME, P_ENABLED, P_AUTOID, P_OFFSCREEN, P_VALUE):
            cache.AddProperty(p)
        cache.TreeScope = TREE_SCOPE_ELEMENT
        visible = uia.CreatePropertyCondition(P_OFFSCREEN, False)
    except Exception as e:  # noqa: BLE001 - comtypes 가 없거나 UIA 를 못 쓰면 조회를 끈다
        _failed.append(repr(e)[:200])
        _ready.set()
        return
    _ready.set()
    while True:
        hwnd, reply = _jobs.get()
        try:
            reply.put(("ok", _read(uia, cache, visible, hwnd)))
        except Exception as e:  # noqa: BLE001 - COM 오류는 빈 결과로 돌린다
            reply.put(("err", repr(e)[:200]))
        finally:
            _busy.clear()


def _read(uia, cache, visible, hwnd: int) -> list[dict]:
    root = uia.ElementFromHandle(hwnd)
    found = root.FindAllBuildCache(TREE_SCOPE_DESCENDANTS, visible, cache)
    n = min(found.Length, MAX_SCAN)
    STATS["last_scanned"] = n
    out = []
    for i in range(n):
        e = found.GetElement(i)
        role = ROLES.get(e.CachedControlType, str(e.CachedControlType))
        if role in SKIP_ROLES:
            continue
        r = e.CachedBoundingRectangle
        w, h = r.right - r.left, r.bottom - r.top
        if w <= 0 or h <= 0:
            continue
        item = {"role": role, "frame": {"x": float(r.left), "y": float(r.top), "w": float(w), "h": float(h)}}
        name = (e.CachedName or "").strip()
        if name:
            item["label"] = name[:200]
        try:
            value = e.GetCachedPropertyValue(P_VALUE)
        except Exception:  # noqa: BLE001
            value = None
        if isinstance(value, str) and value.strip():
            item["value"] = value.strip()[:200]
        autoid = (e.CachedAutomationId or "").strip()
        if autoid:
            item["description"] = autoid[:100]
        if not e.CachedIsEnabled:
            item["enabled"] = False
        out.append(item)
    return out


def elements(hwnd: int, query: str | None = None, max_elements: int = 400) -> list[dict]:
    """창 hwnd 의 보이는 자손 요소. query 가 있으면 그 글자를 이름·값·AutomationId 에 담은 요소만."""
    global _worker
    if not ENABLED or _failed:
        return []
    with _lock:
        if _worker is None:
            _worker = threading.Thread(target=_serve, name="fdu-uia", daemon=True)
            _worker.start()
    if not _ready.wait(READY_S) or _failed or not _worker.is_alive():
        return []
    with _lock:
        if _busy.is_set():  # 앞 조회가 아직 막혀 있다: 쌓지 않는다
            return []
        _busy.set()
    t0 = time.perf_counter()
    reply: queue.Queue = queue.Queue()
    _jobs.put((int(hwnd), reply))
    STATS["calls"] += 1
    try:
        status, els = reply.get(timeout=TIMEOUT_S)
    except queue.Empty:
        STATS["timeouts"] += 1
        return []
    finally:
        STATS["last_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    if status != "ok":
        STATS["errors"] += 1
        return []
    q = (query or "").replace(" ", "").lower()
    if q:
        els = [e for e in els
               if q in "".join(str(e.get(k) or "") for k in ("label", "value", "description")).replace(" ", "").lower()]
    return els[:max_elements]
