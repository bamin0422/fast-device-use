"""안전 장치: 중지·일시정지 플래그, 민감 앱 대상 확인, 비밀값 가리기, 표시창 관리."""
from __future__ import annotations

import atexit
import os
import re
import subprocess
import sys
import time
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))  # 단독 실행 파일(PyInstaller)
ROOT = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parents[2]
# 단독 실행 파일은 설치 폴더에 쓰지 않는다. 상태·기록은 사용자 폴더에 둔다.
WORK = Path.home() / ".fast-device-use" if FROZEN else ROOT
STATE = Path(os.environ.get("FAST_DEVICE_USE_STATE", WORK / ".state"))
STATE.mkdir(parents=True, exist_ok=True)
STOP = STATE / "STOP"      # Esc 길게, 음성 "멈춰", stop 도구가 만든다. resume 으로만 지운다.
PAUSE = STATE / "PAUSE"    # 음성 끼어들기 중 잠시 멈춤. 발화 처리 뒤 지워진다.
OVERLAY_PID = STATE / "overlay.pid"

# 잘못 보내면 사고가 나는 앱: 키 입력 전에 방 이름(창 제목) 확인을 요구한다.
SENSITIVE_APPS = [s.strip().lower() for s in os.environ.get(
    "FAST_DEVICE_USE_SENSITIVE_APPS",
    "messenger,메신저,slack,kakaotalk,카카오톡,teams,mail,메일,outlook,line,telegram,discord",
).split(",") if s.strip()]


class Stopped(RuntimeError):
    """사용자가 중지를 요청했다."""


def request_stop(reason: str) -> None:
    STOP.write_text(f"{time.strftime('%H:%M:%S')} {reason}\n", encoding="utf-8")


def clear_stop() -> None:
    STOP.unlink(missing_ok=True)
    PAUSE.unlink(missing_ok=True)


def stop_reason() -> str | None:
    return STOP.read_text(encoding="utf-8").strip() if STOP.exists() else None


def checkpoint(max_pause_s: float = 30.0) -> None:
    """각 동작 직전에 부른다. 중지면 예외, 일시정지면 풀릴 때까지 기다린다."""
    t0 = time.monotonic()
    while True:
        if STOP.exists():
            raise Stopped(stop_reason() or "stop")
        if not PAUSE.exists():
            return
        if time.monotonic() - t0 > max_pause_s:
            raise Stopped("일시정지가 30초를 넘어 중지로 바꿨습니다")
        time.sleep(0.05)


def is_sensitive(app_name: str | None, title: str | None = None) -> bool:
    hay = f"{app_name or ''} {title or ''}".lower()
    return any(k in hay for k in SENSITIVE_APPS)


# ---- 비밀값 가리기 ------------------------------------------------------------

_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"), re.compile(r"gh[pousr]_[A-Za-z0-9]{16,}"),
    re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}"),
    re.compile(r"xox[abpr]-[A-Za-z0-9\-]{10,}"), re.compile(r"AKIA[0-9A-Z]{16}"),
]


def looks_secret(text: str) -> bool:
    if any(p.search(text) for p in _SECRET_PATTERNS):
        return True
    # 공백 없는 16자 이상이고 대소문자·숫자·기호가 섞이면 토큰·비밀번호로 본다.
    t = text.strip()
    if len(t) >= 16 and " " not in t:
        kinds = sum(bool(re.search(p, t)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))
        return kinds >= 3
    return False


def redact(text: str) -> str:
    """기록·로그용. 비밀로 보이는 입력은 길이만 남긴다."""
    if looks_secret(text):
        return f"[가림: {len(text)}자]"
    out = text
    for p in _SECRET_PATTERNS:
        out = p.sub("[가림]", out)
    return out


# ---- "AI 조작 중" 표시창 + Esc 길게 누르기 감시 ------------------------------

def self_command(module: str) -> list[str]:
    """이 프로그램의 하위 모듈을 새 프로세스로 띄우는 명령."""
    return [sys.executable, module] if FROZEN else [sys.executable, "-m", f"fast_device_use.{module}"]


def overlay_running() -> bool:
    if not OVERLAY_PID.exists():
        return False
    try:
        os.kill(int(OVERLAY_PID.read_text()), 0)
        return True
    except (OSError, ValueError):
        return False


_CHILDREN: list[subprocess.Popen] = []  # 이 프로세스가 띄운 도우미(표시창, 음성)


def track(proc: subprocess.Popen) -> None:
    _CHILDREN.append(proc)


def stop_children() -> None:
    """이 프로세스가 띄운 도우미만 끝낸다(다른 프로세스의 것은 건드리지 않는다)."""
    while _CHILDREN:
        proc = _CHILDREN.pop()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()


atexit.register(stop_children)


def overlay_start() -> None:
    if sys.platform != "darwin" or overlay_running():  # 표시창과 Esc 감시는 macOS 만 있다
        return
    proc = subprocess.Popen(self_command("overlay"),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True, env={**os.environ, "FAST_DEVICE_USE_STATE": str(STATE),
                                 "FAST_DEVICE_USE_PARENT": str(os.getpid())})  # 부모가 죽으면 스스로 끝난다
    track(proc)
    OVERLAY_PID.write_text(str(proc.pid))


def overlay_stop() -> None:
    if overlay_running():
        try:
            os.kill(int(OVERLAY_PID.read_text()), 15)
        except OSError:
            pass
    OVERLAY_PID.unlink(missing_ok=True)
