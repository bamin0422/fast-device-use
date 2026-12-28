"""실기 확인: 로컬 서버(HTTP API)로 시험 창의 화면을 받고, 버튼을 누르고, 글자를 넣는다.

  uv run python scripts/smoke.py      # 실제 포인터가 움직인다. 화면 기록·손쉬운 사용 권한 필요.
"""
import json
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from tapfar import web

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "native" / "bin" / "testinput"


def call(base: str, path: str, token: str, body: dict | None = None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body else None,
                                 headers={"X-Tapfar-Token": token})
    return urllib.request.urlopen(req, timeout=10)


def main() -> None:
    BIN.parent.mkdir(exist_ok=True)
    subprocess.run(["swiftc", "-O", "-swift-version", "5", str(ROOT / "scripts" / "testinput.swift"), "-o", str(BIN)],
                   check=True)
    app = subprocess.Popen([str(BIN)], stdout=subprocess.PIPE, text=True)
    seen: list[str] = []
    device = "window:" + app.stdout.readline().split()[1]
    threading.Thread(target=lambda: seen.extend(line.strip() for line in app.stdout), daemon=True).start()
    server, url = web.serve()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base, token = url.split("/#token=")
    result = {}
    try:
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
        # 창 600x432(제목 표시줄 32 포함): 버튼 중심 (300, 142), 입력란 중심 (300, 312)
        call(base, "/api/input", token, {"device": device, "type": "tap", "x": 0.5, "y": 142 / 432})
        time.sleep(0.6)
        result["tap_received"] = "clicked" in seen
        call(base, "/api/input", token, {"device": device, "type": "tap", "x": 0.5, "y": 312 / 432})
        time.sleep(0.3)
        call(base, "/api/input", token, {"device": device, "type": "text", "text": "hello 안녕"})
        time.sleep(0.6)
        result["text_received"] = "text hello 안녕" in seen
    finally:
        app.kill()
        server.shutdown()
    print(json.dumps(result))
    raise SystemExit(0 if all(result.values()) else 1)


if __name__ == "__main__":
    main()
