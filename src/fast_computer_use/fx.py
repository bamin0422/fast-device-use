"""조작 효과 오버레이(native/scu_fx) 연결: AI 커서 이동, 클릭 물결, 입력란 테두리, 단계 말풍선.

scu_fx 는 화면마다 투명 창을 띄워 좌표가 들어 있는 화면에 그린다. 이 모듈은 한 줄 JSON 을 써 넣고
기다리지 않고 돌아간다. 기본은 꺼져 있고 FAST_COMPUTER_USE_FX=1 일 때만 켠다(화면 위 배너로 충분해
커서는 드러내지 않는다). 바이너리가 없거나 죽으면 조용히 건너뛴다.
"""
from __future__ import annotations

import json
import os
import subprocess
import time

from fast_computer_use import safety

BIN = safety.ROOT / "native" / "bin" / "scu_fx"
_proc: subprocess.Popen | None = None


def enabled() -> bool:
    return os.environ.get("FAST_COMPUTER_USE_FX", "0") == "1" and BIN.exists()


def _ensure() -> subprocess.Popen | None:
    global _proc
    if not enabled():
        return None
    if _proc is None or _proc.poll() is not None:
        try:
            _proc = subprocess.Popen([str(BIN)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1)
            time.sleep(0.15)  # 창이 뜨기 전에 보낸 첫 이동이 사라지지 않게
        except OSError:
            _proc = None
    return _proc


def send(**msg) -> None:
    p = _ensure()
    if not p or not p.stdin:
        return
    try:
        p.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
    except (BrokenPipeError, OSError):
        pass


def move(x: float, y: float, ms: int = 220) -> None:
    send(k="move", x=x, y=y, ms=ms)


def click(x: float, y: float) -> None:
    send(k="click", x=x, y=y)


def focus(x0: float, y0: float, x1: float, y1: float) -> None:
    send(k="focus", x0=x0, y0=y0, x1=x1, y1=y1)


def unfocus() -> None:
    send(k="unfocus")


def step(text: str) -> None:
    send(k="step", text=text)


def stop() -> None:
    global _proc
    if _proc and _proc.poll() is None:
        send(k="quit")
    _proc = None
