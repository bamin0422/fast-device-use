"""Windows·Linux(X11) 조작 효과 도우미 프로세스. fx.py 가 띄우고 stdin 으로 한 줄 JSON 을 보낸다.

  fast-device-use fx            효과 창을 띄우고 stdin 명령을 기다린다(stdin 이 닫히면 끝난다)
  fast-device-use fx --probe    이 화면에서 효과를 그릴 수 있는지 JSON 한 줄로 알리고 끝난다

명령은 macOS 의 scu_fx 와 같다: move, click, frame, unframe, quit. focus, unfocus, step 은 받기만 하고
그리지 않는다(입력란 테두리와 단계 말풍선은 macOS 에만 있다).

그리는 것은 세 부분이고 모습은 fx_paint 가 정한다.
- 테두리(Border): 대상 창 둘레의 흐르는 색. 네 조각 표시 창.
- 조명(Spot): 대상 창 안을 옅게 어둡게 하고 빛(커서를 늦게 따라간다) 둘레만 밝게 둔다. 빛 둘레 정사각 한 장과
  그 바깥 네 띠(한 색 채우기, 그림을 보내지 않는다).
- 커서: 누를 자리로 미끄러져 가는 화살표.
효과는 조작과 따로 돈다. 누름(click)은 바로 도착하고, 커서가 아직 미끄러지는 중이면 커서가 닿을 때 누름 효과를 시작한다.
그리는 일은 모두 이 프로세스가 하므로 조작하는 프로세스는 한 줄을 쓰고 곧바로 돌아간다.
그릴 수 없는 화면(Wayland, 합성기 없는 X11)이면 아무 창도 만들지 않고 종료 코드 3 으로 끝난다.
"""
from __future__ import annotations

import json
import math
import os
import queue
import sys
import threading
import time

import numpy as np

from fast_device_use import fx_paint as P

UNSUPPORTED = 3      # 이 화면에서는 그릴 수 없다(fx.py 는 다시 띄우지 않는다)
FPS = 30             # 커서·조명
GLOW_FPS = 15        # 테두리(천천히 도는 색은 초당 15장이면 부드럽고 CPU 를 덜 쓴다)
IDLE_HIDE_S = 4.0    # 마지막 명령 뒤 커서를 숨기는 시간(scu_fx 와 같다)
FRAME_TIMEOUT_S = 30.0
FOLLOW_EVERY_S = 0.1  # 창 위치를 다시 읽는 간격
GLOW_IN_S, GLOW_OUT_S = 0.2, 0.35


def _num(v, default: float = 0.0) -> float:
    """명령의 숫자. 숫자가 아니거나 유한하지 않으면 default(틀린 명령 하나로 도우미가 죽지 않게)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


MAX_COORD = 32768  # 화면 좌표의 절댓값 상한. 틀린 좌표로 큰 그림을 만들어 메모리를 다 쓰지 않게 자른다
MAX_SIDE = 16384  # 창 한 변의 상한(가장 큰 가상 화면보다 넉넉하다)


def _clip_rect(x: float, y: float, w: float, h: float) -> tuple[int, int, int, int]:
    """창 사각형을 좌표 상한 안으로 자르고 한 변을 MAX_SIDE 이하로 줄인다."""
    x0, y0 = max(-MAX_COORD, min(MAX_COORD, x)), max(-MAX_COORD, min(MAX_COORD, y))
    x1, y1 = max(-MAX_COORD, min(MAX_COORD, x + w)), max(-MAX_COORD, min(MAX_COORD, y + h))
    return int(x0), int(y0), int(min(x1 - x0, MAX_SIDE)), int(min(y1 - y0, MAX_SIDE))


def _wid(v) -> int:
    """창 번호. 32비트 범위 밖이면 0(번호 없이 좌표만 쓴다)."""
    w = int(_num(v))
    return w if 0 < w < 2**32 else 0


class Unsupported(RuntimeError):
    """이 화면에서는 효과를 그릴 수 없다."""


def _ease(p: float) -> float:
    return p * p * (3 - 2 * p)


class Host:
    """명령을 받아 테두리·조명·커서를 그린다. 그리는 창(surface)과 창 정보는 backend 가 맡는다.

    backend 가 낼 것: scale(), reduce_motion(), radius(), surface(), window_rect(wid), is_front(wid), pump(), alive().
    surface 가 낼 것: update(x, y, w, h, bgra), fill(x, y, w, h, pixel), move(x, y), hide(), close().
    """

    def __init__(self, backend, clock=time.monotonic):
        self.b, self.clock = backend, clock
        self.k = float(backend.scale())
        self.reduce = bool(backend.reduce_motion())
        self.colors, self.shade = P.palette()
        self.t0 = clock()
        # 커서
        self.cursor_cache: dict[int, tuple[int, bytes]] = {}
        self.tip = P.CURSOR_TIP * self.k
        self.cursor_surf = None
        self.cursor_key: int | None = None
        self.pos: tuple[float, float] | None = None   # 커서 끝의 화면 좌표
        self.glide: tuple[float, float, float, float, float, float] | None = None
        self.pending: list[tuple[float, float, float]] = []   # (누름 효과를 시작할 시각, x, y)
        self.press_at: float | None = None
        self.last_cmd = clock()
        # 대상 창
        self.wid = 0
        self.rect: tuple[int, int, int, int] | None = None
        self.glow_on = False          # frame 을 받아 켜져 있어야 하는가
        self.glow_alpha = 0.0
        self.glow_seen = False        # 대상 창이 맨 앞이라 보여도 되는가
        self.glow_tick = clock()
        self.unframe_at: float | None = None
        self.frame_at = 0.0
        self.followed_at = 0.0
        # 테두리
        self.border: P.Border | None = None
        self.border_surfs: list = []
        self.border_due = -1.0        # 다음 테두리 장면을 그릴 시각
        self.border_static = False    # 움직임 줄이기일 때 한 번 그렸는가
        # 조명
        self.spot = P.Spot(self.k, self.reduce, self.colors, self.shade)
        self.light: tuple[float, float] | None = None
        self.light_tick = clock()
        self.spot_surf = None
        self.band_surfs: list = []
        self.spot_drawn: tuple | None = None
        self.drew = False             # 이번 tick 에 테두리·조명 창을 그렸는가(그렸으면 커서를 다시 맨 위로)  # 마지막으로 그린 (x, y, q, alpha) - 같으면 다시 그리지 않는다

    # 명령 ------------------------------------------------------------------
    def handle(self, m: dict) -> bool:
        """명령 하나를 처리한다. quit 이면 False."""
        now = self.clock()
        self.last_cmd = now
        if self.glow_on:
            self.frame_at = now  # 조작이 이어지는 동안은 창 효과의 시한을 늘린다
        k = m.get("k")
        num = lambda name: _num(m.get(name))  # noqa: E731
        if k == "move":
            self._move(num("x"), num("y"), _num(m.get("ms", 220), 220) / 1000, now)
        elif k == "click":
            x, y = num("x"), num("y")
            if self.pos is None:
                self._move(x, y, 0, now)
            at = self.glide[5] if self.glide and self.glide[5] > now else now
            self.pending.append((at, x, y))
        elif k == "frame":
            self.wid = _wid(m.get("wid"))
            rect = self.b.window_rect(self.wid) if self.wid else None
            if rect is None:
                x0, y0 = num("x0"), num("y0")
                rect = (x0, y0, num("x1") - x0, num("y1") - y0)
            rect = _clip_rect(*rect)
            if rect[2] > 1 and rect[3] > 1:
                self._place(rect)
                self.glow_on = True
                self.glow_seen = self.b.is_front(self.wid) if self.wid else True
                self.unframe_at = None
                self.frame_at = self.followed_at = now
        elif k == "unframe":
            after = _num(m.get("after"))
            if after <= 0:
                self._clear_glow()
            else:
                self.unframe_at = now + after
        elif k == "quit":
            return False
        return True  # focus, unfocus, step 은 macOS 에만 그린다

    def _move(self, x: float, y: float, secs: float, now: float) -> None:
        if self.pos is None or secs <= 0:
            self.pos, self.glide = (x, y), None
        else:
            sx, sy = self._cursor_now(now)
            self.glide = (sx, sy, x, y, now, now + secs)
            self.pos = (x, y)
        self._show_cursor(*self._cursor_now(now), now)

    def _cursor_now(self, now: float) -> tuple[float, float]:
        if self.glide:
            sx, sy, x, y, a, b = self.glide
            if now < b:
                p = _ease((now - a) / max(b - a, 1e-6))
                return sx + (x - sx) * p, sy + (y - sy) * p
        return self.pos or (0.0, 0.0)

    def press(self, now: float) -> float:
        return P.press_level(now - self.press_at) if self.press_at is not None else 0.0

    def _cursor_image(self, q: float) -> tuple[int, bytes]:
        key = int(round(q * 10))  # 누름 세기를 열한 단계로 나눠 한 번씩만 그린다
        if key not in self.cursor_cache:
            img = P.cursor(self.k, 1 - P.CURSOR_PRESS * key / 10)
            self.cursor_cache[key] = (img.shape[0], P.to_bgra8(img))
        return self.cursor_cache[key]

    def _show_cursor(self, x: float, y: float, now: float) -> None:
        if self.cursor_surf is None:
            self.cursor_surf = self.b.surface()
        key = int(round(self.press(now) * 10))
        cx, cy = int(round(x - self.tip)), int(round(y - self.tip))
        if key != self.cursor_key or not self.cursor_surf.shown:
            n, raw = self._cursor_image(key / 10)
            self.cursor_surf.update(cx, cy, n, n, raw)
            self.cursor_key = key
        else:
            self.cursor_surf.move(cx, cy)

    def _hide_cursor(self) -> None:
        if self.cursor_surf is not None:
            self.cursor_surf.hide()
        self.cursor_key = None
        self.pos = self.glide = None

    def _place(self, rect: tuple[int, int, int, int]) -> None:
        if self.rect and self.border and (rect[2], rect[3]) == (self.rect[2], self.rect[3]):
            self.rect = rect
            self.border_static = False
            self.spot_drawn = None
            return
        self.rect = rect
        self.border = P.Border(rect[2], rect[3], radius=self.b.radius(), k=self.k, reduce_motion=self.reduce,
                               colors=self.colors)
        while len(self.border_surfs) < len(self.border.strips()):
            self.border_surfs.append(self.b.surface())
        for s in self.border_surfs[len(self.border.strips()):]:
            s.hide()
        self.border_static = False
        self.spot_drawn = None

    def _clear_glow(self) -> None:
        self.glow_on = False
        self.unframe_at = None
        self.wid = 0

    # 시간 ------------------------------------------------------------------
    def tick(self) -> bool:
        """지금 모습을 그린다. 움직이는 것이 있으면 True(다음 장면을 곧 그려야 한다)."""
        now = self.clock()
        busy = False
        if self.unframe_at is not None and now >= self.unframe_at:
            self._clear_glow()
        if self.glow_on and now - self.frame_at > FRAME_TIMEOUT_S:
            self._clear_glow()  # 끄라는 말 없이 오래 지나면(부른 쪽이 죽는 등) 스스로 끈다
        if self.glow_on and self.wid and now - self.followed_at >= FOLLOW_EVERY_S:
            self.followed_at = now
            rect = self.b.window_rect(self.wid)
            if rect is None:
                self._clear_glow()  # 창이 닫혔거나 최소화됐다
            else:
                rect = _clip_rect(*rect)
                if rect != self.rect:
                    self._place(rect)
                self.glow_seen = self.b.is_front(self.wid)
        for at, x, y in [p for p in self.pending if p[0] <= now]:
            self.pending.remove((at, x, y))
            self.press_at = now
        busy |= bool(self.pending)
        q = self.press(now)
        busy |= q > 0
        if self.glide and now >= self.glide[5]:
            self.glide = None
            if self.pos:
                self._show_cursor(*self.pos, now)
        elif self.glide:
            self._show_cursor(*self._cursor_now(now), now)
            busy = True
        elif self.pos is not None and self.cursor_key != int(round(q * 10)):
            self._show_cursor(*self.pos, now)  # 누르는 동안 커서 크기
        self._fade(now)
        self.drew = False
        busy |= self._draw_border(now, q)
        busy |= self._draw_spot(now, q)
        if self.drew and self.cursor_surf is not None and self.cursor_surf.shown:
            self.cursor_surf.raise_top()  # 테두리·조명 창이 커서를 덮지 않게
        if self.pos is not None and not self.glide and now - self.last_cmd > IDLE_HIDE_S:
            self._hide_cursor()
        return busy

    def _fade(self, now: float) -> None:
        dt = min(max(now - self.glow_tick, 0.0), 0.5)
        self.glow_tick = now
        want = 1.0 if (self.glow_on and self.glow_seen) else 0.0
        if self.reduce:
            self.glow_alpha = want  # 움직임 줄이기: 서서히 켜고 끄지 않는다
        elif want > self.glow_alpha:  # 흐른 시간만큼 켜고 끈다(tick 간격이 고르지 않아도 같은 시간에 끝난다)
            self.glow_alpha = min(want, self.glow_alpha + dt / GLOW_IN_S)
        elif want < self.glow_alpha:
            self.glow_alpha = max(want, self.glow_alpha - dt / GLOW_OUT_S)

    def _draw_border(self, now: float, q: float) -> bool:
        if not self.border:
            return False
        if self.glow_alpha <= 0:
            for s in self.border_surfs:
                s.hide()
            self.border_static = False
            if not self.glow_on:
                self.border, self.rect = None, None
            return False
        fading = 0 < self.glow_alpha < 1
        if self.reduce and self.border_static and q <= 0 and not fading:
            return False
        if now < self.border_due - 1e-3:
            return True  # 다음 장면까지 기다린다
        # 다음 장면 시각을 쌓아 가므로 tick 이 초당 30번이어도 평균 초당 GLOW_FPS 장을 그린다
        due = self.border_due + 1 / GLOW_FPS
        self.border_due = due if now - due < 1 / GLOW_FPS else now + 1 / GLOW_FPS
        x0, y0 = self.rect[0] - self.border.margin, self.rect[1] - self.border.margin
        parts = self.border.render_bgra(now - self.t0, q, self.glow_alpha)
        for s, (sx, sy, sw, sh), raw in zip(self.border_surfs, self.border.strips(), parts):
            s.update(x0 + sx, y0 + sy, sw, sh, raw)
        self.drew = True
        self.border_static = self.reduce and q <= 0 and not fading
        return not self.border_static

    def _draw_spot(self, now: float, q: float) -> bool:
        """빛 둘레 정사각과 바깥 네 띠. 모두 대상 창 안으로 자른다."""
        dt = min(max(now - self.light_tick, 0.0), 0.2)
        self.light_tick = now
        if not self.rect or self.glow_alpha <= 0:
            for s in [self.spot_surf, *self.band_surfs]:
                if s is not None:
                    s.hide()
            self.spot_drawn = None
            return False
        wx, wy, ww, wh = self.rect
        target = self._cursor_now(now) if self.pos is not None else (wx + ww / 2, wy + wh / 2)
        moving = False
        if self.light is None:
            self.light = target
        else:
            z = 1 - math.exp(-dt * P.LIGHT_FOLLOW)
            lx, ly = self.light
            self.light = (lx + (target[0] - lx) * z, ly + (target[1] - ly) * z)
            moving = math.hypot(target[0] - self.light[0], target[1] - self.light[1]) > 0.5
            if not moving:
                self.light = target
        lx, ly = int(round(self.light[0])), int(round(self.light[1]))
        alpha = self.glow_alpha
        turn = round((now - self.t0) * P.RING_TURN, 2) if q > 0.01 else 0  # 고리는 누르는 동안 돈다
        key = (lx, ly, round(q, 3), round(alpha, 3), self.rect, turn)
        if key == self.spot_drawn:
            return moving
        self.spot_drawn = key
        if self.spot_surf is None:
            self.spot_surf = self.b.surface()
        while len(self.band_surfs) < 4:
            self.band_surfs.append(self.b.surface())
        half = self.spot.half
        # 정사각을 창 안으로 자른다
        x0, y0 = max(lx - half, wx), max(ly - half, wy)
        x1, y1 = min(lx + half, wx + ww), min(ly + half, wy + wh)
        if x1 > x0 and y1 > y0:
            img = self.spot.patch_bgra(now - self.t0, q)
            part = img[y0 - (ly - half):y1 - (ly - half), x0 - (lx - half):x1 - (lx - half)]
            if alpha < 1:
                part = (part * alpha + 0.5).astype(np.uint8)
            self.spot_surf.update(x0, y0, x1 - x0, y1 - y0, np.ascontiguousarray(part).tobytes())
        else:
            self.spot_surf.hide()
            x0 = x1 = wx
            y0 = y1 = wy  # 빛이 창 밖이면 창 전체를 띠 하나로 채운다
        px = P.pixel(self.shade, self.spot.shade_alpha(q) * alpha)
        bands = [(wx, wy, ww, y0 - wy), (wx, y1, ww, wy + wh - y1),
                 (wx, y0, x0 - wx, y1 - y0), (x1, y0, wx + ww - x1, y1 - y0)]
        for s, (bx, by, bw, bh) in zip(self.band_surfs, bands):
            s.fill(bx, by, bw, bh, px)
        self.drew = True
        return moving or q > 0

    def close(self) -> None:
        for s in [self.cursor_surf, self.spot_surf, *self.border_surfs, *self.band_surfs]:
            if s is not None:
                try:
                    s.close()
                except Exception:  # noqa: BLE001 - 끝내는 중이다
                    pass


def _backend():
    if sys.platform == "win32":
        from fast_device_use import fx_win
        return fx_win.Backend()
    if sys.platform.startswith("linux"):
        from fast_device_use import fx_x11
        return fx_x11.Backend()
    raise Unsupported("macOS 는 scu_fx 가 그린다")


def _reader(q: queue.Queue) -> None:
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if isinstance(m, dict):
            q.put(m)
    q.put(None)  # stdin 이 닫혔다(부른 프로세스가 끝났다)


def run(backend, q: queue.Queue) -> None:
    host = Host(backend)
    try:
        while True:
            busy = host.tick()
            backend.pump()
            if not backend.alive():
                return  # 합성기가 꺼졌다. 검은 상자가 남지 않게 바로 끝낸다
            try:
                m = q.get(timeout=1 / FPS if busy else 0.25)
            except queue.Empty:
                continue
            while m is not None:
                if not host.handle(m):
                    return
                try:
                    m = q.get_nowait()
                except queue.Empty:
                    break
            if m is None:
                return
    finally:
        host.close()


def main() -> None:
    probe = "--probe" in sys.argv[1:]
    try:
        backend = _backend()
    except Unsupported as e:
        if probe:
            print(json.dumps({"ok": False, "reason": str(e)}, ensure_ascii=False))
        sys.exit(UNSUPPORTED)
    if probe:
        print(json.dumps({"ok": True, "scale": backend.scale(), "reduce_motion": backend.reduce_motion(),
                          **backend.describe()}, ensure_ascii=False))
        backend.close()
        return
    q: queue.Queue = queue.Queue()
    threading.Thread(target=_reader, args=(q,), daemon=True).start()
    try:
        run(backend, q)
    finally:
        backend.close()
    os._exit(0)  # stdin 읽는 스레드를 기다리지 않는다


if __name__ == "__main__":
    main()
