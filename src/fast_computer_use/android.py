"""Android 기기·에뮬레이터 백엔드(adb). 좌표는 기기 화면 픽셀이다.

driver 가 '창'처럼 다룰 수 있도록 기기 하나를 창 사전 하나로 돌려준다.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import xml.etree.ElementTree as ET

ADB = os.environ.get("FAST_COMPUTER_USE_ADB") or shutil.which("adb") or ""
KEYS = {"return": 66, "enter": 66, "back": 4, "escape": 4, "tab": 61, "delete": 67, "home": 3,
        "space": 62, "up": 19, "down": 20, "left": 21, "right": 22}


def _adb(serial: str, *args: str, binary: bool = False, timeout: float = 20):
    r = subprocess.run([ADB, "-s", serial, *args], capture_output=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"adb 실패: {r.stderr.decode(errors='replace').strip()[:200]}")
    return r.stdout if binary else r.stdout.decode(errors="replace")


def parse_devices(text: str) -> list[str]:
    """`adb devices` 출력에서 사용할 수 있는 기기의 일련번호만 고른다."""
    return [p[0] for p in (line.split() for line in text.splitlines()[1:]) if len(p) >= 2 and p[1] == "device"]


def list_devices() -> list[dict]:
    if not ADB:
        return []
    r = subprocess.run([ADB, "devices"], capture_output=True, text=True, timeout=10)
    out = []
    for i, serial in enumerate(parse_devices(r.stdout)):
        sizes = re.findall(r"(\d+)x(\d+)", _adb(serial, "shell", "wm", "size"))
        if not sizes:
            continue
        w, h = map(int, sizes[-1])  # Override size 가 있으면 마지막 줄이 실제 값이다
        out.append({"window_id": -(i + 1), "pid": 0, "serial": serial, "app_name": "Android", "title": serial,
                    "layer": 0, "z_index": 10_000 + i, "bounds": {"x": 0.0, "y": 0.0, "width": w, "height": h}})
    return out


def screenshot(serial: str, out: str) -> None:
    with open(out, "wb") as f:
        f.write(_adb(serial, "exec-out", "screencap", "-p", binary=True))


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


def type_text(serial: str, text: str) -> None:
    _adb(serial, "shell", "input", "text", input_text_args(text))


def press_key(serial: str, key: str) -> None:
    code = KEYS.get(key.lower())
    if code is None:
        raise RuntimeError(f"모르는 키: {key}")
    _adb(serial, "shell", "input", "keyevent", str(code))
