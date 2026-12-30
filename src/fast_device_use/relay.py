"""대상마다 하나씩 도는 relay(화면이 바뀔 때만 프레임을 넘기는 흐름)를 관찰·조작이 함께 쓴다.

브라우저 화면(serve)이 쓰는 engine.frames 와 같은 경로다. Mac 창은 ScreenCaptureKit 스트림
(native/bin/fast_device_use_stream), Android·Windows·Linux 는 폴링 캡처다.

- observe, act(observe=true), wait_for, 시나리오, agent_task 가 대상 하나당 relay 하나를 같이 쓴다.
- 조작 뒤 결과는 조작이 끝난 뒤에 시작한 캡처(또는 도착한 스트림 프레임)만 쓴다. 조작 전 프레임을 결과로 내지 않는다.
- relay 가 실패하거나 끊기면 부른 쪽이 단발 캡처로 돌아가고, 결과의 "relay" 항목에 그 사실을 적는다.
- 프레임은 메모리에만 둔다. 쓰지 않으면 IDLE_S 초 뒤, 그리고 중지 요청·창 닫힘·기기 분리·프로세스 종료 때 멈추며
  도우미 프로세스를 끝낸다.
"""
from __future__ import annotations

import atexit
import io
import os
import subprocess
import sys
import threading
import time
from dataclasses import replace

import numpy as np
from PIL import Image

from fast_device_use import driver, engine, safety
from fast_device_use.observe import MAX_DIM, Frame, capture

ENABLED = os.environ.get("FAST_DEVICE_USE_RELAY", "1") != "0"
IDLE_S = float(os.environ.get("FAST_DEVICE_USE_RELAY_IDLE_S", "60"))
SETTLE_MAX_S = float(os.environ.get("FAST_DEVICE_USE_SETTLE_MAX_S", "2"))  # 조작 뒤 화면이 바뀌기를 기다리는 상한
FIRST_S = 5.0          # relay 를 막 띄웠을 때 첫 프레임을 기다리는 상한
POLL_S = 0.03          # 폴링 캡처 사이의 쉼
QUIET_S = 0.3          # 스트림: 마지막 프레임 뒤 이만큼 새 프레임이 없으면 화면이 멈췄다고 본다
STREAM_LAG_S = 0.15    # 스트림: 기준 시각 뒤 이만큼 지나도록 프레임이 없으면 그 사이 바뀐 것이 없다고 본다
RETRY_S = 5.0          # 끊긴 relay 를 다시 띄우기 전에 단발 캡처로 지내는 시간
WINDOW_CHECK_S = 2.0   # 스트림: 대상 창이 아직 있는지 보는 간격
IDLE_REASON = "쓰지 않아 멈춤"
RESIZED_REASON = "창 크기가 바뀌어 다시 띄움"
QUIET_REASONS = (IDLE_REASON, RESIZED_REASON)  # 실패가 아니므로 다음 호출에서 바로 다시 띄운다


def key_of(win: dict) -> tuple:
    return ("android", win["serial"]) if win.get("serial") else ("window", win["window_id"])


def _jpeg_frame(jpeg: bytes, win: dict, mono: float) -> Frame:
    img = Image.open(io.BytesIO(jpeg)).convert("L")
    gray = np.asarray(img.reduce(4), dtype=np.int16)
    return Frame(png=jpeg, win=win, scale=img.width / win["bounds"]["width"], gray=gray, mono=mono,
                 fmt="jpeg", size=(img.width, img.height))


class Relay:
    """대상 하나의 최신 프레임을 계속 받아 둔다."""

    def __init__(self, win: dict, *, stream: bool):
        self.win = dict(win)
        self.key = key_of(win)
        self.mode = "stream" if stream else "poll"
        self.latest: Frame | None = None    # 가장 최근 프레임. 폴링은 바뀌지 않았어도 캡처마다 바꾼다(작은 변화도 담기게)
        self.latest_at = float("-inf")   # 최신 프레임이 들어온 단조 시각
        self.changed_at = float("-inf")  # 화면이 바뀐 것을 본 프레임의 캡처 시각
        self.checked = float("-inf")     # 폴링: 마지막으로 끝난 캡처의 시작 시각
        self.seq = 0                     # 바뀐 프레임 수
        self.first_at = float("inf")     # 첫 프레임의 캡처 시각. 조작보다 늦으면 조작 전 기준이 없다
        self.started = time.monotonic()
        self.last_used = self.started
        self.reason: str | None = None   # 멈춘 이유. None 이면 돌고 있다
        self._cond = threading.Condition()
        self._stop = threading.Event()
        self._proc: subprocess.Popen | None = None
        self._threads: list[threading.Thread] = []

    # -- 수명 --
    def start(self) -> Relay:
        targets = [self._run_stream, self._watch] if self.mode == "stream" else [self._run_poll]
        for target in targets:
            t = threading.Thread(target=target, name=f"relay-{self.key}", daemon=True)
            self._threads.append(t)
            t.start()
        return self

    @property
    def alive(self) -> bool:
        return self.reason is None and not self._stop.is_set()

    def touch(self) -> None:
        self.last_used = time.monotonic()

    def close(self, reason: str) -> None:
        with self._cond:
            if self.reason is None:
                self.reason = reason
            self._stop.set()
            self._cond.notify_all()
        p = self._proc
        if p and p.poll() is None:
            p.kill()

    def join(self, timeout: float = 3.0) -> None:
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(timeout)
        p = self._proc
        if p:
            try:
                p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                pass

    def _idle_or_stopped(self) -> str | None:
        if safety.STOP.exists():
            return "중지 요청"
        if time.monotonic() - self.last_used > IDLE_S:
            return IDLE_REASON
        return None

    # -- 받기 --
    def _publish(self, frame: Frame, changed: bool, checked_at: float) -> None:
        with self._cond:
            first = self.latest is None
            self.latest, self.latest_at = frame, time.monotonic()
            if first:
                self.first_at = frame.mono  # 첫 프레임은 비교 기준이지 변화가 아니다
            if changed:
                if not first:
                    self.changed_at = frame.mono
                self.seq += 1
            self.checked = max(self.checked, checked_at)
            self._cond.notify_all()

    def _run_poll(self) -> None:
        prev = None
        try:
            while not self._stop.is_set():
                why = self._idle_or_stopped()
                if why:
                    self.close(why)
                    break
                f = capture(self.win)
                changed = engine.changed(prev, f.gray)
                if changed:
                    prev = f.gray
                self._publish(f, changed, f.mono)
                self._stop.wait(POLL_S)
        except Exception as e:  # noqa: BLE001 - 창 닫힘, 기기 분리, adb 멈춤 등. 부른 쪽이 단발 캡처로 돌아간다
            self.close(f"{type(e).__name__}: {e}"[:200])
        finally:
            self.close("멈춤")

    def _run_stream(self) -> None:
        try:
            p = self._proc = subprocess.Popen([str(engine.STREAM_BIN), str(self.win["window_id"]), str(MAX_DIM)],
                                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                              stderr=subprocess.DEVNULL)
            if self._stop.is_set():
                p.kill()
            while (frame := engine.read_frame(p.stdout)) is not None:
                now = time.monotonic()
                self._publish(_jpeg_frame(frame[1], self.win, now), True, now)
            self.close("화면 스트림이 끝났습니다(창이 닫혔거나 캡처가 멈춤)")
        except Exception as e:  # noqa: BLE001
            self.close(f"{type(e).__name__}: {e}"[:200])
        finally:
            self.close("멈춤")
            p = self._proc
            if p:
                if p.poll() is None:
                    p.kill()
                try:
                    p.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass
                for pipe in (p.stdin, p.stdout):
                    if pipe:
                        try:
                            pipe.close()
                        except OSError:
                            pass

    def _watch(self) -> None:
        """스트림은 화면이 그대로면 읽기에서 막혀 있으므로, 유휴·중지·창 닫힘은 따로 본다."""
        last_check = time.monotonic()
        while not self._stop.wait(0.5):
            why = self._idle_or_stopped()
            if not why and time.monotonic() - last_check >= WINDOW_CHECK_S:
                last_check = time.monotonic()
                try:
                    ids = {w["window_id"] for w in driver.list_windows(on_screen_only=False, devices=False)}
                    if self.win["window_id"] not in ids:
                        why = "대상 창이 닫혔습니다"
                except Exception:  # noqa: BLE001 - 목록을 못 읽으면 다음에 다시 본다
                    pass
            if why:
                self.close(why)
                break

    # -- 꺼내기 --
    # 폴링 프레임은 늘 마지막 캡처다. 스트림은 바뀔 때만 오므로, 기준 시각보다 먼저 온 프레임은 부른 쪽이 새로 캡처한다.
    def current(self, since: float, timeout: float = FIRST_S) -> tuple[Frame | None, str]:
        """since 시각 이후의 화면. 폴링은 since 뒤에 시작한 캡처를 기다린다."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                now = time.monotonic()
                f = self.latest
                if f is not None and (f.mono >= since or (self.mode == "stream" and now >= since + STREAM_LAG_S)):
                    return f, "current"
                if not self.alive:
                    return None, f"relay 가 멈췄습니다: {self.reason}"
                if now >= deadline:
                    return None, f"{timeout:.1f}초 안에 relay 프레임이 오지 않았습니다"
                self._cond.wait(min(0.05, deadline - now))

    def settled(self, start: float, end: float, timeout: float = SETTLE_MAX_S) -> tuple[Frame | None, str]:
        """조작(start~end)의 결과 화면. start 뒤에 바뀌었으면 멈출 때까지, 아니면 end 뒤 timeout 까지 기다린다.

        상태: changed(바뀌고 멈춤), changed_unsettled(바뀌었으나 상한까지 계속 바뀜), unchanged(상한까지 바뀌지 않음),
        no_baseline(조작 전 프레임이 없어 바뀌었는지 모름. 부른 쪽이 이전 보고 화면과 비교한다).
        조작이 진행되는 동안 바뀐 것도 바뀐 것으로 센다. 조작 뒤 화면을 보지 못했으면 (None, 이유).
        """
        deadline = end + max(0.0, timeout)
        with self._cond:
            while True:
                now = time.monotonic()
                f = self.latest
                after_end = f is not None and (f.mono >= end if self.mode == "poll" else now >= end + STREAM_LAG_S)
                changed = self.changed_at >= start
                if changed and after_end:
                    stable = self.checked > self.changed_at if self.mode == "poll" else now - self.latest_at >= QUIET_S
                    if stable:
                        return f, "changed"
                    if now >= deadline or not self.alive:
                        return f, "changed_unsettled"
                elif not self.alive:
                    return None, f"relay 가 멈췄습니다: {self.reason}"
                elif self.first_at >= start and after_end and (
                        self.checked > max(self.first_at, self.changed_at) if self.mode == "poll"
                        else now - self.latest_at >= QUIET_S):
                    return f, "no_baseline"
                elif now >= deadline:
                    if after_end:
                        return f, "unchanged"
                    if now >= deadline + FIRST_S:  # 조작 뒤 캡처가 하나도 끝나지 않음(느린 adb 등)
                        return None, "조작 뒤 relay 프레임을 받지 못했습니다"
                self._cond.wait(0.05 if now >= deadline else min(0.05, max(0.005, deadline - now)))

    def wait_change(self, seq: int, timeout: float) -> int:
        """seq 보다 새 프레임이 오거나 timeout 이 지나면 지금 seq 를 돌려준다."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while self.seq == seq and self.alive:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self._cond.wait(min(0.1, left))
            return self.seq


# ---- 대상별 relay 관리 ----------------------------------------------------------

_RELAYS: dict[tuple, Relay] = {}
_FAILED: dict[tuple, tuple[float, str]] = {}
_LOCK = threading.Lock()


def _use_stream(win: dict) -> bool:
    return not win.get("serial") and sys.platform == "darwin" and engine.STREAM_BIN.exists()


def use(win: dict) -> tuple[Relay | None, str | None]:
    """대상의 relay 를 돌려준다(없으면 띄운다). 쓸 수 없으면 (None, 이유)."""
    if not ENABLED:
        return None, "relay 를 껐습니다(FAST_DEVICE_USE_RELAY=0)"
    if safety.STOP.exists():
        return None, "중지 상태라 relay 를 띄우지 않았습니다"
    if not win.get("serial") and "window_id" not in win:
        return None, "대상 창 번호가 없습니다"
    k = key_of(win)
    now = time.monotonic()
    with _LOCK:
        r = _RELAYS.get(k)
        if r and r.alive:
            r.touch()
            return r, None
        if r:
            _RELAYS.pop(k)
            if r.reason not in QUIET_REASONS:
                _FAILED[k] = (now, r.reason or "멈춤")
        failed = _FAILED.get(k)
        if failed and now - failed[0] < RETRY_S:
            return None, f"relay 가 끊겨 단발 캡처로 바꿨습니다: {failed[1]}"
        _FAILED.pop(k, None)
        r = _RELAYS[k] = Relay(win, stream=_use_stream(win)).start()
        return r, None


def get(win: dict) -> Relay | None:
    """띄우지 않고, 돌고 있는 relay 만 돌려준다."""
    with _LOCK:
        r = _RELAYS.get(key_of(win))
    return r if r and r.alive else None


_ACTIONS: dict[tuple, tuple[float, float]] = {}  # 대상 → (이번 조작 묶음의 시작, 마지막 단계가 끝난 시각)


def begin_action(win: dict) -> float:
    """조작 묶음을 시작한다. 이 시각 뒤에 바뀐 화면을 '조작으로 바뀐 것'으로 센다."""
    t = time.monotonic()
    with _LOCK:
        _ACTIONS[key_of(win)] = (t, _ACTIONS.get(key_of(win), (t, t))[1])
    return t


def note_action(win: dict) -> float:
    """조작 단계 하나가 끝난 시각을 남긴다. 이후 관찰·글자 찾기는 이 시각 뒤의 화면만 쓴다."""
    t = time.monotonic()
    with _LOCK:
        start = _ACTIONS.get(key_of(win), (t, t))[0]
        _ACTIONS[key_of(win)] = (start, t)
    r = get(win)
    if r:
        r.touch()
    return t


def action_times(win: dict) -> tuple[float, float]:
    """(조작 묶음 시작, 마지막 단계 끝). 조작한 적이 없으면 둘 다 -inf."""
    with _LOCK:
        return _ACTIONS.get(key_of(win), (float("-inf"), float("-inf")))


def fit(frame: Frame, win: dict) -> Frame | None:
    """relay 프레임에 지금 창 정보를 붙인다(창이 옮겨졌으면 좌표가 맞게). 창 비율이 바뀌었으면 None."""
    b = win["bounds"]
    w, h = frame.size
    if not (w and h and b["width"] and b["height"]):
        return None
    if not win.get("serial") and abs(w / h - b["width"] / b["height"]) > 0.03:
        return None  # 크기가 바뀐 창의 옛 프레임
    return replace(frame, win={**win, "title": win.get("title") or frame.win.get("title")}, scale=w / b["width"])


def frame_now(win: dict, *, png_only: bool = False) -> Frame | None:
    """마지막 조작 뒤의 relay 프레임. 없거나 쓸 수 없으면 None(부른 쪽이 캡처한다)."""
    r, _ = use(win)
    if r is None:
        return None
    end = action_times(win)[1]
    f, _ = r.current(end)
    if f is None or f.mono < end or (png_only and f.fmt != "png"):
        return None  # 스트림이 조작 뒤 프레임을 아직 안 보냈으면 부른 쪽이 새로 캡처한다
    return fit(f, win)


def stop_all(reason: str = "종료") -> None:
    """모든 relay 를 멈추고 도우미 프로세스와 스레드가 끝나기를 기다린다."""
    with _LOCK:
        relays = list(_RELAYS.values())
        _RELAYS.clear()
        _FAILED.clear()
        _ACTIONS.clear()
    for r in relays:
        r.close(reason)
    for r in relays:
        r.join()


def active() -> list[dict]:
    with _LOCK:
        relays = list(_RELAYS.values())
    return [{"target": ":".join(map(str, r.key)), "mode": r.mode, "frames": r.seq,
             "idle_s": round(time.monotonic() - r.last_used, 1)} for r in relays if r.alive]


atexit.register(stop_all)
