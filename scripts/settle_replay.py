"""기록한 프레임 시각표(숫자만)에 멈춤 판정 정책을 다시 돌려, 정책마다 '돌려주기까지 시간'과 '전환 중 화면 수'를 낸다.

    uv run python scripts/settle_replay.py timelines.jsonl
    uv run python scripts/settle_bench.py --dump | uv run python scripts/settle_replay.py -   # 합성 장면으로 재생기 확인

입력 한 줄(조작 하나):
    {"kind": "timeline", "label": "...", "step": "...", "tap_s": 0.11,
     "frames": [{"t": 0.083, "chg": true, "m": {"major": true, "area": 0.9, "bbox": [0, 0, 148, 320]} | null,
                 "vs_final": 0.21}, ...]}
  t: 누르기가 끝난 시각 기준 도착 시각(초, 누르는 동안은 음수). chg: relay 의 변화 판정(engine.changed).
  m: 직전 프레임과의 움직임(settle.motion), 없으면 null. vs_final: 기록 끝 화면과 다른 칸 비율(0.4% 이상이면 전환 중).
화면은 들어 있지 않다.

relay._settled 와 같은 조건으로 판정한다: 조작 시작 뒤 변화가 있었고, 조작 뒤 화면이 확실하며(도착 시각 - 지연 여유 ≥ 조작 끝,
또는 조작 끝 + 지연 여유가 지남), 정책이 멈췄다고 볼 때 돌려준다. 상한(2초)까지 바뀌지 않으면 unchanged.
"""
from __future__ import annotations

import argparse
import itertools
import json
import statistics
import sys

from fast_device_use import relay, settle

STEP = 0.002


def replay(tl: dict, policy: str, cap: float = relay.SETTLE_MAX_S, lag: float = relay.ANDROID_LAG_S) -> dict:
    frames = sorted(tl["frames"], key=lambda f: f["t"])
    start, end = -tl.get("tap_s", 0.1) - 0.005, 0.0
    now = 0.0
    while True:
        seen = [f for f in frames if f["t"] <= now]
        latest = seen[-1] if seen else None
        changed = any(f["chg"] and f["t"] >= start for f in seen)
        after_end = latest is not None and (latest["t"] - lag >= end or now >= end + lag)
        if changed and after_end:
            motions = [settle.Motion(f["t"], f["m"]["major"], f["m"]["area"], tuple(f["m"]["bbox"]))
                       for f in seen if f["m"] and f["t"] >= start]
            state, info = settle.decide(motions, latest["t"], now, policy)
            if state:
                return {"s": round(now, 3), "state": state, "vs_final": latest["vs_final"]}
            if now >= cap:
                return {"s": round(now, 3), "state": "changed_unsettled", "vs_final": latest["vs_final"]}
        elif now >= cap and after_end:
            return {"s": round(now, 3), "state": "unchanged", "vs_final": latest["vs_final"]}
        if now > cap + 5:
            return {"s": None, "state": "no_frame", "vs_final": 1.0}
        now = round(now + STEP, 6)


def configs(grid: bool):
    yield "fixed 0.3", "fixed", {}
    yield "adaptive (default)", "adaptive", {}
    if grid:
        for qmin, k in itertools.product((0.10, 0.12, 0.15, 0.2), (2, 3, 4)):
            yield f"adaptive min={qmin:g} k={k:g}", "adaptive", {"QUIET_MIN_S": qmin, "GAP_K": k}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--grid", action="store_true", help="하한·배수 조합을 함께 본다")
    a = ap.parse_args()
    src = sys.stdin if a.path == "-" else open(a.path)
    tls = [json.loads(line) for line in src if line.strip() and json.loads(line).get("kind") == "timeline"]
    defaults = {k: getattr(settle, k) for k in ("QUIET_MIN_S", "GAP_K", "MINOR_HOLD_S", "QUIET_S")}
    print(f"조작 {len(tls)}개")
    for name, policy, params in configs(a.grid):
        for k, v in {**defaults, **params}.items():
            setattr(settle, k, v)
        res = [replay(tl, policy) for tl in tls]
        ts = [r["s"] for r in res if r["s"] is not None]
        trans = [f"{tl['label']}/{tl['step']}" for tl, r in zip(tls, res) if r["vs_final"] >= 0.004]
        states = {s: sum(r["state"] == s for r in res) for s in dict.fromkeys(r["state"] for r in res)}
        print(f"{name:28s} 중앙값 {statistics.median(ts):.3f}초 합계 {sum(ts):.2f}초 전환 중 {len(trans)}회 {states}"
              + (f" {trans[:6]}" if trans else ""))
    for k, v in defaults.items():
        setattr(settle, k, v)


if __name__ == "__main__":
    main()
