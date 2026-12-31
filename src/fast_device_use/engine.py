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
import os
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
# 작은 구역 변화: 화면 전체 비율은 문턱 아래여도, 축소 흑백 TILE×TILE 칸(원본 약 32픽셀) 창 하나에서 TILE_CELLS 칸 넘게
# 바뀌면 바뀐 것으로 본다. 창은 STEP 칸씩 겹쳐 놓아 타일 경계에 걸친 글자도 한 창에 들어간다.
# 한 줄 입력의 글자 하나(16칸 안팎)는 넘고, 1픽셀 커서 깜빡임(4칸 안팎)은 넘지 못한다.
TILE, STEP = 8, 4
TILE_CELLS = int(os.environ.get("FAST_DEVICE_USE_TILE_CELLS", "10"))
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


def tile_sums(mask: np.ndarray) -> np.ndarray:
    """바뀐 칸 마스크를 STEP 칸 간격으로 놓은 TILE×TILE 창마다 센다. 결과 [i, j] 는 칸 (STEP*i, STEP*j) 에서 시작하는 창."""
    h, w = mask.shape
    gh, gw = -(-h // STEP), -(-w // STEP)
    pad = np.zeros((gh * STEP + TILE, gw * STEP + TILE), dtype=np.int32)
    pad[:h, :w] = mask
    s = np.zeros((pad.shape[0] + 1, pad.shape[1] + 1), dtype=np.int32)
    s[1:, 1:] = pad.cumsum(0).cumsum(1)
    ys, xs = np.arange(gh)[:, None] * STEP, np.arange(gw)[None, :] * STEP
    return s[ys + TILE, xs + TILE] - s[ys, xs + TILE] - s[ys + TILE, xs] + s[ys, xs]


def tile_cells(hot: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    """tile_sums 격자의 창 마스크를 칸 마스크로 펼친다(창이 덮는 칸 전부)."""
    blocks = hot.copy()
    k = TILE // STEP
    for dy in range(k):
        for dx in range(k):
            if dy or dx:
                blocks[dy:, dx:] |= hot[:hot.shape[0] - dy, :hot.shape[1] - dx]
    return np.kron(blocks, np.ones((STEP, STEP), dtype=bool))[:shape[0], :shape[1]]


def tile_counts(prev: np.ndarray, cur: np.ndarray) -> np.ndarray:
    return tile_sums(np.abs(cur - prev) > PIX_DELTA)


def small_change(prev: np.ndarray | None, cur: np.ndarray, busy: np.ndarray | None = None) -> bool:
    """화면 전체로는 문턱 아래인 작은 구역 변화가 있는가. busy 는 조작과 무관하게 바뀌던 타일(시계·동영상)이며 뺀다."""
    if prev is None or prev.shape != cur.shape:
        return False
    hot = tile_counts(prev, cur) >= TILE_CELLS
    if busy is not None and busy.shape == hot.shape:
        hot &= ~busy
    return bool(hot.any())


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
