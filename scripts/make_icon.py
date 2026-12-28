"""assets/icon-art.png(투명 배경 3D 그림) → README 용 assets/icon.png 와 macOS 앱 아이콘(icon.icns).

  uv run python scripts/make_icon.py
"""
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SIZE, MARGIN, RADIUS, ART = 1024, 100, 186, 720


def compose() -> Image.Image:
    art = Image.open(ROOT / "assets" / "icon-art.png").convert("RGBA")
    art = art.crop(art.getchannel("A").point(lambda a: 255 if a > 24 else 0).getbbox())
    art.thumbnail((ART, ART), Image.LANCZOS)
    plate = Image.linear_gradient("L").resize((SIZE, SIZE))
    base = Image.composite(Image.new("RGBA", (SIZE, SIZE), "#d9eaff"), Image.new("RGBA", (SIZE, SIZE), "#ffffff"), plate)
    mask = Image.new("L", (SIZE * 4, SIZE * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle([MARGIN * 4, MARGIN * 4, (SIZE - MARGIN) * 4, (SIZE - MARGIN) * 4],
                                           RADIUS * 4, fill=255)
    icon = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    icon.paste(base, mask=mask.resize((SIZE, SIZE), Image.LANCZOS))
    icon.alpha_composite(art, ((SIZE - art.width) // 2, (SIZE - art.height) // 2))
    return icon


def main() -> None:
    icon = compose()
    icon.save(ROOT / "assets" / "icon.png", optimize=True)
    tauri = ROOT / "app" / "src-tauri" / "icons"
    icon.resize((512, 512), Image.LANCZOS).save(tauri / "icon.png", optimize=True)
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "icon.iconset"
        iconset.mkdir()
        for s in (16, 32, 128, 256, 512):
            icon.resize((s, s), Image.LANCZOS).save(iconset / f"icon_{s}x{s}.png")
            icon.resize((s * 2, s * 2), Image.LANCZOS).save(iconset / f"icon_{s}x{s}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(tauri / "icon.icns")], check=True)


if __name__ == "__main__":
    main()
