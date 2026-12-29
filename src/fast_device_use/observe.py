"""화면 관찰: 낮춘 해상도로 캡처 → 이전 프레임과 차분 → 바뀐 영역만 잘라서 넘긴다.

속도 장치
- 해상도 낮추기: 창 캡처를 긴 변 MAX_DIM 픽셀로 받는다.
- 차분 임계치: 1/4 축소 흑백에서 바뀐 픽셀 비율이 CHANGE_MIN 미만이면 '변화 없음'만 돌려준다(이미지 없음).
- 바뀐 영역만 잘라 보내기: 변화 상자(bbox)에 여백을 붙여 잘라 낸 PNG 를 넘긴다.
- 겹쳐 돌리기: 조작 직후 다음 프레임 캡처·차분을 백그라운드 스레드로 미리 시작한다(prefetch).
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from fast_device_use import driver

MAX_DIM = int(os.environ.get("FAST_DEVICE_USE_MAX_DIM", "1280"))
CHANGE_MIN = float(os.environ.get("FAST_DEVICE_USE_CHANGE_MIN", "0.004"))  # 0.4%
PIX_DELTA = 18
PAD = 24
BASE = Path(tempfile.gettempdir()) / "fast-device-use-frames"
TMP = BASE / str(os.getpid())  # 프로세스마다 따로: 다른 프로세스의 프레임을 지우지 않는다
KEEP = 20          # 화면 캡처는 민감할 수 있으므로 최근 것만 남긴다
STALE_S = 3600     # 강제 종료된 프로세스가 남긴 것


def prune(keep: int = KEEP) -> None:
    files = []
    for p in TMP.glob("*.png"):
        try:
            files.append((p.stat().st_mtime_ns, p.name, p))
        except OSError:
            pass
    for *_, p in sorted(files)[:-keep or None]:
        p.unlink(missing_ok=True)


def sweep_stale() -> None:
    for p in BASE.glob("*"):
        try:
            if p != TMP and time.time() - p.stat().st_mtime > STALE_S:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        except OSError:
            pass


def cleanup() -> None:
    shutil.rmtree(TMP, ignore_errors=True)


sweep_stale()
atexit.register(cleanup)


@dataclass
class Frame:
    path: str
    win: dict
    scale: float              # 이미지 픽셀 / 화면 포인트
    gray: np.ndarray          # 1/4 축소 흑백
    t: float = field(default_factory=time.time)
    capture_ms: float = 0.0


def window_to_screen(win: dict, scale: float, x: float, y: float) -> tuple[float, float]:
    b = win["bounds"]
    return b["x"] + x / scale, b["y"] + y / scale


def capture(win: dict, max_dim: int = MAX_DIM) -> Frame:
    t0 = time.perf_counter()
    TMP.mkdir(parents=True, exist_ok=True)
    prune(KEEP - 1)
    out = str(TMP / f"w{win['window_id']}_{int(time.time() * 1000)}.png")
    meta = driver.window_screenshot(win["pid"], win["window_id"], out, max_dim=max_dim)
    img = Image.open(out).convert("L")
    scale = img.width / win["bounds"]["width"]
    small = np.asarray(img.reduce(4), dtype=np.int16)
    return Frame(path=out, win={**win, "title": meta.get("window_title") or win.get("title")},
                 scale=scale, gray=small, capture_ms=(time.perf_counter() - t0) * 1000)


def diff(prev: Frame | None, cur: Frame) -> dict:
    """{changed, fraction, bbox(이미지 픽셀) | None}"""
    if prev is None or prev.gray.shape != cur.gray.shape or prev.win["window_id"] != cur.win["window_id"]:
        h, w = cur.gray.shape
        return {"changed": True, "fraction": 1.0, "bbox": [0, 0, w * 4, h * 4], "reason": "first_or_resized"}
    mask = np.abs(cur.gray - prev.gray) > PIX_DELTA
    frac = float(mask.mean())
    if frac < CHANGE_MIN:
        return {"changed": False, "fraction": round(frac, 5), "bbox": None}
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = xs.min() * 4, (xs.max() + 1) * 4, ys.min() * 4, (ys.max() + 1) * 4
    return {"changed": True, "fraction": round(frac, 5), "bbox": [int(x0), int(y0), int(x1), int(y1)]}


def crop(frame: Frame, bbox: list[int]) -> str:
    img = Image.open(frame.path)
    x0, y0, x1, y1 = bbox
    box = (max(0, x0 - PAD), max(0, y0 - PAD), min(img.width, x1 + PAD), min(img.height, y1 + PAD))
    out = frame.path.replace(".png", "_crop.png")
    img.crop(box).save(out, optimize=False, compress_level=1)
    return out


def ax_summary(win: dict, max_chars: int = 1800) -> str:
    """접근성 트리 요약(버튼·입력란 위주 앞부분)."""
    try:
        d = driver.window_state(win["pid"], win["window_id"], include_screenshot=False,
                                max_elements=120, max_depth=12)
    except driver.DriverError as e:
        return f"(접근성 트리 읽기 실패: {str(e)[:160]})"
    keep = []
    for line in d.get("tree_markdown", "").splitlines():
        s = line.strip()
        if any(r in s for r in ("AXMenuBar", "AXMenuItem", "AXMenu ")):
            continue
        if "[" in s and ("AXButton" in s or "AXTextField" in s or "AXComboBox" in s or "AXLink" in s
                         or "AXHeading" in s or "AXSearchField" in s or "AXTextArea" in s
                         or "AXCheckBox" in s or "AXRadioButton" in s or "AXWebArea" in s):
            keep.append(s)
    text = "\n".join(keep)
    return text[:max_chars] + ("\n…" if len(text) > max_chars else "")


class Observer:
    """창 하나를 지켜보며 마지막으로 '보고한' 프레임과 비교한다."""

    def __init__(self):
        self.reported: Frame | None = None
        self.latest: Frame | None = None
        self._prefetch: threading.Thread | None = None
        self._lock = threading.Lock()
        self.stats = {"observe_calls": 0, "images_sent": 0, "bytes_sent": 0, "skipped_no_change": 0}

    # -- 겹쳐 돌리기 --
    def prefetch(self, win: dict, delay_s: float = 0.15) -> None:
        def run():
            time.sleep(delay_s)
            try:
                f = capture(win)
                with self._lock:
                    self.latest = f
            except Exception:
                pass
        self._prefetch = threading.Thread(target=run, daemon=True)
        self._prefetch.start()

    def _fresh(self, win: dict, max_age_s: float) -> Frame:
        if self._prefetch and self._prefetch.is_alive():
            self._prefetch.join(timeout=3)
        with self._lock:
            f = self.latest
        if f and f.win["window_id"] == win["window_id"] and time.time() - f.t <= max_age_s and os.path.exists(f.path):
            return f
        f = capture(win)
        with self._lock:
            self.latest = f
        return f

    def observe(self, win: dict, *, include_ax: bool = True, full: bool = False,
                max_age_s: float = 0.6) -> dict:
        t0 = time.perf_counter()
        self.stats["observe_calls"] += 1
        cur = self._fresh(win, max_age_s)
        d = diff(self.reported, cur)
        res = {"window": {k: cur.win.get(k) for k in ("pid", "window_id", "app_name", "title", "bounds")},
               "image_scale": round(cur.scale, 4),
               "coords": "x,y 는 전체 창 이미지 픽셀(왼쪽 위 원점). act 에 그대로 넘기면 된다.",
               "changed": d["changed"], "changed_fraction": d["fraction"], "changed_bbox": d["bbox"]}
        if d["changed"] or full:
            if full or d["bbox"] is None or d.get("reason"):
                res["image"] = cur.path
            else:
                res["image"] = crop(cur, d["bbox"])
                res["image_offset"] = [max(0, d["bbox"][0] - PAD), max(0, d["bbox"][1] - PAD)]
            res["full_image"] = cur.path
            self.stats["images_sent"] += 1
            self.stats["bytes_sent"] += Path(res["image"]).stat().st_size
            self.reported = cur
        else:
            self.stats["skipped_no_change"] += 1
        if include_ax and (d["changed"] or full):
            res["ax_summary"] = ax_summary(cur.win)
        res["ms"] = round((time.perf_counter() - t0) * 1000)
        return res


OBSERVER = Observer()
