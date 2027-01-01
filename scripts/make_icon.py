"""assets/icon-art.png(정사각형 손그림) → README 용 assets/icon.png.

그림을 둥근 모서리 판 크기로 줄여 그대로 판으로 씁니다. 그림 오른쪽 아래의 생성 AI 표시는 둥근 모서리 안쪽에 남습니다.

  uv run python scripts/make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[1]
SIZE, MARGIN, RADIUS = 1024, 100, 186


def compose() -> Image.Image:
    plate = SIZE - 2 * MARGIN
    art = Image.open(ROOT / "assets" / "icon-art.png").convert("RGBA").resize((plate, plate), Image.LANCZOS)
    mask = Image.new("L", (SIZE * 4, SIZE * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle([MARGIN * 4, MARGIN * 4, (SIZE - MARGIN) * 4, (SIZE - MARGIN) * 4],
                                           RADIUS * 4, fill=255)
    full = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    full.paste(art, (MARGIN, MARGIN))
    icon = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    icon.paste(full, mask=mask.resize((SIZE, SIZE), Image.LANCZOS))
    return icon


def main() -> None:
    icon = compose()
    # 색 단계를 채널당 5비트로 줄여 용량을 줄입니다. 256색 팔레트로 줄이면 옅은 AI 표시가 사라지므로 쓰지 않습니다.
    alpha = icon.getchannel("A")
    icon = ImageOps.posterize(icon.convert("RGB"), 5).convert("RGBA")
    icon.putalpha(alpha)
    icon.save(ROOT / "assets" / "icon.png", optimize=True)


if __name__ == "__main__":
    main()
