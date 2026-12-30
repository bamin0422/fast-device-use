"""실기 iPhone 확인(1~2분). WDA 를 ios start 로 띄운 뒤 실행한다. 설정 앱만 연다.

  python scripts/ios_check.py [--udid UDID]

확인 항목: 케이블 연결·신뢰, 개발자 모드, WDA 응답(케이블), Wi-Fi 주소로는 닿지 않음, 목록·관찰·누르기·기다리기·뒤로,
조작 5회 시간. 결과에는 UDID 앞뒤 네 글자만 적는다.
"""
from __future__ import annotations

import argparse
import json
import socket
import statistics
import sys
import time


def line(ok: bool | None, what: str, detail: str = "") -> bool:
    mark = {True: "통과", False: "실패", None: "참고"}[ok]
    print(f"[{mark}] {what}" + (f" — {detail}" if detail else ""), flush=True)
    return ok is not False


def reachable(ip: str, port: int) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=2):
            return True
    except OSError:
        return False


def main() -> int:
    from fast_device_use import ios, ios_setup, server

    ap = argparse.ArgumentParser()
    ap.add_argument("--udid")
    a = ap.parse_args()
    ok = True
    sim = a.udid and ios.read_registry().get(a.udid, {}).get("kind") == "sim"  # 스크립트 자체 시험용
    if sim:
        udid = a.udid
        line(None, "시뮬레이터로 돌립니다", "케이블·신뢰·Wi-Fi 항목은 실기에서만 뜻이 있습니다")
    else:
        usb = ios.usb_devices()
        ok &= line(bool(usb), "케이블로 연결된 iPhone", f"{len(usb)}대")
        if not usb:
            return 1
        udid = a.udid or usb[0]["udid"]
        ok &= line(ios.paired(udid), "이 Mac 을 신뢰함", ios.short(udid))
    ready, msg = ios_setup.check(udid)
    ok &= line(ready, "준비 상태", msg)
    if not ready:
        return 1
    t = ios.read_registry()[udid]
    st = ios.status({**t, "udid": udid}) or {}
    ok &= line(bool(st), "케이블로 WDA 응답", f"iOS {st.get('os', {}).get('version', '?')}")
    wifi = (st.get("ios") or {}).get("ip")
    if sim:
        pass
    elif wifi and wifi != "127.0.0.1":
        exposed = [p for p in (ios_setup.DEVICE_PORT, ios_setup.DEVICE_MJPEG) if reachable(wifi, p)]
        ok &= line(not exposed, "Wi-Fi 주소로는 닿지 않음", f"열린 포트 {exposed}" if exposed else "8100·9100 모두 닫힘")
    else:
        line(None, "Wi-Fi 주소로는 닿지 않음", "폰이 Wi-Fi 주소를 알려 주지 않아 확인하지 못했습니다(Wi-Fi 꺼짐 등)")
    targets = json.loads(server.list_targets(app="ios"))
    win = next((w for w in targets if w["title"] == f"ios:{udid}"), None)
    ok &= line(win is not None, "list_targets 에 ios:<UDID> 가 나옴")
    if win is None:
        return 1
    wid = win["window_id"]
    c = ios.client(udid)
    c.call("POST", "/wda/apps/terminate", {"bundleId": "com.apple.Preferences"}, session=True)  # 첫 화면부터 시작
    c.call("POST", "/wda/apps/launch", {"bundleId": "com.apple.Preferences"}, session=True)
    time.sleep(2)
    obs = json.loads(server.observe(window_id=wid, full=True)[0])
    ok &= line(obs.get("changed") is not None, "observe", f"relay {obs.get('relay')}")
    for name in ("일반", "General"):
        r = json.loads(server.act([{"click": {"element": name}}], window_id=wid))
        if r["ok"]:
            break
    ok &= line(r["ok"], "act click(이름)", r.get("error") or r["done"][0].get("via", ""))
    r = json.loads(server.act([{"wait_for": {"text": "정보" if name == "일반" else "About", "timeout": 8}}], window_id=wid))
    ok &= line(r["ok"], "act wait_for", r.get("error") or "")
    r = json.loads(server.act([{"key": "back"}], window_id=wid))
    time.sleep(1)
    ios.invalidate()
    here = "정보" if name == "일반" else "About"
    left = not any(e["role"] in ("Cell", "Button") and e["label"].split("   ")[0] == here for e in ios.elements(udid))
    ok &= line(r["ok"] and left, "act key back(앞 화면으로 돌아감)", r.get("error") or ("" if left else "화면이 그대로입니다"))
    times = []
    for _ in range(5):
        t0 = time.perf_counter()
        server.act([{"click": {"element": name}}], window_id=wid, observe=True)
        times.append((time.perf_counter() - t0) * 1000)
        server.act([{"key": "back"}], window_id=wid, observe=True)
    line(None, f"조작 5회(누르기~멈춘 화면, {'시뮬레이터' if sim else '실기'})", f"중앙값 {statistics.median(times):.0f}ms, 최대 {max(times):.0f}ms")
    c.call("POST", "/wda/pressButton", {"name": "home"}, session=True)
    print("모두 통과" if ok else "실패한 항목이 있습니다", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
