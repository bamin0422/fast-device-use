"""조작 효과 미리보기 GIF 를 만든다(화면에 아무것도 띄우지 않는다). 바탕은 가짜 창이다.

  uv run python scripts/fx_preview.py out.gif [--look icon|glint] [--reduce-motion] [--zoom 1.6]

Windows·Linux 표시 창과 같은 그림(fx_paint)을 쓴다. macOS 는 scu_fx.swift 가 같은 색·시간으로 그린다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fast_device_use import fx_paint as P  # noqa: E402

W, H = 720, 440
WIN = (110, 70, 500, 300)  # 가짜 창 x, y, 폭, 높이
FPS = 30
BUTTON = (470, 320)
FIELD = (250, 320)
# (시각, 자리) - 커서는 220ms 동안 미끄러져 가고, 닿으면 고리가 퍼진다
SCRIPT = [(0.25, FIELD), (1.45, BUTTON), (2.55, (360, 215))]
GLIDE = 0.22
DURATION = 3.6


def backdrop(k: float) -> np.ndarray:
    """가짜 바탕화면과 창(글자 없는 회색 막대만)."""
    w, h = int(W * k), int(H * k)
    img = Image.new("RGB", (w, h))
    top, bot = np.array([40, 46, 62]), np.array([24, 27, 38])
    grad = (top + (bot - top) * np.linspace(0, 1, h)[:, None]).astype(np.uint8)
    img.paste(Image.fromarray(np.repeat(grad[:, None, :], w, axis=1)))
    d = ImageDraw.Draw(img)
    x, y, ww, wh = (int(v * k) for v in WIN)
    r = int(8 * k)
    d.rounded_rectangle((x, y, x + ww, y + wh), r, fill=(250, 250, 252))
    d.rounded_rectangle((x, y, x + ww, y + int(30 * k)), r, fill=(236, 238, 242))
    d.rectangle((x, y + int(22 * k), x + ww, y + int(30 * k)), fill=(236, 238, 242))
    for i, c in enumerate([(200, 204, 212)] * 3):  # 창 단추는 회색(GIF 팔레트를 효과 색에 쓴다)
        cx = x + int((16 + i * 18) * k)
        d.ellipse((cx - 5 * k, y + 10 * k, cx + 5 * k, y + 20 * k), fill=c)
    for i, frac in enumerate([0.7, 0.55, 0.8, 0.4]):
        yy = y + int((60 + i * 30) * k)
        d.rounded_rectangle((x + 24 * k, yy, x + 24 * k + (ww - 48 * k) * frac, yy + 12 * k), 6 * k,
                            fill=(226, 229, 235))
    bx, by = BUTTON
    d.rounded_rectangle(((bx - 60) * k, (by - 18) * k, (bx + 60) * k, (by + 18) * k), 10 * k, fill=(29, 110, 123))
    d.rounded_rectangle(((bx - 30) * k, (by - 4) * k, (bx + 30) * k, (by + 4) * k), 4 * k, fill=(170, 214, 222))
    fx_, fy = FIELD
    d.rounded_rectangle(((fx_ - 120) * k, (fy - 16) * k, (fx_ + 120) * k, (fy + 16) * k), 8 * k,
                        fill=(255, 255, 255), outline=(210, 214, 222), width=max(1, int(k)))
    return np.asarray(img, dtype=np.float32) / 255


def cursor_at(t: float, start=(640, 400)) -> tuple[float, float] | None:
    pos = start
    for at, pt in SCRIPT:
        if t < at:
            break
        p = min((t - at) / GLIDE, 1.0)
        e = p * p * (3 - 2 * p)  # easeInOut
        cur = (pos[0] + (pt[0] - pos[0]) * e, pos[1] + (pt[1] - pos[1]) * e)
        if p < 1:
            return cur
        pos = pt
    return pos if t >= SCRIPT[0][0] else None


def moving(t: float) -> bool:
    return any(at <= t < at + GLIDE for at, _ in SCRIPT)


def heading(t: float):
    """(움직이는 방향 dx, dy, 곡선 세기 0~1). 닿은 뒤 LINES_FADE 동안 옅어진다."""
    prev = (640, 400)
    best = None
    for at, pt in SCRIPT:
        if at <= t < at + GLIDE + P.LINES_FADE:
            p = min((t - at) / GLIDE, 1.0)
            strength = min(1.0, p / 0.25) if t < at + GLIDE else 1 - (t - at - GLIDE) / P.LINES_FADE
            best = (pt[0] - prev[0], pt[1] - prev[1], max(0.0, strength))
        prev = pt
    return best


def camera(t: float) -> tuple[float, float]:
    """장면이 따라가는 자리. 커서가 미끄러지는 동안 다음 누를 자리로 부드럽게 옮겨 간다."""
    c = SCRIPT[0][1]
    for at, pt in SCRIPT:
        if t < at:
            break
        p = min((t - at) / (GLIDE + 0.15), 1.0)
        e = p * p * (3 - 2 * p)
        c = (c[0] + (pt[0] - c[0]) * e, c[1] + (pt[1] - c[1]) * e)
    return c


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--look", choices=P.LOOKS, default=P.DEFAULT_LOOK)
    ap.add_argument("--reduce-motion", action="store_true")
    ap.add_argument("--zoom", type=float, default=1.6, help="따라가는 장면의 배율(이 배율로 직접 그린다)")
    ap.add_argument("--fps", type=int, default=FPS)
    ap.add_argument("--still", help="두 번째 누름 0.2초 뒤 장면을 PNG 로도 저장한다")
    a = ap.parse_args()
    k = a.zoom
    base = backdrop(k)
    x, y, ww, wh = WIN
    glow = P.Glow(int(ww * k), int(wh * k), radius=8, k=k, reduce_motion=a.reduce_motion, seed=7)
    arrow = P.cursor(k)
    ripples = [(at + GLIDE, pt, P.Ripple(k, a.look, a.reduce_motion, seed=i)) for i, (at, pt) in enumerate(SCRIPT)]
    vw, vh = W / k, H / k  # 장면이 보여 주는 범위(pt)
    frames = []
    still = None
    for i in range(int(DURATION * a.fps)):
        t = i / a.fps
        img = base.copy()
        fade = min(t / 0.2, 1.0) if t < 3.2 else max(0.0, 1 - (t - 3.2) / 0.35)  # 켜질 때·꺼질 때
        P.over(img, glow.canvas(t, fade), int(x * k) - glow.margin, int(y * k) - glow.margin)
        for at, (px, py), rp in ripples:
            frame = rp.render(t - at)
            if frame is not None:
                n = rp.size()
                P.over(img, frame, int(px * k) - n // 2, int(py * k) - n // 2)
        c = cursor_at(t)
        hd = heading(t)
        if not a.reduce_motion and c is not None and hd is not None and hd[2] > 0.02 and t < 3.3:
            lines, ox, oy = P.motion_lines(k, hd[0], hd[1], hd[2])
            P.over(img, lines, int(c[0] * k + ox), int(c[1] * k + oy))
        if c is not None and t < 3.3:
            P.over(img, arrow, int(c[0] * k - P.CURSOR_TIP * k), int(c[1] * k - P.CURSOR_TIP * k))
        cx, cy = camera(t)
        x0 = int(round(min(max(cx - vw / 2 + 20, 0), W - vw) * k))  # 커서가 오른쪽 아래에 있으므로 조금 비킨다
        y0 = int(round(min(max(cy - vh / 2 + 15, 0), H - vh) * k))
        view = np.clip(img[y0:y0 + H, x0:x0 + W], 0, 1)
        out = Image.fromarray((view * 255 + 0.5).astype(np.uint8))
        if still is None and t >= SCRIPT[1][0] + GLIDE + 0.2:
            still = out
        frames.append(out)
    if a.still and still is not None:
        still.save(a.still)
    # 한 팔레트를 모든 장면에 쓴다(장면마다 팔레트가 바뀌면 색이 깜박인다)
    picks = frames[3::max(1, len(frames) // 10)][:10]
    sample = Image.new("RGB", (frames[0].width, frames[0].height * len(picks)))
    for j, f in enumerate(picks):
        sample.paste(f, (0, frames[0].height * j))
    palette = sample.quantize(colors=255, method=Image.Quantize.MEDIANCUT)
    pal = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    pal[0].save(a.out, save_all=True, append_images=pal[1:], duration=int(1000 / a.fps), loop=0, optimize=True)
    print(a.out, len(frames), "frames", Path(a.out).stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
