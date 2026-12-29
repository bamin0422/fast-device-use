"""화면 변화 감지 방식 비교: screencapture 폴링+화소 비교 vs ScreenCaptureKit 스트림(fast_computer_use_stream).

자체 시험 창(scripts/testwin.swift)만 캡처하며 포인터·키보드를 쓰지 않는다.
  uv run python scripts/stream_bench.py [--n 20]
재는 값: 알림이 뜬 시각 → 그 변화를 담은 프레임을 받은 시각, 놓친 횟수, 내보낸 프레임 수·바이트, CPU 시간.
"""
from __future__ import annotations

import argparse
import json
import queue
import resource
import statistics
import subprocess
import threading
import time
from pathlib import Path

from fast_computer_use import engine

ROOT = Path(__file__).resolve().parents[1]
TESTWIN = ROOT / "native" / "bin" / "testwin"
OUT = ROOT / "runs" / "stream_bench.json"


def cpu_s() -> float:
    return sum(resource.getrusage(w).ru_utime + resource.getrusage(w).ru_stime
               for w in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN))


def run(mode: str, n: int) -> dict:
    app = subprocess.Popen([str(TESTWIN), str(n)], stdout=subprocess.PIPE, text=True)
    window_id = int(app.stdout.readline().split()[1])
    shows: list[float] = []
    finished = threading.Event()

    def read_app():
        for line in app.stdout:
            if line.startswith("show"):
                shows.append(float(line.split()[1]))
        finished.set()

    threading.Thread(target=read_app, daemon=True).start()
    time.sleep(0.5)
    c0, t0 = cpu_s(), time.time()
    if mode == "stream":
        gen = engine._stream_frames(window_id, 800)
    else:
        win = next(w for w in engine.driver.list_windows(on_screen_only=False) if w["window_id"] == window_id)
        gen = engine._poll_frames(win, 800, 0.1)
    got: list[tuple[float, int]] = []
    q: queue.Queue = queue.Queue()
    stop = threading.Event()

    def pump():
        try:
            for jpeg in gen:
                q.put((time.time() * 1000, len(jpeg)))
                if stop.is_set():
                    break
        except engine.driver.DriverError:
            pass  # 시험 창이 닫힘
        finally:
            gen.close()

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    while not finished.is_set():
        try:
            got.append(q.get(timeout=0.2))
        except queue.Empty:
            pass
    stop.set()
    wall = time.time() - t0
    app.wait(timeout=10)
    reader.join(timeout=3)
    cpu = cpu_s() - c0
    latency = []
    for show in shows:
        hit = next((t for t, _ in got if show <= t <= show + 1200), None)
        if hit is not None:
            latency.append(hit - show)
    latency.sort()
    return {"mode": mode, "n": len(shows), "miss": len(shows) - len(latency),
            "median_ms": round(statistics.median(latency)) if latency else None,
            "p90_ms": round(latency[int(len(latency) * 0.9) - 1]) if latency else None,
            "frames": len(got), "kbytes": round(sum(b for _, b in got) / 1024),
            "wall_s": round(wall, 1), "cpu_s": round(cpu, 2)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    n = ap.parse_args().n
    TESTWIN.parent.mkdir(exist_ok=True)
    subprocess.run(["swiftc", "-O", "-swift-version", "5", str(ROOT / "scripts" / "testwin.swift"), "-o", str(TESTWIN)],
                   check=True)
    results = [run(m, n) for m in ("poll", "stream")]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
