"""대상마다 하나씩 도는 relay(화면이 바뀔 때만 프레임을 넘기는 흐름)를 관찰·조작이 함께 쓴다.

브라우저 화면(serve)이 쓰는 engine.frames 와 같은 경로다. Mac 창은 ScreenCaptureKit 스트림
(native/bin/fast_device_use_stream), Android 는 macOS 에서 기기의 screenrecord H.264 흐름을 VideoToolbox 로 푸는
연속 화면(native/bin/fast_device_use_h264, 기기에 앱을 설치하지 않는다), 그 밖은 폴링 캡처다.
연속 화면을 쓸 수 없는 기기(screenrecord 가 없거나 형식을 지원하지 않음, 디코더 없음)는 폴링으로 돌아간다.

- observe, act(observe=true), wait_for, 시나리오, agent_task 가 대상 하나당 relay 하나를 같이 쓴다.
- 조작 뒤 결과는 조작이 끝난 뒤에 시작한 캡처(또는 도착한 스트림 프레임)만 쓴다. 조작 전 프레임을 결과로 내지 않는다.
- relay 가 실패하거나 끊기면 부른 쪽이 단발 캡처로 돌아가고, 결과의 "relay" 항목에 그 사실을 적는다.
- 프레임은 메모리에만 둔다. screenrecord 는 파일 대신 표준 출력("-")으로만 보낸다. 쓰지 않으면 IDLE_S 초 뒤, 그리고 중지 요청·창 닫힘·기기 분리·프로세스 종료 때 멈추며
  도우미 프로세스를 끝낸다.
"""
from __future__ import annotations

import atexit
import io
import os
import shlex
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import replace

import numpy as np
from PIL import Image

from fast_device_use import android, driver, engine, fx, ios, safety, settle
from fast_device_use.observe import MAX_DIM, Frame, capture

ENABLED = os.environ.get("FAST_DEVICE_USE_RELAY", "1") != "0"
IDLE_S = float(os.environ.get("FAST_DEVICE_USE_RELAY_IDLE_S", "60"))
SETTLE_MAX_S = float(os.environ.get("FAST_DEVICE_USE_SETTLE_MAX_S", "2"))  # 조작 뒤 화면이 바뀌기를 기다리는 상한
FIRST_S = 5.0          # relay 를 막 띄웠을 때 첫 프레임을 기다리는 상한
POLL_S = 0.03          # 폴링 캡처 사이의 쉼
QUIET_S = 0.3          # 스트림: 마지막 프레임 뒤 이만큼 새 프레임이 없으면 화면이 멈췄다고 본다
# 작은 구역 변화(engine.small_change)에서 뺄 타일: 조작 밖에서 BUSY_S 안에 바뀐 적이 있는 타일(시계·동영상·로딩 표시).
# 조작 묶음 시작부터 마지막 단계 뒤 SETTLE_MAX_S + 0.5초까지의 변화는 조작의 결과일 수 있어 세지 않는다.
# 조작을 쉬지 않고 이어 가면 조작 밖 프레임이 드물어지므로, 한 번 본 시계는 넉넉히 30초 기억한다.
BUSY_S = float(os.environ.get("FAST_DEVICE_USE_BUSY_S", "30"))
# 앱이 조작을 받았다는 플랫폼 신호(Linux: 입력란 글자 바뀜·커서 이동·포커스, 클립보드 주인 바뀜). 화면이 거의 바뀌지
# 않는 조작은 이 신호가 오면 EVENT_QUIET_S 동안 화면이 더 바뀌지 않는지만 보고 끝낸다(2초 상한까지 기다리지 않는다).
# 그 사이 화면이 바뀌면 보통 판정으로 넘어간다. 끄기: FAST_DEVICE_USE_ACTION_EVENTS=0.
# 신호 종류마다 조용히 볼 시간이 다르다. 클립보드(Ctrl+C)는 화면이 원래 바뀌지 않는다. 입력란 포커스·글자·커서 뒤에는
# 자동완성처럼 조금 늦게 뜨는 화면이 있을 수 있어 더 본다. 1.2초는 조작 뒤 1초 늦게 바뀌는 화면까지 잡는 값이다
# (0.6초로 두면 그런 화면을 놓쳤다). 조작 끝에서 EVENT_WINDOW_S 안에 온 신호만 센다.
ACTION_EVENTS = os.environ.get("FAST_DEVICE_USE_ACTION_EVENTS", "1") != "0"
EVENT_QUIET_S = float(os.environ.get("FAST_DEVICE_USE_EVENT_QUIET_S", "1.2"))
EVENT_QUIET_CLIPBOARD_S = float(os.environ.get("FAST_DEVICE_USE_EVENT_QUIET_CLIPBOARD_S", "0.3"))
EVENT_WINDOW_S = float(os.environ.get("FAST_DEVICE_USE_EVENT_WINDOW_S", "0.5"))


def event_quiet(kind: str) -> float:
    return EVENT_QUIET_CLIPBOARD_S if kind == "clipboard" else EVENT_QUIET_S
STREAM_LAG_S = 0.15    # 스트림: 기준 시각 뒤 이만큼 지나도록 프레임이 없으면 그 사이 바뀐 것이 없다고 본다
ANDROID_STREAM = os.environ.get("FAST_DEVICE_USE_ANDROID_STREAM", "1") != "0"
ANDROID_LAG_S = 0.25   # Android 연속 화면: 기기 인코딩·USB·디코딩 지연을 넉넉히 잡은 값
ANDROID_TIME_LIMIT = 180  # screenrecord 한 번의 길이(Android 13 이하는 180초가 최대). 끝나면 이어 붙인다
STREAM_RETRY_S = 60.0  # Android 연속 화면이 실패한 기기는 이 시간 동안 폴링한다
# 흐름이 시간 제한 전에 끊기면 screenrecord 를 바로 다시 띄운다. RESTART_WINDOW_S 안에 MAX_RESTARTS 번을 넘게 끊기면
# 그 기기는 폴링으로 돌아간다. 디코더는 프레임 중간에서 입력이 STALL_MS 넘게 멈추면(부하가 높을 때 USB·adb 전달 지연)
# 반쯤 푼 화면을 내지 않으려고 스스로 끝나므로(native/fast_device_use_h264.swift), 다시 띄워 새 키 프레임부터 받는다.
MAX_RESTARTS = int(os.environ.get("FAST_DEVICE_USE_STREAM_RESTARTS", "3"))
RESTART_WINDOW_S = 60.0
RETRY_S = 5.0          # 끊긴 relay 를 다시 띄우기 전에 단발 캡처로 지내는 시간
WINDOW_CHECK_S = 2.0   # 스트림: 대상 창이 아직 있는지 보는 간격
IDLE_REASON = "쓰지 않아 멈춤"
UNPLUGGED = "기기가 분리되었습니다"
RESIZED_REASON = "창 크기가 바뀌어 다시 띄움"
QUIET_REASONS = (IDLE_REASON, RESIZED_REASON)  # 실패가 아니므로 다음 호출에서 바로 다시 띄운다
# 결과의 relay.source 와 조작 화면 표시에 쓰는 이름. mode 는 판정 방식(poll·stream·android_stream)이고 source 는 받는 방식이다.
SOURCE_LABELS = {"ios_mjpeg": "연속 화면(WDA)", "android_stream": "연속 화면(H.264)", "stream": "연속 화면(창 스트림)",
                 "poll": "반복 캡처"}
FPS_WINDOW_S = 2.0     # 초당 장수를 셀 때 보는 최근 구간
STATUS_EVERY_S = 1.0   # 조작 화면이 읽는 상태 파일을 고쳐 쓰는 간격
_BREAKS: dict[tuple, int] = {}  # 대상 → 이 프로세스에서 relay 가 끊긴 횟수(조용히 멈춘 것은 세지 않는다)
_BREAKS_LOCK = threading.Lock()  # _LOCK 을 쥔 채로 부르는 곳(use)이 있어 따로 둔다


def key_of(win: dict) -> tuple:
    if win.get("serial"):
        return ("ios" if win.get("platform") == "ios" else "android", win["serial"])
    return ("window", win["window_id"])


def out_size(width: float, height: float) -> tuple[int, int]:
    """폴링 캡처(observe.capture 의 thumbnail)와 같은 크기."""
    img = Image.new("L", (int(width), int(height)))
    img.thumbnail((MAX_DIM, MAX_DIM))
    return img.size


def _raw_frame(body: bytes, w: int, h: int, win: dict, mono: float) -> Frame:
    img = Image.frombuffer("RGBA", (w, h), body, "raw", "BGRA", 0, 1)
    gray = np.asarray(img.convert("L").reduce(4), dtype=np.int16)
    return Frame(png=b"", win=win, scale=w / win["bounds"]["width"], gray=gray, mono=mono,
                 fmt="raw", size=(w, h), pixels=img)


def _jpeg_frame(jpeg: bytes, win: dict, mono: float) -> Frame:
    img = Image.open(io.BytesIO(jpeg)).convert("L")
    gray = np.asarray(img.reduce(4), dtype=np.int16)
    return Frame(png=jpeg, win=win, scale=img.width / win["bounds"]["width"], gray=gray, mono=mono,
                 fmt="jpeg", size=(img.width, img.height))


class _tail:
    """프로세스 stderr 의 마지막 몇 줄을 따로 읽어 둔다(파이프가 차서 도우미가 멈추지 않게)."""

    def __init__(self, pipe, keep: int = 400):
        self.buf, self.keep = b"", keep
        self.t = threading.Thread(target=self._run, args=(pipe,), daemon=True)
        self.t.start()

    def _run(self, pipe) -> None:
        try:
            for chunk in iter(lambda: pipe.read1(4096) if hasattr(pipe, "read1") else pipe.read(4096), b""):
                self.buf = (self.buf + chunk)[-self.keep:]
        except (OSError, ValueError):
            pass

    def text(self) -> str:
        self.t.join(0.5)
        return " ".join(self.buf.decode(errors="replace").split())


class Relay:
    """대상 하나의 최신 프레임을 계속 받아 둔다."""

    def __init__(self, win: dict, *, mode: str):
        self.win = dict(win)
        self.key = key_of(win)
        self.mode = mode                 # "poll" | "stream"(Mac 창) | "android_stream"
        # complete: 화면이 조금이라도 바뀌면 프레임이 온다(H.264 인코더). 프레임이 없으면 그대로인 것이다.
        self.complete = mode == "android_stream"
        self.lag = ANDROID_LAG_S if mode == "android_stream" else STREAM_LAG_S
        self.live_since = float("inf")   # 스트림: 지금 흐름의 첫 프레임이 온 시각. 다시 띄우는 동안 inf
        # Android 연속 화면: 지금 흐름의 첫 프레임이 도착한 단조 시각. 끊긴 동안 프레임이 없는 것은 화면이 멈춰서가
        # 아니므로, 다시 이어진 뒤에도 이 시각부터 조용한 시간을 센다(실기: 전환 도중 끊겨 움직이는 화면을 돌려줌).
        self.live_at = float("inf")
        self.note: str | None = None     # 결과에 덧붙일 안내(예: 연속 화면을 못 써 폴링함)
        self.latest: Frame | None = None    # 가장 최근 프레임. 폴링은 바뀌지 않았어도 캡처마다 바꾼다(작은 변화도 담기게)
        self.latest_at = float("-inf")   # 최신 프레임이 들어온 단조 시각
        # Android 연속 화면: 상태 표시줄 밖에서 화소가 실제로 바뀐 마지막 프레임의 도착 시각. 멈춤 판정은 여기서 센다.
        # 화면이 멈춘 뒤에도 인코더가 변화 없는 프레임이나 상태 표시줄(시계·통신 표시)만 바뀐 프레임을 보내면,
        # latest_at 으로 세는 조용한 시간이 끝나지 않아 2초 상한까지 기다렸다(실기 SM-S901N, 40단계 중 28단계).
        self.content_at = float("-inf")
        self.changed_at = float("-inf")  # 화면이 바뀐 것을 본 프레임의 캡처 시각
        self.checked = float("-inf")     # 폴링: 마지막으로 끝난 캡처의 시작 시각
        self.seq = 0                     # 바뀐 프레임 수
        self.first_at = float("inf")     # 첫 프레임의 캡처 시각. 조작보다 늦으면 조작 전 기준이 없다
        self.started = time.perf_counter()
        self.last_used = self.started
        self.reason: str | None = None   # 멈춘 이유. None 이면 돌고 있다
        self._cond = threading.Condition()
        self._stop = threading.Event()
        self._proc: subprocess.Popen | None = None
        self._procs: list[subprocess.Popen] = []  # Android 연속 화면: adb, 디코더
        self._threads: list[threading.Thread] = []
        self._prev_gray = None           # 마지막으로 '바뀐' 프레임의 축소 흑백(변화 판정 기준)
        self._tile_prev = None           # 직전 프레임의 축소 흑백(작은 구역 변화는 프레임 사이로 본다)
        self._tile_seen = None           # 타일마다 조작 밖에서 바뀐 마지막 시각(작은 구역 변화에서 뺄 타일)
        self._inflight = float("-inf")   # 폴링: 지금 도는 캡처의 시작 시각
        self._kicking = False
        self._ready_cache: tuple | None = None
        self._stream_started = float("inf")  # Android 연속 화면: 지금 screenrecord 를 띄운 시각
        self._last_gray = None           # Android 연속 화면: 직전에 받은 프레임의 축소 흑백(프레임 사이 움직임)
        self.motions: deque[settle.Motion] = deque(maxlen=600)  # Android 연속 화면: 프레임마다의 움직임(멈춤 판정)
        self.settle_info: dict = {}      # 마지막 settled 판정의 근거(Q, 계속 움직이는 영역)
        self.event_at = float("-inf")    # 앱이 조작을 받았다는 플랫폼 신호의 마지막 시각(note_app_change)
        self.event_kind = ""
        self.restarts = 0                # Android 연속 화면: 끊겨서 다시 띄운 횟수
        self.last_break: str | None = None  # 마지막으로 끊긴 이유(디코더·adb 종료 코드와 메시지)
        self._breaks: deque[float] = deque()
        self.source = mode               # 받는 방식(SOURCE_LABELS). iOS 는 ios_mjpeg 로 바꾼다
        self._arrivals: deque[float] = deque(maxlen=256)  # 프레임 도착 시각(바뀌지 않은 프레임 포함)
        self._status_at = float("-inf")

    # -- 수명 --
    def start(self) -> Relay:
        targets = {"stream": [self._run_stream, self._watch], "android_stream": [self._run_android_stream, self._watch],
                   "poll": [self._run_poll]}[self.mode]
        for target in targets:
            t = threading.Thread(target=target, name=f"relay-{self.key}", daemon=True)
            self._threads.append(t)
            t.start()
        return self

    @property
    def alive(self) -> bool:
        return self.reason is None and not self._stop.is_set()

    def touch(self) -> None:
        self.last_used = time.perf_counter()

    def close(self, reason: str) -> None:
        with self._cond:
            first = self.reason is None
            if first:
                self.reason = reason
            self._stop.set()
            self._cond.notify_all()
        if first:
            quiet = self.reason in QUIET_REASONS or self.reason in ("멈춤", "종료")
            if not quiet:
                with _BREAKS_LOCK:
                    _BREAKS[self.key] = _BREAKS.get(self.key, 0) + 1
            write_status(self.key, {"used": False, "source": "idle" if quiet else "single", "reason": self.reason,
                                    "breaks": breaks(self.key) + self.restarts})
        for p in (self._proc, *self._procs):
            if p and p.poll() is None:
                p.kill()

    def join(self, timeout: float = 3.0) -> None:
        if self.mode == "android_stream":
            timeout = max(timeout, 7.0)  # 기기의 screenrecord 를 끝내는 adb 호출(최대 3초)과 기다림이 끝나도록
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(timeout)
        for p in (self._proc, *self._procs):
            if p:
                try:
                    p.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    pass

    def _idle_or_stopped(self) -> str | None:
        if safety.STOP.exists():
            return "중지 요청"
        if time.perf_counter() - self.last_used > IDLE_S:
            return IDLE_REASON
        return None

    # -- 상태 --
    def stats(self) -> dict:
        """받는 방식, 최근 초당 장수(바뀌지 않은 프레임 포함, 도착 기준), 마지막 프레임이 온 지, 끊긴 횟수."""
        now = time.perf_counter()
        recent = [t for t in list(self._arrivals) if now - t <= FPS_WINDOW_S]
        fps = (len(recent) - 1) / (recent[-1] - recent[0]) if len(recent) > 2 and recent[-1] > recent[0] else 0.0
        out = {"source": self.source, "fps": round(fps, 1),
               "last_frame_ms": round((now - self.latest_at) * 1000) if self.latest_at > float("-inf") else None,
               "breaks": breaks(self.key) + self.restarts}
        if self.mode in ("stream", "android_stream"):
            out["fps_counts"] = "changes"  # 화면이 바뀔 때만 프레임이 온다. 가만히 있으면 0 이 정상이다
        return out

    def _status(self, now: float) -> None:
        if now - self._status_at < STATUS_EVERY_S:
            return
        self._status_at = now
        write_status(self.key, {"used": True, **self.stats(), "note": self.note})

    # -- 받기 --
    def _small(self, gray, checked_at: float, act: tuple[float, float]) -> bool:
        """직전 프레임과 비교한 작은 구역 변화. 조작 밖의 변화는 그 타일을 BUSY_S 동안 빼도록 적어 둔다."""
        prev, self._tile_prev = self._tile_prev, gray
        if prev is None or prev.shape != gray.shape:
            return False
        hot = engine.tile_counts(prev, gray) >= engine.TILE_CELLS
        if self._tile_seen is None or self._tile_seen.shape != hot.shape:
            self._tile_seen = np.full(hot.shape, float("-inf"))
        busy = checked_at - self._tile_seen <= BUSY_S
        start, end = act
        if not (start - 0.05 <= checked_at <= end + SETTLE_MAX_S + 0.5):
            self._tile_seen[hot] = checked_at
        return bool((hot & ~busy).any())

    def note_event(self, at: float, kind: str) -> None:
        with self._cond:
            if at > self.event_at:
                self.event_at, self.event_kind = at, kind
                self._cond.notify_all()

    def busy_tiles(self) -> np.ndarray | None:
        with self._cond:
            if self._tile_seen is None:
                return None
            return time.perf_counter() - self._tile_seen <= BUSY_S

    def _publish(self, frame: Frame, changed: bool | None, checked_at: float) -> None:
        """changed 가 None 이면 마지막으로 바뀐 프레임과 비교해 정한다.

        화면 전체 비율(engine.CHANGE_MIN)로는 문턱 아래여도 작은 구역 변화(engine.small_change)가 있으면 바뀐 것이다.
        조작 밖에서 바뀌던 타일(시계·동영상)은 작은 구역 변화에서만 뺀다.
        """
        act = action_times(self.win)  # _LOCK 을 _cond 안에서 잡지 않는다
        self._arrivals.append(time.perf_counter())
        with self._cond:
            if self.latest is not None and frame.mono < self.latest.mono:
                return  # 늦게 끝난 옛 캡처(조작 직후 따로 띄운 캡처와 겹친 경우)
            if self.complete:
                m = settle.motion(self._last_gray, frame.gray, checked_at)
                self._last_gray = frame.gray
                if m is not None and self.latest is not None and not settle.status_bar_only(m, frame.gray.shape):
                    self.motions.append(m)
                    self.content_at = time.perf_counter()
                elif self.latest is None:
                    self.content_at = time.perf_counter()
            small = self._small(frame.gray, checked_at, act)  # 스트림도 바쁜 타일은 적어 둔다(observe.diff 가 뺀다)
            if changed is None:
                changed = engine.changed(self._prev_gray, frame.gray) or small
                if changed:
                    self._prev_gray = frame.gray
            if self.live_since == float("inf"):
                self.live_since = frame.mono
                self.live_at = checked_at  # 움직임 시각(Motion.at)과 같은 기준
            first = self.latest is None
            self.latest, self.latest_at = frame, time.perf_counter()
            if first:
                self.first_at = frame.mono  # 첫 프레임은 비교 기준이지 변화가 아니다
            if changed:
                if not first:
                    # Android 연속 화면은 도착 시각으로 센다: 조작 뒤 도착한 변화를 조작으로 바뀐 것으로 본다
                    self.changed_at = checked_at if self.complete else frame.mono
                self.seq += 1
            self.checked = max(self.checked, checked_at)
            self._cond.notify_all()
        self._status(time.perf_counter())

    def _run_poll(self) -> None:
        try:
            while not self._stop.is_set():
                why = self._idle_or_stopped()
                if why:
                    self.close(why)
                    break
                self._inflight = time.perf_counter()
                f = capture(self.win)
                self._publish(f, None, f.mono)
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
                now = time.perf_counter()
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

    def kick(self, end: float) -> None:
        """폴링: 조작이 끝났는데 도는 캡처가 조작 전에 시작했으면, 기다리지 않고 캡처 하나를 따로 시작한다."""
        with self._cond:
            if self.mode != "poll" or not self.alive or self._kicking or self._inflight >= end:
                return
            self._kicking = True

        def run():
            try:
                f = capture(self.win)
                self._publish(f, None, f.mono)
            except Exception:  # noqa: BLE001 - 도는 폴링이 다음 캡처를 한다
                pass
            finally:
                self._kicking = False
        threading.Thread(target=run, name=f"relay-kick-{self.key}", daemon=True).start()

    def _run_android_stream(self) -> None:
        """기기의 screenrecord H.264 흐름을 디코더 도우미로 풀어 받는다. 시간 제한으로 끝나면 이어 붙이고,
        그 전에 끊기면 MAX_RESTARTS 번까지 바로 다시 띄운다. 다시 띄우는 동안 live_since 는 inf 라 조작 결과는
        새 흐름의 프레임을 기다린다(끊기기 전 프레임을 조작 뒤 화면으로 내지 않는다)."""
        try:
            while not self._stop.is_set():
                t0 = time.perf_counter()
                got, why = self._android_stream_once()
                if self._stop.is_set():
                    break
                if not got:
                    raise RuntimeError(f"screenrecord 가 화면을 보내지 않았습니다({why})")
                now = time.perf_counter()
                if now - t0 < ANDROID_TIME_LIMIT - 10:
                    with self._cond:
                        self.restarts += 1
                        self.last_break = why
                        self._breaks.append(now)
                        while self._breaks and now - self._breaks[0] > RESTART_WINDOW_S:
                            self._breaks.popleft()
                        too_many = len(self._breaks) > MAX_RESTARTS
                    if too_many:
                        raise RuntimeError(f"화면 흐름이 {RESTART_WINDOW_S:g}초 안에 {len(self._breaks)}번 끊겼습니다({why})")
        except Exception as e:  # noqa: BLE001 - 부른 쪽이 폴링·단발 캡처로 돌아간다
            gone = not self._stop.is_set() and self.win["serial"] not in {
                d["serial"] for d in android.list_devices(fresh=True)}
            self.close(UNPLUGGED if gone else f"{type(e).__name__}: {e}"[:200])
        finally:
            self.close("멈춤")

    def _android_stream_once(self) -> tuple[bool, str]:
        """screenrecord 한 번. (화면을 받았는가, 끝난 이유)"""
        serial = self.win["serial"]
        b = self.win["bounds"]
        w, h = out_size(b["width"], b["height"])
        ew, eh = (w + 15) // 16 * 16, (h + 15) // 16 * 16  # 인코더가 받는 크기. 디코더가 w×h 로 맞춘다
        cmd = (f"echo $$; exec screenrecord --output-format=h264 --size={ew}x{eh} "
               f"--time-limit={ANDROID_TIME_LIMIT} -")
        self.live_since = self.live_at = float("inf")
        self._stream_started = time.perf_counter()
        adb_path = android.ADB
        adb = subprocess.Popen([adb_path, "-s", serial, "exec-out", cmd], stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self._procs = [adb]
        remote = None
        got = False
        try:
            line = b""
            while len(line) < 16 and not line.endswith(b"\n"):  # 한 바이트씩: 뒤따르는 화면 바이트를 버퍼에 삼키지 않게
                c = os.read(adb.stdout.fileno(), 1)
                if not c:
                    break
                line += c
            if not line.strip().isdigit():
                try:
                    adb.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass
                return False, f"adb 종료(코드 {adb.poll()})"
            remote = line.strip().decode()
            dec = subprocess.Popen([str(engine.H264_BIN), str(w), str(h)], stdin=adb.stdout,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self._procs = [adb, dec]
            err = _tail(dec.stderr)
            if self._stop.is_set():
                return False, "멈춤"
            while (frame := engine.read_frame(dec.stdout)) is not None:
                head, body = frame
                now = time.perf_counter()
                # 도착 시각이 아니라 '늦어도 이때부터의 화면'으로 적는다(기기 인코딩·USB·디코딩 지연 lag 를 뺀다).
                # 그래야 조작 직전에 찍혀 조작 뒤에 도착한 프레임을 조작 결과로 쓰지 않는다.
                self._publish(_raw_frame(body, head["w"], head["h"], self.win, now - self.lag), None, now)
                got = True
            try:
                dec.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            msg = err.text()
            return got, (f"디코더 종료(코드 {dec.poll()}" + (f": {msg}" if msg else "") + f"), adb 코드 {adb.poll()}")[:200]
        finally:
            self.live_since = self.live_at = float("inf")
            # 시간 제한으로 스스로 끝남(우리가 끝낸 것은 음수 코드): 같은 PID 를 다른 프로세스가 받았을 수 있어 신호를 보내지 않는다
            ended_by_itself = adb.poll() is not None and adb.returncode >= 0
            for p in self._procs:
                if p.poll() is None:
                    p.kill()
            if remote and not ended_by_itself:  # adb 를 끊어도 기기의 screenrecord 는 화면이 바뀔 때까지 남으므로 직접 끝낸다
                try:
                    subprocess.run([adb_path, "-s", serial, "shell", "kill", "-INT", shlex.quote(remote)],
                                   capture_output=True, timeout=3)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            for p in self._procs:
                try:
                    p.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass
                for pipe in (p.stdout, p.stderr):
                    if pipe:
                        try:
                            pipe.close()
                        except OSError:
                            pass

    def _watch(self) -> None:
        """스트림은 화면이 그대로면 읽기에서 막혀 있으므로, 유휴·중지·창 닫힘·기기 분리는 따로 본다."""
        last_check = time.perf_counter()
        while not self._stop.wait(0.5):
            why = self._idle_or_stopped()
            if (not why and self.mode == "android_stream" and self.live_since == float("inf")
                    and time.perf_counter() - self._stream_started > FIRST_S):
                why = f"{FIRST_S:g}초 안에 첫 화면이 오지 않았습니다"  # 화면이 꺼졌거나 screenrecord 가 멈춤
            if not why and time.perf_counter() - last_check >= WINDOW_CHECK_S:
                last_check = time.perf_counter()
                try:
                    if self.mode == "android_stream":
                        if self.win["serial"] not in {d["serial"] for d in android.list_devices()}:
                            why = UNPLUGGED
                    else:
                        ids = {w["window_id"] for w in driver.list_windows(on_screen_only=False, devices=False)}
                        if self.win["window_id"] not in ids:
                            why = "대상 창이 닫혔습니다"
                except Exception:  # noqa: BLE001 - 목록을 못 읽으면 다음에 다시 본다
                    pass
            if why:
                self.close(why)
                break

    # -- 꺼내기 --
    # 폴링 프레임은 늘 마지막 캡처다. 스트림은 바뀔 때만 오므로, 흐름이 since 전부터 이어졌고 since 뒤 lag 가
    # 지나도록 새 프레임이 없으면 마지막 프레임이 지금 화면이다. Mac 스트림은 작은 변화를 보내지 않으므로
    # (complete=False) 기준 시각보다 먼저 온 프레임은 부른 쪽이 새로 캡처한다.
    def _stream_quiet_since(self, t: float, now: float) -> bool:
        return self.mode != "poll" and self.live_since <= t and now >= t + self.lag

    def _ready(self, f: Frame | None) -> Frame | None:
        """Android 연속 화면 프레임은 꺼낼 때 PNG 로 만든다(전환 중 프레임마다 만들지 않도록)."""
        if f is None or f.fmt != "raw":
            return f
        cached = self._ready_cache
        if cached and cached[0] is f:
            return cached[1]
        out = io.BytesIO()
        f.pixels.convert("RGB").save(out, "PNG", compress_level=1)
        done = replace(f, png=out.getvalue(), fmt="png", pixels=None)
        self._ready_cache = (f, done)
        return done

    def current(self, since: float, timeout: float = FIRST_S) -> tuple[Frame | None, str]:
        """since 시각 이후의 화면. 폴링은 since 뒤에 시작한 캡처를 기다린다."""
        f, state = self._current(since, timeout)
        return self._ready(f), state

    def _current(self, since: float, timeout: float) -> tuple[Frame | None, str]:
        deadline = time.perf_counter() + timeout
        with self._cond:
            while True:
                now = time.perf_counter()
                f = self.latest
                if f is not None and (f.mono >= since or self._stream_quiet_since(since, now)):
                    return f, "current"
                if not self.alive:
                    return None, f"relay 가 멈췄습니다: {self.reason}"
                if now >= deadline:
                    return None, f"{timeout:.1f}초 안에 relay 프레임이 오지 않았습니다"
                self._cond.wait(min(0.05, deadline - now))

    def settled(self, start: float, end: float, timeout: float = SETTLE_MAX_S) -> tuple[Frame | None, str]:
        """조작(start~end)의 결과 화면. start 뒤에 바뀌었으면 멈출 때까지, 아니면 end 뒤 timeout 까지 기다린다.

        상태: changed(바뀌고 멈춤), changed_moving(Android 연속 화면: 넓은 변화는 멈췄고 좁은 영역만 계속 움직임. settle.py),
        changed_unsettled(바뀌었으나 상한까지 계속 바뀜), unchanged(상한까지 바뀌지 않음),
        no_baseline(조작 전 프레임이 없어 바뀌었는지 모름. 부른 쪽이 이전 보고 화면과 비교한다).
        조작이 진행되는 동안 바뀐 것도 바뀐 것으로 센다. 조작 뒤 화면을 보지 못했으면 (None, 이유).
        """
        f, state = self._settled(start, end, timeout)
        return self._ready(f), state

    def _settled(self, start: float, end: float, timeout: float) -> tuple[Frame | None, str]:
        deadline = end + max(0.0, timeout)
        with self._cond:
            while True:
                now = time.perf_counter()
                f = self.latest
                after_end = f is not None and (f.mono >= end or self._stream_quiet_since(end, now))
                changed = self.changed_at >= start
                if changed and self.complete and not any(m.at >= start for m in self.motions):
                    # Android 연속 화면: 조작 뒤 화면 움직임(상태 표시줄 제외)이 하나도 없으면 바뀐 것이 아니다
                    # (실기: 「연결」 누름 뒤 움직임 없이 바뀜으로 판정해 전환 전 화면을 0.64초에 돌려줌)
                    changed = False
                wake = 0.05  # 새 프레임이 오면 그 전에 깨어난다(notify)
                ev_done = float("inf")  # 플랫폼 신호를 받았으면, 화면 변화 없이 끝낼 수 있는 시각
                if ACTION_EVENTS and start > float("-inf") and start <= self.event_at <= end + EVENT_WINDOW_S:
                    ev_done = max(self.event_at, end) + event_quiet(self.event_kind)
                if changed and not after_end and self.mode != "poll":
                    wake = min(wake, end + self.lag - now)
                if changed and after_end:
                    if self.mode == "poll":
                        stable = self.checked > self.changed_at
                    elif self.complete and self.live_since == float("inf"):
                        # 흐름이 끊겨 다시 띄우는 중: 프레임이 없는 것은 멈춤이 아니다. 새 흐름의 프레임을 기다린다
                        stable, self.settle_info = None, {"gap": "stream_restart"}
                    elif self.complete:
                        stable, self.settle_info = settle.decide([m for m in self.motions if m.at >= start],
                                                                 self.content_at, now, floor=self.live_at)
                        wake = min(wake, self.settle_info.get("wait_s", wake))
                    else:
                        stable = now - self.latest_at >= QUIET_S
                        wake = min(wake, self.latest_at + QUIET_S - now)
                    if stable:
                        return f, stable if isinstance(stable, str) else "changed"
                    if not self.alive:  # 끊긴 흐름의 마지막 프레임은 믿지 않는다. 부른 쪽이 단발 캡처한다
                        return None, f"relay 가 멈췄습니다: {self.reason}"
                    if now >= deadline:
                        return f, "changed_unsettled"
                elif not self.alive:
                    return None, f"relay 가 멈췄습니다: {self.reason}"
                elif self.first_at >= start and after_end and (
                        self.checked > max(self.first_at, self.changed_at) if self.mode == "poll"
                        else now - self.latest_at >= QUIET_S):
                    return f, "no_baseline"
                elif after_end and now >= ev_done and (
                        self.checked >= ev_done if self.mode == "poll" else now - self.latest_at >= QUIET_S):
                    # 화면은 (거의) 그대로이고 앱이 조작을 받았다. 신호 뒤 조용히 볼 시간이 지나 시작한 캡처까지 바뀌지 않았다
                    self.settle_info = {"event": self.event_kind}
                    return f, "changed_event"
                elif now >= deadline:
                    if after_end:
                        return f, "unchanged"
                    if now >= deadline + FIRST_S:  # 조작 뒤 캡처가 하나도 끝나지 않음(느린 adb 등)
                        return None, "조작 뒤 relay 프레임을 받지 못했습니다"
                if ev_done > now:
                    wake = min(wake, ev_done - now)
                # 멈춤 판정은 Q가 끝나는 그 시각에 다시 본다(0.05초마다 보면 평균 25ms 늦다). docs/PERFORMANCE_RESEARCH.md 6.1절
                self._cond.wait(max(0.001, wake if now >= deadline else min(wake, deadline - now)))

    def wait_change(self, seq: int, timeout: float) -> int:
        """seq 보다 새 프레임이 오거나 timeout 이 지나면 지금 seq 를 돌려준다."""
        deadline = time.perf_counter() + timeout
        with self._cond:
            while self.seq == seq and self.alive:
                left = deadline - time.perf_counter()
                if left <= 0:
                    break
                self._cond.wait(min(0.1, left))
            return self.seq


# ---- 대상별 relay 관리 ----------------------------------------------------------

_RELAYS: dict[tuple, Relay] = {}
_FAILED: dict[tuple, tuple[float, str]] = {}
IS_MAC = sys.platform == "darwin"
_NO_STREAM: dict[str, tuple[float, str]] = {}  # 일련번호 → (실패 시각, 이유): Android 연속 화면을 쓰지 못한 기기
_LOCK = threading.Lock()


def _mode_for(win: dict, now: float) -> tuple[str, str | None]:
    """(방식, 안내). 연속 화면을 쓸 수 없으면 폴링한다."""
    serial = win.get("serial")
    if not serial:
        return ("stream" if IS_MAC and engine.STREAM_BIN.exists() else "poll"), None
    if not ANDROID_STREAM:
        return "poll", None
    if not (IS_MAC and engine.H264_BIN.exists()):
        return "poll", None
    failed = _NO_STREAM.get(serial)
    if failed and now - failed[0] < STREAM_RETRY_S:
        return "poll", f"Android 연속 화면을 쓸 수 없어 폴링합니다: {failed[1]}"
    return "android_stream", None


def use(win: dict) -> tuple[Relay | None, str | None]:
    """대상의 relay 를 돌려준다(없으면 띄운다). 쓸 수 없으면 (None, 이유)."""
    if not ENABLED:
        return None, "relay 를 껐습니다(FAST_DEVICE_USE_RELAY=0)"
    if safety.STOP.exists():
        return None, "중지 상태라 relay 를 띄우지 않았습니다"
    if not win.get("serial") and "window_id" not in win:
        return None, "대상 창 번호가 없습니다"
    k = key_of(win)
    now = time.perf_counter()
    with _LOCK:
        r = _RELAYS.get(k)
        if r and r.alive:
            r.touch()
            return r, None
        if r:
            _RELAYS.pop(k)
            if r.reason not in QUIET_REASONS:
                if r.mode == "android_stream" and r.reason != UNPLUGGED:
                    _NO_STREAM[win["serial"]] = (now, r.reason or "멈춤")  # 같은 기기는 폴링 relay 로 바로 다시 띄운다
                else:
                    _FAILED[k] = (now, r.reason or "멈춤")
        failed = _FAILED.get(k)
        if failed and now - failed[0] < RETRY_S:
            why = f"relay 가 끊겨 단발 캡처로 바꿨습니다: {failed[1]}"
            write_status(k, {"used": False, "source": "single", "reason": why, "breaks": breaks(k)})
            return None, why
        _FAILED.pop(k, None)
        if win.get("platform") == "ios":  # WDA MJPEG(ios.py). 끊기면 위의 _FAILED 로 RETRY_S 동안 단발 캡처한다
            r = ios.make_relay(win)
        else:
            mode, note = _mode_for(win, now)
            r = Relay(win, mode=mode)
            r.note = note
        _RELAYS[k] = r.start()
    if not win.get("serial") and win.get("platform") != "ios":
        watch = getattr(driver, "watch_changes", None)  # Linux: 앱이 조작을 받았다는 신호(_atspi, _x11)
        if watch is not None:
            watch(note_app_change, watched_pid)
    return r, None


def breaks(key: tuple) -> int:
    with _BREAKS_LOCK:
        return _BREAKS.get(key, 0)


def target_name(key: tuple) -> str:
    """조작 화면의 기기 id 와 같은 이름(ios:<UDID>, android:<일련번호>, window:<번호>)."""
    return f"{key[0]}:{key[1]}"


def write_status(key: tuple, info: dict) -> None:
    """조작 화면(viewer, 다른 프로세스)이 읽을 relay 상태를 남긴다. 실패해도 조작에는 영향이 없다."""
    info = {k: v for k, v in info.items() if v is not None}
    if "source" in info:
        info["label"] = SOURCE_LABELS.get(info["source"], {"single": "단발 캡처", "idle": "쉬는 중"}.get(info["source"], info["source"]))
    fx.relay_mark(target_name(key), info)


def fallback_info(win: dict, why: str | None) -> dict:
    """relay 를 쓰지 못했을 때 결과에 붙일 항목."""
    return {"used": False, "reason": why, "source": "single", "breaks": breaks(key_of(win))}


def get(win: dict) -> Relay | None:
    """띄우지 않고, 돌고 있는 relay 만 돌려준다."""
    with _LOCK:
        r = _RELAYS.get(key_of(win))
    return r if r and r.alive else None


_ACTIONS: dict[tuple, tuple[float, float]] = {}  # 대상 → (이번 조작 묶음의 시작, 마지막 단계가 끝난 시각)


def begin_action(win: dict) -> float:
    """조작 묶음을 시작한다. 이 시각 뒤에 바뀐 화면을 '조작으로 바뀐 것'으로 센다."""
    t = time.perf_counter()
    with _LOCK:
        _ACTIONS[key_of(win)] = (t, _ACTIONS.get(key_of(win), (t, t))[1])
    return t


def note_action(win: dict) -> float:
    """조작 단계 하나가 끝난 시각을 남긴다. 이후 관찰·글자 찾기는 이 시각 뒤의 화면만 쓴다."""
    t = time.perf_counter()
    with _LOCK:
        start = _ACTIONS.get(key_of(win), (t, t))[0]
        _ACTIONS[key_of(win)] = (start, t)
    r = get(win)
    if r:
        r.touch()
        r.kick(t)
    return t


def note_app_change(pid: int | None, at: float, kind: str) -> None:
    """앱(pid)이 조작을 받았다는 플랫폼 신호. 그 앱 창의 relay 가 조작 결과를 기다리는 중이면 기다림을 줄인다.
    pid 를 모르는 신호는 버린다(다른 프로그램의 클립보드 관리자 등을 조작 결과로 세지 않도록).
    조작 묶음 밖에서 온 신호는 settled 가 쓰지 않는다."""
    if not ACTION_EVENTS or pid is None:
        return
    with _LOCK:
        targets = [r for r in _RELAYS.values() if not r.win.get("serial") and r.win.get("pid") == pid]
    for r in targets:
        r.note_event(at, kind)


def watched_pid(pid: int | None) -> bool:
    """그 pid 의 데스크톱 relay 가 돌고 있는가. 신호를 듣는 쪽이 상관없는 앱의 신호를 일찍 버리는 데 쓴다."""
    with _LOCK:
        return any(r.win.get("pid") == pid and not r.win.get("serial") for r in _RELAYS.values())


def busy_tiles(win: dict) -> np.ndarray | None:
    """그 대상의 relay 가 조작과 무관하게 바뀌는 것을 본 타일(observe.diff 가 작은 구역 변화에서 뺀다)."""
    with _LOCK:
        r = _RELAYS.get(key_of(win))
    return r.busy_tiles() if r is not None else None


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
    if f is None or (f.mono < end and not r.complete) or (png_only and f.fmt != "png"):
        return None  # 스트림이 조작 뒤 프레임을 아직 안 보냈으면 부른 쪽이 새로 캡처한다
    return fit(f, win)


def stop_all(reason: str = "종료") -> None:
    """모든 relay 를 멈추고 도우미 프로세스와 스레드가 끝나기를 기다린다."""
    with _LOCK:
        relays = list(_RELAYS.values())
        _RELAYS.clear()
        _FAILED.clear()
        _NO_STREAM.clear()
        _ACTIONS.clear()
    for r in relays:
        r.close(reason)
    for r in relays:
        r.join()


def active() -> list[dict]:
    with _LOCK:
        relays = list(_RELAYS.values())
    return [{"target": ":".join(map(str, r.key)), "mode": getattr(r, "source", r.mode), "frames": r.seq,
             "restarts": r.restarts, **r.stats(),
             "idle_s": round(time.perf_counter() - r.last_used, 1)} for r in relays if r.alive]


atexit.register(stop_all)
