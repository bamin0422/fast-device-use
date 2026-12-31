"""Linux 접근성(AT-SPI2) 백엔드. jeepney 로 접근성 D-Bus 에 직접 붙는다(gi·pyatspi 없이).

두 가지를 한다.
- elements: 대상 창의 보이는 요소를 이름·역할·화면 좌표로 돌려준다. 창 요소에서 Collection.GetMatches 를
  한 번 부르고, 이름·역할·좌표는 요청을 몰아 보낸 뒤 답을 한꺼번에 받는다(요소마다 왕복하지 않게).
- Watcher: 앱이 조작을 받았다는 신호(편집 가능한 입력란의 글자 바뀜·커서 이동·포커스)를 받아 알린다.
  화면이 거의 바뀌지 않는 조작(본문 누르기, Return)에서 2초 상한까지 기다리지 않게 하는 데 쓴다(relay.note_app_change).

AT-SPI 가 없거나(접근성 버스 없음, jeepney 없음) 실패하면 elements 는 빈 목록, Watcher 는 조용히 멈춘다.
끄기: FAST_DEVICE_USE_ATSPI_FIND=0(요소 찾기), FAST_DEVICE_USE_ATSPI_EVENTS=0(조작 신호).
"""
from __future__ import annotations

import os
import subprocess
import threading
import time

FIND = os.environ.get("FAST_DEVICE_USE_ATSPI_FIND", "1") != "0"
EVENTS = os.environ.get("FAST_DEVICE_USE_ATSPI_EVENTS", "1") != "0"
FIND_BUDGET_S = float(os.environ.get("FAST_DEVICE_USE_ATSPI_BUDGET_S", "0.8"))  # 요소 찾기 한 번의 상한
IN_FLIGHT = 64          # 한 번에 띄워 두는 요청 수. dbus-daemon 의 연결당 대기 응답 한도(기본 128) 아래로 둔다
WALK_MAX = 1500         # Collection 이 없는 앱(GTK4 등)에서 트리를 따라 내려갈 때 읽는 요소 수 상한
RETRY_S = 60.0          # 조작 신호 듣기를 띄우지 못하면 이만큼 다시 띄우지 않는다

REGISTRY = "org.a11y.atspi.Registry"
ROOT = "/org/a11y/atspi/accessible/root"
ACC = "org.a11y.atspi.Accessible"
COMP = "org.a11y.atspi.Component"
COLL = "org.a11y.atspi.Collection"
PROPS = "org.freedesktop.DBus.Properties"
EV_OBJ = "org.a11y.atspi.Event.Object"
STATE_EDITABLE, STATE_SHOWING, STATE_VISIBLE = 7, 25, 30
MATCH_ALL = 1
COORD_SCREEN = 0
# 이름 없이 틀만 잡는 역할. 찾기 결과에서 뺀다(AT-SPI 역할 이름).
SKIP_ROLES = {"filler", "panel", "scroll pane", "viewport", "layered pane", "split pane", "frame", "window",
              "unknown", "redundant object", "separator", "invalid"}

status = "아직 쓰지 않음"  # 마지막 상태(진단용)


class Unavailable(Exception):
    pass


def _jeepney():
    try:
        import jeepney
        from jeepney.io.blocking import open_dbus_connection
    except ImportError as e:  # Linux 가 아니거나 의존성이 빠졌다
        raise Unavailable("jeepney 가 없습니다") from e
    return jeepney, open_dbus_connection


def bus_address() -> str:
    """접근성 버스 주소. 환경 변수 → 세션 버스의 org.a11y.Bus → X 루트 창 속성 순으로 찾는다."""
    addr = os.environ.get("AT_SPI_BUS_ADDRESS")
    if addr:
        return addr
    jeepney, open_conn = _jeepney()
    if os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        try:
            with open_conn("SESSION") as c:
                msg = jeepney.new_method_call(jeepney.DBusAddress("/org/a11y/bus", bus_name="org.a11y.Bus",
                                                                  interface="org.a11y.Bus"), "GetAddress")
                return jeepney.wrappers.unwrap_msg(c.send_and_get_reply(msg, timeout=2))[0]
        except Exception:  # noqa: BLE001 - 아래 X 속성으로 넘어간다
            pass
    try:
        out = subprocess.run(["xprop", "-root", "AT_SPI_BUS"], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        out = ""
    if '"' in out:
        return out.split('"')[1]
    raise Unavailable("접근성 버스를 찾지 못했습니다")


class Bus:
    """접근성 버스 연결 하나. call 은 한 번 왕복, batch 는 요청을 몰아 보낸 뒤 답을 모은다."""

    def __init__(self, address: str | None = None, conn=None):
        self.jeepney, open_conn = _jeepney()
        self.conn = conn if conn is not None else open_conn(address or bus_address())
        self.lock = threading.Lock()
        self._pids: dict[str, int | None] = {}

    def close(self) -> None:
        try:
            self.conn.close()
        except OSError:
            pass

    def msg(self, dest: str, path: str, iface: str, member: str, sig: str | None = None, body: tuple = ()):
        j = self.jeepney
        return j.new_method_call(j.DBusAddress(path, bus_name=dest, interface=iface), member, sig, body)

    def call(self, dest, path, iface, member, sig=None, body=(), timeout: float = 1.0):
        with self.lock:
            reply = self.conn.send_and_get_reply(self.msg(dest, path, iface, member, sig, body),
                                                 timeout=max(0.02, timeout))
        return self.jeepney.wrappers.unwrap_msg(reply)

    def batch(self, msgs: list, deadline: float) -> list:
        """요청을 보내고 답을 보낸 순서대로 돌려준다. 동시에 띄우는 요청은 IN_FLIGHT 개까지(하나 받으면 하나 더 보낸다).
        오류 답이나 시간 안에 오지 않은 답은 None. 오류 이름은 self.errors 에 센다."""
        j = self.jeepney
        out: dict[int, object] = {}
        serials: list[int] = []
        self.errors: dict[str, int] = {}
        with self.lock:
            pending: set[int] = set()
            nxt = 0
            while nxt < len(msgs) or pending:
                while nxt < len(msgs) and len(pending) < IN_FLIGHT:
                    s = next(self.conn.outgoing_serial)
                    self.conn.send(msgs[nxt], serial=s)
                    serials.append(s)
                    pending.add(s)
                    nxt += 1
                left = deadline - time.perf_counter()
                if left <= 0:
                    break
                try:
                    r = self.conn.receive(timeout=left)
                except TimeoutError:
                    break
                s = r.header.fields.get(j.HeaderFields.reply_serial)
                if s in pending:
                    pending.discard(s)
                    if r.header.message_type == j.MessageType.method_return:
                        out[s] = r.body
                    else:
                        name = str(r.header.fields.get(j.HeaderFields.error_name, "?"))
                        self.errors[name] = self.errors.get(name, 0) + 1
        return [out.get(s) for s in serials] + [None] * (len(msgs) - len(serials))

    def pid_of(self, bus_name: str, timeout: float = 1.0) -> int | None:
        if bus_name not in self._pids:
            if len(self._pids) > 512:  # 끝난 앱의 이름이 쌓이지 않게
                self._pids.clear()
            try:
                self._pids[bus_name] = int(self.call("org.freedesktop.DBus", "/org/freedesktop/DBus",
                                                     "org.freedesktop.DBus", "GetConnectionUnixProcessID", "s",
                                                     (bus_name,), timeout=timeout)[0])
            except Exception:  # noqa: BLE001 - 앱이 이미 끝났다
                self._pids[bus_name] = None
        return self._pids[bus_name]


def _states(words) -> set[int]:
    return {i * 32 + b for i, w in enumerate(words) for b in range(32) if w & (1 << b)}


def _state_words(*states: int) -> list[int]:
    words = [0, 0]
    for s in states:
        words[s // 32] |= 1 << (s % 32)
    return [w - (1 << 32) if w >= 1 << 31 else w for w in words]  # D-Bus 'ai' 는 부호 있는 정수


def match_rule(*states: int) -> tuple:
    """Collection.GetMatches 의 규칙: states 를 모두 가진 요소. 역할·속성·인터페이스 조건은 비워 둔다(빈 ALL 은 통과)."""
    return (_state_words(*states), MATCH_ALL, {}, MATCH_ALL, [], MATCH_ALL, [], MATCH_ALL, False)


def _variant(reply) -> str:
    """Properties.Get 의 답 ((서명, 값),) 에서 글자 값. 답이 없으면 빈 글자."""
    if not reply:
        return ""
    v = reply[0]
    return str(v[1] if isinstance(v, tuple) else v or "")


_BUS: Bus | None = None
_BUS_LOCK = threading.Lock()


def _bus() -> Bus:
    global _BUS
    with _BUS_LOCK:
        if _BUS is None:
            _BUS = Bus()
        return _BUS


def _drop_bus() -> None:
    global _BUS
    with _BUS_LOCK:
        bus, _BUS = _BUS, None
    if bus is not None:
        with bus.lock:  # 다른 스레드가 쓰는 도중에 닫지 않는다
            bus.close()


def _left(deadline: float) -> float:
    return max(0.02, deadline - time.perf_counter())


def frame_for(bus: Bus, pid: int, bounds: dict, title: str, deadline: float) -> tuple[str, str] | None:
    """pid 앱의 최상위 창(frame) 가운데 대상 창. 제목이 같은 것을 앞세우고, 위치·크기 차이가 가장 작은 것을 고른다."""
    apps = bus.call(REGISTRY, ROOT, ACC, "GetChildren", timeout=_left(deadline))[0]
    frames: list[tuple[str, str]] = []
    for name, path in apps:
        if bus.pid_of(name, timeout=_left(deadline)) == pid:
            try:
                frames += [tuple(c) for c in bus.call(name, path, ACC, "GetChildren", timeout=_left(deadline))[0]]
            except Exception:  # noqa: BLE001 - 끝나는 중인 앱
                continue
    if not frames:
        return None
    msgs = []
    for name, path in frames:
        msgs.append(bus.msg(name, path, COMP, "GetExtents", "u", (COORD_SCREEN,)))
        msgs.append(bus.msg(name, path, PROPS, "Get", "ss", (ACC, "Name")))
    got = bus.batch(msgs, deadline)
    best, best_key = None, None
    for i, f in enumerate(frames):
        ext, nm = got[2 * i], got[2 * i + 1]
        if ext is None:
            continue
        x, y, w, h = ext[0]
        # 창 관리자 테두리만큼 어긋난다. 위치·크기 차이의 합으로 고른다
        key = (title != _variant(nm),
               abs(x - bounds["x"]) + abs(y - bounds["y"]) + abs(w - bounds["width"]) + abs(h - bounds["height"]))
        if best_key is None or key < best_key:
            best, best_key = f, key
    if best_key is None or best_key[1] > 200:  # 같은 창이라고 볼 수 없다
        return None
    return best


def elements(pid: int, bounds: dict, title: str = "", query: str | None = None,
             max_elements: int = 400) -> list[dict]:
    """대상 창(pid, bounds)의 보이는 요소. query 가 있으면 이름·설명에 그 글자를 담은 요소만. 좌표는 화면 픽셀."""
    global status
    if not FIND:
        status = "꺼짐(FAST_DEVICE_USE_ATSPI_FIND=0)"
        return []
    t0 = time.perf_counter()
    deadline = t0 + FIND_BUDGET_S
    try:
        bus = _bus()
        frame = frame_for(bus, pid, bounds, title, deadline)
        if frame is None:
            status = "대상 창을 접근성 트리에서 찾지 못함"
            return []
        name, path = frame
        try:
            hits = bus.call(name, path, COLL, "GetMatches", "(aiia{ss}iaiiasib)uib",
                            (match_rule(STATE_SHOWING, STATE_VISIBLE), 0, max_elements * 4, True),
                            timeout=_left(deadline))[0]
            hits = [tuple(h) for h in hits][: max_elements * 4]
            how = "collection"
        except bus.jeepney.wrappers.DBusErrorResponse:  # Collection 이 없는 앱(GTK4 등): 트리를 따라 내려간다
            hits, how = walk(bus, frame, deadline, min(WALK_MAX, max_elements * 4)), "walk"
        msgs = []
        for n, p in hits:
            msgs.append(bus.msg(n, p, PROPS, "Get", "ss", (ACC, "Name")))
            msgs.append(bus.msg(n, p, PROPS, "Get", "ss", (ACC, "Description")))
            msgs.append(bus.msg(n, p, ACC, "GetRoleName"))
        got = bus.batch(msgs, deadline)
        q = (query or "").replace(" ", "").lower()
        keep = []
        for i, h in enumerate(hits):
            label, description = _variant(got[3 * i]).strip(), _variant(got[3 * i + 1]).strip()
            role = str(got[3 * i + 2][0]) if got[3 * i + 2] else ""
            if role in SKIP_ROLES or not (label or description):
                continue
            if q and q not in (label + description).replace(" ", "").lower():
                continue
            keep.append((h, role, label, description))
            if len(keep) >= max_elements:
                break
        ext = bus.batch([bus.msg(h[0], h[1], COMP, "GetExtents", "u", (COORD_SCREEN,)) for h, *_ in keep], deadline)
        out = []
        for (_h, role, label, description), e in zip(keep, ext):
            if e is None:
                continue
            x, y, w, hgt = e[0]
            if w <= 0 or hgt <= 0:
                continue
            item = {"role": role, "frame": {"x": x, "y": y, "w": w, "h": hgt}}
            if label:
                item["label"] = label[:200]
            if description:
                item["description"] = description[:200]
            out.append(item)
        errs = getattr(bus, "errors", None)
        status = (f"{len(out)}개(후보 {len(hits)}개, {how}), {(time.perf_counter() - t0) * 1000:.0f}ms"
                  + (f", 오류 {errs}" if errs else ""))
        return out
    except Unavailable as e:
        status = str(e)
        return []
    except TimeoutError as e:  # 앱 하나가 늦다(TimeoutError 는 OSError 이므로 먼저 잡는다). 버스는 그대로 둔다
        status = f"시간 초과: {e}"[:200]
        return []
    except (OSError, EOFError, ConnectionError) as e:  # 버스가 끊겼다. 다음 호출에서 다시 붙는다
        status = f"{type(e).__name__}: {e}"[:200]
        _drop_bus()
        return []
    except Exception as e:  # noqa: BLE001 - 앱 하나의 오류·시간 초과. 버스는 그대로 둔다
        status = f"{type(e).__name__}: {e}"[:200]
        return []


def walk(bus: Bus, frame: tuple[str, str], deadline: float, cap: int) -> list[tuple[str, str]]:
    """Collection 이 없을 때: 너비 우선으로 자식을 몰아 읽고, 보이는(SHOWING·VISIBLE) 요소만 돌려준다."""
    level, seen = [frame], []
    while level and len(seen) < cap and time.perf_counter() < deadline:
        got = bus.batch([bus.msg(n, p, ACC, "GetChildren") for n, p in level], deadline)
        level = [tuple(c) for r in got if r for c in r[0]][: cap - len(seen)]
        seen += level
    states = bus.batch([bus.msg(n, p, ACC, "GetState") for n, p in seen], deadline)
    return [h for h, st in zip(seen, states) if st and {STATE_SHOWING, STATE_VISIBLE} <= _states(st[0])]


# ---- 조작 신호 ---------------------------------------------------------------

EVENT_NAMES = ("object:text-caret-moved", "object:text-changed", "object:state-changed:focused")
_MEMBERS = {"TextCaretMoved": "caret", "TextChanged": "text", "StateChanged": "focus"}


def event_kind(member: str, detail: str, detail1: int) -> str | None:
    """신호 하나를 조작 신호 종류로. 해당하지 않으면 None."""
    kind = _MEMBERS.get(member)
    if kind == "focus" and not (detail == "focused" and detail1 == 1):
        return None
    return kind


class Watcher(threading.Thread):
    """접근성 버스에서 조작 신호를 받아 notify(pid, 시각, 종류)를 부른다. 편집 가능한 요소에서 온 신호만 센다
    (시계처럼 글자 표시만 바뀌는 것은 세지 않는다)."""

    def __init__(self, notify, wants=None):
        super().__init__(name="fdu-atspi-events", daemon=True)
        self.notify = notify
        self.wants = wants or (lambda pid: True)  # 이 pid 의 신호를 볼 필요가 있는가(조작 중인 앱만)
        self._editable: dict[tuple[str, str], tuple[float, bool]] = {}
        self.error: str | None = None
        self.ready = threading.Event()
        self.calls: Bus | None = None

    def _register(self, calls: Bus) -> None:
        """듣는 쪽이 registryd 에 등록해야 앱이 신호를 보낸다. 판마다 서명이 달라 차례로 시도하고, 맞은 서명을 계속 쓴다."""
        sigs = [("sas", lambda ev: (ev, [])), ("s", lambda ev: (ev,)), ("sass", lambda ev: (ev, [], ""))]
        for ev in EVENT_NAMES:
            for i, (sig, body) in enumerate(sigs):
                try:
                    calls.call(REGISTRY, "/org/a11y/atspi/registry", "org.a11y.atspi.Registry", "RegisterEvent",
                               sig, body(ev), timeout=0.5)
                    sigs.insert(0, sigs.pop(i))
                    break
                except Exception:  # noqa: BLE001 - 다른 서명으로 다시
                    continue

    def editable(self, sender: str, path: str, now: float) -> bool:
        hit = self._editable.get((sender, path))
        if hit and now - hit[0] < 1.0:
            return hit[1]
        ok = STATE_EDITABLE in _states(self.calls.call(sender, path, ACC, "GetState", timeout=0.3)[0])
        if len(self._editable) > 256:
            self._editable.clear()
        self._editable[(sender, path)] = (now, ok)
        return ok

    def handle(self, member: str, sender: str, path: str, body, at: float) -> None:
        try:
            detail, d1 = body[0], body[1]
        except (IndexError, TypeError):
            return
        kind = event_kind(member, detail, d1)
        if kind is None:
            return
        pid = self.calls.pid_of(sender, timeout=0.3)
        if pid is None or not self.wants(pid):  # 조작 중이 아닌 앱(페이지를 그리는 브라우저 등)은 묻지 않고 버린다
            return
        try:
            if not self.editable(sender, path, at):
                return
        except Exception:  # noqa: BLE001 - 사라진 요소
            return
        self.notify(pid, at, kind)

    def run(self) -> None:
        listen = None
        try:
            jeepney, open_conn = _jeepney()
            from jeepney.bus_messages import MatchRule, message_bus
            addr = bus_address()
            self.calls = Bus(addr)
            listen = open_conn(addr)
            for member in _MEMBERS:
                rule = MatchRule(type="signal", interface=EV_OBJ, member=member)
                if member == "StateChanged":
                    rule.add_arg_condition(0, "focused")  # 다른 상태 바뀜은 버스가 거른다
                jeepney.wrappers.unwrap_msg(listen.send_and_get_reply(message_bus.AddMatch(rule), timeout=2))
            self._register(self.calls)
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"[:200]
            self._close(listen)
            self.ready.set()
            return
        self.ready.set()
        F = jeepney.HeaderFields
        try:
            while True:
                m = listen.receive()
                at = time.perf_counter()
                h = m.header.fields
                if h.get(F.interface) == EV_OBJ:
                    self.handle(h.get(F.member, ""), h.get(F.sender, ""), h.get(F.path, ""), m.body, at)
        except Exception as e:  # noqa: BLE001 - 버스가 끊겼다
            self.error = f"{type(e).__name__}: {e}"[:200]
        finally:
            self._close(listen)

    def _close(self, listen) -> None:
        for c in (listen, self.calls and self.calls.conn):
            try:
                if c is not None:
                    c.close()
            except Exception:  # noqa: BLE001
                pass


_WATCHER: Watcher | None = None
_WATCH_STARTED = [float("-inf")]


def watch(notify, wants=None) -> Watcher | None:
    """조작 신호 듣기를 한 번만 띄운다. 끝났으면 RETRY_S 뒤에 다시 띄운다. 꺼져 있으면 None."""
    global _WATCHER
    if not EVENTS:
        return None
    with _BUS_LOCK:
        dead = _WATCHER is not None and not _WATCHER.is_alive()
        if _WATCHER is None or (dead and time.monotonic() - _WATCH_STARTED[0] > RETRY_S):
            _WATCHER = Watcher(notify, wants)
            _WATCH_STARTED[0] = time.monotonic()
            _WATCHER.start()
        return _WATCHER
