"""실기 확인: 로컬 서버(HTTP API)로 시험 창의 화면을 받고, 버튼을 누르고, 글자를 넣는다.

  uv run python scripts/smoke.py      # 실제 포인터가 움직인다. 화면 기록·손쉬운 사용 권한 필요.
"""
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from fast_computer_use import engine, web

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "native" / "bin" / "testinput"


def call(base: str, path: str, token: str, body: dict | None = None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body else None,
                                 headers={"X-Fast-Computer-Use-Token": token})
    return urllib.request.urlopen(req, timeout=10)


def find_window(title: str) -> str:
    for _ in range(50):
        for d in engine.devices():
            if title in d.name:
                return d.id
        time.sleep(0.2)
    raise SystemExit(f"시험 창을 찾지 못했습니다: {[d.name for d in engine.devices()]}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.platform == "darwin":
        BIN.parent.mkdir(exist_ok=True)
        subprocess.run(["swiftc", "-O", "-swift-version", "5", str(ROOT / "scripts" / "testinput.swift"), "-o", str(BIN)],
                       check=True)
        command, button_y, entry_y = [str(BIN)], 142 / 432, 312 / 432  # 창 600x432(제목 표시줄 32 포함)
    else:  # Windows·Linux 의 창 좌표는 제목 표시줄을 뺀 내용 영역이다
        command, button_y, entry_y = [sys.executable, str(ROOT / "scripts" / "testinput_tk.py")], 110 / 400, 280 / 400
    # Tk 는 입력기(XIM)가 없는 X11 에서 한글 글자를 버린다. Linux 의 한글 입력은 smoke_gtk.py 가 GTK 창으로 확인한다.
    text = "hello world" if sys.platform == "linux" else "hello 안녕"
    app = subprocess.Popen(command, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    seen: list[str] = []
    first = app.stdout.readline().split()
    device = "window:" + first[1] if len(first) > 1 else find_window("fast-computer-use testinput")
    threading.Thread(target=lambda: seen.extend(line.strip() for line in app.stdout), daemon=True).start()
    server, url = web.serve()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base, token = url.split("/#token=")
    result = {}
    try:
        for _ in range(50):  # 창이 화면에 뜨기까지 1초 넘게 걸릴 수 있다
            if any(d.id == device for d in engine.devices()):
                break
            time.sleep(0.2)
        time.sleep(1)
        result["device_listed"] = any(d["id"] == device for d in json.load(call(base, "/api/devices", token)))
        try:
            call(base, "/api/devices", "wrong")
            result["bad_token_rejected"] = False
        except urllib.error.HTTPError as e:
            result["bad_token_rejected"] = e.code == 403
        stream = call(base, f"/api/stream?device={device}&token={token}", token)
        result["first_frame"] = b"image/jpeg" in stream.read(200)
        stream.close()
        call(base, "/api/input", token, {"device": device, "type": "tap", "x": 0.5, "y": button_y})
        time.sleep(0.6)
        result["tap_received"] = "clicked" in seen
        call(base, "/api/input", token, {"device": device, "type": "tap", "x": 0.5, "y": entry_y})
        time.sleep(0.3)
        call(base, "/api/input", token, {"device": device, "type": "text", "text": text})
        for _ in range(50):  # 부하가 높으면 글자가 다 들어가는 데 0.6초를 넘긴다
            if f"text {text}" in seen:
                break
            time.sleep(0.1)
        result["text_received"] = f"text {text}" in seen
    finally:
        app.kill()
        server.shutdown()
    print(json.dumps(result))
    if not all(result.values()):
        print("시험 창 출력(마지막 8줄):", json.dumps(seen[-8:], ensure_ascii=False))
    raise SystemExit(0 if all(result.values()) else 1)


if __name__ == "__main__":
    main()
