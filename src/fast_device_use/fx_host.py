"""Windows·Linux(X11) 조작 효과 도우미 프로세스. fx.py 가 띄우고 stdin 으로 한 줄 JSON 을 보낸다.

  fast-device-use fx            효과 창을 띄우고 stdin 명령을 기다린다(stdin 이 닫히면 끝난다)
  fast-device-use fx --probe    이 화면에서 효과를 그릴 수 있는지 JSON 한 줄로 알리고 끝난다

명령은 macOS 의 scu_fx 와 같다: move, click, frame, unframe, quit. focus, unfocus, step 은 받기만 하고
그리지 않는다(입력란 테두리와 단계 말풍선은 macOS 에만 있다).

효과는 조작과 따로 돈다. 누름(click)은 바로 도착하고, 커서가 아직 미끄러지는 중이면 커서가 닿을 때 고리를 그린다.
그리는 일은 모두 이 프로세스가 하므로 조작하는 프로세스는 한 줄을 쓰고 곧바로 돌아간다.
커서가 움직이는 동안에는 뒤쪽에 하얀 곡선 두세 줄을 그린다(움직임 줄이기면 그리지 않는다).
모양은 fx_paint 의 look 하나로 정한다(FAST_DEVICE_USE_FX_LOOK=icon|glint|dust, 기본 icon).
그릴 수 없는 화면(Wayland, 합성기 없는 X11)이면 아무 창도 만들지 않고 종료 코드 3 으로 끝난다.
"""
from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time

import numpy as np

from fast_device_use import fx_paint as P

UNSUPPORTED = 3      # 이 화면에서는 그릴 수 없다(fx.py 는 다시 띄우지 않는다)
FPS = 30             # 커서·물결·곡선
GLOW_FPS = 20        # 창 빛(천천히 도는 빛은 초당 20장이면 부드럽고 CPU 를 덜 쓴다)
IDLE_HIDE_S = 4.0    # 마지막 명령 뒤 커서를 숨기는 시간(scu_fx 와 같다)
FRAME_TIMEOUT_S = 30.0
FOLLOW_EVERY_S = 0.1  # 창 위치를 다시 읽는 간격
GLOW_IN_S, GLOW_OUT_S = 0.2, 0.35


class Unsupported(RuntimeError):
    """이 화면에서는 효과를 그릴 수 없다."""


def _ease(p: float) -> float:
    return p * p * (3 - 2 * p)


class Host:
    """명령을 받아 커서·고리·창 빛을 그린다. 그리는 창(surface)과 창 정보는 backend 가 맡는다.

    backend 가 낼 것: scale(), reduce_motion(), radius(), surface(), window_rect(wid), is_front(wid), pump(), alive().
    surface 가 낼 것: update(x, y, w, h, bgra), move(x, y), hide(), close().
    """

    def __init__(self, backend, clock=time.monotonic):
        self.b, self.clock = backend, clock
        self.k = float(backend.scale())
        self.reduce = bool(backend.reduce_motion())
        self.t0 = clock()
        arrow = P.cursor(self.k)
        self.cursor_n = arrow.shape[0]
        self.cursor_bgra = P.to_bgra8(arrow)
        self.tip = P.CURSOR_TIP * self.k
        self.cursor_surf = None
        self.cursor_drawn = False
        self.pos: tuple[float, float] | None = None   # 커서 끝의 화면 좌표
        self.glide: tuple[float, float, float, float, float, float] | None = None
        self.pending: list[tuple[float, float, float]] = []   # (그릴 시각, x, y)
        self.ripples: list[list] = []                          # [시작, x, y, Ripple, surface]
        self.pool: list = []
        look = os.environ.get("FAST_DEVICE_USE_FX_LOOK", P.DEFAULT_LOOK)
        self.look = look if look in P.LOOKS else P.DEFAULT_LOOK
        self.lines_surf = None
        self.lines_img: np.ndarray | None = None   # 이번 움직임의 곡선(세기 1). 장면마다 세기만 곱한다
        self.lines_off = (0.0, 0.0)
        self.lines_end = 0.0                       # 커서가 닿은 시각(이후 LINES_FADE 동안 옅어진다)
        self.last_cmd = clock()
        self.seed = 0
        # 창 빛
        self.wid = 0
        self.rect: tuple[int, int, int, int] | None = None
        self.glow: P.Glow | None = None
        self.glow_surfs: list = []
        self.glow_on = False          # frame 을 받아 켜져 있어야 하는가
        self.glow_alpha = 0.0
        self.glow_seen = False        # 대상 창이 맨 앞이라 보여도 되는가
        self.unframe_at: float | None = None
        self.frame_at = 0.0
        self.followed_at = 0.0
        self.drawn_static = False     # 움직임 줄이기일 때 한 번 그렸는가
        self.glow_tick = clock()
        self.glow_drawn_at = -1.0  # 다음 창 빛 장면을 그릴 시각

    # 명령 ------------------------------------------------------------------
    def handle(self, m: dict) -> bool:
        """명령 하나를 처리한다. quit 이면 False."""
        now = self.clock()
        self.last_cmd = now
        if self.glow_on:
            self.frame_at = now  # 조작이 이어지는 동안은 창 빛의 시한을 늘린다
        k = m.get("k")
        num = lambda name: float(m.get(name) or 0)  # noqa: E731
        if k == "move":
            self._move(num("x"), num("y"), float(m.get("ms", 220)) / 1000, now)
        elif k == "click":
            x, y = num("x"), num("y")
            if self.pos is None:
                self._move(x, y, 0, now)
            at = self.glide[5] if self.glide and self.glide[5] > now else now
            self.pending.append((at, x, y))
        elif k == "frame":
            self.wid = int(m.get("wid") or 0)
            rect = self.b.window_rect(self.wid) if self.wid else None
            if rect is None:
                x0, y0 = num("x0"), num("y0")
                rect = (int(x0), int(y0), int(num("x1") - x0), int(num("y1") - y0))
            if rect[2] > 1 and rect[3] > 1:
                self._place(rect)
                self.glow_on = True
                self.glow_seen = self.b.is_front(self.wid) if self.wid else True
                self.unframe_at = None
                self.frame_at = self.followed_at = now
        elif k == "unframe":
            after = float(m.get("after") or 0)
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
            if not self.reduce and (abs(x - sx) + abs(y - sy)) > 4 * self.k:
                self.seed += 1
                self.lines_img, ox, oy = P.motion_lines(self.k, x - sx, y - sy, 1.0, seed=self.seed)
                self.lines_off = (ox, oy)
                self.lines_end = now + secs
        self._show_cursor(*self._cursor_now(now))

    def _cursor_now(self, now: float) -> tuple[float, float]:
        if self.glide:
            sx, sy, x, y, a, b = self.glide
            if now < b:
                p = _ease((now - a) / max(b - a, 1e-6))
                return sx + (x - sx) * p, sy + (y - sy) * p
        return self.pos or (0.0, 0.0)

    def _show_cursor(self, x: float, y: float) -> None:
        if self.cursor_surf is None:
            self.cursor_surf = self.b.surface()
        cx, cy = int(round(x - self.tip)), int(round(y - self.tip))
        if not self.cursor_drawn:
            self.cursor_surf.update(cx, cy, self.cursor_n, self.cursor_n, self.cursor_bgra)
            self.cursor_drawn = True
        else:
            self.cursor_surf.move(cx, cy)

    def _hide_cursor(self) -> None:
        if self.cursor_surf is not None:
            self.cursor_surf.hide()
            self.cursor_drawn = False
        self.pos = self.glide = None

    def _place(self, rect: tuple[int, int, int, int]) -> None:
        if self.rect and self.glow and (rect[2], rect[3]) == (self.rect[2], self.rect[3]):
            self.rect = rect
            self.drawn_static = False
            return
        self.rect = rect
        self.glow = P.Glow(rect[2], rect[3], radius=self.b.radius(), k=self.k, reduce_motion=self.reduce)
        while len(self.glow_surfs) < len(self.glow.strips()):
            self.glow_surfs.append(self.b.surface())
        for s in self.glow_surfs[len(self.glow.strips()):]:
            s.hide()
        self.drawn_static = False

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
                if rect != self.rect:
                    self._place(rect)
                self.glow_seen = self.b.is_front(self.wid)
        busy |= self._draw_glow(now)
        if self.glide and now >= self.glide[5]:
            self.glide = None
            if self.pos:
                self._show_cursor(*self.pos)
        elif self.glide:
            cx, cy = self._cursor_now(now)
            self._show_cursor(cx, cy)
            busy = True
        for at, x, y in [p for p in self.pending if p[0] <= now]:
            self.pending.remove((at, x, y))
            self._start_ripple(x, y, now)
        busy |= bool(self.pending)
        busy |= self._draw_ripples(now)
        busy |= self._draw_lines(now)
        if self.pos is not None and not self.glide and now - self.last_cmd > IDLE_HIDE_S:
            self._hide_cursor()
        return busy

    def _draw_glow(self, now: float) -> bool:
        dt = min(max(now - self.glow_tick, 0.0), 0.5)
        self.glow_tick = now
        if not self.glow:
            return False
        want = 1.0 if (self.glow_on and self.glow_seen) else 0.0
        if self.reduce:
            self.glow_alpha = want  # 움직임 줄이기: 서서히 켜고 끄지 않는다
        elif want > self.glow_alpha:  # 흐른 시간만큼 켜고 끈다(tick 간격이 고르지 않아도 같은 시간에 끝난다)
            self.glow_alpha = min(want, self.glow_alpha + dt / GLOW_IN_S)
        elif want < self.glow_alpha:
            self.glow_alpha = max(want, self.glow_alpha - dt / GLOW_OUT_S)
        if self.glow_alpha <= 0:
            for s in self.glow_surfs:
                s.hide()
            self.drawn_static = False
            if not self.glow_on:
                self.glow, self.rect = None, None
            return False
        if self.reduce and self.drawn_static:
            return False
        if not self.reduce and now < self.glow_drawn_at - 1e-3:
            return True  # 다음 장면까지 기다린다
        # 다음 장면 시각을 쌓아 가므로 tick 이 초당 30번이어도 평균 초당 GLOW_FPS 장을 그린다
        due = self.glow_drawn_at + 1 / GLOW_FPS
        self.glow_drawn_at = due if now - due < 1 / GLOW_FPS else now + 1 / GLOW_FPS
        x0, y0 = self.rect[0] - self.glow.margin, self.rect[1] - self.glow.margin
        parts = self.glow.render_bgra(now - self.t0, self.glow_alpha)
        for s, (sx, sy, sw, sh), raw in zip(self.glow_surfs, self.glow.strips(), parts):
            s.update(x0 + sx, y0 + sy, sw, sh, raw)
        self.drawn_static = self.reduce
        return not self.reduce

    def _start_ripple(self, x: float, y: float, now: float) -> None:
        self.seed += 1
        surf = self.pool.pop() if self.pool else self.b.surface()
        self.ripples.append([now, x, y, P.Ripple(self.k, self.look, self.reduce, seed=self.seed), surf])

    def _draw_ripples(self, now: float) -> bool:
        for r in list(self.ripples):
            start, x, y, rp, surf = r
            img = rp.render(now - start)
            if img is None:
                surf.hide()
                self.pool.append(surf)
                self.ripples.remove(r)
                continue
            n = rp.size()
            surf.update(int(round(x)) - n // 2, int(round(y)) - n // 2, n, n, P.to_bgra8(img))
        return bool(self.ripples)

    def _draw_lines(self, now: float) -> bool:
        """커서 뒤의 하얀 곡선. 미끄러지는 동안 짙어지고, 닿은 뒤 LINES_FADE 동안 옅어진다."""
        if self.lines_img is None:
            return False
        if self.glide:
            start = self.glide[4]
            strength = min(1.0, (now - start) / max((self.glide[5] - start) * 0.25, 1e-3))
            cx, cy = self._cursor_now(now)
        else:
            strength = 1 - (now - self.lines_end) / P.LINES_FADE
            cx, cy = self.pos or (0.0, 0.0)
        if strength <= 0 or self.pos is None:
            self.lines_img = None
            if self.lines_surf is not None:
                self.lines_surf.hide()
            return False
        if self.lines_surf is None:
            self.lines_surf = self.b.surface()
        n = self.lines_img.shape[0]
        ox, oy = self.lines_off
        self.lines_surf.update(int(round(cx + ox)), int(round(cy + oy)), n, n,
                               P.to_bgra8(self.lines_img * min(1.0, strength)))
        return True

    def close(self) -> None:
        for s in [self.cursor_surf, *self.glow_surfs, *self.pool, *(r[4] for r in self.ripples),
                  self.lines_surf]:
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
