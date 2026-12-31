"""조작 효과 오버레이(native/scu_fx) 연결: AI 커서 이동, 클릭 물결, 입력란 테두리, 단계 말풍선, 창 테두리 빛.

scu_fx 는 화면마다 투명 창을 띄워 좌표가 들어 있는 화면에 그린다. 이 모듈은 한 줄 JSON 을 써 넣고
기다리지 않고 돌아간다. macOS 에서는 기본으로 켜고 FAST_DEVICE_USE_FX=0 으로 끈다(다른 OS 는 scu_fx 가 없다).
바이너리가 없거나 죽으면 조용히 건너뛴다. 효과 창은 마우스를 통과시키고, observe 는 대상 창 하나만
찍으므로 AI 가 받는 화면에 들어가지 않는다.

Android·케이블 iPhone(WDA)은 폰에 그리지 않는다. 누른 자리와 조작 중 여부를 상태 폴더의 작은 파일(phone_mark)에 남기면
조작 화면(viewer.html)이 폰 틀에 커서와 테두리 빛으로 보여 준다.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

from fast_device_use import safety

BIN = safety.ROOT / "native" / "bin" / "scu_fx"
_proc: subprocess.Popen | None = None


def wanted() -> bool:
    """사용자가 효과를 원하는가. macOS 는 기본 켬, 다른 OS 는 FAST_DEVICE_USE_FX=1 일 때만."""
    default = "1" if sys.platform == "darwin" else "0"
    return os.environ.get("FAST_DEVICE_USE_FX", default) != "0"


def enabled() -> bool:
    return wanted() and BIN.exists()


def _ensure() -> subprocess.Popen | None:
    global _proc
    if not enabled():
        return None
    if _proc is None or _proc.poll() is not None:
        try:
            _proc = subprocess.Popen([str(BIN)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1)
            time.sleep(0.15)  # 창이 뜨기 전에 보낸 첫 이동이 사라지지 않게
        except OSError:
            _proc = None
    return _proc


def send(**msg) -> None:
    p = _ensure()
    if not p or not p.stdin:
        return
    try:
        p.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
    except (BrokenPipeError, OSError):
        pass


def move(x: float, y: float, ms: int = 220) -> None:
    send(k="move", x=x, y=y, ms=ms)


def click(x: float, y: float) -> None:
    send(k="click", x=x, y=y)


def focus(x0: float, y0: float, x1: float, y1: float) -> None:
    send(k="focus", x0=x0, y0=y0, x1=x1, y1=y1)


def unfocus() -> None:
    send(k="unfocus")


def frame(win: dict) -> None:
    """조작 중인 창 둘레에 빛을 돌린다. scu_fx 가 창 번호로 위치를 따라간다."""
    b = win.get("bounds") or {}
    x, y = b.get("x", 0), b.get("y", 0)
    send(k="frame", wid=int(win.get("window_id") or 0), x0=x, y0=y,
         x1=x + b.get("width", 0), y1=y + b.get("height", 0))


def unframe(after: float = 0.0) -> None:
    send(k="unframe", after=after)


def _phone_file(serial: str):
    safe = "".join(c if c.isalnum() else "_" for c in serial)[:40]
    tag = hashlib.sha1(serial.encode()).hexdigest()[:8]  # emu-1 과 emu_1 이 같은 파일이 되지 않게
    return safety.STATE / f"fx-phone-{safe}-{tag}.json"


def _read(f) -> dict:
    try:
        m = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return m if isinstance(m, dict) else {}


def phone_mark(serial: str, *, active: bool, x: float | None = None, y: float | None = None) -> None:
    """조작 화면이 폰 틀에 그릴 표시를 남긴다. x, y 는 화면 비율(0~1). 실패해도 조작에는 영향이 없다."""
    if not wanted():
        return
    f = _phone_file(serial)
    now = time.time()
    tap = _read(f).get("tap")
    if x is not None and y is not None:
        tap = {"x": round(x, 4), "y": round(y, 4), "at": now, "n": time.time_ns()}  # n: 누름마다 다른 값
    try:  # 프로세스·스레드마다 다른 임시 파일에 쓰고 바꿔 넣는다(동시에 써도 JSON 이 섞이지 않는다)
        fd, tmp = tempfile.mkstemp(dir=f.parent, prefix=f.name, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump({"active": active, "at": now, "tap": tap}, out)
        os.replace(tmp, f)
    except OSError:
        pass


def phone_state(serial: str) -> dict:
    """phone_mark 가 남긴 것. age 는 마지막 표시 뒤, tap.age 는 그 누름 뒤 지난 초."""
    m = _read(_phone_file(serial))
    if not m:
        return {"active": False}
    now = time.time()
    out = {"active": bool(m.get("active")), "age": round(max(0.0, now - float(m.get("at") or 0)), 3)}
    tap = m.get("tap")
    if isinstance(tap, dict):
        out["tap"] = {"x": tap.get("x"), "y": tap.get("y"), "n": tap.get("n"),
                      "age": round(max(0.0, now - float(tap.get("at") or 0)), 3)}
    return out


def step(text: str) -> None:
    send(k="step", text=text)


def stop() -> None:
    global _proc
    if _proc and _proc.poll() is None:
        send(k="quit")
    _proc = None


# ---- relay 상태(조작 화면 표시) -----------------------------------------------------------
# relay 는 MCP 서버 프로세스 안에서 돌고 조작 화면(web.py)은 다른 프로세스라, 상태를 작은 파일로 넘긴다.
RELAY_STALE_S = 90.0  # 이보다 오래 고쳐 쓰지 않은 상태는 꺼진 것으로 본다(relay 는 쓰지 않으면 60초 뒤 멈춘다)


def _relay_file(target: str):
    safe = "".join(c if c.isalnum() else "_" for c in target)[:40]
    tag = hashlib.sha1(target.encode()).hexdigest()[:8]
    return safety.STATE / f"relay-{safe}-{tag}.json"


def relay_mark(target: str, info: dict) -> None:
    """target 은 조작 화면의 기기 id(ios:…, android:…, window:…). 실패해도 조작에는 영향이 없다."""
    f = _relay_file(target)
    try:
        fd, tmp = tempfile.mkstemp(dir=f.parent, prefix=f.name, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump({**info, "at": time.time()}, out, ensure_ascii=False)
        os.replace(tmp, f)
    except OSError:
        pass


def relay_state(target: str) -> dict:
    """relay_mark 가 남긴 것. age 는 마지막으로 고쳐 쓴 뒤 지난 초. 없거나 오래되었으면 {"used": None}."""
    m = _read(_relay_file(target))
    if not m:
        return {"used": None}
    age = max(0.0, time.time() - float(m.get("at") or 0))
    if age > RELAY_STALE_S:
        return {"used": None, "age": round(age, 1)}
    return {**m, "age": round(age, 1)}
