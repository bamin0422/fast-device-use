"""Android 기기·에뮬레이터 백엔드(adb). 좌표는 기기 화면 픽셀이다.

driver 가 '창'처럼 다룰 수 있도록 기기 하나를 창 사전 하나로 돌려준다.
"""
from __future__ import annotations

import atexit
import base64
import copy
import hashlib
import io
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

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


# 입력(tap·swipe·text·keyevent)은 기기마다 열어 둔 `adb shell` 하나로 보낸다. 명령마다 adb 클라이언트를 새로 띄우고
# 기기 쪽 셸 세션을 새로 여는 비용을 없앤다(adb 의 shell: 서비스, AOSP input.sh). 근거: docs/PERFORMANCE_RESEARCH.md 6.2절.
PERSIST = os.environ.get("FAST_DEVICE_USE_ADB_PERSIST", "1") != "0"
_SHELLS: dict[str, "_Shell"] = {}
_SHELLS_LOCK = threading.Lock()


class _Shell:
    """기기 하나에 열어 둔 `adb -s <serial> shell`. 명령 뒤에 표지와 종료 코드를 찍어 끝을 안다."""

    def __init__(self, serial: str):
        self.serial = serial
        self.lock = threading.Lock()
        self.n = 0
        self.p = subprocess.Popen([ADB, "-s", serial, "shell"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL)
        # Windows 의 select 는 파이프를 받지 않는다. 명령을 보낸 뒤 실패하면 같은 입력이 두 번 나가므로 읽기는 스레드가 맡는다.
        self.out: queue.SimpleQueue[bytes] = queue.SimpleQueue()
        threading.Thread(target=self._read, args=(self.p.stdout.fileno(), self.out), name=f"adb-shell-{serial}",
                         daemon=True).start()

    @staticmethod
    def _read(fd: int, out: queue.SimpleQueue) -> None:
        while True:
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                chunk = b""
            out.put(chunk)  # 빈 값은 끝났다는 표시
            if not chunk:
                return

    def alive(self) -> bool:
        return self.p.poll() is None

    def run(self, cmd: str, timeout: float) -> tuple[int, str]:
        with self.lock:
            self.n += 1
            mark = f"__fdu_{os.getpid()}_{self.n}__"
            self.p.stdin.write(f"{cmd} 2>&1; echo {mark}$?\n".encode())
            self.p.stdin.flush()
            buf, deadline = b"", time.monotonic() + timeout
            while True:
                i = buf.find(mark.encode())
                if i >= 0 and buf.find(b"\n", i) >= 0:
                    j = buf.find(b"\n", i)
                    return int(buf[i + len(mark):j].strip() or b"1"), buf[:i].decode(errors="replace")
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError
                try:
                    chunk = self.out.get(timeout=left)
                except queue.Empty:
                    raise TimeoutError from None
                if not chunk:
                    raise EOFError("adb shell 이 끝났습니다")
                buf += chunk

    def close(self) -> None:
        if self.p.poll() is None:
            self.p.kill()
        try:
            self.p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
        for pipe in (self.p.stdin, self.p.stdout):
            try:
                pipe.close()
            except OSError:
                pass


def close_shells() -> None:
    with _SHELLS_LOCK:
        shells = list(_SHELLS.values())
        _SHELLS.clear()
    for sh in shells:
        sh.close()


atexit.register(close_shells)


def _shell(serial: str) -> "_Shell | None":
    """기기에 열어 둔 셸. 없거나 끊겼으면 새로 연다. 열지 못하면 None."""
    with _SHELLS_LOCK:
        sh = _SHELLS.get(serial)
        if sh is None or not sh.alive():
            try:
                sh = _SHELLS[serial] = _Shell(serial)
            except OSError:
                sh = None
        return sh


def _drop_shell(serial: str, sh: "_Shell") -> None:
    with _SHELLS_LOCK:
        if _SHELLS.get(serial) is sh:
            _SHELLS.pop(serial)
    sh.close()
    invalidate()


def _input(serial: str, *args: str, timeout: float = 20) -> None:
    """`input <args>`. 열어 둔 셸로 보내고, 셸이 끊기거나 멈추면 그 셸을 버리고 한 번만 새 adb 프로세스로 보낸다."""
    cmd = " ".join(("input", *args))  # adb 도 인자를 공백으로 이어 기기 셸에 넘긴다(같은 해석)
    if PERSIST and ADB and "\n" not in cmd:
        sh = _shell(serial)
        if sh is not None:
            try:
                rc, out = sh.run(cmd, timeout)
            except (TimeoutError, EOFError, OSError, ValueError):
                _drop_shell(serial, sh)
            else:
                if rc != 0:
                    raise AdbError(f"adb 실패: {out.strip()[:200]}")
                return
    _adb(serial, "shell", *("input", *args), timeout=timeout)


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


def parse_ui(xml: str) -> list[dict]:
    """`uiautomator dump` XML → driver.window_elements 와 같은 모양의 요소 목록."""
    out = []
    for n in ET.fromstring(xml).iter("node"):
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.get("bounds", ""))
        label, desc = n.get("text", "").strip(), n.get("content-desc", "").strip()
        if not m or not (label or desc or n.get("clickable") == "true"):
            continue
        x0, y0, x1, y1 = map(int, m.groups())
        out.append({"role": n.get("class", "").rsplit(".", 1)[-1], "label": label, "description": desc,
                    "frame": {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}})
    return out


def elements(serial: str) -> list[dict]:
    raw = _adb(serial, "exec-out", "uiautomator", "dump", "/dev/tty")
    return parse_ui(raw[raw.index("<?xml"):raw.rindex("</hierarchy>") + len("</hierarchy>")])


def tap(serial: str, x: float, y: float) -> None:
    _input(serial, "tap", str(round(x)), str(round(y)))


def swipe(serial: str, x0: float, y0: float, x1: float, y1: float, ms: int = 200) -> None:
    _input(serial, "swipe", *(str(round(v)) for v in (x0, y0, x1, y1)), str(ms))


def input_text_args(text: str) -> str:
    """`input text` 에 넘길 인자. 기기 셸이 다시 해석하므로 따옴표로 감싼다."""
    if not text.isascii():
        raise RuntimeError("adb input text 는 영문·숫자·기호만 넣을 수 있습니다(한글 입력 미지원).")
    return shlex.quote(text.replace(" ", "%s"))


# 비 ASCII 글자(한글·이모지 등)는 `input text` 로 넣을 수 없다. 패키지에 든 작은 dex(native/android/FduPaste.java)를
# app_process 로 셸 권한에서 띄워, 클립보드에 넣고 붙여넣기 키를 보낸 뒤 원래 클립보드를 되돌린다. 앱 설치와 키보드 변경이 없다.
PASTE_DEX = Path(__file__).with_name("fdu_paste.dex")
_PUSHED: dict[str, str] = {}  # 일련번호 → 기기에 올린 dex 경로. 프로세스가 끝날 때 지운다.
_PUSHED_LOCK = threading.Lock()


def _paste_dex(serial: str) -> str:
    """기기에 올린 도우미 경로. 이 프로세스에서 처음이면 올린다(내용이 바뀌면 이름도 바뀐다)."""
    data = PASTE_DEX.read_bytes()
    path = f"/data/local/tmp/fdu_paste_{hashlib.sha256(data).hexdigest()[:12]}.dex"
    with _PUSHED_LOCK:
        if _PUSHED.get(serial) != path:
            _adb(serial, "push", str(PASTE_DEX), path, timeout=30)
            _PUSHED[serial] = path
    return path


def paste_command(path: str, text: str) -> str:
    """도우미를 띄우는 기기 셸 명령. 글자는 base64 로 넘겨 따옴표·줄바꿈·셸 특수문자를 셸이 해석하지 않게 한다."""
    b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
    return f"CLASSPATH={shlex.quote(path)} app_process / FduPaste {b64}"


def _remove_pushed() -> None:
    with _PUSHED_LOCK:
        items = list(_PUSHED.items())
        _PUSHED.clear()
    for serial, path in items:
        try:
            _run(["-s", serial, "shell", "rm", "-f", path], timeout=3)
        except AdbError:
            pass


atexit.register(_remove_pushed)


def _paste(serial: str, text: str, timeout: float = 20) -> str:
    """도우미로 붙여넣는다. 명령을 보낸 뒤에는 다시 보내지 않는다(같은 글자가 두 번 들어가지 않게).
    돌려주는 값은 클립보드 처리 결과("ok restored" 따위)이며 글자 내용은 담지 않는다."""
    cmd = paste_command(_paste_dex(serial), text)
    sh = _shell(serial) if PERSIST and ADB else None
    if sh is not None:
        try:
            rc, out = sh.run(cmd, timeout)
        except (TimeoutError, EOFError, OSError, ValueError) as e:
            _drop_shell(serial, sh)
            raise AdbError("붙여넣기 도우미가 응답하지 않았습니다. 입력란을 확인한 뒤 다시 시도하십시오"
                           "(같은 글자가 두 번 들어가지 않도록 다시 보내지 않았습니다).") from e
    else:
        out = _adb(serial, "shell", cmd, timeout=timeout)
    status = (out.strip().splitlines() or [""])[-1].strip()
    if not status.startswith("ok"):
        with _PUSHED_LOCK:  # 기기가 다시 켜져 /data/local/tmp 가 비었을 수 있다. 다음 입력 때 다시 올린다.
            _PUSHED.pop(serial, None)
        raise AdbError(f"붙여넣기 도우미 실패: {status[:120] or '응답 없음'}")
    if not status.startswith(("ok restored", "ok cleared")):  # 넣은 글자가 기기 클립보드에 남았다(내용은 적지 않는다)
        print("경고: 기기 클립보드를 되돌리지 못했습니다. 입력한 글자가 클립보드에 남아 있을 수 있습니다.", file=sys.stderr)
    return status


def focused_text(serial: str) -> str | None:
    """커서가 있는 입력란의 글자. 읽을 수 없으면(입력란 아님·비밀번호란·덤프 실패) None."""
    try:
        raw = _adb(serial, "exec-out", "uiautomator", "dump", "/dev/tty")
        root = ET.fromstring(raw[raw.index("<?xml"):raw.rindex("</hierarchy>") + len("</hierarchy>")])
    except (AdbError, ValueError, ET.ParseError):
        return None
    for n in root.iter("node"):
        if n.get("focused") == "true" and n.get("password") != "true" and n.get("class", "").endswith(("EditText", "TextView")):
            return n.get("text", "")
    return None


_TYPE_MISMATCH = ("입력한 글자가 입력란에 그대로 들어가지 않았습니다. 기기 키보드를 영문으로 바꾸거나 "
                  "ADBKeyboard 를 기본 키보드로 설정한 뒤, 입력란을 지우고 다시 시도하십시오.")
_PASTE_MISMATCH = ("붙여넣은 글자가 입력란에 그대로 들어가지 않았습니다. 입력란이 붙여넣기를 받지 않거나 글자 수 제한이 있을 수 "
                   "있습니다. 입력란을 지우고 다시 시도하십시오.")


def _one_line(s: str) -> str:
    """비교용. 한 줄 입력란은 붙여넣은 줄바꿈을 공백으로 바꾸므로(설정 검색창에서 확인) 줄바꿈을 공백으로 본다."""
    return re.sub(r"\r\n|\r|\n", " ", s).casefold()


def type_text(serial: str, text: str, seen=None) -> bool:
    """입력하고 입력란에 그대로 들어갔는지 확인한다. 확인할 수 없었으면 False, 다르게 들어갔으면 예외.

    영문·숫자·기호(ASCII)만 있으면 `input text` 로 키를 보낸다. 한글 자판이 켜져 있으면 영문이 한글로 조합된다.
    한글·이모지 같은 비 ASCII 가 하나라도 있으면 글자 전체를 붙여넣기 도우미로 한 번에 넣는다(_paste).
    seen(since=None) 이 있으면 화면 OCR 로 먼저 확인한다: 입력 뒤 화면에 그 글자가 전보다 많이 보이면 통과.
    늘지 않았으면(비밀번호 칸·한글로 조합됨·OCR 이 못 읽음) 입력 뒤 접근성 트리로 한 번 확인한다.
    이때는 입력 전 트리를 읽지 않았으므로, 입력란에 같은 글자가 원래 있었으면 실패를 놓칠 수 있다.
    """
    if text.isascii():
        args = input_text_args(text)
        norm = str.casefold  # 자동 대문자는 넘어간다
        want = norm(text.replace("%s", " "))
        send, mismatch = (lambda: _input(serial, "text", args)), _TYPE_MISMATCH
    else:
        if not PASTE_DEX.is_file():  # 도우미가 빠진 설치면 아무것도 보내기 전에 멈춘다
            raise AdbError(f"한글 등 비 ASCII 입력 도우미가 설치본에 없습니다({PASTE_DEX.name}). 다시 설치하십시오.")
        norm = _one_line
        want = norm(text)
        send, mismatch = (lambda: _paste(serial, text)), _PASTE_MISMATCH
    if seen is not None:
        before_n = seen()
        if before_n is not None:
            t = time.perf_counter()
            send()
            after_n = seen(t)
            if after_n is not None and after_n > before_n:
                return True
            after = focused_text(serial)
            if after is None:
                return False
            if want in norm(after):
                return True
            raise AdbError(mismatch)
    before = focused_text(serial)
    send()
    if before is None:
        return False
    for _ in range(3):
        time.sleep(0.3)
        after = focused_text(serial)
        if after is None:
            return False
        if norm(after).count(want) > norm(before).count(want):
            return True
    raise AdbError(mismatch)


def press_key(serial: str, key: str) -> None:
    code = KEYS.get(key.lower())
    if code is None:
        raise RuntimeError(f"모르는 키: {key}")
    _input(serial, "keyevent", str(code))
