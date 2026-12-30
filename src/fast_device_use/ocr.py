"""macOS Vision 으로 스크린샷 속 글자와 위치를 읽는다(기기 안 처리, 권한 불필요)."""
from __future__ import annotations

import sys

def read_text(png: str | bytes, languages=("ko-KR", "en-US"), fast: bool = False, words: bool = False) -> list[dict]:
    """[{text, conf, box:[x0,y0,x1,y1] (이미지 픽셀, 왼쪽 위 원점)}]

    words=True 면 줄마다 띄어쓰기 단위 상자 "words": [{text, start, box}] 를 붙인다. Vision 은 떨어진 두 요소
    ("사진.jpg" 와 "삭제" 버튼)를 한 줄로 묶기도 하므로, 줄 가운데가 아니라 찾는 글자의 상자를 써야 한다.
    """
    if sys.platform != "darwin":
        raise RuntimeError("화면 글자(OCR)로 대상 찾기는 macOS 에서만 됩니다. 좌표를 쓰십시오.")
    import Quartz
    import Vision
    from Foundation import NSURL, NSData

    if isinstance(png, bytes):
        src = Quartz.CGImageSourceCreateWithData(NSData.dataWithBytes_length_(png, len(png)), None)
    else:
        src = Quartz.CGImageSourceCreateWithURL(NSURL.fileURLWithPath_(png), None)
    if src is None:
        return []
    img = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)
    w, h = Quartz.CGImageGetWidth(img), Quartz.CGImageGetHeight(img)
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelFast if fast
                             else Vision.VNRequestTextRecognitionLevelAccurate)
    req.setRecognitionLanguages_(list(languages))
    req.setUsesLanguageCorrection_(not fast)
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(img, None)
    ok, _err = handler.performRequests_error_([req], None)
    out = []
    for obs in (req.results() or []):
        cand = obs.topCandidates_(1)
        if not cand:
            continue
        bb = obs.boundingBox()  # 정규화, 왼쪽 아래 원점
        x0 = bb.origin.x * w
        y0 = (1 - bb.origin.y - bb.size.height) * h
        item = {"text": str(cand[0].string()), "conf": round(float(cand[0].confidence()), 2),
                "box": [round(x0), round(y0), round(x0 + bb.size.width * w), round(y0 + bb.size.height * h)]}
        if words:
            item["words"] = _word_boxes(cand[0], item["text"], w, h)
        out.append(item)
    return out


def _word_boxes(cand, text: str, w: int, h: int) -> list[dict]:
    import re
    out = []
    for m in re.finditer(r"\S+", text):
        # NSRange 는 UTF-16 단위다
        loc = len(text[:m.start()].encode("utf-16-le")) // 2
        n = len(m.group().encode("utf-16-le")) // 2
        rect, _err = cand.boundingBoxForRange_error_((loc, n), None)
        if rect is None:
            continue
        bb = rect.boundingBox()
        x0 = bb.origin.x * w
        y0 = (1 - bb.origin.y - bb.size.height) * h
        out.append({"text": m.group(), "start": m.start(),
                    "box": [round(x0), round(y0), round(x0 + bb.size.width * w), round(y0 + bb.size.height * h)]})
    return out


def find_text(items: list[dict], needle: str) -> dict | None:
    """대소문자·공백 무시 부분 일치. 가장 짧은(가장 정확한) 줄을 고른다."""
    n = needle.replace(" ", "").lower()
    hits = [it for it in items if n in it["text"].replace(" ", "").lower()]
    return min(hits, key=lambda it: len(it["text"])) if hits else None
