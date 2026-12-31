"""조작 효과 미리보기 GIF 를 만든다(화면에 아무것도 띄우지 않는다). 바탕은 글자 없는 가짜 창이다.

  uv run python scripts/fx_preview.py out.gif [--dark] [--reduce-motion] [--scale 2]

Windows·Linux 표시 창과 같은 그림(fx_paint)과 같은 순서(조명 → 테두리 → 커서)로 그린다.
macOS 는 scu_fx.swift 가 같은 색·시간으로 그린다(scu_fx --render-preview).
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fast_device_use import fx_paint as P  # noqa: E402

W, H = 480, 300
WIN = (44, 34, 392, 232)          # 가짜 창 x, y, 폭, 높이(pt)
FIELD = (78, 206, 190, 32)
BUTTON = (300, 206, 104, 32)
TARGETS = [(150, 222), (352, 222), (205, 118)]
GLIDE = 0.22
STEP = 1.2                        # 누름 사이 간격
FPS = 25
GIF_W = 480


def backdrop(k: float, dark: bool) -> np.ndarray:
    w, h = int(W * k), int(H * k)
    top, bot = np.array([223, 230, 238]), np.array([203, 213, 225])
    grad = (top + (bot - top) * np.linspace(0, 1, h)[:, None]).astype(np.uint8)
    img = Image.fromarray(np.repeat(grad[:, None, :], w, axis=1))
    d = ImageDraw.Draw(img)
    s = lambda *v: [int(round(x * k)) for x in v]  # noqa: E731
    x, y, ww, wh = WIN
    d.rounded_rectangle(s(x, y, x + ww, y + wh), int(12 * k), fill=(29, 32, 38) if dark else (255, 255, 255))
    for i in range(3):
        d.ellipse(s(x + 14 + i * 14, y + 12, x + 22 + i * 14, y + 20), fill=(69, 75, 85) if dark else (203, 210, 218))
    for bx, by, bw in [(78, 82, 150), (78, 112, 226), (78, 142, 180), (78, 168, 120)]:
        d.rounded_rectangle(s(bx, by, bx + bw, by + 9), int(5 * k), fill=(52, 57, 66) if dark else (229, 233, 238))
    fx_, fy, fw, fh = FIELD
    d.rounded_rectangle(s(fx_, fy, fx_ + fw, fy + fh), int(8 * k), fill=(38, 42, 49) if dark else (255, 255, 255),
                        outline=(74, 81, 92) if dark else (211, 217, 224), width=max(1, int(k)))
    bx, by, bw, bh = BUTTON
    d.rounded_rectangle(s(bx, by, bx + bw, by + bh), int(8 * k), fill=(75, 85, 99) if dark else (31, 41, 55))
    d.rounded_rectangle(s(bx + 30, by + 13, bx + bw - 30, by + 19), int(3 * k), fill=(229, 231, 235))  # 글자 대신 막대
    return np.asarray(img, dtype=np.float32) / 255


def cursor_at(t: float):
    """(x, y, 누른 시각 목록). 누름마다 STEP 초, 그 안에서 GLIDE 초 동안 미끄러진다."""
    start = (240, 160)
    pos = start
    presses = []
    for i, pt in enumerate(TARGETS):
        at = 0.3 + i * STEP
        presses.append(at + GLIDE)
        if t < at:
            return pos, [p for p in presses if p <= t]
        p = min((t - at) / GLIDE, 1.0)
        e = p * p * (3 - 2 * p)
        cur = (pos[0] + (pt[0] - pos[0]) * e, pos[1] + (pt[1] - pos[1]) * e)
        if p < 1:
            return cur, [x for x in presses if x <= t]
        pos = pt
    return pos, [x for x in presses if x <= t]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--dark", action="store_true")
    ap.add_argument("--reduce-motion", action="store_true")
    ap.add_argument("--scale", type=float, default=2.0)
    ap.add_argument("--still", help="두 번째 누름 0.3초 뒤 장면을 PNG 로도 저장한다")
    a = ap.parse_args()
    k = a.scale
    colors, shade = P.palette()
    base = backdrop(k, a.dark)
    x, y, ww, wh = WIN
    border = P.Border(int(ww * k), int(wh * k), radius=12, k=k, reduce_motion=a.reduce_motion, colors=colors)
    spot = P.Spot(k, a.reduce_motion, colors, shade)
    wx, wy, wpx, wph = int(x * k), int(y * k), int(ww * k), int(wh * k)
    light = None
    frames, still = [], None
    duration = 0.3 + len(TARGETS) * STEP + 0.4
    for i in range(int(duration * FPS)):
        t = i / FPS
        (cx, cy), presses = cursor_at(t)
        q = P.press_level(t - presses[-1]) if presses else 0.0
        target = (cx * k, cy * k)
        if light is None:
            light = target
        else:
            z = 1 - math.exp(-P.LIGHT_FOLLOW / FPS)
            light = (light[0] + (target[0] - light[0]) * z, light[1] + (target[1] - light[1]) * z)
        img = base.copy()
        # 조명: 창 안을 한 색으로 채우고 빛 둘레 정사각을 얹는다(표시 창의 띠 네 개 + 정사각과 같다)
        lx, ly, half = int(round(light[0])), int(round(light[1])), spot.half
        patch = spot.patch(t, q)
        x0, y0, x1, y1 = max(lx - half, wx), max(ly - half, wy), min(lx + half, wx + wpx), min(ly + half, wy + wph)
        sa = spot.shade_alpha(q)
        P.fill_rect(img, wx, wy, wx + wpx, y0, shade, sa)
        P.fill_rect(img, wx, y1, wx + wpx, wy + wph, shade, sa)
        P.fill_rect(img, wx, y0, x0, y1, shade, sa)
        P.fill_rect(img, x1, y0, wx + wpx, y1, shade, sa)
        P.over(img, patch[y0 - (ly - half):y1 - (ly - half), x0 - (lx - half):x1 - (lx - half)], x0, y0)
        P.over(img, border.canvas(t, q), wx - border.margin, wy - border.margin)
        arrow = P.cursor(k, 1 - P.CURSOR_PRESS * q)
        P.over(img, arrow, int(cx * k - P.CURSOR_TIP * k), int(cy * k - P.CURSOR_TIP * k))
        frame = Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8))
        if still is None and len(presses) >= 2 and t >= presses[1] + 0.3:
            still = frame
        frames.append(frame)
    if a.still and still is not None:
        still.save(a.still)
    # GIF 는 폭 GIF_W 로 줄이고 두 장에 한 장만 쓴다. 디더를 끄면 매끈한 그라데이션이 장면마다 흔들리지 않아 파일이 작다
    frames = [f.resize((GIF_W, round(f.height * GIF_W / f.width)), Image.Resampling.LANCZOS) for f in frames[::2]]
    picks = frames[2::max(1, len(frames) // 12)][:12]
    sample = Image.new("RGB", (frames[0].width, frames[0].height * len(picks)))
    for j, f in enumerate(picks):
        sample.paste(f, (0, frames[0].height * j))
    palette = sample.quantize(colors=255, method=Image.Quantize.MEDIANCUT)
    pal = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    pal[0].save(a.out, save_all=True, append_images=pal[1:], duration=int(2000 / FPS), loop=0, optimize=True)
    print(a.out, len(frames), "frames", Path(a.out).stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
