"""합성 화면으로 Android 연속 화면의 멈춤 판정을 잰다. 기기 없이 1분 안팎에 끝난다.

    uv run python scripts/settle_bench.py            # 고정(0.3초)과 적응 정책을 장면마다 번갈아 잰다
    uv run python scripts/settle_bench.py --reps 3

relay.Relay(android_stream) 에 미리 만든 프레임을 정한 시각에 넣고(_publish), relay._settled 를 불러
'조작이 끝난 뒤 돌려주기까지의 시간'과 '돌려준 화면이 마지막 화면과 0.4% 넘게 다른가(전환 중)'를 잰다.
화면은 1/4 축소 흑백 격자(320×148)로만 만들며 파일로 남기지 않는다.

장면의 시각은 실기 관찰값에 맞췄다: 누른 뒤 첫 변화 0.1초(실기 0.06~0.18초), 전환 0.25~0.4초.
"""
from __future__ import annotations

import argparse
import json
import statistics
import threading
import time

import numpy as np

from fast_device_use import relay, settle
from fast_device_use.observe import Frame

H, W = 320, 148
RNG = np.random.default_rng(7)
WIN = {"window_id": -1, "serial": "SIM", "title": "SIM", "bounds": {"x": 0, "y": 0, "width": 1080, "height": 2340}}
FIRST = 0.10  # 누른 뒤 첫 변화가 도착하기까지


def screen(seed: int) -> np.ndarray:
    """줄 목록처럼 생긴 화면."""
    r = np.random.default_rng(seed)
    g = np.full((H, W), 250, np.int16)
    for i in range(0, H, 14):
        g[i:i + 12, 6:6 + int(r.integers(40, 130))] = int(r.integers(30, 120))
    return g


A, B, C = screen(1), screen(2), screen(3)


def slide(a, b, p):
    """b 가 오른쪽에서 밀려 들어온다(p: 0~1)."""
    x = int(round(W * (1 - p)))
    out = a.copy()
    out[:, x:] = b[:, :W - x]
    return out


def ease(t):
    return 1 - (1 - t) ** 3


def anim(a, b, t0, dur, fps, jitter=0.004, drop=None):
    """(시각, 화면) 목록. drop 이면 그 시각 근처 프레임 하나를 건너뛴다(간격이 벌어짐)."""
    out, n = [], max(1, int(dur * fps))
    for i in range(1, n + 1):
        t = t0 + dur * i / n + float(RNG.uniform(-jitter, jitter))
        if drop is not None and abs(t - drop) < 0.5 / fps:
            continue
        out.append((t, slide(a, b, ease(i / n))))
    return out


def spinner(base, t0, t1, fps=60, y=150, x=70, n=8):
    out, k, t = [], 0, t0
    while t < t1:
        g = base.copy()
        blk = np.full((n, n), 250, np.int16)
        blk[k % n, :] = 40
        blk[:, (k * 3) % n] = 40
        g[y:y + n, x:x + n] = blk
        out.append((t, g))
        k += 1
        t += 1 / fps
    return out


def cursor(base, t0, t1, period=0.5, y=40, x=20):
    out, on, t = [], True, t0
    while t < t1:
        g = base.copy()
        if on:
            g[y:y + 6, x:x + 1] = 20
        out.append((t, g))
        on = not on
        t += period
    return out


def scenes() -> dict[str, list[tuple[float, np.ndarray]]]:
    s = {}
    s["dense 60fps 0.3s"] = anim(A, B, FIRST, 0.30, 60)
    s["sparse 5 frames 0.25s"] = anim(A, B, FIRST, 0.25, 20)
    s["30fps 0.4s + 100ms gap"] = anim(A, B, FIRST, 0.40, 30, drop=FIRST + 0.25)
    s["single frame switch"] = [(FIRST, B.copy())]
    t = FIRST + 0.15
    s["ripple, slide 80ms later"] = spinner(A, FIRST, t, n=10)[:9] + anim(A, B, t + 0.08, 0.3, 60)
    for pause in (0.12, 0.25):
        s[f"two phases, {pause:g}s pause"] = anim(A, B, FIRST, 0.25, 60) + [(FIRST + 0.25 + pause, C.copy())]
    end = FIRST + 0.3
    s["cursor blink after slide"] = anim(A, B, FIRST, 0.3, 60) + cursor(B, end + 0.25, end + 2.6)
    s["endless spinner after slide"] = anim(A, B, FIRST, 0.3, 60) + spinner(B, end + 0.02, end + 2.6)
    for load in (0.6, 1.3):
        sp = spinner(B, end + 0.02, end + load)
        s[f"spinner, content after {load:g}s"] = anim(A, B, FIRST, 0.3, 60) + sp + [(end + load + 0.01, C.copy())]
    return s


def held_out() -> dict[str, list[tuple[float, np.ndarray]]]:
    """조정에 쓰지 않은 확인용 장면. 안전장치(settle.SAFE)를 정한 뒤에 만들었고, 이 결과로 규칙을 고치지 않는다."""
    D, E = screen(11), screen(12)
    s = {}
    fade = []
    for i in range(1, 7):  # 30fps 0.2초 서서히 바뀜
        p = i / 6
        fade.append((FIRST + 0.2 * p, (A * (1 - p) + D * p).astype(np.int16)))
    s["fade 30fps 0.2s"] = fade
    s["list in two chunks, 0.18s pause"] = anim(A, D, FIRST, 0.2, 60) + [(FIRST + 0.2 + 0.18, E.copy())]
    toast = D.copy()
    toast[280:300, 20:128] = 60
    end = FIRST + 0.3
    s["slide, toast 0.2s later"] = anim(A, D, FIRST, 0.3, 60) + [(end + 0.2, toast)]
    bar = []
    t = end + 0.02
    k = 0
    while t < end + 0.8:  # 얇은 진행 막대가 자란다(국소 움직임)
        g = D.copy()
        g[2:4, 0:min(W, 4 + k)] = 20
        bar.append((t, g))
        k += 3
        t += 1 / 30
    s["slide, progress bar 0.8s, content"] = anim(A, D, FIRST, 0.3, 60) + bar + [(end + 0.81, E.copy())]
    kb = []
    for i in range(1, 16):  # 아래에서 자판이 올라온다
        g = D.copy()
        h = int(120 * ease(i / 15))
        g[H - h:, :] = 200
        kb.append((FIRST + 0.25 * i / 15, g))
    s["keyboard opens, cursor blinks"] = kb + cursor(kb[-1][1], FIRST + 0.25 + 0.3, FIRST + 2.5)
    pull = [(FIRST + 0.3 * i / 18, np.roll(A, int(30 * i / 18), axis=0)) for i in range(1, 19)]
    s["pull to refresh, spinner 0.5s, content"] = pull + spinner(pull[-1][1], FIRST + 0.32, FIRST + 0.82) + [(FIRST + 0.83, D.copy())]
    return s


def changed_frac(a, b):
    return float((np.abs(a - b) > settle.PIX_DELTA).mean())


def frame(g, mono):
    return Frame(png=b"", win=WIN, scale=1, gray=g, mono=mono, fmt="png", size=(W * 4, H * 4))


def run(name: str, frames, policy: str) -> dict:
    settle.POLICY = policy
    r = relay.Relay(WIN, mode="android_stream")
    t0 = time.perf_counter()
    r._publish(frame(A.copy(), t0 - 1), None, t0 - 1)  # 조작 전 화면
    start = time.perf_counter() - 0.1
    end = time.perf_counter()  # 누르기가 끝난 시각
    stop = threading.Event()

    def feed():
        for t, g in frames:
            delay = end + t - time.perf_counter()
            if delay > 0 and stop.wait(delay):
                return
            now = time.perf_counter()
            r._publish(frame(g, now - r.lag), None, now)

    th = threading.Thread(target=feed, daemon=True)
    th.start()
    f, state = r._settled(start, end, relay.SETTLE_MAX_S)
    took = time.perf_counter() - end
    stop.set()
    th.join()
    final = frames[-1][1] if frames else A
    frac = changed_frac(f.gray, final) if f is not None else 1.0
    return {"scene": name, "policy": policy, "s": round(took, 3), "state": state,
            "transitional": frac >= 0.004, "vs_final": round(frac, 4), "quiet_s": getattr(r, "settle_info", {}).get("quiet_s")}


def timeline(name: str, frames) -> dict:
    """settle_replay.py 형식. 실기 기록(측정 폴더의 timeline.py)과 같은 계산이다."""
    from fast_device_use import engine
    final = frames[-1][1] if frames else A
    prev, base, out = A, A, []
    for t, g in frames:
        m = settle.motion(prev, g, t)
        chg = engine.changed(base, g)
        if chg:
            base = g
        out.append({"t": round(t, 4), "chg": bool(chg), "vs_final": round(changed_frac(g, final), 5),
                    "m": None if m is None else {"major": m.major, "area": m.area, "bbox": list(m.bbox)}})
        prev = g
    return {"kind": "timeline", "label": "synthetic", "step": name, "tap_s": 0.1, "frames": out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--dump", action="store_true", help="장면을 시각표(숫자)로 내보낸다. settle_replay.py 가 읽는다")
    ap.add_argument("--held-out", action="store_true", help="조정에 쓰지 않은 확인용 장면만")
    a = ap.parse_args()
    pick = held_out if a.held_out else scenes
    if a.dump:
        for name, frames in pick().items():
            print(json.dumps(timeline(name, frames), ensure_ascii=False))
        return
    rows = []
    for name, frames in pick().items():
        for _ in range(a.reps):
            for policy in ("fixed", "adaptive"):  # 번갈아
                rows.append(run(name, frames, policy))
                time.sleep(0.05)
    if a.json:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False))
        return
    print(f"{'scene':30s} | {'fixed 0.3s':32s} | adaptive")
    for name in dict.fromkeys(r["scene"] for r in rows):
        out = []
        for policy in ("fixed", "adaptive"):
            rr = [r for r in rows if r["scene"] == name and r["policy"] == policy]
            med = statistics.median(r["s"] for r in rr)
            tr = sum(r["transitional"] for r in rr)
            st = "/".join(sorted({r["state"] for r in rr}))
            q = rr[-1]["quiet_s"]
            out.append(f"{med:5.2f}s trans={tr} {st}" + (f" Q={q}" if policy == "adaptive" and q else ""))
        print(f"{name:30s} | {out[0]:32s} | {out[1]}")
    for policy in ("fixed", "adaptive"):
        rr = [r for r in rows if r["policy"] == policy]
        print(f"{policy}: total {sum(r['s'] for r in rr) / a.reps:.2f}s, transitional {sum(r['transitional'] for r in rr)}")


if __name__ == "__main__":
    main()
