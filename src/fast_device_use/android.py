"""Android 기기·에뮬레이터 백엔드(adb). 좌표는 기기 화면 픽셀이다.

driver 가 '창'처럼 다룰 수 있도록 기기 하나를 창 사전 하나로 돌려준다.
"""
from __future__ import annotations

import copy
import io
import os
import re
import shutil
import subprocess
import threading
import time

from fast_device_use import android_agent, android_dump

ADB = os.environ.get("FAST_DEVICE_USE_ADB") or shutil.which("adb") or ""
KEYS = {"return": 66, "enter": 66, "back": 4, "escape": 4, "tab": 61, "delete": 67, "home": 3,
        "space": 62, "up": 19, "down": 20, "left": 21, "right": 22}


# `adb devices` 와 기기마다의 `wm size` 는 합쳐 150ms 넘게 걸린다. 조작마다 기기 목록을 다시 읽지 않도록 짧게 담아 둔다.
# 조작은 늘 일련번호(adb -s)로 보내므로, 목록이 낡아도 다른 기기를 누르지 않는다(빠진 기기는 adb 가 실패한다).
CACHE_S = float(os.environ.get("FAST_DEVICE_USE_ADB_CACHE_S", "2"))
_LOCK = threading.Lock()
_CACHE: dict = {"at": float("-inf"), "devices": []}
_SIZES: dict[str, tuple[int, int]] = {}  # 일련번호 → 화면 크기. 목록에서 빠지면 지운다.
_IDS: dict[str, int] = {}  # 일련번호 → window_id. 한 번 준 번호는 다른 기기에 다시 주지 않는다.


class AdbError(RuntimeError):
    pass


def invalidate() -> None:
    """기기 목록을 다음에 새로 읽게 한다(adb 실패, 기기 분리 의심)."""
    with _LOCK:
        _CACHE["at"] = float("-inf")
        _CACHE["gen"] = _CACHE.get("gen", 0) + 1


def reset_cache() -> None:
    """시험용: 목록, 화면 크기, 번호를 모두 잊는다."""
    with _LOCK:
        _CACHE.update(at=float("-inf"), devices=[])
        _SIZES.clear()
        _IDS.clear()


def _window_id(serial: str) -> int:
    """기기 번호. 앞 기기가 빠져도 뒤 기기의 번호가 당겨지지 않아, window_id 가 가리키는 기기가 바뀌지 않는다."""
    with _LOCK:
        if serial not in _IDS:
            _IDS[serial] = -(len(_IDS) + 1)
        return _IDS[serial]


def _run(args: list[str], timeout: float, **kw) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([ADB, *args], capture_output=True, timeout=timeout, **kw)
    except subprocess.TimeoutExpired as e:
        raise AdbError(f"adb 가 {timeout:.0f}초 안에 응답하지 않았습니다. 기기 연결을 확인하십시오.") from e
    except OSError as e:
        raise AdbError(f"adb 를 실행하지 못했습니다: {e}") from e


def _adb(serial: str, *args: str, binary: bool = False, timeout: float = 20):
    try:
        r = _run(["-s", serial, *args], timeout)
    except AdbError:
        invalidate()
        raise
    if r.returncode != 0:
        invalidate()
        raise AdbError(f"adb 실패: {r.stderr.decode(errors='replace').strip()[:200]}")
    return r.stdout if binary else r.stdout.decode(errors="replace")


def parse_devices(text: str) -> list[str]:
    """`adb devices` 출력에서 사용할 수 있는 기기의 일련번호만 고른다."""
    return [p[0] for p in (line.split() for line in text.splitlines()[1:]) if len(p) >= 2 and p[1] == "device"]


def list_devices(fresh: bool = False) -> list[dict]:
    """연결된 기기를 창 사전으로 돌려준다. CACHE_S 초 안에 다시 부르면 담아 둔 목록을 준다."""
    if not ADB:
        return []
    with _LOCK:
        if not fresh and time.monotonic() - _CACHE["at"] < CACHE_S:
            return copy.deepcopy(_CACHE["devices"])
    try:
        r = _run(["devices"], 10, text=True)
    except AdbError:
        invalidate()
        return []  # adb 가 멈춰도 컴퓨터 창 목록은 나와야 한다
    out = []
    serials = parse_devices(r.stdout)
    with _LOCK:
        gen = _CACHE.get("gen", 0)
        for gone in set(_SIZES) - set(serials):
            _SIZES.pop(gone, None)
        known = dict(_SIZES)
    for i, serial in enumerate(serials):
        size = known.get(serial)
        if size is None:
            try:
                sizes = re.findall(r"(\d+)x(\d+)", _adb(serial, "shell", "wm", "size", timeout=10))
            except AdbError:
                continue
            if not sizes:
                continue
            size = tuple(map(int, sizes[-1]))  # Override size 가 있으면 마지막 줄이 실제 값이다
            with _LOCK:
                _SIZES[serial] = size
        w, h = size
        out.append({"window_id": _window_id(serial), "pid": 0, "serial": serial, "app_name": "Android", "title": serial,
                    "layer": 0, "z_index": 10_000 + i, "bounds": {"x": 0.0, "y": 0.0, "width": w, "height": h}})
    with _LOCK:
        if _CACHE.get("gen", 0) == gen:  # 읽는 동안 무효화되었으면 담지 않는다
            _CACHE.update(at=time.monotonic(), devices=out)
    return copy.deepcopy(out)


def screenshot(serial: str, out: str | io.BytesIO) -> None:
    data = _adb(serial, "exec-out", "screencap", "-p", binary=True)
    if isinstance(out, io.BytesIO):
        out.write(data)
    else:
        with open(out, "wb") as f:
            f.write(data)


AGENT = os.environ.get("FAST_DEVICE_USE_ANDROID_AGENT", "1") != "0"  # 0 이면 늘 dump 방식(android_dump)
VIA: dict[str, str] = {}  # 일련번호 → 마지막 호출이 쓴 경로("agent" | "dump"). 결과 보고와 시험용


class _Unavailable(Exception):
    """에이전트를 쓸 수 없다(띄우지 못했거나, 명령을 보내기 전에 끊겼다). dump 방식으로 돌아간다."""


def _call(serial: str, op: str, sock_timeout: float = 10, **kw) -> dict:
    """에이전트 명령. 에이전트를 쓸 수 없으면 _Unavailable.

    읽기 명령이 도중에 끊기면 _Unavailable(다시 읽어도 해가 없다). 입력 명령이 도중에 끊기면 이미 들어갔을 수 있으므로
    AdbError 로 알리고 다시 보내지 않는다. 어느 쪽이든 30초 동안 에이전트를 다시 띄우지 않고 dump 방식을 쓴다.
    """
    a = android_agent.get(serial) if AGENT else None
    if a is None:
        raise _Unavailable
    try:
        r = a.call(op, sock_timeout=sock_timeout, **kw)
    except android_agent.AgentError as e:
        android_agent.failed(serial)
        invalidate()
        if op in android_agent.READ_OPS:
            raise _Unavailable from e
        raise AdbError(f"기기 에이전트가 {op} 도중 끊겼습니다. 입력이 들어갔는지 화면으로 확인하십시오: {e}") from e
    VIA[serial] = "agent"
    return r


def _send(serial: str, op: str, **kw) -> dict:
    r = _call(serial, op, **kw)
    if not r.get("ok"):
        raise AdbError(f"기기 에이전트 {op} 실패: {r.get('error')}")
    return r


def _dump(serial: str):
    VIA[serial] = "dump"
    return android_dump


def elements(serial: str) -> list[dict]:
    """화면의 접근성 트리(글자·설명·누를 수 있는 요소). 에이전트 실기 약 10ms, dump 방식 약 2.4초."""
    try:
        return android_agent.to_elements(_send(serial, "dump")["nodes"])
    except _Unavailable:
        return _dump(serial).elements(serial)


def click_text(serial: str, text: str, timeout: float = 0, pkg: str = "") -> dict | None:
    """이름(글자·설명·resource-id)으로 찾아 누르기를 기기 안에서 한 번에 한다. 못 찾으면 ok=False 인 응답을 돌려준다.

    pkg 를 주면 그 앱이 앞에 있을 때만 누른다(다른 화면이 끼어들었을 때 엉뚱한 것을 누르지 않도록).
    에이전트를 쓸 수 없으면 None(부른 쪽이 화면 트리·OCR 로 찾아 누른다).
    """
    try:
        return _call(serial, "click", sock_timeout=timeout + 10, text=text, timeout=int(timeout * 1000), pkg=pkg)
    except _Unavailable:
        VIA[serial] = "dump"
        return None


def wait_text(serial: str, text: str, timeout: float) -> dict | None:
    """text 가 화면 트리에 나타날 때까지 기다린다(접근성 이벤트가 오면 바로 다시 본다). 에이전트가 없으면 None."""
    try:
        return _call(serial, "find", sock_timeout=timeout + 10, text=text, timeout=int(timeout * 1000))
    except _Unavailable:
        VIA[serial] = "dump"
        return None


def events(serial: str) -> dict | None:
    """마지막 입력 뒤에 온 접근성 이벤트({"events": [[종류, ms], ...], "since_ms": ms}). 에이전트가 없으면 None."""
    a = android_agent.running(serial) if AGENT else None  # 관찰 때문에 에이전트를 새로 띄우지 않는다
    if a is None:
        return None
    try:
        r = a.call("events", sock_timeout=2)
    except android_agent.AgentError:
        return None
    return r if r.get("ok") else None


def foreground(serial: str) -> str:
    """앞 화면 앱의 패키지 이름."""
    try:
        return _send(serial, "pkg").get("pkg", "")
    except _Unavailable:
        return _dump(serial).foreground(serial)


def tap(serial: str, x: float, y: float) -> None:
    try:
        _send(serial, "tap", x=x, y=y)
    except _Unavailable:
        _dump(serial).tap(serial, x, y)


def swipe(serial: str, x0: float, y0: float, x1: float, y1: float, ms: int = 200) -> None:
    try:
        _send(serial, "swipe", x0=x0, y0=y0, x1=x1, y1=y1, ms=ms)
    except _Unavailable:
        _dump(serial).swipe(serial, x0, y0, x1, y1, ms)


def focused_text(serial: str) -> str | None:
    """커서가 있는 입력란의 글자. 입력란이 없으면 None."""
    try:
        nodes = _send(serial, "dump")["nodes"]
    except _Unavailable:
        return _dump(serial).focused_text(serial)
    f = [n for n in nodes if n.get("focus") and n.get("edit")]
    return f[0].get("text", "") if f else None


VERIFY_READS = 3  # 앱이 입력란을 늦게 갱신하는 경우(Play 스토어 등)를 위해 0.2초 간격으로 다시 읽는 횟수


def type_text(serial: str, text: str, seen=None) -> bool:
    """커서가 있는 입력란의 글자를 text 로 바꾸고, 정확히 그 글자가 되었는지 확인한다.

    에이전트: ACTION_SET_TEXT 로 입력란 전체를 바꾸므로 원래 있던 글자 뒤에 덧붙지 않고, 한글도 자판 상태와 무관하게 들어간다.
    입력란이 없거나 확인한 글자가 다르면 AdbError. 에이전트를 쓸 수 없으면 dump 방식(adb input text, 영문만)으로 넣는다.
    """
    want = text
    try:
        _send(serial, "set_text", text=want, timeout=1500)
    except _Unavailable:
        return _dump(serial).type_text(serial, text, seen=seen)
    got = None
    for i in range(VERIFY_READS):
        got = focused_text(serial)
        if got == want:
            return True
        if i < VERIFY_READS - 1:
            time.sleep(0.2)
    if got is None:
        raise AdbError("커서가 있는 입력란을 찾지 못했습니다. 입력란을 먼저 누르십시오.")
    raise AdbError(f"입력란 글자가 넣은 글자와 다릅니다(넣은 글자 {len(want)}자, 입력란 {len(got)}자). "
                   "입력란이 글자를 바꾸거나 막는지 확인하십시오.")


def press_key(serial: str, key: str) -> None:
    code = KEYS.get(key.lower())
    if code is None:
        raise RuntimeError(f"모르는 키: {key}")
    try:
        _send(serial, "key", code=code)
    except _Unavailable:
        _dump(serial).press_key(serial, code)
