"""Android 화면 글자를 macOS Vision OCR 로 읽고, 화면이 그대로면 다시 읽지 않는다.

uiautomator 로 접근성 트리를 읽는 데는 실기에서 2.30초가 들었다(덤프 전에 1초 idle 대기,
AOSP DumpCommand.java). 연속 화면의 최신 프레임을 Vision(정확 인식)으로 읽으면 591×1280 화면이
0.1초 안팎이다. 다만 OCR 은 보이는 글자만 알고 역할·비밀번호 여부·가림을 모르므로, 확실한 경우에만
OCR 결과를 쓰고 나머지는 부른 쪽이 uiautomator 로 넘어가게 한다(locate 의 상태값).
근거와 측정: docs/PERFORMANCE_RESEARCH.md 6.4절.
"""
from __future__ import annotations

import io
import os
import threading
import time
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from fast_device_use import ocr

MIN_CONF = float(os.environ.get("FAST_DEVICE_USE_OCR_MIN_CONF", "0.5"))
# 바뀐 영역만 다시 읽기. 바뀐 줄이 화면 높이의 이 비율보다 넓으면 전체를 다시 읽는다.
PARTIAL = os.environ.get("FAST_DEVICE_USE_OCR_PARTIAL", "1") != "0"
PARTIAL_MAX = 0.5
DIFF_LEVEL = 12   # 1/4 축소 흑백에서 이만큼 넘게 바뀐 칸을 바뀐 것으로 본다
BAND_PAD = 24     # 바뀐 띠 위아래 여유(이미지 픽셀)


def norm(s: str) -> str:
    return "".join(s.split()).casefold()


@dataclass
class Reading:
    items: list[dict]
    how: str            # "full" | "partial" | "cached"
    ms: float
    band: tuple[int, int] | None = None


@dataclass
class _Entry:
    ident: tuple
    gray: np.ndarray
    items: list[dict]
    size: tuple[int, int]
    extra: dict = field(default_factory=dict)   # 같은 프레임에 붙여 둘 결과(uiautomator 등)


_CACHE: dict[object, _Entry] = {}
_LOCK = threading.Lock()


def frame_ident(frame) -> tuple:
    return (frame.mono, frame.size, len(frame.png))


def _overlaps(box, y0: int, y1: int) -> bool:
    return box[1] < y1 and box[3] > y0


def changed_band(prev: np.ndarray, cur: np.ndarray) -> tuple[int, int] | None:
    """1/4 축소 흑백 두 장에서 바뀐 줄의 위아래(이미지 픽셀). 바뀐 것이 없으면 None."""
    if prev.shape != cur.shape:
        return (0, cur.shape[0] * 4)
    rows = np.nonzero((np.abs(cur.astype(np.int16) - prev.astype(np.int16)) > DIFF_LEVEL).any(axis=1))[0]
    if rows.size == 0:
        return None
    return (int(rows[0]) * 4, int(rows[-1] + 1) * 4)


def _read_band(png: bytes, y0: int, y1: int) -> list[dict]:
    part = io.BytesIO()
    with Image.open(io.BytesIO(png)) as im:
        im.crop((0, y0, im.width, y1)).save(part, "PNG", compress_level=1)
    out = []
    for it in ocr.read_text(part.getvalue(), words=True):
        x0, b0, x1, b1 = it["box"]
        ws = [{**wd, "box": [wd["box"][0], wd["box"][1] + y0, wd["box"][2], wd["box"][3] + y0]} for wd in it.get("words", [])]
        out.append({**it, "box": [x0, b0 + y0, x1, b1 + y0], "words": ws})
    return out


def read(key, frame, *, partial: bool | None = None) -> Reading:
    """frame(png 바이트와 1/4 흑백이 있는 Frame) 의 글자 줄. 같은 프레임이면 다시 읽지 않는다.

    partial: 지난 프레임과 바뀐 띠만 다시 읽는다. 띠에 걸친 지난 줄은 버리고, 띠를 그 줄까지 넓힌다.
    """
    partial = PARTIAL if partial is None else partial
    t0 = time.perf_counter()
    ident = frame_ident(frame)
    with _LOCK:
        prev = _CACHE.get(key)
    if prev and prev.ident == ident:
        return Reading(prev.items, "cached", (time.perf_counter() - t0) * 1000)
    how, band = "full", None
    band0 = changed_band(prev.gray, frame.gray) if prev and prev.size == frame.size else (0, 0)
    h = frame.size[1]
    if prev and band0 is None:
        items, how = prev.items, "cached"
    elif partial and prev and prev.size == frame.size and band0[1] - band0[0] <= h * PARTIAL_MAX:
        y0, y1 = max(0, band0[0] - BAND_PAD), min(h, band0[1] + BAND_PAD)
        # 띠에 걸친 줄이 잘리지 않게 그 줄까지 넓힌다(넓힌 뒤 다시 걸치는 줄이 없을 때까지).
        grown = True
        while grown:
            grown = False
            for it in prev.items:
                b = it["box"]
                if _overlaps(b, y0, y1) and (b[1] < y0 or b[3] > y1):
                    y0, y1 = min(y0, max(0, b[1] - 4)), max(y1, min(h, b[3] + 4))
                    grown = True
        kept = [it for it in prev.items if not _overlaps(it["box"], y0, y1)]
        items = kept + _read_band(frame.png, y0, y1)
        items.sort(key=lambda it: (it["box"][1], it["box"][0]))
        how, band = "partial", (y0, y1)
    else:
        items = ocr.read_text(frame.png, words=True)
    with _LOCK:
        _CACHE[key] = _Entry(ident, frame.gray, items, frame.size)
    return Reading(items, how, (time.perf_counter() - t0) * 1000, band)


def extra(key, frame) -> dict:
    """같은 프레임에 붙여 둘 결과 자리(uiautomator 결과 등). 프레임이 바뀌면 새 빈 자리다."""
    with _LOCK:
        e = _CACHE.get(key)
        if e is None or e.ident != frame_ident(frame):
            return {}
        return e.extra


def forget(key=None) -> None:
    with _LOCK:
        if key is None:
            _CACHE.clear()
        else:
            _CACHE.pop(key, None)


def _occurrences(item: dict, n: str) -> list[dict]:
    """줄 안에서 n 이 나오는 자리마다 {box, exact}. 상자는 그 글자가 걸친 단어들의 상자를 합친 것이다."""
    text = item["text"]
    chars, raw = [], []
    for i, ch in enumerate(text):
        if ch.isspace():
            continue
        for c in ch.casefold():
            chars.append(c)
            raw.append(i)
    hay = "".join(chars)
    out, k = [], hay.find(n)
    while k >= 0:
        r0, r1 = raw[k], raw[k + len(n) - 1]
        ws = [wd for wd in item.get("words") or [] if wd["start"] <= r1 and wd["start"] + len(wd["text"]) > r0]
        if ws:
            box = [min(wd["box"][0] for wd in ws), min(wd["box"][1] for wd in ws),
                   max(wd["box"][2] for wd in ws), max(wd["box"][3] for wd in ws)]
        else:
            box = list(item["box"])
        out.append({"text": text, "conf": item.get("conf", 1.0), "box": box, "line_box": item["box"],
                    "exact": len(n) == len(hay)})
        k = hay.find(n, k + 1)
    return out


DIM_RATIO = 0.8   # 대화상자 뒤 막(Material 기본 32% → 밝기 0.68배)보다 밝은 쪽에 둔다. 6.4절


def dimmed(gray: np.ndarray | None, box, png: bytes | None = None) -> bool:
    """글자 상자 안에서 가장 밝은 값이 화면에서 가장 밝은 값의 DIM_RATIO 배보다 어두우면 True.

    대화상자 뒤를 어둡게 덮는 막 아래 글자는 OCR 로 또렷이 읽히지만, 누르면 대화상자가 닫힌다.
    상자 안은 원래 해상도(png)로 본다. 1/4 축소본에서는 색 버튼 위의 흰 글자 획이 바탕과 섞여 어둡게 보인다.
    png 가 없으면 둘 다 1/4 축소 흑백(gray)으로 잰다. 다크 모드의 흐린 글자도 여기 걸리며,
    그때는 uiautomator 로 넘어간다(느리지만 안전).
    """
    if gray is None or gray.size == 0:
        return False
    ref = float(gray.max())
    x0, y0, x1, y1 = (int(v) for v in box)
    if png is not None:
        # 기준값도 같은 해상도로 잰다. 1/4 축소본에서는 어두운 화면의 밝은 글자 획이 바탕과 섞여 기준이 낮아진다
        # (확인용 장면 「다크 모드 32% 막」에서 잘못 누름 1건으로 드러남, 6.4절).
        with Image.open(io.BytesIO(png)) as im:
            full = np.asarray(im.convert("L"))
        ref = float(full.max())   # 백분위로 잡으면 밝은 글자가 화소의 0.5% 도 안 되는 어두운 화면에서 기준이 낮아진다
        part = full[y0:max(y0 + 1, y1), x0:max(x0 + 1, x1)]
    else:
        part = gray[y0 // 4:max(y0 // 4 + 1, (y1 - 1) // 4 + 1), x0 // 4:max(x0 // 4 + 1, (x1 - 1) // 4 + 1)]
    if part.size == 0:
        return False
    return ref > 0 and float(np.percentile(part, 98)) < ref * DIM_RATIO


MIN_CONTRAST = float(os.environ.get("FAST_DEVICE_USE_OCR_MIN_CONTRAST", "3.0"))


def _luminance(rgb: np.ndarray) -> float:
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return float(c @ np.array([0.2126, 0.7152, 0.0722]))


def contrast(rgb: np.ndarray | None, box) -> float | None:
    """글자 상자 안 획과 바탕의 WCAG 대비비(1~21). 바탕은 상자 화소의 중앙값, 획은 바탕에서 가장 먼 3% 화소의 평균이다."""
    if rgb is None:
        return None
    x0, y0, x1, y1 = (int(v) for v in box)
    p = rgb[max(0, y0):max(y0 + 1, y1), max(0, x0):max(x0 + 1, x1)].reshape(-1, 3).astype(np.float32)
    if p.shape[0] < 4:
        return None
    bg = np.median(p, axis=0)
    d = np.linalg.norm(p - bg, axis=1)
    fg = p[d >= np.percentile(d, 97)].mean(axis=0)
    a, b = _luminance(bg), _luminance(fg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def faded(rgb: np.ndarray | None, box) -> bool:
    """획과 바탕의 대비비가 MIN_CONTRAST(3:1) 보다 낮으면 True.

    반투명 막(흰색·검은색·색)은 획과 바탕을 같은 색 쪽으로 섞어 대비를 줄이고, 흐림은 획 끝을 바탕과 섞는다.
    3:1 은 WCAG 2.2 가 큰 글자(1.4.3)와 UI 부품(1.4.11)에 요구하는 최소 대비다. 이보다 흐린 글자는
    막 뒤에 있거나 원래 흐린 안내문(입력란 힌트 등)이므로 OCR 로 누르지 않고 uiautomator 로 넘긴다.
    화면의 다른 글자와 비교하지 않는다. 화면 전체가 막에 덮이면 비교할 기준 글자가 없다(6.4절).
    """
    r = contrast(rgb, box)
    return r is not None and r < MIN_CONTRAST


REPEAT_DIFF = 6.0   # 같은 그림으로 보는 평균 밝기 차(0~255)


def repeated(gray: np.ndarray | None, box, slack: int = 2) -> bool:
    """고른 글자와 똑같이 그려진 조각이 같은 열의 다른 높이에 또 있으면 True(1/4 축소 흑백에서 본다).

    Vision 은 같은 버튼이 여러 번 있을 때 하나를 빠뜨리기도 한다(합성 화면 「같은 버튼 두 개」).
    그러면 후보가 하나로 보여도 실제로는 모호하다. 목록의 반복 버튼은 같은 x 에 같은 그림으로 그려지므로
    그 열만 위아래로 훑는다. 글자 획이 거의 없는 조각(표준편차 < 8)은 비교하지 않는다.
    """
    if gray is None or gray.size == 0:
        return False
    x0, y0, x1, y1 = (int(v) // 4 for v in box)
    x1, y1 = max(x1, x0 + 2), max(y1, y0 + 2)
    tpl = gray[y0:y1, x0:x1].astype(np.float32)
    if tpl.size == 0 or tpl.std() < 8:
        return False
    th, tw = tpl.shape
    H, W = gray.shape
    for dx in range(-slack, slack + 1):
        xa = x0 + dx
        if xa < 0 or xa + tw > W:
            continue
        strip = gray[:, xa:xa + tw].astype(np.float32)
        win = np.lib.stride_tricks.sliding_window_view(strip, (th, tw))[:, 0]
        diff = np.abs(win - tpl).mean(axis=(1, 2))
        far = np.abs(np.arange(diff.size) - y0) >= th   # 자기 자리와 겹치지 않는 높이만
        if (diff[far] < REPEAT_DIFF).any():
            return True
    return False


def locate(items: list[dict], needle: str, min_conf: float = MIN_CONF,
           gray: np.ndarray | None = None, png: bytes | None = None) -> tuple[str, dict | None, list[dict]]:
    """needle 이 나오는 자리를 찾는다. (상태, 고른 자리, 후보들)

    상태: "unique"(한 자리, 신뢰도 충분, 어둡게 덮이지 않음) / "none" / "ambiguous"(두 자리 이상) /
    "low_conf" / "dimmed"(어둡게 덮임) / "faded"(대비 3:1 미만, 막·흐림 뒤) / "repeated"(같은 그림이 또 있음). unique 가 아니면 부른 쪽은 uiautomator 로 넘어간다.
    같은 글자가 버튼과 문장에 함께 있으면("보내기" 와 "보내기 버튼을 눌러 주세요") 어느 쪽인지 모르므로 넘긴다.
    """
    n = norm(needle)
    if not n:
        return "none", None, []
    cands = [oc for it in items for oc in _occurrences(it, n)]
    if not cands:
        return "none", None, []
    if len(cands) > 1:
        return "ambiguous", None, cands
    c = cands[0]
    if c["conf"] < min_conf:
        return "low_conf", None, cands
    if dimmed(gray, c["box"], png):
        return "dimmed", None, cands
    if png is not None:
        with Image.open(io.BytesIO(png)) as im:
            rgb = np.asarray(im.convert("RGB"))
        if faded(rgb, c["box"]):
            return "faded", None, cands
    if repeated(gray, c["box"]):
        return "repeated", None, cands
    return "unique", c, cands


def count(items: list[dict], needle: str, min_conf: float = MIN_CONF) -> int:
    """needle 이 보이는 횟수(신뢰도가 낮은 줄은 세지 않는다). 입력 확인에 쓴다."""
    n = norm(needle)
    return sum(len(_occurrences(it, n)) for it in items if n and it.get("conf", 1.0) >= min_conf)
