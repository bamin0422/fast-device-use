"""기기 에이전트를 쓸 수 없을 때의 Android 경로: `uiautomator dump` 로 화면 트리를 읽고 `adb shell input` 으로 조작한다.

에이전트(android_agent)가 뜨지 않거나 도중에 끊기면 android.py 가 이 모듈로 돌아간다. 0.3.0 공개판과 같은 방식이며,
한 번 읽는 데 실기 약 2.4초가 든다(uiautomator 가 매번 새 프로세스로 접근성 연결을 맺고 waitForIdle 을 기다린다).
입력은 기기마다 열어 둔 `adb shell` 하나로 보낸다(명령마다 adb 클라이언트를 띄우지 않는다).
"""
from __future__ import annotations

import atexit
import os
import queue
import re
import shlex
import subprocess
import threading
import time
import xml.etree.ElementTree as ET

PERSIST = os.environ.get("FAST_DEVICE_USE_ADB_PERSIST", "1") != "0"
_SHELLS: dict[str, "_Shell"] = {}
_SHELLS_LOCK = threading.Lock()


def _android():
    from fast_device_use import android
    return android


class _Shell:
    """기기 하나에 열어 둔 `adb -s <serial> shell`. 명령 뒤에 표지와 종료 코드를 찍어 끝을 안다."""

    def __init__(self, serial: str):
        self.serial = serial
        self.lock = threading.Lock()
        self.n = 0
        self.p = subprocess.Popen([_android().ADB, "-s", serial, "shell"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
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


def _input(serial: str, *args: str, timeout: float = 20) -> None:
    """`input <args>`. 열어 둔 셸로 보내고, 셸이 끊기거나 멈추면 그 셸을 버리고 한 번만 새 adb 프로세스로 보낸다."""
    a = _android()
    cmd = " ".join(("input", *args))  # adb 도 인자를 공백으로 이어 기기 셸에 넘긴다(같은 해석)
    if PERSIST and a.ADB and "\n" not in cmd:
        with _SHELLS_LOCK:
            sh = _SHELLS.get(serial)
            if sh is None or not sh.alive():
                try:
                    sh = _SHELLS[serial] = _Shell(serial)
                except OSError:
                    sh = None
        if sh is not None:
            try:
                rc, out = sh.run(cmd, timeout)
            except (TimeoutError, EOFError, OSError, ValueError):
                with _SHELLS_LOCK:
                    if _SHELLS.get(serial) is sh:
                        _SHELLS.pop(serial)
                sh.close()
                a.invalidate()
            else:
                if rc != 0:
                    raise a.AdbError(f"adb 실패: {out.strip()[:200]}")
                return
    a._adb(serial, "shell", *("input", *args), timeout=timeout)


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


def dump_xml(serial: str) -> str:
    """`uiautomator dump` 에서 XML 부분만 잘라 낸다. XML 이 없으면(화면 전환 중 `null root node` 등) AdbError."""
    a = _android()
    raw = a._adb(serial, "exec-out", "uiautomator", "dump", "/dev/tty")
    start, end = raw.find("<?xml"), raw.rfind("</hierarchy>")
    if start < 0 or end < start:
        raise a.AdbError(f"화면 구조를 읽지 못했습니다: {raw.strip()[:200] or '빈 응답'}")
    return raw[start:end + len("</hierarchy>")]


def elements(serial: str) -> list[dict]:
    xml = dump_xml(serial)
    try:
        return parse_ui(xml)
    except ET.ParseError as e:
        raise _android().AdbError(f"화면 구조를 해석하지 못했습니다: {e}") from e


def tap(serial: str, x: float, y: float) -> None:
    _input(serial, "tap", str(round(x)), str(round(y)))


def swipe(serial: str, x0: float, y0: float, x1: float, y1: float, ms: int = 200) -> None:
    _input(serial, "swipe", *(str(round(v)) for v in (x0, y0, x1, y1)), str(ms))


def press_key(serial: str, code: int) -> None:
    _input(serial, "keyevent", str(code))


def foreground(serial: str) -> str:
    """앞 화면 앱의 패키지 이름(dumpsys). 모르면 빈 문자열."""
    out = _android()._adb(serial, "shell", "dumpsys activity activities | grep -m1 -E 'topResumedActivity|mResumedActivity'")
    m = re.search(r"\s([\w.]+)/", out)
    return m.group(1) if m else ""


def input_text_args(text: str) -> str:
    """`input text` 에 넘길 인자. 기기 셸이 다시 해석하므로 따옴표로 감싼다."""
    if not text.isascii():
        raise _android().AdbError("에이전트 없이 쓰는 adb input text 는 영문·숫자·기호만 넣을 수 있습니다(한글 입력 미지원).")
    return shlex.quote(text.replace(" ", "%s"))


def focused_text(serial: str) -> str | None:
    """커서가 있는 입력란의 글자. 읽을 수 없으면(입력란 아님·비밀번호란·덤프 실패) None."""
    try:
        root = ET.fromstring(dump_xml(serial))
    except (_android().AdbError, ET.ParseError):
        return None
    for n in root.iter("node"):
        if n.get("focused") == "true" and n.get("password") != "true" and n.get("class", "").endswith(("EditText", "TextView")):
            return n.get("text", "")
    return None


TYPE_MISMATCH = ("입력한 글자가 입력란에 그대로 들어가지 않았습니다. 기기 키보드를 영문으로 바꾸거나 "
                 "ADBKeyboard 를 기본 키보드로 설정한 뒤, 입력란을 지우고 다시 시도하십시오.")
VERIFY_READS = 3  # 입력란 갱신이 늦을 때 다시 읽는 횟수(0.3초 간격)


def type_text(serial: str, text: str, seen=None) -> bool:
    """입력하고 입력란에 그대로 들어갔는지 확인한다. 확인할 수 없었으면 False, 다르게 들어갔으면 예외.

    `input text` 는 키 입력이라 한글 자판이 켜져 있으면 영문이 한글로 조합된다.
    seen(since=None) 이 있으면 화면 OCR 로 먼저 확인한다: 입력 뒤 화면에 그 글자가 전보다 많이 보이면 통과.
    그렇지 않으면 입력 뒤 접근성 트리를 읽는다. 입력은 커서 자리(끝)에 들어가므로 입력란 글자가 넣은 글자로 끝나면 통과한다.
    입력 전 트리는 읽지 않는다(한 번에 약 2.4초). 그래서 입력란이 원래 넣을 글자로 끝나 있었고 입력이 사라졌다면
    통과로 볼 수 있다. 그때도 입력란은 넣으려던 글자로 끝나 있다.
    """
    a = _android()
    args = input_text_args(text)
    want = text.casefold()  # 자동 대문자는 넘어간다
    if seen is not None:
        before_n = seen()
        if before_n is not None:
            t = time.perf_counter()
            _input(serial, "text", args)
            after_n = seen(t)
            if after_n is not None and after_n > before_n:
                return True
            after = focused_text(serial)
            if after is None:
                return False
            if after.casefold().endswith(want):
                return True
            raise a.AdbError(TYPE_MISMATCH)
    _input(serial, "text", args)
    for i in range(VERIFY_READS):
        after = focused_text(serial)
        if after is None:
            return False
        if after.casefold().endswith(want):
            return True
        if i < VERIFY_READS - 1:
            time.sleep(0.3)
    raise a.AdbError(TYPE_MISMATCH)
