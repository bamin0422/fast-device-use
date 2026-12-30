"""iPhone(WDA) 조작 한 번의 시간: 누르기부터 멈춘 화면을 받기까지(act observe=true).

  python scripts/ios_bench.py [--udid UDID] [--n 20] [--out result.json]

설정 앱 첫 화면의 '일반'(영문 기기는 'General') 줄을 좌표로 누르고, 멈춘 화면이 오면 잰다. 다음 회차 전에 뒤로 간다(재지 않음).
fast-device-use ios start 로 WDA 를 먼저 띄워 둔다. 설정 앱 말고는 건드리지 않는다.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def main() -> None:
    from fast_device_use import ios, observe, server

    ap = argparse.ArgumentParser()
    ap.add_argument("--udid")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--out")
    a = ap.parse_args()
    dev = next((d for d in ios.list_devices(fresh=True) if not a.udid or d["serial"] == a.udid), None)
    if dev is None:
        raise SystemExit("WDA 가 응답하는 기기가 없습니다. fast-device-use ios start 를 먼저 실행하십시오.")
    wid, udid = dev["window_id"], dev["serial"]
    c = ios.client(udid)
    c.call("POST", "/wda/apps/terminate", {"bundleId": "com.apple.Preferences"}, session=True)
    c.call("POST", "/wda/apps/launch", {"bundleId": "com.apple.Preferences"}, session=True)
    time.sleep(2)
    row = next((e for e in ios.elements(udid) if e["role"] == "Button" and e["label"] in ("일반", "General")), None)
    if row is None:
        raise SystemExit("설정 첫 화면에서 '일반' 줄을 찾지 못했습니다.")
    server.observe(window_id=wid, full=True)
    scale = observe.OBSERVER.reported.scale
    fr = row["frame"]
    x, y = (fr["x"] + fr["w"] / 2) * scale, (fr["y"] + fr["h"] / 2) * scale
    rows = []
    for i in range(a.n):
        t0 = time.perf_counter()
        out = server.act([{"click": {"x": x, "y": y}}], window_id=wid, observe=True)
        total = (time.perf_counter() - t0) * 1000
        res = json.loads(out[0])
        obs = json.loads(out[1]) if len(out) > 1 and isinstance(out[1], str) else {}
        rows.append({"i": i, "total_ms": round(total), "tap_ms": res["done"][0]["ms"] if res["ok"] else None,
                     "ok": res["ok"], "changed": obs.get("changed_after_action", obs.get("changed")),
                     "relay": obs.get("relay")})
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
        server.act([{"key": "back"}], window_id=wid, observe=True)
        time.sleep(0.3)
    ok = [r["total_ms"] for r in rows if r["ok"]]
    taps = [r["tap_ms"] for r in rows if r["ok"]]
    summary = {"device": dev["app_name"], "n": len(rows), "ok": len(ok),
               "total_median_ms": round(statistics.median(ok)), "total_p90_ms": round(pct(ok, 0.9)),
               "tap_median_ms": round(statistics.median(taps)), "tap_p90_ms": round(pct(taps, 0.9))}
    print(json.dumps(summary, ensure_ascii=False))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fp:
            json.dump({"summary": summary, "rows": rows}, fp, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
