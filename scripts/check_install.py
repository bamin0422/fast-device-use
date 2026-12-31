"""설치한 실행 파일 확인: 버전, 기기 목록, 조작 효과 도우미, HTTP 서버(토큰), 실제 입력, MCP 초기화.

  python scripts/check_install.py <fast-device-use 실행 파일> [--no-input]

실제 입력은 시험 창(testinput_tk.py)을 띄우고 설치본의 HTTP 서버로 누르기·글자·키·스크롤을 보내
창이 받았는지 본다. Windows·Linux(Xvfb 등 화면 필요)에서 돌고, 손쉬운 사용 권한을 줄 수 없는
macOS 빌드 기계에서는 건너뛴다. 입력 백엔드가 빠진 설치본은 여기서 실패한다.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

TK_WINDOW = Path(__file__).resolve().parent / "testinput_tk.py"


def call(base: str, token: str, path: str, body: dict | None = None):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"X-Fast-Device-Use-Token": token})
    return urllib.request.urlopen(req, timeout=60)


def wait_for(seen: list[str], line: str, seconds: float = 5) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if line in seen:
            return True
        time.sleep(0.1)
    return line in seen


def check_input(base: str, token: str) -> dict[str, bool]:
    """설치본으로 시험 창을 누르고, 글자·키·스크롤을 보내 창이 받았는지 본다."""
    app = subprocess.Popen([sys.executable, str(TK_WINDOW)], stdout=subprocess.PIPE, text=True, encoding="utf-8")
    seen: list[str] = []
    threading.Thread(target=lambda: seen.extend(line.strip() for line in app.stdout), daemon=True).start()
    result: dict[str, bool] = {}
    try:
        device = None
        for _ in range(100):
            device = next((d["id"] for d in json.load(call(base, token, "/api/devices"))
                           if "fast-device-use testinput" in d.get("name", "")), None)
            if device:
                break
            time.sleep(0.2)
        result["window_listed"] = device is not None
        if device is None:
            return result
        time.sleep(1)

        def step(name: str, body: dict, line: str | None) -> None:
            try:
                call(base, token, "/api/input", {"device": device, **body})
            except OSError as e:  # 서버가 입력 모듈을 못 읽으면 연결이 끊긴다. 시간 초과도 여기로 온다
                print(name, "요청 실패:", e)
                result[name] = False
                return
            if line is not None:
                result[name] = wait_for(seen, line)

        step("tap", {"type": "tap", "x": 0.5, "y": 110 / 400}, "clicked")  # 버튼(창 내용 영역 600x400 기준)
        step("focus", {"type": "tap", "x": 0.5, "y": 280 / 400}, None)  # 입력란
        time.sleep(0.3)
        step("text", {"type": "text", "text": "abc 123"}, "text abc 123")
        step("key", {"type": "key", "key": "return"}, "key Return")
        step("scroll", {"type": "scroll", "direction": "down", "amount": 2}, "scroll down")
    finally:
        app.kill()
        app.wait()
    if not all(result.values()):
        print("시험 창 출력(마지막 8줄):", json.dumps(seen[-8:], ensure_ascii=False))
    return result


def main() -> None:
    exe = sys.argv[1]
    want_input = "--no-input" not in sys.argv[2:] and sys.platform != "darwin"
    run = lambda *a: subprocess.run([exe, *a], capture_output=True, text=True, encoding="utf-8", timeout=120, check=True)
    print("version", run("--version").stdout.strip())
    print("devices", len(json.loads(run("devices").stdout)))
    dex = list(Path(exe).resolve().parent.rglob("fdu_paste.dex"))  # Android 비 ASCII 입력 도우미
    assert dex and dex[0].read_bytes()[:4] == b"dex\n", "fdu_paste.dex 가 설치본에 없습니다"
    print("android paste helper", dex[0].stat().st_size)
    agent = list(Path(exe).resolve().parent.rglob("fdu-agent.dex"))  # Android 기기 에이전트
    assert agent and agent[0].read_bytes()[:4] == b"dex\n", "fdu-agent.dex 가 설치본에 없습니다"
    print("android agent", agent[0].stat().st_size)
    if sys.platform != "darwin":  # 조작 효과 도우미가 설치본에서 뜨는지(그릴 수 없는 화면이면 종료 코드 3 과 ok:false)
        fx = subprocess.run([exe, "fx", "--probe"], capture_output=True, text=True, encoding="utf-8", timeout=60)
        probe = json.loads(fx.stdout.strip().splitlines()[-1])
        assert fx.returncode in (0, 3) and probe["ok"] == (fx.returncode == 0), (fx.returncode, fx.stdout, fx.stderr)
        print("fx helper", json.dumps(probe))

    server = subprocess.Popen([exe, "serve"], stdout=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        base, token = server.stdout.readline().strip().split("/#token=")
        assert base.startswith("http://127.0.0.1:"), base
        page = urllib.request.urlopen(base + "/", timeout=30).read()
        assert b"<html" in page.lower(), page[:100]
        req = urllib.request.Request(base + "/api/devices", headers={"X-Fast-Device-Use-Token": token})
        print("serve", urllib.request.urlopen(req, timeout=60).status)
        try:
            urllib.request.urlopen(base + "/api/devices", timeout=30)
            raise AssertionError("토큰 없이 열렸습니다")
        except urllib.error.HTTPError as e:
            print("serve without token", e.code)
        if want_input:
            result = check_input(base, token)
            print("input", json.dumps(result))
            if not all(result.values()):
                raise SystemExit("설치본의 실제 입력이 시험 창에 닿지 않았습니다: "
                                 + ", ".join(k for k, ok in result.items() if not ok))
    finally:
        server.kill()
        server.wait()

    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "check", "version": "0"}}}
    mcp = subprocess.Popen([exe, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        mcp.stdin.write(json.dumps(hello) + "\n")
        mcp.stdin.flush()
        reply = json.loads(mcp.stdout.readline())
        print("mcp", reply["result"]["serverInfo"]["name"])
    finally:
        mcp.kill()
        mcp.wait()


if __name__ == "__main__":
    main()
