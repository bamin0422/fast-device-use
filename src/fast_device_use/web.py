"""엔진을 이 컴퓨터 안(127.0.0.1)에서만 여는 HTTP 서버와 조작 화면.

화면을 보고 입력까지 하는 서버이므로 실행마다 새로 만든 토큰이 있어야 하고, Host 헤더가
127.0.0.1/localhost 가 아니면 거절한다(DNS 리바인딩 방지).

  GET  /                        조작 화면
  GET  /api/devices             기기 목록            (X-Fast-Device-Use-Token 헤더)
  GET  /api/stream?device=&token=   바뀐 화면만 multipart/x-mixed-replace 로 보냄
  GET  /api/stats?device=       지금까지 보낸 프레임 수 (X-Fast-Device-Use-Token 헤더)
  GET  /api/fx?device=          AI 가 이 Android 기기를 조작 중인지와 마지막으로 누른 자리(화면 비율) (같은 헤더)
  GET  /api/relay?device=       AI 조작이 쓰는 화면 받기 방식과 초당 장수·끊김 횟수(엔진이 남긴 상태 파일) (같은 헤더)
  POST /api/input               {"device","type":"tap|text|key|scroll", ...}   (X-Fast-Device-Use-Token 헤더)
"""
from __future__ import annotations

import argparse
import json
import secrets
import select
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fast_device_use import __main__ as entry
from fast_device_use import engine, fx, update

PAGE = Path(__file__).with_name("viewer.html")
MAX_BODY = 4096


def _watch_disconnect(conn: socket.socket, gone: threading.Event) -> None:
    """화면이 안 바뀌면 보낼 것이 없어 끊긴 줄 모른다. 소켓을 따로 지켜본다."""
    while not gone.is_set():
        try:
            if select.select([conn], [], [], 0.2)[0]:
                if not conn.recv(1, socket.MSG_PEEK):
                    break
                gone.wait(0.2)  # 읽지 않은 바이트가 있으면 select 가 바로 돌아온다
        except (OSError, ValueError):
            break
    gone.set()


class Handler(BaseHTTPRequestHandler):
    token = ""
    sent: dict[str, int] = {}  # 기기별로 보낸 프레임 수. 화면의 갱신 속도 표시에 쓴다.
    errors: dict[str, str] = {}  # 기기별 마지막 스트림 오류. 화면의 연결 상태에 쓴다.

    def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode())

    def _allowed(self, token: str) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost") and secrets.compare_digest(token, self.token)

    def do_GET(self) -> None:
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/":
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        token = self.headers.get("X-Fast-Device-Use-Token") or query.get("token", "")
        if not self._allowed(token):
            return self._json(403, {"error": "forbidden"})
        if url.path == "/api/devices":
            return self._json(200, engine.devices_json())
        if url.path == "/api/stats":
            device = query.get("device", "")
            return self._json(200, {"frames": self.sent.get(device, 0), "error": self.errors.get(device)})
        if url.path == "/api/fx":
            device = query.get("device", "")
            if not device.startswith(("android:", "ios:")):
                return self._json(200, {"active": False})
            return self._json(200, fx.phone_state(device.split(":", 1)[1]))
        if url.path == "/api/relay":
            return self._json(200, fx.relay_state(query.get("device", "")))
        if url.path == "/api/stream":
            return self._stream(query.get("device", ""))
        return self._json(404, {"error": "not found"})

    def _stream(self, device: str) -> None:
        gone = threading.Event()  # 클라이언트가 끊겼거나 스트림이 끝남
        self.errors.pop(device, None)
        try:
            frames = engine.frames(device, stop=gone)
        except LookupError as e:
            return self._json(404, {"error": str(e)})
        except RuntimeError as e:
            self.errors[device] = str(e)
            return self._json(502, {"error": str(e)})
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            # WebKit 은 다음 파트의 헤더가 와야 앞 프레임을 그린다. 화면이 바뀔 때만 보내므로 다음 헤더를 프레임 뒤에 바로 붙인다.
            # 다음 프레임 길이는 아직 모르므로 Content-Length 는 쓰지 않는다.
            part = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
            self.wfile.write(part)
            threading.Thread(target=_watch_disconnect, args=(self.connection, gone), daemon=True).start()
            for jpeg in frames:
                self.wfile.write(jpeg + b"\r\n" + part)
                self.wfile.flush()
                self.sent[device] = self.sent.get(device, 0) + 1
            if not gone.is_set():
                self.errors[device] = "화면 스트림이 끝났습니다."
        except ConnectionError:
            pass
        except (RuntimeError, OSError, LookupError) as e:  # adb 응답 없음, 창이 닫힘 등
            if not gone.is_set():
                self.errors[device] = str(e)
        finally:
            gone.set()
            frames.close()

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/input":
            return self._json(404, {"error": "not found"})
        if not self._allowed(self.headers.get("X-Fast-Device-Use-Token") or ""):
            return self._json(403, {"error": "forbidden"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size <= MAX_BODY:
                raise ValueError("body size")
            req = json.loads(self.rfile.read(size))
            handle_input(req)
        except (KeyError, ValueError, TypeError, LookupError, RuntimeError) as e:
            return self._json(400, {"error": str(e)})
        return self._json(200, {"ok": True})

    def log_message(self, *args) -> None:
        pass  # 주소에 토큰이 있으므로 요청 로그를 남기지 않는다


def handle_input(req: dict) -> None:
    device, kind = str(req["device"]), req["type"]
    if kind == "tap":
        engine.tap(device, float(req["x"]), float(req["y"]))
    elif kind == "text":
        engine.type_text(device, str(req["text"]))
    elif kind == "key":
        engine.key(device, str(req["key"]))
    elif kind == "scroll":
        engine.scroll(device, str(req["direction"]), int(req.get("amount", 3)))
    else:
        raise ValueError(f"모르는 입력: {kind}")


def serve(port: int = 0, token: str | None = None) -> tuple[ThreadingHTTPServer, str]:
    Handler.token = token or secrets.token_urlsafe(24)
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server, f"http://127.0.0.1:{server.server_address[1]}/#token={Handler.token}"


def main() -> None:
    ap = argparse.ArgumentParser(prog="fast-device-use", description="원격 기기 빠른 조작 엔진",
                                 epilog=entry.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["serve", "devices"], nargs="?", default="serve")
    ap.add_argument("--port", type=int, default=0)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # Windows 콘솔 코드 페이지에서 창 제목 출력이 깨지지 않게
    if args.command == "devices":
        print(json.dumps(engine.devices_json(), ensure_ascii=False, indent=1))
        return
    server, url = serve(args.port)
    print(url, flush=True)
    update.start_background()  # 하루 한 번 새 버전 확인(백그라운드, 다음 실행부터 적용)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
