"""창 캡처·OCR 개선의 전후를 번갈아 잰다(macOS). "before" 는 screencapture 와 정확 OCR 만, "after" 는 지금 코드다.

  uv run python scripts/ab_bench.py [--rounds 5] [--n 8]     # 실제 포인터가 움직인다
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stream_bench  # noqa: E402
from fast_device_use import actions, driver, driver_mac, engine, observe, ocr  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NEW_CAPTURE, NEW_READ = driver_mac._capture_window, ocr.read_text


def use(arm: str) -> None:
    before = arm == "before"
    driver_mac._capture_window = (lambda _: None) if before else NEW_CAPTURE
    ocr.read_text = (lambda path, *a, fast=False, **k: NEW_READ(path)) if before else NEW_READ


def median_ms(fn, n: int) -> float:
    samples = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000)
    return statistics.median(samples)


def measure(n: int) -> dict:
    app = subprocess.Popen([str(ROOT / "native" / "bin" / "testinput")], stdout=subprocess.PIPE, text=True)
    try:
        wid = int(app.stdout.readline().split()[1])
        for _ in range(100):  # 부하가 높으면 창이 뜨기까지 몇 초가 걸린다
            if win := next((w for w in driver.list_windows() if w["window_id"] == wid), None):
                break
            time.sleep(0.1)
        else:
            raise SystemExit("시험 창이 뜨지 않았습니다")
        time.sleep(1)
        shot = observe.capture(win)
        with Image.open(io.BytesIO(shot.png)) as im:
            width, height = im.size
        return {
            "capture_ms": median_ms(lambda: observe.capture(win), n),
            "find_ascii_text_ms": median_ms(lambda: actions.find_text_on_screen(win, "OK"), n),
            "found": actions.find_text_on_screen(win, "OK") is not None,
            "tap_ms": median_ms(lambda: engine.tap(f"window:{wid}", 0.5, 0.9), n),
            "image_tokens": math.ceil(width / 28) * math.ceil(height / 28),
        }
    finally:
        app.kill()
        app.wait()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--max-load", type=float, default=20)
    args = ap.parse_args()
    results: dict[str, list[dict]] = {"before": [], "after": []}
    loads = []
    for i in range(args.rounds):
        while os.getloadavg()[0] > args.max_load:  # 한 쌍은 비슷한 조건에서 잰다
            time.sleep(15)
        for arm in ("before", "after") if i % 2 == 0 else ("after", "before"):
            use(arm)
            loads.append(os.getloadavg()[0])
            row = measure(args.n)
            poll = stream_bench.run("poll", args.n)
            row |= {"poll_detect_ms": poll["median_ms"], "poll_miss": poll["miss"], "poll_changes": poll["n"]}
            results[arm].append(row)
            print(i, arm, round(loads[-1], 1), row, flush=True)
    use("after")
    summary = {arm: {k: (sum(r[k] for r in rows) if k in ("poll_miss", "poll_changes")
                         else all(r[k] for r in rows) if k == "found"
                         else round(statistics.median(r[k] for r in rows), 1)) for k in rows[0]}
               for arm, rows in results.items()}
    summary["load_average"] = [round(min(loads), 1), round(max(loads), 1)]
    out = ROOT / "runs" / "ab_bench.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "rounds": results}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
