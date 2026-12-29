"""각 GIF 맨 앞에 완성된 마지막 장면을 잠깐 넣는다.

첫 프레임은 아직 아무것도 나타나기 전이라, 불러오는 중이거나 재생이 멈춘 README 에서는 빈 그림으로 보인다.
"""
import sys
from pathlib import Path

from PIL import Image, ImageSequence

HOLD_MS = 2500

for path in Path(sys.argv[1]).rglob("*.gif"):
    with Image.open(path) as im:
        frames, durations = [], []
        for frame in ImageSequence.Iterator(im):
            frames.append(frame.convert("RGB"))
            durations.append(frame.info.get("duration", 100))
    if durations[0] == HOLD_MS:  # 이미 넣었다
        continue
    frames, durations = [frames[-1], *frames], [HOLD_MS, *durations]
    # 모든 프레임이 팔레트 하나를 써야 프레임 사이 차이만 저장돼 파일이 커지지 않는다.
    palette = frames[0].quantize(colors=255, dither=Image.Dither.NONE)
    frames = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
