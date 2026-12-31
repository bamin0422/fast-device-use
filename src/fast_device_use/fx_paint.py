"""조작 효과의 그림(Windows·Linux 표시 창과 미리보기 GIF 가 함께 쓴다). numpy 만 쓴다.

모습은 「색이 흐르는 테두리」와 「조명」을 합친 것이다.
- 테두리: 창 둘레를 네 색이 원뿔 그라데이션으로 천천히 돌며 흐른다. 넓게 번진 빛, 중간 빛, 가는 선 세 겹이다.
- 조명: 창 안을 아주 옅게 어둡게 하고 커서 둘레만 밝게 둔다. 빛은 커서를 조금 늦게 따라간다.
  누르면 밝은 원이 조금 좁아지고 둘레가 더 어두워지며, 원 둘레에 흐르는 색의 고리가 잠깐 생긴다.
- 커서: 검은 화살표에 흰 테두리와 옅은 그림자. 누르는 순간 조금 작아진다.
별·반짝임 모양은 없다. 누름 효과는 1.15초 안에 끝나고 한 번만 오르내린다(깜박임 없음).

색은 설정값이다. 기본은 mint 하나다.
  FAST_DEVICE_USE_FX_COLORS="#08a7bf,#4fe3cf,#a5f0e2,#3aa8f0"   흐르는 색 네 개
  FAST_DEVICE_USE_FX_SHADE="6,40,50"                            어두워지는 색(0~255)
macOS 의 scu_fx 도 같은 환경 변수와 같은 기본값을 읽는다.

모든 그림은 미리 곱한(premultiplied) RGBA float32 배열(높이, 폭, 4)이며 값은 0~1 이다. 길이 단위는 pt 이고,
k 는 화면 배율(pt → 화소)이다. 움직임 줄이기면 색이 거의 돌지 않고 누를 때 밝은 원의 크기가 바뀌지 않는다.
"""
from __future__ import annotations

import math
import os
import re

import numpy as np

PALETTES = {"mint": (("#08a7bf", "#4fe3cf", "#a5f0e2", "#3aa8f0"), (6, 40, 50))}
DEFAULT_PALETTE = "mint"

# 테두리. (선 굵기, 흐림, 진하기). 첫 줄은 누를 때 굵기 +8, 진하기 +0.2
BORDER_STROKES = ((18.0, 14.0, 0.5), (7.0, 5.0, 0.8), (2.2, 0.5, 1.0))
BORDER_PRESS = (8.0, 0.2)
BORDER_INSET = -1.0           # 창보다 1pt 바깥에 선을 둔다
BORDER_TURN = 0.8             # 테두리 색이 도는 속도(rad/s)
RING_TURN = 1.6               # 누름 고리 색이 도는 속도(rad/s)
REDUCE_TURN = 0.15            # 움직임 줄이기에서 도는 속도 배율
# 조명
SPOT_R = 56.0                 # 밝은 원 반지름(pt). 누르면 46
SPOT_PRESS_R = 10.0
SPOT_IN, SPOT_OUT = 0.8, 2.3  # 반지름의 이 배수 사이에서 밝음 → 어두움
SHADE_BASE, SHADE_PRESS = 0.07, 0.40
LIGHT_FOLLOW = 11.0           # 빛이 커서를 따라가는 빠르기(1/s)
PRESS_S = 1.15                # 누름 효과 길이
CURSOR_PRESS = 0.12           # 누르는 순간 커서가 줄어드는 비율
CURSOR_BOX = 32               # 커서 그림 정사각(pt). 끝은 (CURSOR_TIP, CURSOR_TIP)
CURSOR_TIP = 5
ARROW = ((0, 0), (0, 19), (5.2, 14.6), (8.6, 22), (12, 20.4), (8.7, 13.4), (15, 13))

_LUT_N = 1024
_BGRA = [2, 1, 0, 3]


def _hex(c: str) -> tuple[float, float, float]:
    c = c.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", c):
        raise ValueError(c)
    return tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))


def palette(env=os.environ) -> tuple[np.ndarray, np.ndarray]:
    """(흐르는 색 (n,3), 어두워지는 색 (3,)) sRGB 0~1. 환경 변수가 틀리면 기본값을 쓴다."""
    colors, shade = PALETTES[DEFAULT_PALETTE]
    cols = [_hex(c) for c in colors]
    sh = tuple(v / 255 for v in shade)
    raw = env.get("FAST_DEVICE_USE_FX_COLORS", "")
    if raw:
        try:
            parsed = [_hex(c) for c in raw.split(",") if c.strip()]
            if len(parsed) >= 2:
                cols = parsed
        except ValueError:
            pass
    raw = env.get("FAST_DEVICE_USE_FX_SHADE", "")
    if raw:
        try:
            parts = [float(v) for v in raw.replace(" ", "").split(",")]
            if len(parts) == 3 and all(math.isfinite(v) for v in parts):
                sh = tuple(min(max(v, 0.0), 255.0) / 255 for v in parts)
        except ValueError:
            pass
    return np.asarray(cols, np.float32), np.asarray(sh, np.float32)


def press_level(age: float) -> float:
    """누른 뒤 age 초의 세기 q(0~1). 0.14초에 오르고 0.7초부터 0.45초 동안 내려간다."""
    if age < 0 or age >= PRESS_S:
        return 0.0
    q = min(1.0, age / 0.14)
    if age > 0.7:
        q *= 1 - (age - 0.7) / 0.45
    return max(0.0, q)


def conic_lut(colors: np.ndarray, n: int = _LUT_N) -> np.ndarray:
    """원뿔 그라데이션 색표 (n, 3). u=0 과 u=1 이 첫 색이다(색이 이어진다)."""
    stops = np.concatenate([colors, colors[:1]], axis=0)
    u = np.arange(n, dtype=np.float32) / n * len(colors)
    i = np.floor(u).astype(int)
    f = (u - i)[:, None]
    return (stops[i] * (1 - f) + stops[i + 1] * f).astype(np.float32)


def _erf(x: np.ndarray) -> np.ndarray:
    """Abramowitz-Stegun 7.1.26(오차 1.5e-7)."""
    s = np.sign(x)
    x = np.abs(x)
    t = 1 / (1 + 0.3275911 * x)
    y = 1 - ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * np.exp(-x * x)
    return s * y


def stroke_profile(d: np.ndarray, width: float, blur: float) -> np.ndarray:
    """선(굵기 width, 가운데가 d=0)을 가우스 흐림(표준편차 blur)한 진하기 0~1."""
    h = width / 2
    if blur < 1e-3:
        return np.clip(h + 0.5 - np.abs(d), 0, 1).astype(np.float32)
    s = blur * math.sqrt(2)
    return (0.5 * (_erf((h - d) / s) + _erf((h + d) / s))).astype(np.float32)


def clamp(img: np.ndarray) -> np.ndarray:
    a = np.clip(img[..., 3:4], 0, 1)
    return np.concatenate([np.minimum(np.clip(img[..., :3], 0, None), a), a], axis=-1)


def _sdf_round_rect(px, py, cx, cy, hx, hy, r):
    qx = np.abs(px - cx) - (hx - r)
    qy = np.abs(py - cy) - (hy - r)
    out = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0))
    return out + np.minimum(np.maximum(qx, qy), 0) - r


def _pack(v: np.ndarray) -> np.ndarray:
    """(4, N) BGRA 0~255 실수 → 화소마다 32비트 하나(메모리에 B, G, R, A 순서로 놓인다)."""
    q = np.minimum(v, 255.0).astype(np.uint32)
    return q[0] | (q[1] << 8) | (q[2] << 16) | (q[3] << 24)


def pixel(rgb, a: float) -> int:
    """한 색 채우기용 미리 곱한 BGRA 32비트(X11 ARGB 시각의 바탕색과 같은 값)."""
    a = min(max(a, 0.0), 1.0)
    r, g, b = (int(min(max(c, 0.0), 1.0) * a * 255 + 0.5) for c in rgb)
    return b | (g << 8) | (r << 16) | (int(a * 255 + 0.5) << 24)


# 테두리 ----------------------------------------------------------------------

class Border:
    """창(폭 w, 높이 h 화소, 모서리 반경 radius pt) 둘레의 흐르는 색. k 는 화면 배율.

    창보다 margin 만큼 큰 캔버스 좌표로 그리고, strips() 의 네 조각(창 안쪽으로도 번진다)만 표시 창으로 띄운다.
    """

    def __init__(self, w: int, h: int, radius: float = 8.0, k: float = 1.0, reduce_motion: bool = False,
                 colors: np.ndarray | None = None):
        self.w, self.h, self.k = int(w), int(h), k
        self.reduce_motion = reduce_motion
        if colors is None:
            colors = palette()[0]
        # (진하기 256단계, 각도 _LUT_N) → 미리 곱한 BGRA 32비트. 화소마다 이 표를 한 번 찾기만 한다
        bgr = conic_lut(colors)[:, [2, 1, 0]]
        lv = np.arange(256, dtype=np.float32)[:, None, None] / 255
        table = np.concatenate([bgr[None] * lv, np.broadcast_to(lv, (256, _LUT_N, 1))], axis=2) * 255 + 0.5
        self.table = _pack(table.reshape(-1, 4).T).astype(np.uint32)
        wide = BORDER_STROKES[0]
        reach = (wide[0] + BORDER_PRESS[0]) / 2 + 2.6 * wide[1] - BORDER_INSET  # 진하기 0.01 쯤에서 자른다
        self.margin = int(math.ceil(reach * k)) + 1
        m = self.margin
        self.cw, self.ch = self.w + 2 * m, self.h + 2 * m
        t = min(2 * m, self.ch // 2, self.cw // 2)
        strips = [(0, 0, self.cw, t), (0, self.ch - t, self.cw, t),
                  (0, t, t, self.ch - 2 * t), (self.cw - t, t, t, self.ch - 2 * t)]
        self._strips = [s for s in strips if s[2] > 0 and s[3] > 0]
        cx, cy = self.cw / 2, self.ch / 2
        g = -BORDER_INSET * k
        hx, hy = self.w / 2 + g, self.h / 2 + g
        rr = min((radius - BORDER_INSET) * k, hx, hy)
        self._geo = []
        for (x, y, sw, sh) in self._strips:
            py, px = np.mgrid[y:y + sh, x:x + sw].astype(np.float32) + 0.5
            d = _sdf_round_rect(px, py, cx, cy, hx, hy, rr) / k  # pt
            a0 = self._alpha(d, 0.0)
            a1 = self._alpha(d, 1.0)
            ang = (np.arctan2(py - cy, px - cx) / (2 * np.pi)) % 1.0  # +x 에서 시계 방향(화면 좌표)
            live = np.flatnonzero((np.maximum(a0, a1) > 0.004).ravel())
            a0l, a1l = a0.ravel()[live], a1.ravel()[live]
            self._geo.append((live, a0l * 255, (a1l - a0l) * 255, (ang.ravel()[live] * _LUT_N).astype(np.int32),
                              np.minimum(a0l * 255 + 0.5, 255).astype(np.int32) * _LUT_N))
        self._bufs = [np.zeros((sw * sh, 4), np.uint8) for (_, _, sw, sh) in self._strips]

    @staticmethod
    def _alpha(d: np.ndarray, q: float) -> np.ndarray:
        keep = np.ones_like(d)
        for i, (width, blur, a) in enumerate(BORDER_STROKES):
            if i == 0:
                width, a = width + BORDER_PRESS[0] * q, a + BORDER_PRESS[1] * q
            keep *= 1 - a * stroke_profile(d, width, blur)
        return 1 - keep

    def strips(self) -> list[tuple[int, int, int, int]]:
        return list(self._strips)

    def turn(self, t: float) -> float:
        """원뿔 그라데이션의 시작 각(rad)."""
        return t * BORDER_TURN * (REDUCE_TURN if self.reduce_motion else 1.0)

    def render_bgra(self, t: float, q: float = 0.0, opacity: float = 1.0) -> list[bytes]:
        """시각 t(초), 누름 세기 q 의 네 조각(미리 곱한 BGRA 8비트). strips() 와 같은 순서다."""
        shift = int(round(self.turn(t) / (2 * np.pi) * _LUT_N)) % _LUT_N
        out = []
        for buf, (live, a0, da, ang_i, row0) in zip(self._bufs, self._geo):
            if q > 0 or opacity < 1:
                a = (a0 + da * q) * opacity if q > 0 else a0 * opacity
                row = np.minimum(a + 0.5, 255).astype(np.int32) * _LUT_N
            else:
                row = row0
            buf.view(np.uint32).ravel()[live] = self.table[row + ((ang_i - shift) & (_LUT_N - 1))]
            out.append(buf.tobytes())
        return out

    def render(self, t: float, q: float = 0.0, opacity: float = 1.0) -> list[np.ndarray]:
        return [np.frombuffer(raw, np.uint8).reshape(sh, sw, 4)[..., _BGRA].astype(np.float32) / 255
                for (_, _, sw, sh), raw in zip(self._strips, self.render_bgra(t, q, opacity))]

    def canvas(self, t: float, q: float = 0.0, opacity: float = 1.0) -> np.ndarray:
        img = np.zeros((self.ch, self.cw, 4), np.float32)
        for (x, y, sw, sh), part in zip(self._strips, self.render(t, q, opacity)):
            img[y:y + sh, x:x + sw] = part
        return img


# 조명 -----------------------------------------------------------------------

class Spot:
    """커서 둘레 조명. patch() 는 빛 둘레 정사각 그림, 그 바깥은 shade_alpha() 의 한 색으로 채운다."""
    STEP = 8  # 반지름 표의 칸(1pt 를 8칸으로)

    def __init__(self, k: float = 1.0, reduce_motion: bool = False, colors: np.ndarray | None = None,
                 shade: np.ndarray | None = None):
        self.k, self.reduce_motion = k, reduce_motion
        pal = palette()
        self.colors = pal[0] if colors is None else colors
        self.shade = pal[1] if shade is None else shade
        self.lut = conic_lut(self.colors)
        self.half = int(math.ceil(SPOT_OUT * SPOT_R * k)) + 1
        n = 2 * self.half
        y, x = np.mgrid[0:n, 0:n].astype(np.float32) + 0.5 - self.half
        r = np.hypot(x, y) / k  # pt
        self._ri = np.minimum((r * self.STEP).astype(np.int32), int(self.half / k * self.STEP) + 1)
        self._rr = np.arange(int(self.half / k * self.STEP) + 2, dtype=np.float32) / self.STEP  # 표의 반지름(pt)
        self._ai = ((np.arctan2(y, x) / (2 * np.pi)) % 1.0 * _LUT_N).astype(np.int32)
        self._still: np.ndarray | None = None

    def size(self) -> int:
        return 2 * self.half

    def radius(self, q: float) -> float:
        return SPOT_R - (0.0 if self.reduce_motion else SPOT_PRESS_R * q)

    @staticmethod
    def shade_alpha(q: float) -> float:
        return SHADE_BASE + SHADE_PRESS * q

    def patch_bgra(self, t: float, q: float) -> np.ndarray:
        """patch 를 미리 곱한 BGRA uint8 (h, w, 4) 로. 누르지 않을 때는 한 번 만든 것을 그대로 돌려준다."""
        if q <= 0.001 and getattr(self, "_still_u8", None) is not None:
            return self._still_u8
        img = np.clip(self.patch(t, q) * 255 + 0.5, 0, 255).astype(np.uint8)[..., _BGRA]
        if q <= 0.001:
            self._still_u8 = img
        return img

    def patch(self, t: float, q: float) -> np.ndarray:
        """빛 가운데가 그림 가운데인 정사각. 가장자리는 shade_alpha(q) 와 이어진다."""
        if q <= 0.001 and self._still is not None:
            return self._still
        R = self.radius(q)
        rr = self._rr
        dim = (self.shade_alpha(q) * np.clip((rr - SPOT_IN * R) / ((SPOT_OUT - SPOT_IN) * R), 0, 1)).astype(np.float32)
        a = dim[self._ri]
        rgb = self.shade[None, None] * a[..., None]
        if q > 0.01:  # 반지름마다 고리 진하기를 한 번 계산하고(표), 화소는 표를 찾는다
            keep = np.ones_like(rr)
            for rad, width, blur, gain in ((R + 4, 9.0, 7.0, 0.75), (R, 1.6, 0.5, 0.9)):
                keep *= 1 - gain * q * stroke_profile(rr - rad, width, blur)
            ring = (1 - keep)[self._ri]
            shift = int(round(t * RING_TURN * (REDUCE_TURN if self.reduce_motion else 1.0) / (2 * np.pi) * _LUT_N))
            col = self.lut[(self._ai - shift) & (_LUT_N - 1)]
            rgb = col * ring[..., None] + rgb * (1 - ring[..., None])
            a = ring + a * (1 - ring)
        img = clamp(np.concatenate([rgb, a[..., None]], axis=-1).astype(np.float32))
        if q <= 0.001:
            self._still = img
        return img


# 커서 -----------------------------------------------------------------------

def _sdf_polygon(px: np.ndarray, py: np.ndarray, poly) -> np.ndarray:
    """다각형까지의 부호 있는 거리(안쪽이 음수)."""
    d = np.full(px.shape, np.inf, np.float32)
    inside = np.zeros(px.shape, bool)
    n = len(poly)
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        ex, ey = x1 - x0, y1 - y0
        wx, wy = px - x0, py - y0
        h = np.clip((wx * ex + wy * ey) / (ex * ex + ey * ey), 0, 1)
        d = np.minimum(d, np.hypot(wx - ex * h, wy - ey * h))
        cond = (py >= y0) != (py >= y1)
        xs = x0 + (py - y0) * ex / (ey if ey else 1e-9)
        inside ^= cond & (px < xs)
    return np.where(inside, -d, d)


def cursor(k: float = 1.0, scale: float = 1.0) -> np.ndarray:
    """검은 화살표, 흰 테두리(2.6pt, 둥근 이음), 옅은 그림자. 끝은 (CURSOR_TIP*k, CURSOR_TIP*k).

    그림을 잘라 쓰지 않고 배율마다 거리장에서 바로 그리므로 어느 배율에서도 윤곽이 매끈하다.
    scale 은 누를 때 줄어드는 비율이다(끝을 중심으로 줄어든다).
    """
    n = int(math.ceil(CURSOR_BOX * k))
    py, px = (np.mgrid[0:n, 0:n].astype(np.float32) + 0.5) / k - CURSOR_TIP
    poly = [(x * scale, y * scale) for x, y in ARROW]
    aa = 0.5 / k
    d = _sdf_polygon(px, py, poly)
    line = 1.3 * scale
    fill = np.clip(0.5 - d / (2 * aa), 0, 1)
    outer = np.clip(0.5 - (d - line) / (2 * aa), 0, 1)       # 테두리까지 포함한 모양
    ds = _sdf_polygon(px, py - 1.5, poly) - line              # 그림자: 아래로 1.5pt, 흐림 약 2pt
    sh = 0.28 / (1 + np.exp(ds / 1.1)) * (1 - outer)
    white = outer - fill
    rgb = np.ones(3, np.float32) * white[..., None]           # 검은 몸통은 색 0
    a = outer + sh
    return clamp(np.concatenate([rgb, a[..., None]], axis=-1).astype(np.float32))


def to_bgra8(img: np.ndarray) -> bytes:
    """미리 곱한 RGBA float → 미리 곱한 BGRA 8비트(Windows UpdateLayeredWindow, X11 ARGB 시각이 받는 순서)."""
    b = np.clip(img * 255 + 0.5, 0, 255).astype(np.uint8)
    return np.ascontiguousarray(b[..., _BGRA]).tobytes()


def over(dst_rgb: np.ndarray, img: np.ndarray, x: int, y: int) -> None:
    """미리보기용: 불투명 RGB(float 0~1) 바탕의 (x, y) 에 효과 그림을 얹는다."""
    h, w = img.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(dst_rgb.shape[1], x + w), min(dst_rgb.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return
    src = img[y0 - y:y1 - y, x0 - x:x1 - x]
    dst_rgb[y0:y1, x0:x1] = src[..., :3] + dst_rgb[y0:y1, x0:x1] * (1 - src[..., 3:4])


def fill_rect(dst_rgb: np.ndarray, x0: int, y0: int, x1: int, y1: int, rgb, a: float) -> None:
    """미리보기용: 한 색 채우기(표시 창의 fill 과 같다)."""
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(dst_rgb.shape[1], x1), min(dst_rgb.shape[0], y1)
    if x1 > x0 and y1 > y0:
        dst_rgb[y0:y1, x0:x1] = np.asarray(rgb, np.float32) * a + dst_rgb[y0:y1, x0:x1] * (1 - a)
