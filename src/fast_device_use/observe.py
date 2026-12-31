"""화면 관찰: 낮춘 해상도로 캡처 → 이전 프레임과 차분 → 바뀐 영역만 잘라서 넘긴다.

속도 장치
- 해상도 낮추기: 창 캡처를 긴 변 MAX_DIM 픽셀로 받는다.
- 차분 임계치: 1/4 축소 흑백에서 바뀐 픽셀 비율이 CHANGE_MIN 미만이고 작은 구역 변화(engine.small_change)도 없으면
  '변화 없음'만 돌려준다(이미지 없음). 한 줄 입력처럼 좁은 변화는 작은 구역 변화로 잡는다.
- 바뀐 영역만 잘라 보내기: 변화 상자(bbox)에 여백을 붙여 잘라 낸 PNG 를 넘긴다.
- relay: 대상마다 계속 도는 relay(relay.py)의 최신 프레임을 쓴다. 조작 결과는 조작 뒤 프레임만 쓴다.
- 겹쳐 돌리기: relay 를 쓸 수 없을 때만, 조작 직후 다음 프레임 캡처를 백그라운드로 미리 시작한다(prefetch).
- 접근성 트리 요약은 include_ax=true 로 요청할 때만 읽는다(Android 는 한 번에 2초 넘게 걸린다).
"""
from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from fast_device_use import driver, engine

MAX_DIM = int(os.environ.get("FAST_DEVICE_USE_MAX_DIM", "1280"))
CHANGE_MIN = float(os.environ.get("FAST_DEVICE_USE_CHANGE_MIN", "0.004"))  # 0.4%
PIX_DELTA = 18
PAD = 24
BASE = Path(tempfile.gettempdir()) / "fast-device-use-frames"
# 프레임은 메모리에만 둔다(강제 종료돼도 화면 캡처가 디스크에 남지 않는다).
# BASE 는 0.1.1 이하가 남긴 파일을 치우기 위해서만 본다.
STALE_S = 3600


def _alive(pid: int) -> bool:
    if sys.platform == "win32":  # Windows 의 os.kill(pid, 0) 은 상대 프로세스를 건드린다
        import ctypes
        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()  # 끝난 프로세스도 핸들이 남아 있으면 열린다
        ok = kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel.CloseHandle(handle)
        return not ok or code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (OSError, OverflowError):  # 권한 없음 등: 살아 있다고 본다
        return True
    return True


def sweep_stale() -> None:
    """죽은 프로세스의 폴더와 오래된 것을 지운다."""
    for p in BASE.glob("*"):
        try:
            dead = p.name.isdigit() and not _alive(int(p.name))
            if dead or time.time() - p.stat().st_mtime > STALE_S:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        except OSError:
            pass


sweep_stale()


@dataclass
class Frame:
    png: bytes                # 이미지 바이트. fmt 가 "jpeg" 면 JPEG(Mac 스트림 relay)
    win: dict
    scale: float              # 이미지 픽셀 / 화면 포인트
    gray: np.ndarray          # 1/4 축소 흑백
    t: float = field(default_factory=time.time)
    capture_ms: float = 0.0
    mono: float = field(default_factory=time.perf_counter)  # 캡처를 시작한 단조 시각. 조작 시각과 비교한다
    fmt: str = "png"          # "png" | "jpeg"(Mac 스트림) | "raw"(Android 연속 화면: pixels 만 있고 png 는 relay 가 꺼낼 때 만든다)
    size: tuple[int, int] = (0, 0)  # 이미지 너비, 높이
    pixels: object = None     # fmt 가 "raw" 일 때의 PIL 이미지


def window_to_screen(win: dict, scale: float, x: float, y: float) -> tuple[float, float]:
    b = win["bounds"]
    return b["x"] + x / scale, b["y"] + y / scale


def capture(win: dict, max_dim: int = MAX_DIM) -> Frame:
    mono = t0 = time.perf_counter()
    out = io.BytesIO()
    meta = driver.window_screenshot(win["pid"], win["window_id"], out, max_dim=max_dim)
    png = out.getvalue()
    img = Image.open(io.BytesIO(png)).convert("L")
    scale = img.width / win["bounds"]["width"]
    small = np.asarray(img.reduce(4), dtype=np.int16)
    return Frame(png=png, win={**win, "title": meta.get("window_title") or win.get("title")},
                 scale=scale, gray=small, capture_ms=(time.perf_counter() - t0) * 1000, mono=mono,
                 size=(img.width, img.height))


def diff(prev: Frame | None, cur: Frame, busy: np.ndarray | None = None) -> dict:
    """{changed, fraction, bbox(이미지 픽셀) | None}

    바뀐 비율이 CHANGE_MIN 미만이어도 작은 구역 변화가 있으면 바뀐 것이며, bbox 는 그 타일들만 감싼다.
    busy 는 조작과 무관하게 바뀌던 타일(relay.busy_tiles)로, 작은 구역 변화에서 뺀다.
    """
    if prev is None or prev.gray.shape != cur.gray.shape or prev.win["window_id"] != cur.win["window_id"]:
        h, w = cur.gray.shape
        return {"changed": True, "fraction": 1.0, "bbox": [0, 0, w * 4, h * 4], "reason": "first_or_resized"}
    mask = np.abs(cur.gray - prev.gray) > PIX_DELTA
    frac = float(mask.mean())
    if frac < CHANGE_MIN:
        hot = engine.tile_sums(mask) >= engine.TILE_CELLS
        if busy is not None and busy.shape == hot.shape:
            hot &= ~busy
        if not hot.any():
            return {"changed": False, "fraction": round(frac, 5), "bbox": None}
        mask = mask & engine.tile_cells(hot, mask.shape)
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = xs.min() * 4, (xs.max() + 1) * 4, ys.min() * 4, (ys.max() + 1) * 4
    return {"changed": True, "fraction": round(frac, 5), "bbox": [int(x0), int(y0), int(x1), int(y1)]}


def crop(frame: Frame, bbox: list[int]) -> bytes:
    img = Image.open(io.BytesIO(frame.png))
    x0, y0, x1, y1 = bbox
    box = (max(0, x0 - PAD), max(0, y0 - PAD), min(img.width, x1 + PAD), min(img.height, y1 + PAD))
    out = io.BytesIO()
    img.crop(box).save(out, "PNG", compress_level=1)
    return out.getvalue()


def ax_summary(win: dict, max_chars: int = 1800) -> str:
    """접근성 트리 요약(버튼·입력란 위주 앞부분)."""
    try:
        d = driver.window_state(win["pid"], win["window_id"], include_screenshot=False,
                                max_elements=120, max_depth=12)
    except driver.DriverError as e:
        return f"(접근성 트리 읽기 실패: {str(e)[:160]})"
    keep = []
    for line in d.get("tree_markdown", "").splitlines():
        s = line.strip()
        if any(r in s for r in ("AXMenuBar", "AXMenuItem", "AXMenu ")):
            continue
        if "[" in s and ("AXButton" in s or "AXTextField" in s or "AXComboBox" in s or "AXLink" in s
                         or "AXHeading" in s or "AXSearchField" in s or "AXTextArea" in s
                         or "AXCheckBox" in s or "AXRadioButton" in s or "AXWebArea" in s):
            keep.append(s)
    text = "\n".join(keep)
    return text[:max_chars] + ("\n…" if len(text) > max_chars else "")


class Observer:
    """창 하나를 지켜보며 마지막으로 '보고한' 프레임과 비교한다."""

    def __init__(self):
        self.reported: Frame | None = None
        self.latest: Frame | None = None
        self._prefetch: threading.Thread | None = None
        self._lock = threading.Lock()
        self.stats = {"observe_calls": 0, "images_sent": 0, "bytes_sent": 0, "skipped_no_change": 0}

    # -- 겹쳐 돌리기 --
    def prefetch(self, win: dict, delay_s: float = 0.15) -> None:
        def run():
            time.sleep(delay_s)
            try:
                f = capture(win)
                with self._lock:
                    self.latest = f
            except Exception:
                pass
        self._prefetch = threading.Thread(target=run, daemon=True)
        self._prefetch.start()

    def _fresh(self, win: dict, max_age_s: float) -> Frame:
        if self._prefetch and self._prefetch.is_alive():
            self._prefetch.join(timeout=3)
        with self._lock:
            f = self.latest
        if f and f.win["window_id"] == win["window_id"] and time.time() - f.t <= max_age_s:
            return f
        f = capture(win)
        with self._lock:
            self.latest = f
        return f

    def _frame(self, win: dict, settle_s: float | None, max_age_s: float,
               fallback_sleep: float) -> tuple[Frame, dict]:
        """relay 의 프레임을 먼저 쓰고, 못 쓰면 단발 캡처로 돌아간다. (프레임, relay 정보)"""
        from fast_device_use import relay  # relay 가 이 모듈의 capture 를 쓴다
        start, end = relay.action_times(win)
        r, why = relay.use(win)
        if r is not None:
            if settle_s is not None:  # 조작 결과: 조작 뒤 화면만, 바뀌면 멈출 때까지
                f, state = r.settled(start, end, settle_s)
                hint = {}
                if win.get("serial") and win.get("platform") != "ios":  # 누른 뒤 늦게 시작하는 전환(android_settle)
                    from fast_device_use import android_settle
                    f, state, hint = android_settle.follow(win["serial"], r, f, state)
            else:
                f, state = r.current(end)
            if f is not None:
                # mode 는 멈춤 판정 방식(옛 값 그대로), source·fps·last_frame_ms·breaks 는 받는 방식과 상태다.
                info = {"used": True, "mode": r.mode, "state": state, **r.stats()}
                if state == "changed_event":
                    info["event"] = r.settle_info.get("event", "")
                if settle_s is not None and hint:
                    info.update(hint)
                if settle_s is not None and os.environ.get("FAST_DEVICE_USE_SETTLE_TRACE"):
                    # 진단용: 조작 뒤 움직임의 시각(ms)·넓은 변화 여부·면적·영역 좌표만 남긴다(픽셀은 남기지 않는다)
                    info["motions"] = [(round((m.at - start) * 1000), int(m.major), m.area, m.bbox)
                                       for m in list(r.motions) if m.at >= start][:80]
                if settle_s is not None and r.complete and state in ("changed", "changed_moving") and r.settle_info:
                    info["quiet_s"] = r.settle_info.get("quiet_s")
                    if "moving_bbox_grid" in r.settle_info:
                        info["moving_bbox_grid"] = r.settle_info["moving_bbox_grid"]
                if r.note:
                    info["note"] = r.note
                if getattr(r, "restarts", 0):  # 연속 화면이 끊겨 다시 띄운 적이 있다
                    info["restarts"], info["last_break"] = r.restarts, r.last_break
                if f.mono < end and not r.complete:  # Mac 스트림이 조작 뒤 새 프레임을 보내지 않음: 바뀐 양이 문턱 아래일 수 있어 새로 찍는다
                    f = capture(win)
                    info["recaptured"] = True
                fitted = relay.fit(f, win)
                if fitted:
                    info["frame_age_ms"] = round((time.perf_counter() - fitted.mono) * 1000)
                    return fitted, info
                if r.mode == "stream":
                    r.close(relay.RESIZED_REASON)  # 스트림 크기는 시작 때 정해진다. 다음 호출에서 새로 띄운다
                why = "창 크기가 바뀌어 relay 프레임을 쓰지 않았습니다"
            else:
                why = state
        if settle_s is not None:
            time.sleep(fallback_sleep)  # 조작이 화면에 그려질 시간(옛 방식)
            f = capture(win)
            with self._lock:
                self.latest = f
        else:
            f = self._fresh(win, max_age_s)
        return f, relay.fallback_info(win, why)

    def observe(self, win: dict, *, include_ax: bool = False, full: bool = False,
                max_age_s: float = 0.6, settle_s: float | None = None, fallback_sleep: float = 0.15) -> dict:
        """settle_s 를 주면 조작 결과 관찰이다: 마지막 조작 뒤 화면이 바뀌어 멈출 때까지, 바뀌지 않으면 settle_s 초까지 기다린다."""
        t0 = time.perf_counter()
        self.stats["observe_calls"] += 1
        cur, info = self._frame(win, settle_s, max_age_s, fallback_sleep)
        from fast_device_use import relay
        d = diff(self.reported, cur, relay.busy_tiles(cur.win))
        res = {"window": {k: cur.win.get(k) for k in ("pid", "window_id", "app_name", "title", "bounds")},
               "image_scale": round(cur.scale, 4),
               "coords": "x,y 는 전체 창 이미지 픽셀(왼쪽 위 원점). act 에 그대로 넘기면 된다.",
               "changed": d["changed"], "changed_fraction": d["fraction"], "changed_bbox": d["bbox"],
               "relay": info}
        if settle_s is not None and info.get("used"):
            # no_baseline: 조작 전 relay 프레임이 없었다. 이전에 보고한 화면과 비교한 값으로 답한다.
            res["changed_after_action"] = d["changed"] if info["state"] == "no_baseline" else info["state"] != "unchanged"
            if info["state"] == "unchanged":
                res["note"] = f"조작 뒤 {settle_s:g}초 안에 화면이 바뀌지 않았습니다."
            elif info["state"] == "changed_moving":
                g = info.get("moving_bbox_grid")
                if g:
                    res["moving_bbox"] = [v * 4 for v in g]  # 축소 흑백 한 칸 = 이미지 4픽셀
                res["note"] = "화면 일부(moving_bbox)가 계속 움직입니다(로딩 표시·커서 등). 나머지는 멈춘 화면입니다."
            elif info["state"] == "changed_event":
                res["note"] = (f"화면은 거의 그대로이고, 앱이 조작을 받았다는 신호({info.get('event', '')})를 받았습니다."
                               f" 신호 뒤 {relay.event_quiet(info.get('event', '')):g}초 동안 화면이 더 바뀌지 않아 기다림을 끝냈습니다.")
            elif info["state"] == "changed_unsettled":
                res["note"] = f"화면이 {settle_s:g}초 넘게 계속 바뀌고 있어 그 시점의 화면을 보냅니다."
        if d["changed"] or full:
            if full or d["bbox"] is None or d.get("reason"):
                res["image"], res["image_format"] = cur.png, cur.fmt
            else:
                res["image"], res["image_format"] = crop(cur, d["bbox"]), "png"
                res["image_offset"] = [max(0, d["bbox"][0] - PAD), max(0, d["bbox"][1] - PAD)]
            res["full_image"] = cur.png
            self.stats["images_sent"] += 1
            self.stats["bytes_sent"] += len(res["image"])
            self.reported = cur
        else:
            self.stats["skipped_no_change"] += 1
        if include_ax:
            res["ax_summary"] = ax_summary(cur.win)
        res["ms"] = round((time.perf_counter() - t0) * 1000)
        if win.get("platform") == "ios" and info.get("used"):
            from fast_device_use import ios  # 멈춘 화면의 요소를 다음 동작을 위해 미리 읽는다(바뀌면 버린다)
            ios.prefetch_elements(win["serial"])
        return res


OBSERVER = Observer()
