"""설치한 실행 파일 확인: 버전, 기기 목록, HTTP 서버(토큰), MCP 초기화.

  python scripts/check_install.py <fast-device-use 실행 파일>
"""
from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path


def main() -> None:
    exe = sys.argv[1]
    run = lambda *a: subprocess.run([exe, *a], capture_output=True, text=True, encoding="utf-8", timeout=120, check=True)
    print("version", run("--version").stdout.strip())
    print("devices", len(json.loads(run("devices").stdout)))
    dex = list(Path(exe).resolve().parent.rglob("fdu_paste.dex"))  # Android 비 ASCII 입력 도우미
    assert dex and dex[0].read_bytes()[:4] == b"dex\n", "fdu_paste.dex 가 설치본에 없습니다"
    print("android paste helper", dex[0].stat().st_size)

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
