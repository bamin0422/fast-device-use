"""병목별 지연 측정: 창 조회, 캡처, 이미지 인코딩, 변화 비교, 탭 왕복.

자체 시험 창(scripts/testwin.swift)만 캡처하고 누른다. 탭 항목은 실제 포인터를 시험 창 가운데로 옮긴다.
  uv run python scripts/latency_bench.py [--n 15]
"""
from __future__ import annotations

import argparse
import io
import json
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

from fast_device_use import android, driver, engine, observe

ROOT = Path(__file__).resolve().parents[1]
TESTWIN = ROOT / "native" / "bin" / "testwin"
OUT = ROOT / "runs" / "latency_bench.json"


def median_ms(fn, n: int) -> float:
    samples = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000)
    return round(statistics.median(samples), 2)


def encode(img: Image.Image, fmt: str, **kw) -> None:
    img.save(io.BytesIO(), fmt, **kw)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=15)
    n = ap.parse_args().n
    TESTWIN.parent.mkdir(exist_ok=True)
    subprocess.run(["swiftc", "-O", "-swift-version", "5", str(ROOT / "scripts" / "testwin.swift"), "-o", str(TESTWIN)],
                   check=True)
    app = subprocess.Popen([str(TESTWIN), "60"], stdout=subprocess.PIPE, text=True)
    try:
        wid = int(app.stdout.readline().split()[1])
        time.sleep(0.8)
        win = next(w for w in driver.list_windows(on_screen_only=False) if w["window_id"] == wid)
        device = f"window:{wid}"
        shot = observe.capture(win)
        with Image.open(io.BytesIO(shot.png)) as im:
            rgb = im.convert("RGB")
        gray = np.asarray(rgb.convert("L").reduce(4), dtype=np.int16)
        with tempfile.TemporaryDirectory() as tmp:
            png = str(Path(tmp) / "a.png")
            cases = {
                "adb devices": android.list_devices,
                "list_windows": driver.list_windows,
                "pid_at": lambda: driver.pid_at(win["bounds"]["x"] + 10, win["bounds"]["y"] + 10),
                "activate": lambda: driver.activate(win["pid"]),
                "screencapture": lambda: subprocess.run(
                    ["screencapture", "-x", "-o", "-t", "png", "-l", str(wid), png], check=True),
                "observe.capture": lambda: observe.capture(win),
                "diff": lambda: engine.changed(gray, gray),
                "encode PNG": lambda: encode(rgb, "PNG", compress_level=1),
                "encode JPEG q60": lambda: encode(rgb, "JPEG", quality=60),
                "engine.tap": lambda: engine.tap(device, 0.5, 0.5),
            }
            result = {name: median_ms(fn, n) for name, fn in cases.items()}
    finally:
        app.kill()
        app.wait()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"n": n, "image": rgb.size, "median_ms": result}, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
