"""Android 기기·에뮬레이터 백엔드(adb). 좌표는 기기 화면 픽셀이다.

driver 가 '창'처럼 다룰 수 있도록 기기 하나를 창 사전 하나로 돌려준다.
"""
from __future__ import annotations

import io
import os
import re
import shlex
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET

ADB = os.environ.get("FAST_DEVICE_USE_ADB") or shutil.which("adb") or ""
KEYS = {"return": 66, "enter": 66, "back": 4, "escape": 4, "tab": 61, "delete": 67, "home": 3,
        "space": 62, "up": 19, "down": 20, "left": 21, "right": 22}


class AdbError(RuntimeError):
    pass


def _run(args: list[str], timeout: float, **kw) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([ADB, *args], capture_output=True, timeout=timeout, **kw)
    except subprocess.TimeoutExpired as e:
        raise AdbError(f"adb 가 {timeout:.0f}초 안에 응답하지 않았습니다. 기기 연결을 확인하십시오.") from e
    except OSError as e:
        raise AdbError(f"adb 를 실행하지 못했습니다: {e}") from e


def _adb(serial: str, *args: str, binary: bool = False, timeout: float = 20):
    r = _run(["-s", serial, *args], timeout)
    if r.returncode != 0:
        raise AdbError(f"adb 실패: {r.stderr.decode(errors='replace').strip()[:200]}")
    return r.stdout if binary else r.stdout.decode(errors="replace")


def parse_devices(text: str) -> list[str]:
    """`adb devices` 출력에서 사용할 수 있는 기기의 일련번호만 고른다."""
    return [p[0] for p in (line.split() for line in text.splitlines()[1:]) if len(p) >= 2 and p[1] == "device"]


def list_devices() -> list[dict]:
    if not ADB:
        return []
    try:
        r = _run(["devices"], 10, text=True)
    except AdbError:
        return []  # adb 가 멈춰도 컴퓨터 창 목록은 나와야 한다
    out = []
    for i, serial in enumerate(parse_devices(r.stdout)):
        try:
            sizes = re.findall(r"(\d+)x(\d+)", _adb(serial, "shell", "wm", "size", timeout=10))
        except AdbError:
            continue
        if not sizes:
            continue
        w, h = map(int, sizes[-1])  # Override size 가 있으면 마지막 줄이 실제 값이다
        out.append({"window_id": -(i + 1), "pid": 0, "serial": serial, "app_name": "Android", "title": serial,
                    "layer": 0, "z_index": 10_000 + i, "bounds": {"x": 0.0, "y": 0.0, "width": w, "height": h}})
    return out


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
    _adb(serial, "shell", "input", "tap", str(round(x)), str(round(y)))


def swipe(serial: str, x0: float, y0: float, x1: float, y1: float, ms: int = 200) -> None:
    _adb(serial, "shell", "input", "swipe", *(str(round(v)) for v in (x0, y0, x1, y1)), str(ms))


def input_text_args(text: str) -> str:
    """`input text` 에 넘길 인자. 기기 셸이 다시 해석하므로 따옴표로 감싼다."""
    if not text.isascii():
        raise RuntimeError("adb input text 는 영문·숫자·기호만 넣을 수 있습니다(한글 입력 미지원).")
    return shlex.quote(text.replace(" ", "%s"))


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


def type_text(serial: str, text: str) -> bool:
    """입력하고 입력란에 그대로 들어갔는지 확인한다. 확인할 수 없었으면 False, 다르게 들어갔으면 예외.

    `input text` 는 키 입력이라 한글 자판이 켜져 있으면 영문이 한글로 조합된다.
    """
    args = input_text_args(text)
    want = text.replace("%s", " ").casefold()  # 자동 대문자는 넘어간다
    before = focused_text(serial)
    _adb(serial, "shell", "input", "text", args)
    if before is None:
        return False
    for _ in range(3):
        time.sleep(0.3)
        after = focused_text(serial)
        if after is None:
            return False
        if after.casefold().count(want) > before.casefold().count(want):
            return True
    raise AdbError("입력한 글자가 입력란에 그대로 들어가지 않았습니다. 기기 키보드를 영문으로 바꾸거나 "
                   "ADBKeyboard 를 기본 키보드로 설정한 뒤, 입력란을 지우고 다시 시도하십시오.")


def press_key(serial: str, key: str) -> None:
    code = KEYS.get(key.lower())
    if code is None:
        raise RuntimeError(f"모르는 키: {key}")
    _adb(serial, "shell", "input", "keyevent", str(code))
