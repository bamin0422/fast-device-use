"""조작 효과의 그림(Windows·Linux 표시 창과 미리보기 GIF 가 함께 쓴다). numpy 와 Pillow 만 쓴다.

모습은 저장소 아이콘(assets/icon.png)을 따른다: 하얀 3D 클레이 커서, 누른 자리에 겹겹이 번지는 연한 파랑 물결,
커서가 지나간 자리의 하얀 곡선 두세 줄, 아이콘 파랑으로 얇고 은은하게 빛나는 창 테두리. 색은 아이콘의 파랑과 흰색만 쓴다.
모든 그림은 미리 곱한(premultiplied) RGBA float32 배열(높이, 폭, 4)이다. 값은 0~1 이다.

모양(look)은 갈아 끼울 수 있다. 둘 다 커서·물결·곡선·테두리는 같고 누른 자리의 덧붙임만 다르다.
- icon(가): 아이콘 그대로.
- glint(나): 가 + 물결 마루를 따라 빛이 유리처럼 한 번 스친다.

누른 자리의 모든 효과는 0.7초 안에 사라진다. 화면 전체를 밝히거나 초당 3회 이상 깜박이는 효과는 없다.
움직임 줄이기: 테두리 빛이 돌지 않고, 곡선과 스치는 빛이 없고, 물결 하나가 크기를 바꾸지 않고 옅어지기만 한다.
"""
from __future__ import annotations

import math
import random

import numpy as np

# 아이콘에서 뽑은 색(sRGB 0~1)
ICON_BLUE = (96 / 255, 143 / 255, 219 / 255)     # 물결 바깥선
ICON_LIGHT = (176 / 255, 201 / 255, 236 / 255)   # 물결 안쪽, 연한 파랑
ICON_DEEP = (72 / 255, 118 / 255, 205 / 255)     # 테두리 띠
WHITE = (1.0, 1.0, 1.0)
SHADOW = (0.20, 0.33, 0.62)                       # 커서·곡선 그림자(아이콘 파랑을 어둡게)

GLOW_WIDTH = 2.0        # 테두리 띠 굵기(pt)
GLOW_PAD = GLOW_WIDTH / 2 + 0.5
HALO = 6.0              # 띠 바깥으로 번지는 빛(pt)
TURN_S = 5.0            # 테두리 빛이 한 바퀴 도는 평균 시간
RIPPLE_LIFE = 0.68      # 누른 뒤 모든 것이 사라지는 시간(누른 자리의 글자가 0.7초 안에 다시 보인다)
LINES_FADE = 0.25       # 커서가 멈춘 뒤 곡선이 사라지는 시간
CURSOR_BOX = 46         # 커서 그림 정사각(pt). 끝은 (CURSOR_TIP, CURSOR_TIP). 커서 자체는 약 25x33pt
CURSOR_TIP = 6
LOOKS = ("icon", "glint")
DEFAULT_LOOK = "icon"

_LUT_N = 1024
_BGRA = [2, 1, 0, 3]


def _rgb(c) -> np.ndarray:
    return np.asarray(c, dtype=np.float32)


def clamp(img: np.ndarray) -> np.ndarray:
    """알파를 1 로 자르고 색이 알파를 넘지 않게 한다(미리 곱한 값의 규칙)."""
    a = np.clip(img[..., 3:4], 0, 1)
    return np.concatenate([np.minimum(np.clip(img[..., :3], 0, None), a), a], axis=-1)


def _over(top_rgb, top_a, rgb, a):
    return top_rgb + rgb * (1 - top_a[..., None]), top_a + a * (1 - top_a)


def _wrap(d):
    return (d + 0.5) % 1.0 - 0.5


# 누름 물결 ------------------------------------------------------------------

class Ripple:
    """누름 한 번. size() 정사각 캔버스의 가운데가 누른 자리다.

    연한 파랑 물결 두세 겹이 시간차를 두고 느려지며 번진다(아이콘의 겹 물결). 첫 겹 안쪽은 유리처럼 옅게 차 있다.
    look 이 glint 면 물결 마루를 따라 흰 빛이 한 번 스친다.
    """
    reach = 50.0

    def __init__(self, k: float = 1.0, look: str = DEFAULT_LOOK, reduce_motion: bool = False,
                 seed: int | None = None):
        self.k, self.look, self.reduce_motion = k, look, reduce_motion
        rnd = random.Random(seed)
        self.n = int(math.ceil(self.reach * k)) * 2 + 1
        c = self.n / 2
        y, x = np.mgrid[0:self.n, 0:self.n].astype(np.float32) + 0.5
        self._r = np.hypot(x - c, y - c)
        self._ang = (np.arctan2(x - c, -(y - c)) / (2 * np.pi)) % 1.0
        n = rnd.choice((2, 3, 3))
        self.waves = [(0.0, rnd.uniform(24, 27), 1.0), (rnd.uniform(0.08, 0.11), rnd.uniform(32, 35), 0.75)]
        if n == 3:
            self.waves.append((rnd.uniform(0.16, 0.2), rnd.uniform(39, 42), 0.5))
        self.glint_at = rnd.uniform(0, 1)
        self.glint_dir = rnd.choice((-1, 1))

    @property
    def duration(self) -> float:
        return 0.4 if self.reduce_motion else RIPPLE_LIFE

    def size(self) -> int:
        return self.n

    def _wave(self, rad: float, gain: float, fill: bool):
        """물결 한 겹: 연한 파랑 마루, 바깥쪽 아이콘 파랑 가장자리, 안쪽으로 옅게 번지는 빛."""
        k = self.k
        d = self._r - rad
        crest = np.exp(-(d / (1.1 * k)) ** 2)                 # 마루(연한 파랑~흰빛)
        edge = np.exp(-((d - 1.5 * k) / (1.3 * k)) ** 2)      # 바깥 가장자리(아이콘 파랑, 밝은 바탕에서 보인다)
        soft = np.exp(-((d + 2.5 * k) / (3.0 * k)) ** 2) * 0.35  # 안쪽으로 번지는 빛
        rgb = (_rgb(ICON_LIGHT) * 0.55 + _rgb(WHITE) * 0.45) * crest[..., None] + _rgb(ICON_BLUE) * (edge * (1 - crest))[..., None]
        a = crest * 0.9 + edge * 0.95 * (1 - crest)
        rgb = rgb + _rgb(ICON_LIGHT) * (soft * (1 - a))[..., None]
        a = a + soft * (1 - a)
        if fill:  # 유리처럼 옅게 찬 안쪽
            inside = np.clip(rad - self._r, 0, 1.0 * k) / k * 0.16
            rgb = rgb + _rgb(ICON_LIGHT) * (inside * (1 - a))[..., None]
            a = a + inside * (1 - a)
        return rgb * gain, a * gain

    def render(self, t: float) -> np.ndarray | None:
        """누른 뒤 t 초의 모습. 끝났으면 None."""
        if not 0 <= t < self.duration:
            return None
        k = self.k
        rgb = np.zeros(self._r.shape + (3,), np.float32)
        a = np.zeros(self._r.shape, np.float32)
        if self.reduce_motion:
            w_rgb, w_a = self._wave(22 * k, 1 - t / self.duration, True)
            return clamp(np.concatenate([w_rgb, w_a[..., None]], axis=-1))
        for i, (delay, far, gain) in enumerate(self.waves):
            age = t - delay
            life = self.duration - delay
            if not 0 <= age < life:
                continue
            rad = (4 + (far - 4) * (1 - math.exp(-age / 0.17))) * k
            q = age / life
            fade = (1 - q ** 3) * (1 - q) ** 0.2 * gain * min(1.0, age / 0.04)  # 오래 진하다가 끝에서 빨리 옅어진다
            w_rgb, w_a = self._wave(rad, fade, i == 0)
            if self.look == "glint":  # 마루를 따라 흰 빛이 유리처럼 한 번 스친다
                s = min(age / 0.5, 1.0)
                head = (self.glint_at + i * 0.17 + self.glint_dir * 0.8 * s * s * (3 - 2 * s)) % 1.0
                dd = _wrap((head - self._ang) * self.glint_dir)
                light = np.where(dd < 0, np.exp(-(dd / 0.045) ** 2), np.exp(-(dd / 0.17) ** 2))
                env = min(1.0, s / 0.15) * (1 - s) ** 0.6 * min(1.0, fade * 1.6)
                dr = self._r - rad
                core = np.clip(1.3 * light * env * np.exp(-(dr / (1.5 * k)) ** 2), 0, 1)       # 흰 심
                halo = light * env * np.exp(-((dr - 2.4 * k) / (1.1 * k)) ** 2) * 0.9         # 바깥쪽 짙은 파랑 테(흰 바탕에서 보인다)
                halo = halo + light * env * np.exp(-((dr + 2.6 * k) / (1.3 * k)) ** 2) * 0.35  # 안쪽 옅은 파랑
                halo = halo * (1 - np.clip(core, 0, 1))
                w_rgb = w_rgb * (1 - np.clip(core + halo, 0, 1))[..., None] + _rgb(WHITE) * core[..., None] + _rgb(ICON_DEEP) * halo[..., None]
                w_a = np.clip(w_a * (1 - np.clip(core + halo, 0, 1)) + core + halo, 0, 1)
            rgb, a = _over(w_rgb, w_a, rgb, a)
        if t < 0.14:  # 누른 점이 잠깐 밝아진다(물방울이 닿는 자리)
            f = (1 - t / 0.14) ** 2 * 0.55
            g = np.exp(-(self._r / (3.5 * k)) ** 2) * f
            rgb, a = _over(_rgb(WHITE) * g[..., None], g, rgb, a)
        return clamp(np.concatenate([rgb, a[..., None]], axis=-1).astype(np.float32))


# 테두리 빛 -------------------------------------------------------------------

def _sdf_round_rect(px, py, cx, cy, hx, hy, r):
    qx = np.abs(px - cx) - (hx - r)
    qy = np.abs(py - cy) - (hy - r)
    out = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0))
    return out + np.minimum(np.maximum(qx, qy), 0) - r


def _pack(v: np.ndarray) -> np.ndarray:
    """(4, N) BGRA 0~255 실수 → 화소마다 32비트 하나(메모리에 B, G, R, A 순서로 놓인다)."""
    q = np.minimum(v, 255.0).astype(np.uint32)
    return q[0] | (q[1] << 8) | (q[2] << 16) | (q[3] << 24)


class Glow:
    """창(폭 w, 높이 h, 모서리 반경 radius) 둘레의 은은한 아이콘 파랑 빛. k 는 화면 배율(pt → 화소).

    얇은 파랑 띠가 늘 켜져 있고, 그 위로 연한 빛 하나가 일정하지 않은 속도로 천천히 돈다.
    그림은 창보다 margin 만큼 큰 캔버스 좌표로 그린다. strips() 의 네 조각만 표시 창으로 띄운다.
    """

    def __init__(self, w: int, h: int, radius: float = 8.0, k: float = 1.0, reduce_motion: bool = False,
                 seed: int | None = None):
        self.w, self.h, self.k = int(w), int(h), k
        self.reduce_motion = reduce_motion
        self.seed = random.Random(seed).uniform(0, 6.28)
        self.margin = int(math.ceil((GLOW_PAD + GLOW_WIDTH / 2 + HALO * 1.6) * k)) + 2
        m = self.margin
        self.cw, self.ch = self.w + 2 * m, self.h + 2 * m
        t = min(m + int(math.ceil(radius * k * 0.35 + 4 * k)), self.ch // 2, self.cw // 2)
        strips = [(0, 0, self.cw, t), (0, self.ch - t, self.cw, t),
                  (0, t, t, self.ch - 2 * t), (self.cw - t, t, t, self.ch - 2 * t)]
        self._strips = [s for s in strips if s[2] > 0 and s[3] > 0]
        cx, cy = self.cw / 2, self.ch / 2
        self.cx, self.cy = cx, cy
        self.hx, self.hy = self.w / 2 + GLOW_PAD * k, self.h / 2 + GLOW_PAD * k
        rr = min((radius + GLOW_PAD) * k, self.hx, self.hy)
        half = GLOW_WIDTH * k / 2
        self._geo = []
        for (x, y, sw, sh) in self._strips:
            py, px = np.mgrid[y:y + sh, x:x + sw].astype(np.float32) + 0.5
            d = _sdf_round_rect(px, py, cx, cy, self.hx, self.hy, rr)
            band = np.clip(half + 0.5 - np.abs(d), 0, 1)
            out = np.maximum(np.abs(d) - half, 0) / (HALO * k * 0.5)
            halo = np.exp(-out * out) * np.where(d > 0, 1.0, 0.25)
            ang = (np.arctan2(px - cx, -(py - cy)) / (2 * np.pi)) % 1.0  # 12시에서 시계 방향
            live = np.flatnonzero(((band > 0.002) | (halo > 0.01)).ravel())  # 빛이 닿는 화소만 계산한다
            b, h_ = band.ravel()[live].astype(np.float32), halo.ravel()[live].astype(np.float32)
            self._geo.append((live, b, h_, (ang.ravel()[live] * _LUT_N).astype(np.int32)))
        self._bufs = [np.zeros((sw * sh, 4), np.uint8) for (_, _, sw, sh) in self._strips]
        self._u = np.arange(_LUT_N, dtype=np.float32) / _LUT_N

    def strips(self) -> list[tuple[int, int, int, int]]:
        return list(self._strips)

    def head(self, t: float) -> float:
        """연한 빛의 자리(둘레 비율, 12시에서 시계 방향). 속도가 천천히 오르내린다."""
        if self.reduce_motion:
            return 0.0
        s = self.seed
        return (t / TURN_S + 0.04 * math.sin(2 * math.pi * t / 6.1 + s) + 0.025 * math.sin(2 * math.pi * t / 3.3 + 2 * s)) % 1.0

    def _luts(self, t: float):
        if self.reduce_motion:
            light = np.zeros(_LUT_N, np.float32)
        else:
            d = _wrap(self.head(t) - self._u)  # > 0: 빛 뒤쪽(꼬리)
            light = np.where(d < 0, np.exp(-(d / 0.025) ** 2), np.exp(-(d / 0.12) ** 2)).astype(np.float32)
        breathe = 1.0 if self.reduce_motion else 0.92 + 0.08 * math.sin(2 * math.pi * t / 3.7 + self.seed)
        col = _rgb(ICON_DEEP)[None] * (1 - light[:, None]) + (_rgb(ICON_LIGHT) * 0.6 + _rgb(WHITE) * 0.4)[None] * light[:, None]
        band_a = (0.55 + 0.35 * light) * breathe
        halo_a = (0.18 + 0.30 * light) * breathe
        halo_col = _rgb(ICON_BLUE)[None] * (1 - light[:, None]) + _rgb(ICON_LIGHT)[None] * light[:, None]
        band = np.concatenate([col * band_a[:, None], band_a[:, None]], axis=1)[:, _BGRA].T * 255
        halo = np.concatenate([halo_col * halo_a[:, None], halo_a[:, None]], axis=1)[:, _BGRA].T * 255
        return np.ascontiguousarray(band, np.float32), np.ascontiguousarray(halo, np.float32)

    def render_bgra(self, t: float, opacity: float = 1.0) -> list[bytes]:
        """시각 t(초)의 네 조각(미리 곱한 BGRA 8비트). strips() 와 같은 순서다."""
        lut_b, lut_h = self._luts(t)
        out = []
        for buf, (live, band, halo, ang_i) in zip(self._bufs, self._geo):
            val = lut_b[:, ang_i] * band + lut_h[:, ang_i] * halo
            if opacity < 1:
                val = val * opacity
            buf.view(np.uint32).ravel()[live] = _pack(val + 0.5)
            out.append(buf.tobytes())
        return out

    def render(self, t: float, opacity: float = 1.0) -> list[np.ndarray]:
        """render_bgra 와 같은 그림을 미리 곱한 RGBA float(0~1)로(미리보기·시험용)."""
        return [np.frombuffer(raw, np.uint8).reshape(sh, sw, 4)[..., _BGRA].astype(np.float32) / 255
                for (_, _, sw, sh), raw in zip(self._strips, self.render_bgra(t, opacity))]

    def canvas(self, t: float, opacity: float = 1.0) -> np.ndarray:
        img = np.zeros((self.ch, self.cw, 4), np.float32)
        for (x, y, sw, sh), part in zip(self._strips, self.render(t, opacity)):
            img[y:y + sh, x:x + sw] = part
        return img


# 커서와 곡선 ----------------------------------------------------------------

# 아이콘 커서의 윤곽(pt). 축을 따라 세운 화살표를 CURSOR_TILT 만큼 기울인다.
# 아이콘 그림에서 잰 비율: 머리 길이 23.6, 날개 반폭 13.0, 꼬리 반폭 5.2, 끝에서 꼬리 끝까지 36.6.
CURSOR_HEAD, CURSOR_WING, CURSOR_STEM, CURSOR_LEN = 23.6, 13.0, 5.2, 36.6
CURSOR_TILT = math.radians(34)
CURSOR_ROUND = 1.5      # 모서리 반경(pt). 끝도 이 반경으로 둥글다


def _arrow_outline() -> list[tuple[float, float]]:
    """화살표 꼭짓점(끝이 원점). 시계 방향."""
    h, w, s, t = CURSOR_HEAD, CURSOR_WING, CURSOR_STEM, CURSOR_LEN
    local = [(0, 0), (w, h), (s, h - 0.6), (s, t), (-s, t), (-s, h - 0.6), (-w, h)]
    ax, ay = math.sin(CURSOR_TILT), math.cos(CURSOR_TILT)   # 축(끝 → 꼬리)
    px, py = math.cos(CURSOR_TILT), -math.sin(CURSOR_TILT)  # 축의 오른쪽
    return [(x * px + y * ax, x * py + y * ay) for x, y in local]


def _inset(poly: list[tuple[float, float]], r: float) -> list[tuple[float, float]]:
    """다각형의 모든 변을 안쪽으로 r 만큼 옮긴 다각형(이 다각형을 r 만큼 부풀리면 모서리가 둥근 원래 모양이 된다)."""
    n = len(poly)
    area = sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))
    sgn = 1 if area > 0 else -1
    lines = []
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        L = math.hypot(x1 - x0, y1 - y0)
        nx, ny = -(y1 - y0) / L * sgn, (x1 - x0) / L * sgn   # 안쪽 법선
        lines.append((x0 + nx * r, y0 + ny * r, x1 - x0, y1 - y0))
    out = []
    for i in range(n):
        ax_, ay_, adx, ady = lines[i - 1]
        bx, by, bdx, bdy = lines[i]
        den = adx * bdy - ady * bdx
        u = ((bx - ax_) * bdy - (by - ay_) * bdx) / den
        out.append((ax_ + adx * u, ay_ + ady * u))
    return out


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


def cursor_sdf(px: np.ndarray, py: np.ndarray) -> np.ndarray:
    """커서 끝을 원점으로 둔 pt 좌표에서 둥근 화살표까지의 부호 있는 거리(pt)."""
    return _sdf_polygon(px, py, _inset(_arrow_outline(), CURSOR_ROUND)) - CURSOR_ROUND


def cursor(k: float = 1.0) -> np.ndarray:
    """아이콘과 같은 하얀 3D 클레이 커서. 면은 거의 흰색이고 가장자리에만 옅은 음영이 있다.
    아이콘 파랑의 가는 바깥선과 파란 그림자로 흰 바탕에서도 보인다.

    그림을 잘라 쓰지 않고 배율마다 거리장(SDF)에서 바로 그리므로 어느 배율에서도 윤곽이 매끈하다.
    끝은 (CURSOR_TIP*k, CURSOR_TIP*k).
    """
    n = int(math.ceil(CURSOR_BOX * k))
    py, px = (np.mgrid[0:n, 0:n].astype(np.float32) + 0.5) / k - CURSOR_TIP
    d = cursor_sdf(px, py)
    aa = 0.5 / k  # 화소 반 개만큼 부드럽게
    body = np.clip(0.5 - d / (2 * aa), 0, 1)
    # 음영: 가장자리 2pt 안쪽에만. 오른쪽 아래를 향한 면은 옅게 어둡고 왼쪽 위는 밝다
    e = 0.05
    gx = (cursor_sdf(px + e, py) - cursor_sdf(px - e, py)) / (2 * e)
    gy = (cursor_sdf(px, py + e) - cursor_sdf(px, py - e)) / (2 * e)
    g = np.hypot(gx, gy) + 1e-6
    lit = (gx * -0.6 + gy * -0.8) / g                     # 바깥 법선이 빛(왼쪽 위)을 향하면 +
    rim = np.clip(1 + d / 2.2, 0, 1) ** 1.6               # 가장자리 1, 안쪽 2.2pt 부터 0
    dark = rim * np.clip(-lit, 0, 1) * 0.16 + rim * 0.04
    light = rim * np.clip(lit, 0, 1) * 0.02
    face = np.clip(0.985 - dark + light, 0, 1)
    tint = np.stack([face - dark * 0.35, face - dark * 0.2, face], axis=-1)  # 그늘은 아주 옅은 파랑
    # 가는 바깥선(약 0.6pt)
    ol = np.clip(0.5 - (np.abs(d - 0.3) - 0.3) / (2 * aa), 0, 1) * (1 - body) * 0.75
    # 파란 그림자: 오른쪽 아래로 (0.9, 1.8)pt 비켜 흐리게
    ds = cursor_sdf(px - 0.9, py - 1.8)
    sh = 0.42 / (1 + np.exp(ds / 0.9)) * (1 - body) * (1 - ol)
    rgb = tint * body[..., None] + _rgb(ICON_BLUE) * ol[..., None] + _rgb(SHADOW) * sh[..., None]
    a = body + ol + sh
    return clamp(np.concatenate([rgb, a[..., None]], axis=-1).astype(np.float32))


def _blur(a: np.ndarray, sigma: float) -> np.ndarray:
    from PIL import Image, ImageFilter
    im = Image.fromarray(np.clip(a * 255, 0, 255).astype(np.uint8))
    return np.asarray(im.filter(ImageFilter.GaussianBlur(sigma)), dtype=np.float32) / 255


def motion_lines(k: float, dx: float, dy: float, strength: float, seed: int = 0) -> tuple[np.ndarray, float, float]:
    """커서가 지나간 자리의 하얀 곡선 두세 줄(아이콘의 움직임 선). (그림, 커서 끝 기준 왼쪽 위 x, y).

    (dx, dy) 는 움직이는 방향, strength 는 0~1(멈춘 뒤 옅어진다). 곡선은 커서 뒤쪽에 놓이고 살짝 휜다.
    """
    from PIL import Image, ImageDraw

    box = 84.0
    n = int(math.ceil(box * k))
    ss = 3
    big = n * ss
    c = big / 2
    L = math.hypot(dx, dy) or 1.0
    ux, uy = dx / L, dy / L          # 움직이는 방향
    px, py = -uy, ux                  # 옆 방향
    rnd = random.Random(seed)
    lines = [(-7.0, 12.0, 30.0), (0.0, 9.0, 34.0), (7.0, 13.0, 28.0)][: 3 if rnd.random() < 0.7 else 2]
    stroke = Image.new("L", (big, big), 0)
    shadow = Image.new("L", (big, big), 0)
    w = max(1, int(round(2.4 * k * ss)))
    for side, near, far in lines:
        pts = []
        for i in range(9):
            q = i / 8
            back = near + (far - near) * q
            bend = side + 2.2 * math.sin(math.pi * q) * (1 if side >= 0 else -1)  # 바깥쪽으로 살짝 휜다
            pts.append((c + (-ux * back + px * bend) * k * ss, c + (-uy * back + py * bend) * k * ss))
        ImageDraw.Draw(stroke).line(pts, fill=255, width=w, joint="curve")
        ImageDraw.Draw(shadow).line([(x + 0.8 * k * ss, y + 1.4 * k * ss) for x, y in pts], fill=255, width=w,
                                    joint="curve")
        for (x, y) in (pts[0], pts[-1]):  # 둥근 끝
            r = w / 2
            ImageDraw.Draw(stroke).ellipse((x - r, y - r, x + r, y + r), fill=255)
            ImageDraw.Draw(shadow).ellipse((x - r + 0.8 * k * ss, y - r + 1.4 * k * ss, x + r + 0.8 * k * ss,
                                            y + r + 1.4 * k * ss), fill=255)

    def down(im, blur=0.0):
        a = np.asarray(im, np.float32) / 255
        if blur:
            a = _blur(a, blur)
        return np.asarray(Image.fromarray((a * 255).astype(np.uint8)).resize((n, n), Image.LANCZOS),
                          dtype=np.float32) / 255

    a_line = down(stroke) * 0.95 * strength
    a_sh = down(shadow, 1.6 * k * ss) * 0.3 * strength * (1 - a_line)
    rgb = _rgb(WHITE) * a_line[..., None] + _rgb(SHADOW) * a_sh[..., None]
    img = clamp(np.concatenate([rgb, (a_line + a_sh)[..., None]], axis=-1).astype(np.float32))
    return img, -n / 2, -n / 2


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
