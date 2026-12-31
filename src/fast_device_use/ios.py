"""iPhone(케이블)·iOS 시뮬레이터 백엔드. 폰 안에서 도는 WebDriverAgent(WDA)에 HTTP 로 명령을 보낸다.

좌표는 화면 포인트다(iPhone 18 Pro 는 402×874). 화면 이미지는 픽셀이라 observe 의 scale 이 3 안팎이 된다.

- 실기: 로컬 포트를 열지 않는다. 연결마다 macOS 의 usbmuxd 소켓(/var/run/usbmuxd)에 Connect 를 보내 케이블로
  폰의 127.0.0.1:8100(명령)·9100(화면)에 바로 붙는다. iproxy 같은 추가 도구가 필요 없다. Wi-Fi 로 붙은 기기는 쓰지 않는다.
- 시뮬레이터: WDA 가 Mac 의 127.0.0.1:<포트>에서 듣는다.
- WDA 는 USE_IP=127.0.0.1 로 띄워 폰의 Wi-Fi 주소에서 듣지 않게 한다(ios_setup.start). WDA 기본값은 모든 주소다.
- 준비(내려받기·빌드·실행)는 ios_setup 이 한다. 여기는 실행 중인 WDA 를 찾아 쓰기만 한다.

driver 가 '창'처럼 다룰 수 있도록 기기 하나를 창 사전 하나로 돌려준다(Android 와 같은 모양, platform="ios").
"""
from __future__ import annotations

import atexit
import base64
import copy
import http.client
import io
import json
import os
import plistlib
import re
import socket
import struct
import threading
import time
from collections import deque
from pathlib import Path

HOME = Path(os.environ.get("FAST_DEVICE_USE_IOS_HOME") or Path.home() / ".fast-device-use" / "ios")
REGISTRY = HOME / "targets.json"  # ios_setup.start 가 쓴다: udid → {kind, port, mjpeg, started}
USBMUXD = os.environ.get("FAST_DEVICE_USE_USBMUXD", "/var/run/usbmuxd")
CACHE_S = float(os.environ.get("FAST_DEVICE_USE_IOS_CACHE_S", "2"))
STATUS_TIMEOUT_S = 1.5
CALL_TIMEOUT_S = 30.0
MJPEG_FPS = int(os.environ.get("FAST_DEVICE_USE_IOS_FPS", "30"))
MJPEG_QUALITY = int(os.environ.get("FAST_DEVICE_USE_IOS_JPEG_QUALITY", "60"))
MAX_DIM = int(os.environ.get("FAST_DEVICE_USE_MAX_DIM", "1280"))  # observe.MAX_DIM 과 같은 값(순환 import 를 피한다)
# /source 는 기본 속성까지 다 읽으면 시뮬레이터에서 5.5초, 이 넷을 빼면 0.5초다(2026-12-30 측정).
SOURCE_PATH = "/source?format=json&excluded_attributes=visible,accessible,enabled,index"
SKIP_TYPES = {"Application", "Window", "Keyboard", "Key"}  # 이름이 있어도 누를 대상이 아니거나 너무 넓다
# iOS 에는 '뒤로' 키가 없다. back 은 화면 왼쪽 끝에서 밀기로 대신한다(대부분의 앱이 뒤로 가기로 받는다).
KEYS = {"return": "\n", "enter": "\n", "tab": "\t", "delete": "\b", "backspace": "\b", "space": " "}
BUTTONS = {"home": "home", "volumeup": "volumeUp", "volumedown": "volumeDown"}
SECURE = "XCUIElementTypeSecureTextField"

# 찾는 요소만 WDA 에 묻는다(predicate string). 0: 끔(전체 /source), 1: 켬, check: 두 방식을 모두 읽어 다르면 /source 를 쓰고
# FIND_LOG 에 남긴다.
# 2026-12-31 실기(설정 앱 메뉴·검색, mjpeg 3회씩)에서 FIND·TYPE_FAST·BACK_TAP·PREFETCH_NO_APPINFO 를 모두 켠 판이 끈 판보다
# 성공 수가 같거나 많고 느려진 단계가 없어 기본으로 켠다(back 2.44초 → 1.67초). 끄려면 각 변수를 0 으로 둔다.
FIND = os.environ.get("FAST_DEVICE_USE_IOS_FIND", "1").strip().lower()
# 입력 확인을 /element/active 한 번으로 줄인다(type_text).
TYPE_FAST = os.environ.get("FAST_DEVICE_USE_IOS_TYPE_FAST", "1") != "0"
# 뒤로 가기를 가장자리 끌기 대신 내비게이션 바의 뒤로 단추 누르기로 한다. 실기(iOS 18.7, 설정 > 일반)에서 뒤로 단추의
# name 은 BackButton 이 아니라 이전 화면 제목이었고 자리는 x 0, y 40, 60x44 였다. 그래서 이름이 아니라 자리로 가린다:
# 내비게이션 바 단추 가운데 왼쪽 끝에 붙은 것이 정확히 하나이고, 화면 왼쪽 위에 있고, 눌리는 상태일 때만. 기본은 켬.
BACK_TAP = os.environ.get("FAST_DEVICE_USE_IOS_BACK_TAP", "1") != "0"
BACK_CHAIN = "**/XCUIElementTypeNavigationBar/XCUIElementTypeButton"
BACK_EDGE = 1.0   # 왼쪽 끝에 붙었다고 보는 x 상한(포인트)
RICH = FIND not in ("", "0") or TYPE_FAST or BACK_TAP
RICH_ATTRS = "type,label,rect,attribute/name,attribute/value"


class IosError(RuntimeError):
    pass


def short(udid: str) -> str:
    return f"{udid[:4]}…{udid[-4:]}" if len(udid) > 12 else udid


# ---- usbmuxd ---------------------------------------------------------------------
# 형식: 16바이트 머리(길이, 판 1, 종류 8=plist, 번호, 모두 little-endian) + plist. Connect 가 성공하면
# 그 소켓이 폰의 TCP 포트에 그대로 이어진다(포트 번호만 network byte order).

def _mux_open(timeout: float) -> socket.socket:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(USBMUXD)
    except OSError as e:
        s.close()
        raise IosError(f"usbmuxd 에 연결하지 못했습니다({USBMUXD}): {e}") from e
    return s


def _mux_send(s: socket.socket, msg: dict, tag: int = 1) -> None:
    body = plistlib.dumps({"ClientVersionString": "fast-device-use", "ProgName": "fast-device-use", **msg})
    s.sendall(struct.pack("<IIII", 16 + len(body), 1, 8, tag) + body)


def _recv_exact(s: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = s.recv(n - len(buf))
        if not chunk:
            raise IosError("usbmuxd 가 응답 중에 연결을 끊었습니다")
        buf += chunk
    return buf


def _mux_recv(s: socket.socket) -> dict:
    length, _, _, _ = struct.unpack("<IIII", _recv_exact(s, 16))
    return plistlib.loads(_recv_exact(s, length - 16))


def _mux_ask(msg: dict, timeout: float) -> dict:
    s = _mux_open(timeout)
    try:
        _mux_send(s, msg)
        return _mux_recv(s)
    except OSError as e:
        raise IosError(f"usbmuxd 응답을 받지 못했습니다: {e}") from e
    finally:
        s.close()


def usb_devices(timeout: float = 2.0) -> list[dict]:
    """케이블로 연결된 기기 [{udid, device_id}]. Wi-Fi(Network)로 보이는 기기는 뺀다."""
    if not os.path.exists(USBMUXD):
        return []
    out = []
    for d in _mux_ask({"MessageType": "ListDevices"}, timeout).get("DeviceList", []):
        p = d.get("Properties", {})
        if p.get("ConnectionType") == "USB" and p.get("SerialNumber"):
            out.append({"udid": str(p["SerialNumber"]), "device_id": int(d.get("DeviceID", 0))})
    return out


def paired(udid: str, timeout: float = 2.0) -> bool:
    """이 Mac 을 '신뢰'한 기기면 True(usbmuxd 에 페어링 기록이 있다)."""
    return "PairRecordData" in _mux_ask({"MessageType": "ReadPairRecord", "PairRecordID": udid}, timeout)


def usb_connect(udid: str, port: int, timeout: float = 5.0) -> socket.socket:
    """케이블로 폰의 127.0.0.1:port 에 붙은 소켓."""
    dev = next((d for d in usb_devices(timeout) if d["udid"] == udid), None)
    if dev is None:
        raise IosError("iPhone 이 케이블로 연결되어 있지 않습니다. 케이블을 꽂고 잠금을 푸십시오.")
    s = _mux_open(timeout)
    try:
        _mux_send(s, {"MessageType": "Connect", "DeviceID": dev["device_id"], "PortNumber": socket.htons(port)})
        reply = _mux_recv(s)
    except BaseException:
        s.close()
        raise
    if reply.get("Number") != 0:
        s.close()
        raise IosError(f"폰의 {port} 포트에 연결하지 못했습니다(usbmuxd {reply.get('Number')}). "
                       "WDA 가 실행 중인지 확인하십시오: fast-device-use ios start")
    return s


# ---- 대상(실행 중인 WDA) ----------------------------------------------------------

def read_registry() -> dict[str, dict]:
    try:
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict) and v.get("kind") in ("sim", "usb")}


def write_registry(data: dict[str, dict]) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(REGISTRY)
    invalidate()


def open_socket(target: dict, port: int, timeout: float) -> socket.socket:
    if target["kind"] == "sim":
        s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return s
    s = usb_connect(target["udid"], port, timeout)
    s.settimeout(timeout)
    return s


class _Conn(http.client.HTTPConnection):
    def __init__(self, target: dict, timeout: float):
        super().__init__("127.0.0.1", target["port"], timeout=timeout)
        self.target = target

    def connect(self) -> None:
        self.sock = open_socket(self.target, self.target["port"], self.timeout)


def _peer_closed(sock: socket.socket) -> bool:
    """열어 둔 연결을 상대가 이미 닫았으면 True. 읽을 것이 없으면 기다리지 않고 False."""
    import select
    try:
        if not select.select([sock], [], [], 0)[0]:
            return False
        return sock.recv(1, socket.MSG_PEEK) == b""
    except (OSError, ValueError):
        return True


# 화면을 바꿀 수 있는 WDA 요청(요소 찾기 말고 모든 POST)을 보낸 마지막 시각. 미리 읽은 요소는 이 시각 뒤에 버린다.
_TOUCHED: dict[str, float] = {}
_READ_ONLY_POST = re.compile(r"/elements?$")


class Wda:
    """WDA 하나와의 연결. 연결을 열어 두고 다시 쓴다(요청마다 usbmuxd 연결을 새로 맺지 않도록)."""

    def __init__(self, target: dict):
        self.target = target
        self.lock = threading.RLock()
        self.conn: _Conn | None = None
        self.session: str | None = None
        self.screen: dict | None = None  # /wda/screen: {screenSize: {width, height}, scale}

    def close(self) -> None:
        with self.lock:
            if self.conn is not None:
                self.conn.close()
            self.conn = None

    def _raw(self, method: str, path: str, body, timeout: float) -> dict:
        data = None if body is None else json.dumps(body).encode()
        for attempt in (0, 1):
            if self.conn is None:
                self.conn = _Conn(self.target, timeout)
            self.conn.timeout = timeout
            if self.conn.sock is not None and _peer_closed(self.conn.sock):
                self.conn.close()  # 상대가 닫은 연결에 보내면 '보냈는데 답이 없음'이 되어 다시 보낼 수 없다
            if self.conn.sock is not None:
                self.conn.sock.settimeout(timeout)
            sent = False
            try:
                if self.conn.sock is None:
                    self.conn.connect()
                self.conn.request(method, path, body=data, headers={"Content-Type": "application/json"})
                sent = True
                raw = self.conn.getresponse().read()
            except (OSError, http.client.HTTPException, IosError) as e:
                self.close()
                # 열어 둔 연결이 낡아 보내기 전에 끊겼거나 읽기 요청이면 한 번만 다시 보낸다.
                # 누르기·입력은 이미 전달되었을 수 있으므로 다시 보내지 않는다(두 번 누르지 않게).
                if attempt == 0 and (not sent or method == "GET") and not isinstance(e, IosError):
                    continue
                invalidate()
                if isinstance(e, IosError):
                    raise
                raise IosError(f"WDA 와 통신하지 못했습니다({type(e).__name__}: {str(e)[:120]}). "
                               "폰 잠금이 풀려 있는지, WDA 가 실행 중인지 확인하십시오: fast-device-use ios check") from e
            try:
                return json.loads(raw or b"{}")
            except ValueError as e:
                raise IosError(f"WDA 응답을 읽지 못했습니다: {raw[:120]!r}") from e
        raise AssertionError("unreachable")

    def call(self, method: str, path: str, body=None, *, session: bool = False, timeout: float = CALL_TIMEOUT_S):
        touch = method == "POST" and not _READ_ONLY_POST.search(path)
        if touch:
            _TOUCHED[self.target.get("udid", "")] = time.perf_counter()
        try:
            return self._call(method, path, body, session=session, timeout=timeout)
        finally:
            if touch:  # 보낸 시각과 끝난 시각을 모두 남긴다(미리 읽기가 그 사이에 시작했어도 버리게)
                _TOUCHED[self.target.get("udid", "")] = time.perf_counter()

    def _call(self, method: str, path: str, body=None, *, session: bool = False, timeout: float = CALL_TIMEOUT_S):
        with self.lock:
            for attempt in (0, 1):
                full = f"/session/{self.ensure_session()}{path}" if session else path
                v = self._raw(method, full, body, timeout).get("value")
                if isinstance(v, dict) and v.get("error"):
                    if session and attempt == 0 and v["error"] in ("invalid session id", "no such driver"):
                        self.session = None  # WDA 가 다시 떴거나 세션이 지워졌다
                        continue
                    raise IosError(f"WDA 오류: {v['error']}: {str(v.get('message', ''))[:200]}")
                return v
        raise AssertionError("unreachable")

    def ensure_session(self) -> str:
        with self.lock:
            if self.session:
                return self.session
            # 조작마다 앱이 잠잠해질 때까지 기다리지 않는다(기본값이면 누르기 한 번에 1초 가까이 걸린다).
            # 화면이 멈췄는지는 relay 가 판정한다.
            caps = {"shouldWaitForQuiescence": False, "waitForIdleTimeout": 0, "shouldUseCompactResponses": True}
            d = self._raw("POST", "/session", {"capabilities": {"alwaysMatch": caps}}, CALL_TIMEOUT_S)
            sid = d.get("sessionId") or (d.get("value") or {}).get("sessionId")
            if not sid:
                raise IosError(f"WDA 세션을 만들지 못했습니다: {str(d)[:200]}")
            self.session = sid
            self._raw("POST", f"/session/{sid}/appium/settings", {"settings": {
                "waitForIdleTimeout": 0, "animationCoolOffTimeout": 0,
                "mjpegServerFramerate": MJPEG_FPS, "mjpegServerScreenshotQuality": MJPEG_QUALITY,
                "mjpegScalingFactor": mjpeg_scale(self.screen_info())}}, CALL_TIMEOUT_S)
            if RICH:
                # 요소를 돌려주는 응답(찾기, /element/active)에 속성을 함께 싣는다. 속성마다 따로 묻지 않아도 된다.
                # WebDriverAgentLib/Routing/FBResponsePayload.m FBDictionaryResponseWithElement
                self._raw("POST", f"/session/{sid}/appium/settings", {"settings": {
                    "shouldUseCompactResponses": False, "elementResponseAttributes": RICH_ATTRS}}, CALL_TIMEOUT_S)
            return sid

    def os_major(self) -> int:
        """iOS 주 판 번호. 읽지 못하면 0."""
        if getattr(self, "_os", None) is None:
            st = status(self.target) or {}
            try:
                self._os = int(str((st.get("os") or {}).get("version") or "0").split(".")[0])
            except ValueError:
                self._os = 0
        return self._os

    def app_info(self) -> str:
        """앞에 있는 앱의 번들 ID(약 0.2초)."""
        v = self.call("GET", "/wda/activeAppInfo") or {}
        return str(v.get("bundleId") or "") if isinstance(v, dict) else ""

    def screen_info(self) -> dict:
        with self.lock:  # 연결 하나를 relay 스레드와 조작 스레드가 함께 쓴다
            return self._screen_info()

    def _screen_info(self) -> dict:
        if self.screen is None:
            v = self._raw("GET", "/wda/screen", None, CALL_TIMEOUT_S).get("value")
            if not isinstance(v, dict) or not v.get("screenSize"):
                raise IosError(f"화면 크기를 읽지 못했습니다: {str(v)[:120]}")
            self.screen = v
        return self.screen


_LOCK = threading.Lock()
_CLIENTS: dict[str, Wda] = {}
_CACHE: dict = {"at": float("-inf"), "devices": [], "gen": 0}
_IDS: dict[str, int] = {}  # udid → window_id. -1000 아래를 쓴다(Android 는 -1 부터 내려간다)


def invalidate() -> None:
    with _LOCK:
        _CACHE["at"] = float("-inf")
        _CACHE["gen"] += 1


def reset_cache() -> None:
    """시험용."""
    with _LOCK:
        _CACHE.update(at=float("-inf"), devices=[])
        _IDS.clear()
        _EL_CACHE.clear()
        _LAST_ROOT.clear()
        _PF_STATUS.clear()
        clients = list(_CLIENTS.values())
        _CLIENTS.clear()
    for c in clients:
        c.close()


def _window_id(udid: str) -> int:
    with _LOCK:
        if udid not in _IDS:
            _IDS[udid] = -(1000 + len(_IDS) + 1)
        return _IDS[udid]


def client(udid: str) -> Wda:
    t = read_registry().get(udid)
    if t is None:
        raise IosError("이 기기에는 실행 중인 WDA 가 없습니다. 먼저 fast-device-use ios start 를 실행하십시오.")
    t = {**t, "udid": udid}
    with _LOCK:
        c = _CLIENTS.get(udid)
        if c is None or c.target != t:
            if c is not None:
                c.close()
            c = _CLIENTS[udid] = Wda(t)
        return c


def close_all() -> None:
    with _LOCK:
        clients = list(_CLIENTS.values())
        _CLIENTS.clear()
    for c in clients:
        c.close()


atexit.register(close_all)


def status(target: dict, timeout: float = STATUS_TIMEOUT_S) -> dict | None:
    """WDA /status. 응답이 없으면 None. 열어 둔 조작 연결을 막지 않도록 따로 묻는다."""
    try:
        c = _Conn(target, timeout)
        try:
            c.request("GET", "/status")
            d = json.loads(c.getresponse().read())
        finally:
            c.close()
    except (OSError, http.client.HTTPException, IosError, ValueError):
        return None
    v = d.get("value") or {}
    return v if v.get("ready") else None


def list_devices(fresh: bool = False) -> list[dict]:
    """WDA 가 응답하는 기기를 창 사전으로 돌려준다. CACHE_S 초 안에 다시 부르면 담아 둔 목록을 준다."""
    with _LOCK:
        if not fresh and time.monotonic() - _CACHE["at"] < CACHE_S:
            return copy.deepcopy(_CACHE["devices"])
        gen = _CACHE["gen"]
    out = []
    usb = None
    for i, (udid, t) in enumerate(sorted(read_registry().items())):
        if t["kind"] == "usb":
            if usb is None:
                try:
                    usb = {d["udid"] for d in usb_devices()}
                except IosError:
                    usb = set()
            if udid not in usb:
                continue  # 케이블이 빠졌다
        if status({**t, "udid": udid}) is None:
            continue
        try:
            info = client(udid).screen_info()
        except IosError:
            continue
        size = info["screenSize"]
        out.append({"window_id": _window_id(udid), "pid": 0, "serial": udid, "platform": "ios",
                    "app_name": "iOS Simulator" if t["kind"] == "sim" else "iOS", "title": f"ios:{udid}",
                    "layer": 0, "z_index": 20_000 + i,
                    "bounds": {"x": 0.0, "y": 0.0, "width": float(size["width"]), "height": float(size["height"])}})
    with _LOCK:
        if _CACHE["gen"] == gen:
            _CACHE.update(at=time.monotonic(), devices=out)
    return copy.deepcopy(out)


# ---- 화면 ---------------------------------------------------------------------------

def frame_size(screen: dict, max_dim: int | None = MAX_DIM) -> tuple[int, int]:
    """화면 이미지 크기(픽셀). 단발 캡처와 relay 가 같은 크기를 내야 바뀐 영역 비교가 맞는다."""
    size, scale = screen.get("screenSize") or {}, screen.get("scale") or 3
    w, h = round(size.get("width", 0) * scale), round(size.get("height", 0) * scale)
    if max_dim and max(w, h) > max_dim:
        r = max_dim / max(w, h)
        w, h = max(1, round(w * r)), max(1, round(h * r))
    return w, h


def mjpeg_scale(screen: dict) -> int:
    """MJPEG 축소 비율(%). 목표 크기보다 조금 크게 받아 relay 가 정확한 크기로 줄인다."""
    size, scale = screen.get("screenSize") or {}, screen.get("scale") or 3
    full = max(size.get("width", 0), size.get("height", 0)) * scale
    if not full:
        return 50
    return max(1, min(100, int(MAX_DIM / full * 100) + 2))


def screenshot(udid: str, out, max_dim: int | None = None) -> None:
    from PIL import Image
    c = client(udid)
    png = base64.b64decode(c.call("GET", "/screenshot"))
    want = frame_size(c.screen_info(), max_dim or MAX_DIM)
    with Image.open(io.BytesIO(png)) as img:
        if img.size != want:
            buf = io.BytesIO()
            img.convert("RGB").resize(want, Image.LANCZOS).save(buf, "PNG", compress_level=1)
            png = buf.getvalue()
    if isinstance(out, io.BytesIO):
        out.write(png)
    else:
        with open(out, "wb") as f:
            f.write(png)


def parse_source(tree: dict) -> list[dict]:
    """WDA /source(json) → driver.window_elements 와 같은 모양의 요소 목록. 비밀번호 칸의 값은 읽지 않는다."""
    out = []
    stack = [tree]
    while stack:
        n = stack.pop()
        stack.extend(reversed(n.get("children") or []))
        kind = str(n.get("type") or "").removeprefix("XCUIElementType")
        label = str(n.get("label") or "").replace("\xa0", " ").strip()
        name = str(n.get("name") or "").replace("\xa0", " ").strip()
        value = n.get("value")
        value = "" if value is None or kind == "SecureTextField" else str(value).replace("\xa0", " ").strip()
        r = n.get("rect") or {}
        if kind in SKIP_TYPES or (kind == "Other" and not label) or not (label or name or value):
            continue
        if r.get("width", 0) <= 0 or r.get("height", 0) <= 0:
            continue
        el = {"role": kind, "label": label, "description": "" if name == label else name,
              "frame": {"x": r.get("x", 0), "y": r.get("y", 0), "w": r["width"], "h": r["height"]}}
        if value and value != label:
            el["value"] = value[:200]
        out.append(el)
    return out


# ---- 요소 미리 읽기 -------------------------------------------------------------------
# /source 는 실기에서 한 번에 0.6~1.0초다(iPhone XS Max, 2026-12-30). 화면이 멈춘 뒤 다음 동작을 위해 미리 읽어 두고,
# 그 뒤 relay 가 바뀐 프레임을 하나도 받지 않았고 조작도 없었을 때만 다시 쓴다. 바뀌었으면 새로 읽는다.
# 홈 화면과 iOS 27 이상 실기에서는 미리 읽지 않는다(홈 화면에서 /source 를 부르면 WDA 가 끝나는 문제, WDA #1266).
PREFETCH = os.environ.get("FAST_DEVICE_USE_IOS_PREFETCH", "1") != "0"
# 첫 조작 묶음에서는 relay 가 끝난 시각을 시작 시각으로 적는다. 켜면 그 경우 WDA 에 실제로 조작을 보낸 시각을 쓴다.
TOUCH_CLOCK = os.environ.get("FAST_DEVICE_USE_IOS_TOUCH_CLOCK", "1") != "0"
HOME_BUNDLES = {"com.apple.springboard"}
# 미리 읽기 전에 앞 앱을 묻는 호출(/wda/activeAppInfo, 약 0.2초)은 홈 화면에서 /source 를 부르지 않으려고 둔 것이다.
# 그 문제(WDA #1266)는 iOS 27 이상에서만 보고되었고, iOS 18.7 실기는 홈 화면에서 /source 로 앱을 열었다(docs/IOS.md).
# 켜면 iOS 판을 알고 27 미만일 때만 그 호출을 건너뛴다. 판을 모르면(0) 건너뛰지 않는다. 기본은 켬.
PREFETCH_NO_APPINFO = os.environ.get("FAST_DEVICE_USE_IOS_PREFETCH_NO_APPINFO", "1") != "0"
_EL_CACHE: dict[str, dict] = {}     # udid → {"els", "seq", "at"}
_LAST_ROOT: dict[str, str] = {}     # udid → 마지막으로 읽은 트리의 앱 이름(홈 화면 판정)
_PREFETCHING: dict[str, threading.Thread] = {}
_PF_STATUS: dict[str, str] = {}     # udid → 마지막 미리 읽기의 결과(담음, 건너뜀 이유)
CACHE_LOG: dict[str, deque] = {}    # udid → elements() 마다 적중·폐기 이유(측정용, 화면 내용 없음)


def _log(udid: str, **kw) -> None:
    CACHE_LOG.setdefault(udid, deque(maxlen=64)).append(kw)


def _read_elements(udid: str, c: Wda | None = None) -> list[dict]:
    tree = (c or client(udid)).call("GET", SOURCE_PATH, timeout=20) or {}
    _LAST_ROOT[udid] = str(tree.get("name") or tree.get("label") or "")
    return parse_source(tree)


def _relay_state(udid: str) -> tuple[int, float] | None:
    """(relay 가 받은 바뀐 프레임 수, 마지막 조작이 끝난 시각). relay 가 돌지 않으면 None."""
    from fast_device_use import relay
    win = {"serial": udid, "platform": "ios"}
    r = relay.get(win)
    if r is None:
        return None
    start, end = relay.action_times(win)
    if not TOUCH_CLOCK:
        return r.seq, end
    # 이 프로세스의 첫 조작 묶음은 시작과 동시에 '끝' 시각도 찍힌다(relay.begin_action). 아직 끝난 단계가 없는데도 미리
    # 읽은 요소가 버려지므로, 그때는 WDA 로 실제 보낸 조작 시각만 본다. 단계 중간의 조작은 _TOUCHED 가 잡는다.
    if start == end:
        end = float("-inf")
    return r.seq, max(end, _TOUCHED.get(udid, float("-inf")))



# ---- 찾는 요소만 묻기 -----------------------------------------------------------------
# /source 는 화면 전체를 JSON 으로 만들어 보낸다. 누를 요소 하나를 찾을 때는 이름이 맞는 요소만 묻는다.
# 술어는 지금 방식(driver_mac.window_elements: label+description 에서 공백을 빼고 소문자로 비교)이 고르는 요소를
# 모두 담도록 넓게 만들고(공백 무시, 대소문자 무시, label 과 name 경계를 넘는 일치 포함), 받은 뒤 같은 규칙으로 다시 거른다.
# 가장 짧은 이름이 둘 이상이면 WDA 가 준 순서와 /source 순서가 같다는 보장이 없으므로 /source 로 돌아간다.
FIND_LOG: dict[str, list] = {}   # udid → check 모드에서 두 방식이 달랐던 경우(측정용)
_FIND_MAX = 24                  # 이보다 긴 이름은 술어가 길어지므로 /source 로 찾는다
_WS = "[ \u00a0]*"
_UNSAFE = set('"\\[]^\n\r\t')   # 술어 문자열이나 정규식 문자 집합 안에서 그대로 쓸 수 없는 글자


def _rx(text: str) -> str:
    """글자 사이 공백을 무시하는 ICU 정규식 조각. 영문·숫자·한글은 그대로, 나머지는 [c] 로 감싼다."""
    return _WS.join(c if c.isalnum() else f"[{c}]" for c in text)


def find_predicate(query: str) -> str | None:
    """query 를 담은 요소를 찾는 술어. 술어로 나타낼 수 없으면 None(부른 쪽이 /source 로 찾는다)."""
    q = query.replace("\xa0", " ").replace(" ", "")
    if not q or len(q) > _FIND_MAX or any(c in _UNSAFE for c in q):
        return None
    whole = f'"(?is).*{_rx(q)}.*"'
    parts = [f"label MATCHES {whole}", f"name MATCHES {whole}"]
    for k in range(1, len(q)):  # label 끝과 name 앞에 걸친 일치("label+description" 로 이어 붙여 비교하므로)
        parts.append(f'(label MATCHES "(?is).*{_rx(q[:k])}{_WS}" AND name MATCHES "(?is){_WS}{_rx(q[k:])}.*")')
    return " OR ".join(parts)


def _hay(el: dict) -> str:
    return (el["label"] + el["description"]).replace(" ", "").lower()


def _rank_key(el: dict) -> int:
    """actions.match_element 가 쓰는 길이(label, value, description 을 이어 공백을 뺀 것)."""
    return len((el["label"] + (el.get("value") or "") + el["description"]).replace(" ", "").lower())


def _order_safe(els: list[dict]) -> bool:
    """역할을 주든 안 주든 가장 짧은 후보가 하나뿐인지. 둘 이상이면 고르는 요소가 순서에 달려 있다."""
    groups: dict = {None: els}
    for e in els:
        groups.setdefault(e["role"], []).append(e)
    for g in groups.values():
        m = min(_rank_key(e) for e in g)
        if sum(1 for e in g if _rank_key(e) == m) > 1:
            return False
    return True


def find_query(udid: str, query: str) -> list[dict] | None:
    """query 를 담은 요소만 WDA 에 물어 /source 와 같은 모양으로 돌려준다. 지금 방식과 다를 수 있으면 None."""
    pred = find_predicate(query)
    if pred is None:
        return None
    found = client(udid).call("POST", "/elements", {"using": "predicate string", "value": pred}, session=True, timeout=20)
    if not isinstance(found, list):
        return None
    kids = []
    for d in found:
        if not isinstance(d, dict) or "rect" not in d or "type" not in d:
            return None  # 속성이 실리지 않았다(compact 응답). 요소마다 다시 묻지 않고 /source 로 찾는다
        kids.append({"type": d.get("type"), "label": d.get("label"), "name": d.get("attribute/name"),
                     "value": d.get("attribute/value"), "rect": d.get("rect") or {}})
    q = query.replace(" ", "").lower()
    els = [e for e in parse_source({"type": "XCUIElementTypeOther", "children": kids}) if q in _hay(e)]
    if not els or not _order_safe(els):
        return None
    return els


def _same(a: list[dict], b: list[dict]) -> bool:
    key = lambda e: json.dumps(e, sort_keys=True, ensure_ascii=False)  # noqa: E731
    return sorted(map(key, a)) == sorted(map(key, b))


def elements(udid: str, query: str | None = None) -> list[dict]:
    """화면 요소. iOS 27 실기의 홈 화면처럼 WDA 가 트리를 읽다 멈추면 빈 목록(부른 쪽이 OCR 로 찾는다).

    미리 읽어 둔 요소가 있고 그 뒤 화면이 바뀌지 않았으면 그것을 준다(prefetch_elements).
    """
    t0 = time.perf_counter()
    th = _PREFETCHING.get(udid)
    waited = 0.0
    if th is not None and th.is_alive():
        th.join(timeout=20)  # 이미 읽는 중이면 같은 것을 또 읽지 않는다
        waited = time.perf_counter() - t0
    hit = _EL_CACHE.get(udid)
    st = _relay_state(udid)
    info: dict = {"wait_s": round(waited, 3)}
    if st is None:
        why = "no_relay"
    elif not hit:
        why = "none:" + _PF_STATUS.get(udid, "not_called")
    elif st[1] >= hit["at"]:
        why = "action"   # 조작 뒤에는 언제나 새로 읽는다
    elif st[0] == hit["seq"]:
        why = "hit"
    else:
        why = "seq"      # 미리 읽은 뒤 화면이 바뀌었다
    if why == "hit":
        _log(udid, r=why, **info)
        return copy.deepcopy(hit["els"])
    _EL_CACHE.pop(udid, None)
    if query and FIND not in ("", "0"):
        try:
            got = find_query(udid, query)
        except IosError:
            got = None
        if got is not None and FIND != "check":
            _log(udid, r=why, find=len(got), **info)
            return got
        if got is not None:  # check: 지금 방식으로도 읽어 비교하고, 다르면 지금 방식 결과를 쓴다
            try:
                full = _read_elements(udid)
            except IosError:
                return []
            q = query.replace(" ", "").lower()
            ref = [e for e in full if q in _hay(e)]
            if not _same(got, ref):
                FIND_LOG.setdefault(udid, []).append({"query_len": len(q), "find": len(got), "source": len(ref)})
            return full
    t1 = time.perf_counter()
    try:
        return _read_elements(udid)
    except IosError:
        return []
    finally:
        _log(udid, r=why, read_s=round(time.perf_counter() - t1, 3), **info)


def prefetch_ok(udid: str) -> bool:
    if not PREFETCH:
        return False
    t = read_registry().get(udid) or {}
    c = client(udid)
    if t.get("kind") == "usb" and c.os_major() >= 27:
        return False
    root = _LAST_ROOT.get(udid, "")
    return root not in ("SpringBoard", "홈 화면", "Home screen")


def prefetch_elements(udid: str) -> None:
    """화면이 멈춘 뒤 불린다. 요소를 따로 읽어 두고, 읽는 동안 화면이 바뀌지 않았을 때만 담아 둔다."""
    st = _relay_state(udid)
    if st is None:
        _PF_STATUS[udid] = "no_relay"
        return
    if not prefetch_ok(udid):
        _PF_STATUS[udid] = "not_ok"
        return
    old = _PREFETCHING.get(udid)
    if old is not None and old.is_alive():
        _PF_STATUS[udid] = "busy"
        return
    seq0, at = st[0], time.perf_counter()
    _EL_CACHE.pop(udid, None)
    _PF_STATUS[udid] = "reading"

    def run():
        try:
            c = client(udid)
            skip = PREFETCH_NO_APPINFO and 0 < c.os_major() < 27
            info = "" if skip else c.app_info()
            if info in HOME_BUNDLES:
                _LAST_ROOT[udid] = "SpringBoard"
                _PF_STATUS[udid] = "home"
                return
            els = _read_elements(udid)
        except IosError:
            _PF_STATUS[udid] = "error"
            return
        now = _relay_state(udid)
        if not now or now[1] >= at:
            _PF_STATUS[udid] = "action_while_reading"
        elif now[0] != seq0:
            _PF_STATUS[udid] = "changed_while_reading"
        else:
            _EL_CACHE[udid] = {"els": els, "seq": seq0, "at": at}
            _PF_STATUS[udid] = "stored"
    th = threading.Thread(target=run, name=f"ios-prefetch-{short(udid)}", daemon=True)
    _PREFETCHING[udid] = th
    th.start()


# ---- 조작 -----------------------------------------------------------------------------

def _pointer(steps: list[dict]) -> dict:
    return {"actions": [{"type": "pointer", "id": "finger1", "parameters": {"pointerType": "touch"},
                         "actions": steps}]}


def tap(udid: str, x: float, y: float) -> None:
    # W3C actions 가 /wda/tap 보다 빠르다(시뮬레이터 중앙값 0.41초 대 0.52초, 2026-12-30)
    client(udid).call("POST", "/actions", _pointer([
        {"type": "pointerMove", "duration": 0, "x": round(x), "y": round(y)},
        {"type": "pointerDown"}, {"type": "pause", "duration": 40}, {"type": "pointerUp"}]), session=True)


# 밀기 끝에서 손을 떼기 전에 멈춘다. 움직이던 채 떼면 목록이 관성으로 더 가서(실기에서 2초 넘게) 거리가 매번 다르고
# 멈춘 화면 판정이 상한까지 기다린다. 멈췄다 떼면 iOS 는 속도를 0 으로 보고 관성을 주지 않는다.
SWIPE_HOLD_MS = int(os.environ.get("FAST_DEVICE_USE_IOS_SWIPE_HOLD_MS", "150"))


def swipe(udid: str, x0: float, y0: float, x1: float, y1: float, ms: int = 200, hold_ms: int | None = None) -> None:
    hold = SWIPE_HOLD_MS if hold_ms is None else hold_ms
    steps = [{"type": "pointerMove", "duration": 0, "x": round(x0), "y": round(y0)},
             {"type": "pointerDown"},
             {"type": "pointerMove", "duration": int(ms), "x": round(x1), "y": round(y1)}]
    if hold > 0:
        steps.append({"type": "pause", "duration": int(hold)})
    client(udid).call("POST", "/actions", _pointer([*steps, {"type": "pointerUp"}]), session=True)


def focused(udid: str) -> dict | None:
    """커서가 있는 입력란 {type, value}. 비밀번호 칸이면 value 는 None. 입력란이 없거나 읽지 못하면 None."""
    return _focused(udid)[1]


def _focused(udid: str) -> tuple[str | None, dict | None]:
    """(요소 ID, focused() 와 같은 값). TYPE_FAST 이고 응답에 속성이 실려 있으면 /element/active 한 번으로 끝낸다."""
    c = client(udid)
    try:
        el = c.call("GET", "/element/active", session=True, timeout=10) or {}
        eid = el.get("ELEMENT") or el.get("element-6066-11e4-a52e-4f735466cecf")
        if not eid:
            return None, None
        if TYPE_FAST and el.get("type"):
            kind = str(el["type"])
            if kind == SECURE:
                return eid, {"type": kind, "value": None}  # 실린 값은 쓰지 않는다
            if "attribute/value" in el:
                value = el["attribute/value"]
                return eid, {"type": kind, "value": "" if value is None else str(value)}
        kind = str(c.call("GET", f"/element/{eid}/attribute/type", session=True, timeout=10) or "")
        if kind == SECURE:
            return eid, {"type": kind, "value": None}
        value = c.call("GET", f"/element/{eid}/attribute/value", session=True, timeout=10)
    except IosError as e:
        if "no such element" in str(e):  # 커서가 있는 입력란이 없다
            return None, None
        raise
    return eid, {"type": kind, "value": "" if value is None else str(value)}


def _value_of(udid: str, eid: str, kind: str) -> dict | None:
    """입력한 뒤의 값. 입력 전에 찾은 그 입력란의 값만 한 번 읽는다(포커스를 다시 찾지 않는다)."""
    value = client(udid).call("GET", f"/element/{eid}/attribute/value", session=True, timeout=10)
    return {"type": kind, "value": "" if value is None else str(value)}


_TYPE_MISMATCH = ("입력한 글자가 입력란에 그대로 들어가지 않았습니다(자동 수정·자동 완성이 바꿨을 수 있습니다). "
                  "입력란을 지우고 다시 시도하십시오.")


def type_text(udid: str, text: str, seen=None) -> bool:
    """입력하고 입력란에 그대로 들어갔는지 확인한다. 확인할 수 없었으면 False, 다르게 들어갔으면 예외.

    비밀번호 칸(SecureTextField)에는 입력하지 않는다. 로그인은 사람이 직접 한다. seen 은 Android 용이라 쓰지 않는다.
    """
    try:
        eid, before = _focused(udid) if TYPE_FAST else (None, focused(udid))
    except IosError as e:  # 비밀번호 칸인지 확인하지 못했으면 입력하지 않는다
        raise IosError(f"입력란을 확인하지 못해 입력하지 않았습니다: {str(e)[:120]}") from e
    if before and before["type"] == SECURE:
        raise IosError("비밀번호 칸에는 입력하지 않습니다. 로그인은 사람이 직접 해야 합니다.")
    client(udid).call("POST", "/wda/keys", {"value": list(text)}, session=True, timeout=60)
    if before is None:
        return False
    want = text.casefold()
    for _ in range(3):
        try:
            after = _value_of(udid, eid, before["type"]) if eid else focused(udid)
        except IosError:  # 입력란이 사라졌거나 읽지 못했다: 확인하지 못한 것으로 둔다
            return False
        if after is None or after["value"] is None:
            return False
        if after["value"].replace("\xa0", " ").casefold().count(want) > before["value"].casefold().count(want):
            return True
        time.sleep(0.2)
    if after["value"].replace("\xa0", " ").strip("\u200e ").casefold() == want.strip():
        return False  # 선택된 글자를 같은 글자로 바꾼 경우. 값은 맞지만 새로 들어간 것인지는 가릴 수 없다
    raise IosError(_TYPE_MISMATCH)


def back_button(udid: str) -> tuple[float, float] | None:
    """내비게이션 바 뒤로 단추의 가운데. 왼쪽 끝에 붙은 단추가 정확히 하나이고, 화면 왼쪽 위에 있고, 눌리는 상태일 때만.

    시트나 경고창이 단추를 덮고 있으면 hittable 이 거짓이므로 누르지 않고 가장자리 끌기로 돌아간다.
    응답에 rect 가 없으면(compact) 단추마다 다시 묻지 않고 끌기로 돌아간다.
    """
    c = client(udid)
    found = c.call("POST", "/elements", {"using": "class chain", "value": BACK_CHAIN}, session=True, timeout=10)
    if not isinstance(found, list) or not all(isinstance(d, dict) and d.get("rect") for d in found):
        return None
    left = [d for d in found if 0 <= float(d["rect"].get("x", -1)) <= BACK_EDGE]
    if len(left) != 1:
        return None
    d, r = left[0], left[0]["rect"]
    eid = d.get("ELEMENT") or d.get("element-6066-11e4-a52e-4f735466cecf")
    size = c.screen_info()["screenSize"]
    w, h = r.get("width", 0), r.get("height", 0)
    if not eid or w <= 0 or h <= 0 or r["x"] + w / 2 > size["width"] * 0.35 \
            or r.get("y", -1) < 0 or r["y"] + h / 2 > size["height"] * 0.2:
        return None
    hit = c.call("GET", f"/element/{eid}/attribute/hittable", session=True, timeout=10)
    if str(hit).lower() not in ("true", "1"):
        return None
    return r["x"] + w / 2, r["y"] + h / 2


def press_key(udid: str, key: str) -> None:
    k = key.lower()
    c = client(udid)
    if k in BUTTONS:
        c.call("POST", "/wda/pressButton", {"name": BUTTONS[k]}, session=True)
    elif k in KEYS:
        c.call("POST", "/wda/keys", {"value": [KEYS[k]]}, session=True)
    elif k in ("back", "escape"):
        if BACK_TAP:
            try:
                pt = back_button(udid)
            except IosError:
                pt = None
            if pt:
                tap(udid, *pt)
                return
        size = c.screen_info()["screenSize"]
        # 실기(iOS 18.7)는 W3C 포인터로 만든 밀기를 가장자리 제스처로 받지 않는다. XCTest 의 끌기는 받는다.
        y = round(size["height"] * 0.45)
        c.call("POST", "/wda/dragfromtoforduration",
               {"fromX": 0, "fromY": y, "toX": round(size["width"] * 0.8), "toY": y, "duration": 0.05}, session=True)
    else:
        raise IosError(f"모르는 키: {key}. iPhone 은 {', '.join(sorted([*BUTTONS, *KEYS, 'back']))} 만 됩니다.")


# ---- relay: WDA MJPEG ---------------------------------------------------------------
# WDA 의 MJPEG 서버는 화면이 바뀌지 않아도 정해 둔 빈도로 JPEG 을 보낸다(FBMjpegServer). 그래서 relay 의 폴링 방식과
# 같은 규칙을 쓴다: 프레임마다 바뀌었는지 비교하고, 바뀐 뒤 QUIET_S 동안 같은 프레임이 이어지면 멈췄다고 본다.

LAG_S = float(os.environ.get("FAST_DEVICE_USE_IOS_LAG_S", "0.12"))  # 캡처→도착 지연(스크린샷·축소·전송)
QUIET_S = float(os.environ.get("FAST_DEVICE_USE_IOS_QUIET_S", "0.2"))
STALL_S = 3.0  # 이만큼 프레임이 오지 않으면 끊긴 것으로 본다
EDGE_COLS = int(os.environ.get("FAST_DEVICE_USE_IOS_EDGE_COLS", "3"))  # 1/4 흑백 기준(이미지 12픽셀, 약 8pt)
_RELAY_CLASS: list = []


def read_mjpeg(sock: socket.socket):
    """MJPEG(multipart) 흐름에서 JPEG 을 내놓는다. 흐름이 끝나면 멈춘다.

    처리가 받기보다 늦어 프레임이 쌓이면, 소켓에 와 있는 것을 다 읽은 뒤 가장 최근 것만 내놓는다
    (낡은 화면에 지금 시각이 붙지 않게).
    """
    sock.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
    buf = b""
    while True:
        chunk = sock.recv(1 << 17)
        eof = not chunk
        buf += chunk
        while not eof and _readable(sock) and len(buf) < 16 << 20:
            more = sock.recv(1 << 17)
            eof = not more
            buf += more
        latest = None
        while True:
            i = buf.find(b"Content-Length:")
            j = buf.find(b"\r\n\r\n", i) if i >= 0 else -1
            if i < 0 or j < 0:
                break
            n = int(buf[i + 15:buf.find(b"\r\n", i)].strip())
            if len(buf) < j + 4 + n:
                break
            latest, buf = buf[j + 4:j + 4 + n], buf[j + 4 + n:]
        if latest is not None:
            yield latest
        if eof:
            return
        if len(buf) > 32 << 20:
            raise IosError("MJPEG 흐름을 해석하지 못했습니다")


def _readable(sock: socket.socket) -> bool:
    import select
    try:
        return bool(select.select([sock], [], [], 0)[0])
    except (OSError, ValueError):
        return False


def stream_fps(udid: str, secs: float = 1.5) -> tuple[float, int]:
    """WDA 화면 흐름(MJPEG)을 secs 초 받아 (초당 장수, 받은 장수). ios check 가 쓴다. 받지 못하면 IosError."""
    c = client(udid)
    c.ensure_session()  # 빈도·크기 설정은 세션을 만들 때 넣는다
    s = open_socket(c.target, c.target.get("mjpeg") or 9100, STALL_S)
    arr: list[float] = []
    try:
        gen = read_mjpeg(s)
        next(gen)  # 연결 직후 한 장은 쌓여 있던 것일 수 있어 세지 않는다
        end = time.perf_counter() + secs
        for _ in gen:
            arr.append(time.perf_counter())
            if arr[-1] >= end:
                break
    except (OSError, StopIteration) as e:
        raise IosError(f"WDA 화면 흐름을 받지 못했습니다: {type(e).__name__}") from e
    finally:
        s.close()
    if len(arr) < 2:
        return 0.0, len(arr)
    return (len(arr) - 1) / (arr[-1] - arr[0]), len(arr)


# ---- 케이블 화면 영상(H.264, QuickTime 과 같은 CoreMediaIO·AVFoundation 경로) ----------------------
# 도우미 앱(native/ios_screen, FastDeviceUseiPhoneScreen.app)이 UDID 가 같은 iPhone 화면 장치만 열어, 바뀐 프레임만
# JPEG 으로 Unix 소켓에 보낸다. 카메라 권한이 이 앱에 있어야 한다. 기본값은 MJPEG 이다(WDA 만 있으면 되고 도우미 빌드와
# 카메라 권한이 필요 없다). FAST_DEVICE_USE_IOS_SCREEN=h264 로 고르며, 켜지 못하면 H264_RETRY_S 동안 MJPEG 로 받는다.
# relay 를 끄면(FAST_DEVICE_USE_RELAY=0) 조작마다 WDA 스크린샷 한 장을 찍는다. docs/IOS.md 「화면을 받는 방법」.
SCREEN = os.environ.get("FAST_DEVICE_USE_IOS_SCREEN", "mjpeg").strip().lower()  # mjpeg(기본) | h264
SCREEN_APP = Path(__file__).resolve().parents[2] / "native" / "bin" / "FastDeviceUseiPhoneScreen.app"
# 기본 1(2026-12-31 실기 켬/끔: 멈춘 화면 판정 0/21 → 21/21, 시간 같음). 1 이면 도우미가 relay 크기(frame_size)로 바로 Lanczos 축소하고 색 변환을 하지 않는다. 0 이면 0.3.0 방식
# (도우미가 1280 기준으로 줄여 sRGB 로 내보내고, 크기가 1화소 다르면 여기서 다시 줄여 JPEG 으로 다시 만든다).
H264_EXACT = os.environ.get("FAST_DEVICE_USE_IOS_H264_EXACT", "1") != "0"
H264_START_S = 15.0     # 도우미가 붙고 첫 장을 보내기까지의 상한
H264_RETRY_S = 60.0
_H264_FAILED: dict[str, tuple[float, str]] = {}


def make_relay(win: dict):
    """iPhone relay. 케이블 기기에 H.264 를 켰고 최근에 실패하지 않았으면 화면 영상, 아니면 WDA MJPEG."""
    if not _RELAY_CLASS:
        _RELAY_CLASS.extend(_relay_class())
    udid = win["serial"]
    t = read_registry().get(udid) or {}
    failed = _H264_FAILED.get(udid)
    if SCREEN == "h264" and t.get("kind") == "usb" and SCREEN_APP.exists():
        if failed and time.monotonic() - failed[0] < H264_RETRY_S:
            r = _RELAY_CLASS[0](win)
            r.note = f"케이블 화면 영상을 쓰지 못해 MJPEG 로 받습니다: {failed[1]}"
            return r
        return _RELAY_CLASS[1](win)
    return _RELAY_CLASS[0](win)


def _relay_class():
    import numpy as np
    from PIL import Image

    from fast_device_use import engine, relay
    from fast_device_use.observe import Frame

    class MjpegRelay(relay.Relay):
        def __init__(self, win: dict):
            super().__init__(win, mode="poll")
            self.source = "ios_mjpeg"
            self._sock: socket.socket | None = None

        def start(self):
            t = threading.Thread(target=self._run_mjpeg, name=f"relay-{self.key}", daemon=True)
            self._threads.append(t)
            t.start()
            return self

        def kick(self, end: float) -> None:  # 프레임이 계속 오므로 따로 캡처하지 않는다
            return

        def close(self, reason: str) -> None:
            super().close(reason)
            s = self._sock
            if s is not None:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

        def _frame(self, jpeg: bytes, want: tuple[int, int], mono: float):
            img = Image.open(io.BytesIO(jpeg))
            if img.size != want:
                img = img.convert("RGB").resize(want, Image.BILINEAR)
                out = io.BytesIO()
                img.save(out, "JPEG", quality=85)
                jpeg = out.getvalue()
            gray = np.asarray(img.convert("L").reduce(4), dtype=np.int16)
            if EDGE_COLS and gray.shape[1] > 4 * EDGE_COLS:
                # 오른쪽 끝 띠(스크롤 막대 자리)는 바뀜 판정에서 뺀다. 화면이 넘어간 뒤 막대가 잠깐 나타났다 사라져서
                # 멈춘 화면 판정이 0.2~0.3초 늦어졌다(실기 측정). 내용이 바뀌면 이 띠 밖도 바뀌므로 놓치지 않는다.
                gray = gray.copy()
                gray[:, -EDGE_COLS:] = 0
            return Frame(png=jpeg, win=self.win, scale=want[0] / self.win["bounds"]["width"], gray=gray,
                         mono=mono, fmt="jpeg", size=want)

        def _run_mjpeg(self) -> None:
            udid = self.win["serial"]
            try:
                c = client(udid)
                c.ensure_session()  # MJPEG 빈도·크기 설정은 세션 설정으로 바꾼다
                want = frame_size(c.screen_info())
                s = self._sock = open_socket(c.target, c.target.get("mjpeg") or 9100, STALL_S)
                if self._stop.is_set():
                    return
                prev, moved_at = None, float("-inf")
                for jpeg in read_mjpeg(s):
                    why = self._idle_or_stopped()
                    if why:
                        self.close(why)
                        break
                    mono = time.perf_counter() - LAG_S
                    self._inflight = mono
                    f = self._frame(jpeg, want, mono)
                    changed = engine.changed(prev, f.gray)
                    if changed:
                        prev, moved_at = f.gray, mono
                    # 바뀐 뒤 QUIET_S 동안 그대로여야 '확인된 프레임'으로 센다(폴링의 checked 와 같은 뜻).
                    checked = mono if not changed and mono - moved_at >= QUIET_S else float("-inf")
                    self._publish(f, changed, checked)
                if not self._stop.is_set():
                    self.close("WDA 화면 흐름이 끝났습니다")
            except Exception as e:  # noqa: BLE001 - 부른 쪽이 단발 캡처로 돌아간다
                if not self._stop.is_set():
                    if isinstance(e, socket.timeout):
                        reason = f"{STALL_S:g}초 동안 WDA 화면이 오지 않았습니다(폰 잠김·WDA 멈춤)"
                    elif udid not in {d["serial"] for d in list_devices(fresh=True)}:
                        reason = relay.UNPLUGGED
                    else:
                        reason = f"{type(e).__name__}: {e}"[:200]
                    self.close(reason)
            finally:
                self.close("멈춤")
                if self._sock is not None:
                    self._sock.close()

    class H264Relay(relay.Relay):
        """케이블 화면 영상. 화면이 바뀔 때만 프레임이 온다(complete). 멈춤 판정은 Android 연속 화면과 같다."""

        def __init__(self, win: dict):
            super().__init__(win, mode="android_stream")
            self.source = "ios_h264"
            self.info: dict = {}
            self._sock: socket.socket | None = None
            self._srv: socket.socket | None = None

        def start(self):
            t = threading.Thread(target=self._run_h264, name=f"relay-{self.key}", daemon=True)
            self._threads.append(t)
            t.start()
            return self

        def kick(self, end: float) -> None:
            return

        def close(self, reason: str) -> None:
            super().close(reason)
            for s in (self._sock, self._srv):
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass

        def _frame(self, jpeg: bytes, want: tuple[int, int], mono: float):
            img = Image.open(io.BytesIO(jpeg))
            if img.size != want:
                img = img.convert("RGB").resize(want, Image.BILINEAR)
                out = io.BytesIO()
                img.save(out, "JPEG", quality=85)
                jpeg = out.getvalue()
            gray = np.asarray(img.convert("L").reduce(4), dtype=np.int16)
            if EDGE_COLS and gray.shape[1] > 4 * EDGE_COLS:
                gray = gray.copy()
                gray[:, -EDGE_COLS:] = 0
            return Frame(png=jpeg, win=self.win, scale=want[0] / self.win["bounds"]["width"], gray=gray,
                         mono=mono, fmt="jpeg", size=want)

        def _run_h264(self) -> None:
            import shutil
            import subprocess
            import tempfile
            udid = self.win["serial"]
            d = tempfile.mkdtemp(prefix="fdu-ios-")
            path = os.path.join(d, "s")
            got_first = False
            try:
                want = frame_size(client(udid).screen_info())
                srv = self._srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                srv.bind(path)
                os.chmod(path, 0o600)
                srv.listen(1)
                srv.settimeout(H264_START_S)
                # LaunchServices 로 띄워야 카메라 권한이 이 도우미 앱의 것으로 쓰인다
                # 화면 장치의 uniqueID 는 UDID 와 다를 수 있다(실기 확인). 케이블 iPhone 이 한 대뿐일 때만 --single 로
                # 하나뿐인 iPhone 화면 장치를 쓰게 한다. 여러 대면 어느 장치가 어느 폰인지 알 수 없어 주지 않는다.
                single = ["--single"] if len(usb_devices()) == 1 else []
                exact = ["--exact", "--width", str(want[0]), "--height", str(want[1])] if H264_EXACT else []
                subprocess.run(["open", "-n", str(SCREEN_APP), "--args", "--capture", "--udid", udid, *single, *exact,
                                "--socket", path, "--out", os.path.join(d, "err.json")], timeout=10, check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    s, _ = srv.accept()
                except socket.timeout:
                    err = ""
                    try:
                        err = json.loads(Path(d, "err.json").read_text()).get("error", "")
                    except (OSError, ValueError):
                        pass
                    raise IosError(f"화면 도우미가 붙지 않았습니다{(': ' + err) if err else ''}") from None
                self._sock = s
                s.settimeout(STALL_S)  # 도우미는 1초마다 살아 있음을 보낸다
                f = s.makefile("rb")
                while not self._stop.is_set():
                    why = self._idle_or_stopped()
                    if why:
                        self.close(why)
                        break
                    line = f.readline()
                    if not line:
                        break
                    head = json.loads(line)
                    n = int(head.get("len") or 0)
                    body = f.read(n) if n else b""
                    if n == 0:
                        if isinstance(head.get("info"), dict):  # 첫 프레임의 원본 크기·색 표시(화면 내용 없음)
                            self.info = head["info"]
                        continue
                    if len(body) != n:
                        break
                    got_first = True
                    mono = time.perf_counter() - relay.ANDROID_LAG_S
                    self._publish(self._frame(body, want, mono), None, time.perf_counter())
                if not self._stop.is_set():
                    self.close("케이블 화면 영상이 끝났습니다")
            except Exception as e:  # noqa: BLE001 - 부른 쪽이 단발 캡처로, 다음 relay 는 MJPEG 로 돌아간다
                if not self._stop.is_set():
                    reason = (f"{STALL_S:g}초 동안 화면 영상이 오지 않았습니다" if isinstance(e, socket.timeout)
                              else f"{type(e).__name__}: {e}"[:200])
                    if not got_first:
                        _H264_FAILED[udid] = (time.monotonic(), reason)
                    self.close(reason)
            finally:
                self.close("멈춤")
                shutil.rmtree(d, ignore_errors=True)

    return MjpegRelay, H264Relay
