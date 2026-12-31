"""Android 기기 안에 상주하는 조작 에이전트(native/android-agent)의 호스트 쪽 클라이언트.

Android 의 화면 트리 읽기, 누르기, 글자 입력, 기다리기는 모두 이 에이전트로 한다. 에이전트는 `app_process` 로 띄운
Java 프로세스이고, UiAutomation 연결 하나를 유지하며 로컬 소켓으로 한 줄짜리 JSON 명령을 받는다
(앱 설치 없음, 기기의 /data/local/tmp 에 dex 파일 하나). 이 프로세스가 끝나면 에이전트도 끈다.

  화면 트리   dump        실기 9~13ms (uiautomator dump 2,270ms)
  누르기      tap/click   injectInputEvent. click 은 찾기와 누르기를 기기 안에서 한 번에 한다
  입력        set_text    ACTION_SET_TEXT 라 한글도 들어간다(adb input text 는 ASCII 만)
  기다리기    find        접근성 이벤트가 오면 바로 다시 본다(고정 대기 없음)

수명: 이 프로세스가 IDLE_S 초(기본 30) 동안 에이전트를 쓰지 않으면 연결을 놓고 에이전트를 끈다. 기기에 UiAutomation 연결은
하나뿐이라, 쥐고 있으면 같은 기기의 다른 UI 자동화 도구(uiautomator, Appium, mobile-mcp 등)가 막히기 때문이다. 다음 요청 때
다시 띄운다(약 0.5~1초). 에이전트도 스스로 끝난다: 연결이 모두 끊기고 2초가 지나거나 명령 없이 WATCHDOG_S 초가 지나면
(호스트가 죽거나 USB 가 빠진 경우) dex·로그를 지우고 끝난다.

보안: 소켓 이름은 띄울 때마다 추측할 수 없게 정하고(고정 이름을 다른 앱이 먼저 차지하는 경우 대비),
에이전트는 접속한 쪽의 UID 가 shell(2000)·root(0)가 아니면 끊는다. 띄우지 못하면 get() 이 None 을 돌려준다.
"""
from __future__ import annotations

import atexit
import json
import os
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path

DEX = Path(__file__).resolve().parent / "assets" / "fdu-agent.dex"  # native/android-agent/build.sh 가 만든다
REMOTE = "/data/local/tmp/fdu-agent.dex"
SOCK = "fdu-agent"
_LOCK = threading.Lock()
_CLIENTS: dict[str, "Agent"] = {}
_FAILED: dict[str, float] = {}  # 일련번호 → 마지막으로 띄우지 못한 시각(30초 동안 다시 시도하지 않는다)
IDLE_S = float(os.environ.get("FAST_DEVICE_USE_ANDROID_AGENT_IDLE_S", "30"))  # 0 이면 놓지 않는다
WATCHDOG_S = max(120.0, 3 * IDLE_S)  # 에이전트가 명령 없이 버티는 상한(호스트가 사라진 경우의 안전장치)
READ_OPS = ("ping", "dump", "find", "idle", "pkg", "events")  # 다시 보내도 되는 명령
_REAPER: list[threading.Thread] = []


class AgentError(RuntimeError):
    pass


def _adb(serial: str, *args: str, timeout: float = 10) -> str:
    from fast_device_use.android import ADB
    r = subprocess.run([ADB, "-s", serial, *args], capture_output=True, timeout=timeout)
    if r.returncode != 0:
        raise AgentError(r.stderr.decode(errors="replace").strip()[:200])
    return r.stdout.decode(errors="replace")


class Agent:
    def __init__(self, serial: str):
        self.serial = serial
        self.lock = threading.Lock()
        self.sock: socket.socket | None = None
        self.f = None
        self.name = ""
        self.port = 0
        self.used = time.monotonic()
        self._connect()

    def _forward(self) -> int:
        """호스트 127.0.0.1 의 빈 포트를 기기 소켓에 잇는다. 앞서 이은 포트는 지운다(쌓이지 않도록)."""
        self.unforward()
        self.port = int(_adb(self.serial, "forward", "tcp:0", f"localabstract:{self.name}").strip())
        return self.port

    def unforward(self) -> None:
        if self.port:
            port, self.port = self.port, 0
            try:
                _adb(self.serial, "forward", "--remove", f"tcp:{port}", timeout=5)
            except (AgentError, OSError, subprocess.SubprocessError):
                pass

    def close(self) -> None:
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
        self.unforward()

    def _start(self) -> None:
        if not DEX.exists():
            raise AgentError(f"{DEX} 가 없습니다. native/android-agent/build.sh 로 빌드하십시오.")
        _adb(self.serial, "push", str(DEX), REMOTE, timeout=20)
        # 고정 이름에 미리 자리 잡은 다른 앱의 소켓에 붙지 않도록, 띄울 때마다 추측할 수 없는 이름을 쓴다.
        # UiAutomation 연결은 기기에 하나뿐이므로 앞서 띄운 에이전트는 끝낸다.
        self.name = f"{SOCK}-{secrets.token_hex(16)}"
        subprocess.run([__import__("fast_device_use.android", fromlist=["ADB"]).ADB, "-s", self.serial, "shell",
                        "pkill -f 'fdu[.]Agent'"], capture_output=True, timeout=10)  # 패턴이 제 셸 명령줄과 맞지 않게 [.] 로 쓴다
        _adb(self.serial, "shell", f"CLASSPATH={REMOTE}:/system/framework/uiautomator.jar nohup app_process / fdu.Agent {self.name} {int(WATCHDOG_S * 1000)}"
             " > /data/local/tmp/fdu-agent.log 2>&1 &")

    def _try(self, port: int) -> bool:
        try:
            s = socket.create_connection(("127.0.0.1", port), timeout=2)
            f = s.makefile("rwb")
            f.write(b'{"op":"ping"}\n')
            f.flush()
            if f.readline():  # adb forward 는 기기 쪽 소켓이 없어도 연결을 받아 주고 바로 끊는다
                s.settimeout(None)
                self.sock, self.f = s, f
                return True
            s.close()
        except OSError:
            pass
        return False

    def _connect(self) -> None:
        if self.name:  # 이 프로세스가 띄운 에이전트에 다시 붙는다(끊겼을 때)
            port = self._forward()
            if self._try(port):
                return
        self._start()
        port = self._forward()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            time.sleep(0.1)
            if self._try(port):
                return
        self.unforward()
        raise AgentError("에이전트에 연결하지 못했습니다(/data/local/tmp/fdu-agent.log 확인)")

    def idle_for(self) -> float:
        return time.monotonic() - self.used

    def call(self, op: str, sock_timeout: float = 10, **kw) -> dict:
        with self.lock:
            self.used = time.monotonic()
            for attempt in (0, 1):
                try:
                    self.sock.settimeout(sock_timeout)
                    self.f.write((json.dumps({"op": op, **kw}, ensure_ascii=False) + "\n").encode())
                    self.f.flush()
                    line = self.f.readline()
                    if not line:
                        raise OSError("에이전트 연결이 끊겼습니다")
                    self.used = time.monotonic()
                    return json.loads(line)
                except OSError:
                    if attempt or op not in READ_OPS:  # 입력은 두 번 나갈 수 있어 다시 보내지 않는다
                        raise AgentError(f"에이전트 호출 실패: {op}") from None
                    self._connect()
        raise AgentError("unreachable")


def _retire(serial: str, a: "Agent") -> None:
    """_LOCK 안에서 부른다. 목록에서 빼고 기기 쪽 에이전트를 끈다.

    잠금을 쥔 채 끄므로, 그 사이 다른 스레드가 get() 으로 새 에이전트를 띄웠다가 이 pkill 에 꺼지는 일이 없다.
    """
    if _CLIENTS.get(serial) is a:
        _CLIENTS.pop(serial)
    a.close()
    _kill(serial)


def reap_once() -> list[str]:
    """IDLE_S 동안 쓰지 않은 에이전트를 끈다(다른 UI 자동화 도구가 기기를 쓸 수 있게). 끈 기기 목록을 돌려준다.

    호출 중인 에이전트(a.lock)는 건드리지 않는다. get() 이 돌려준 직후의 에이전트도 used 가 새로워 유휴가 아니다.
    """
    out = []
    with _LOCK:
        for serial, a in list(_CLIENTS.items()):
            if IDLE_S <= 0 or a.idle_for() <= IDLE_S or not a.lock.acquire(blocking=False):
                continue
            try:
                _retire(serial, a)
                out.append(serial)
            finally:
                a.lock.release()
    return out


def _reap() -> None:
    while True:
        time.sleep(1.0)
        reap_once()


def get(serial: str) -> Agent | None:
    """기기의 에이전트. 처음 부르면 띄운다. 쓸 수 없으면 None."""
    with _LOCK:
        a = _CLIENTS.get(serial)
        if a is not None and a.idle_for() >= WATCHDOG_S - 5:  # 에이전트가 스스로 끝났을 수 있다. 입력을 보내기 전에 새로 띄운다
            _retire(serial, a)
            a = None
        if a is not None:
            a.used = time.monotonic()  # reaper 가 돌려준 직후의 에이전트를 끄지 않도록
            return a
        if time.monotonic() - _FAILED.get(serial, float("-inf")) < 30:
            return None
        try:
            a = _CLIENTS[serial] = Agent(serial)
        except (AgentError, OSError, subprocess.SubprocessError, ValueError):
            _FAILED[serial] = time.monotonic()
            return None
        if not _REAPER:
            t = threading.Thread(target=_reap, name="fdu-agent-reaper", daemon=True)
            _REAPER.append(t)
            t.start()
        return a


def running(serial: str) -> Agent | None:
    """이미 떠 있는 에이전트만. 없으면 띄우지 않고 None."""
    with _LOCK:
        return _CLIENTS.get(serial)


def failed(serial: str) -> None:
    """에이전트가 도중에 끊겼다. 30초 동안은 다시 띄우지 않고 dump 방식을 쓴다."""
    stop(serial)
    with _LOCK:
        _FAILED[serial] = time.monotonic()


def drop(serial: str) -> None:
    with _LOCK:
        a = _CLIENTS.pop(serial, None)
    if a:
        a.close()


def to_elements(nodes: list[dict]) -> list[dict]:
    """에이전트 dump → driver.window_elements 와 같은 모양의 요소 목록."""
    out = []
    for n in nodes:
        x0, y0, x1, y1 = n["b"]
        out.append({"role": n.get("cls", "").rsplit(".", 1)[-1], "label": n.get("text", "").strip(),
                    "description": n.get("desc", "").strip(), "frame": {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}})
    return out


def stop(serial: str) -> None:
    """한 기기의 에이전트를 끈다. 연결을 끊으면 에이전트가 2초 안에 스스로 끝나지만, 바로 놓도록 끝내기도 한다."""
    with _LOCK:
        a = _CLIENTS.pop(serial, None)
        if a:
            a.close()
        _kill(serial)


def _kill(serial: str) -> None:
    try:
        from fast_device_use.android import ADB
        subprocess.run([ADB, "-s", serial, "shell", "pkill -f 'fdu[.]Agent'; rm -f " + REMOTE + " /data/local/tmp/fdu-agent.log"],
                       capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def shutdown() -> None:
    """이 프로세스가 띄운 에이전트를 모두 끈다(기기에 UiAutomation 연결은 하나뿐이라, 남겨 두면 다른 도구가 막힌다)."""
    with _LOCK:
        serials = list(_CLIENTS)
    for serial in serials:
        stop(serial)


atexit.register(shutdown)
