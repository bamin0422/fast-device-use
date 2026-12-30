"""fast-device-use 엔진의 공개 API: 기기 목록, 바뀐 화면만 받는 스트림, 조작.

    from fast_device_use import engine
    dev = engine.devices()[0]
    for frame in engine.frames(dev.id):   # 화면이 바뀔 때만 JPEG 한 장
        ...
    engine.tap(dev.id, 0.5, 0.5)          # 좌표는 화면 크기에 대한 비율(0~1)

기기 id 는 'window:<번호>'(Mac 창, iPhone 미러링 창 포함), 'android:<일련번호>', 'ios:<UDID>'(케이블 iPhone·시뮬레이터, WDA) 다.
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
from collections.abc import Iterator
from dataclasses import asdict, dataclass

import numpy as np
from PIL import Image

from fast_device_use import android, driver, safety

STREAM_BIN = safety.ROOT / "native" / "bin" / "fast_device_use_stream"
H264_BIN = safety.ROOT / "native" / "bin" / "fast_device_use_h264"  # Android 연속 화면(screenrecord H.264) 디코더, macOS 만
PIX_DELTA = 18
CHANGE_MIN = 0.001
DESKTOP_KIND = {"darwin": "mac", "win32": "windows"}.get(sys.platform, "linux")


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    kind: str  # "mac" | "windows" | "linux" | "iphone"(미러링 창) | "android" | "ios"(케이블·시뮬레이터, WDA)
    width: int
    height: int


def _wins(devices: bool = True) -> list[dict]:
    return [w for w in driver.list_windows(devices=devices)
            if w["layer"] == 0 and w["bounds"]["width"] >= 200 and w["bounds"]["height"] >= 200]


def _device(w: dict) -> Device:
    size = (int(w["bounds"]["width"]), int(w["bounds"]["height"]))
    if w.get("platform") == "ios":
        return Device(f"ios:{w['serial']}", f"{w['app_name']} {w['serial']}", "ios", *size)
    if w.get("serial"):
        return Device(f"android:{w['serial']}", f"Android {w['serial']}", "android", *size)
    kind = "iphone" if w["app_name"] in ("iPhone Mirroring", "iPhone 미러링") else DESKTOP_KIND
    name = f"{w['app_name']} · {w['title']}" if w["title"] else w["app_name"]
    return Device(f"window:{w['window_id']}", name, kind, *size)


def devices() -> list[Device]:
    return [_device(w) for w in _wins()]


def devices_json() -> list[dict]:
    return [asdict(d) for d in devices()]


def _window(device_id: str) -> dict:
    for w in _wins(devices=device_id.startswith(("android:", "ios:"))):
        if _device(w).id == device_id:
            return w
    raise LookupError(f"기기를 찾지 못했습니다: {device_id}")


def changed(prev: np.ndarray | None, cur: np.ndarray) -> bool:
    if prev is None or prev.shape != cur.shape:
        return True
    return float((np.abs(cur - prev) > PIX_DELTA).mean()) >= CHANGE_MIN


def read_frame(pipe) -> tuple[dict, bytes] | None:
    """fast_device_use_stream 출력에서 프레임 하나를 읽는다. 끝이면 None."""
    line = pipe.readline()
    if not line:
        return None
    head = json.loads(line)
    body = pipe.read(head["len"])
    return (head, body) if len(body) == head["len"] else None


def _stream_frames(window_id: int, max_width: int, stop: threading.Event | None = None) -> Iterator[bytes]:
    p = subprocess.Popen([str(STREAM_BIN), str(window_id), str(max_width)],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if stop:  # 화면이 멈춰 있으면 읽기에서 막혀 있으므로, 중지 때 도우미를 끝낸다
        threading.Thread(target=lambda: (stop.wait(), p.kill()), daemon=True).start()
    try:
        while (frame := read_frame(p.stdout)) is not None:
            yield frame[1]
    finally:
        p.kill()
        p.wait()


def _poll_frames(w: dict, max_width: int, interval: float, stop: threading.Event | None = None) -> Iterator[bytes]:
    stop = stop or threading.Event()
    prev = None
    while not stop.is_set():
        shot = io.BytesIO()
        driver.window_screenshot(w["pid"], w["window_id"], shot, max_dim=max_width)
        img = Image.open(shot).convert("RGB")
        gray = np.asarray(img.convert("L").reduce(4), dtype=np.int16)
        if changed(prev, gray):
            prev = gray
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=60)
            yield buf.getvalue()
        stop.wait(interval)


def frames(device_id: str, *, max_width: int = 1280, interval: float = 0.1,
           stop: threading.Event | None = None) -> Iterator[bytes]:
    """화면이 바뀔 때만 JPEG 을 내놓는다. Mac 창은 ScreenCaptureKit 스트림, Android 는 adb 폴링이다."""
    w = _window(device_id)
    if not w.get("serial") and STREAM_BIN.exists():
        return _stream_frames(w["window_id"], max_width, stop)
    return _poll_frames(w, max_width, interval, stop)


def _point(w: dict, rx: float, ry: float) -> tuple[float, float]:
    if not (0 <= rx <= 1 and 0 <= ry <= 1):
        raise ValueError("좌표는 0~1 비율입니다")
    b = w["bounds"]
    return b["x"] + rx * b["width"], b["y"] + ry * b["height"]


def tap(device_id: str, rx: float, ry: float) -> None:
    safety.checkpoint()
    w = _window(device_id)
    driver.click_screen_point(w, *_point(w, rx, ry), glide_ms=0)


def type_text(device_id: str, text: str) -> bool | None:
    safety.checkpoint()
    return driver.type_text(_window(device_id), text)


def key(device_id: str, name: str) -> None:
    safety.checkpoint()
    driver.press_key(_window(device_id), name)


def scroll(device_id: str, direction: str, amount: int = 3) -> None:
    safety.checkpoint()
    if direction not in ("up", "down", "left", "right"):
        raise ValueError("direction 은 up/down/left/right 입니다")
    driver.scroll(_window(device_id), direction, max(1, min(int(amount), 20)))


__all__ = ["Device", "android", "devices", "devices_json", "frames", "tap", "type_text", "key", "scroll"]
