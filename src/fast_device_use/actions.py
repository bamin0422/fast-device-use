"""조작 실행기.

동작 하나는 dict 하나다. 여러 개를 한 번에 넘기면 중간 관찰 없이 차례로 실행한다(판단 생략·묶어 실행).

  {"click": {"x": 520, "y": 96}}                     # 마지막 observe 이미지 픽셀
  {"click": {"element": "검색", "role": "AXTextField"}} # 접근성 트리로 찾기(화면 안 보냄)
  {"click": {"text": "로그인 없이"}}                    # 화면 글자(OCR)로 찾기
  {"type": {"text": "검색어", "expect_title": "DuckDuckGo"}}
  {"type": {"text": "안녕하세요", "confirm_target": "개발팀 방"}}  # 메신저류는 필수
  {"key": "return"}  /  {"key": {"key": "l", "modifiers": ["cmd"]}}
  {"scroll": {"direction": "down", "amount": 3}}
  {"wait": 0.5}
  {"wait_for": {"text": "결과", "timeout": 8}}
  {"wait_title": {"contains": "검색어", "timeout": 8}}
"""
from __future__ import annotations

import io
import json
import os
import sys
import threading
import time

from PIL import Image

from fast_device_use import driver, fx, ocr, relay, safety, screen_text
from fast_device_use.observe import OBSERVER, capture, window_to_screen

LOG = safety.STATE / "actions.jsonl"


class ActionError(RuntimeError):
    pass


# ---- 대상 창 ------------------------------------------------------------------

TARGET_KEYS = {"app", "pid", "window_id", "title_contains"}


def resolve_window(target: dict | None) -> dict:
    """대상 창 하나를 고른다. 지정한 것과 다른 창으로 넘어가지 않고, 모호하면 실패한다.

    Android 기기의 pid 는 0, window_id 는 음수다. 값의 참·거짓이 아니라 지정했는지로 판단한다.
    """
    target = {k: v for k, v in (target or {}).items() if v is not None and v != ""}
    if set(target) - TARGET_KEYS:
        raise ActionError(f"모르는 대상 지정입니다: {sorted(set(target) - TARGET_KEYS)}")

    def matches(w: dict) -> bool:
        return (("window_id" not in target or w["window_id"] == target["window_id"])
                and ("pid" not in target or w["pid"] == target["pid"])
                and ("app" not in target or target["app"].lower() in w["app_name"].lower()
                     or target["app"].lower() in (w.get("app_alias") or "").lower())  # macOS 영어 이름(System Settings)
                and ("title_contains" not in target or target["title_contains"] in (w.get("title") or "")))

    if "window_id" in target:  # 콕 집은 창: 없으면 다른 창으로 대신하지 않는다
        wins = [w for w in driver.list_windows(on_screen_only=False, devices=target["window_id"] < 0) if matches(w)]
        if len(wins) != 1:
            raise ActionError(f"창을 찾지 못했습니다: {target}")
        return wins[0]
    wins = driver.list_windows(app=target["app"]) if "app" in target else driver.list_windows()
    wins = [w for w in wins if matches(w) and w.get("z_index") is not None and driver.is_app_window(w)]
    if not wins:
        raise ActionError(f"화면에 보이는 대상 창이 없습니다: {target}")
    phones = [w for w in wins if w.get("serial")]
    if phones and (not target or len(wins) > 1):
        raise ActionError("Android·iPhone 기기가 연결되어 있어 대상이 모호합니다. list_targets 의 window_id(또는 app)를 지정하십시오: "
                          + ", ".join(f"{w['serial']}={w['window_id']}" for w in phones))
    return min(wins, key=lambda w: w["z_index"])


def current_title(win: dict) -> str:
    if win.get("serial"):
        return win.get("title") or ""
    return driver.window_title(win["window_id"])


# ---- 요소 찾기 ----------------------------------------------------------------

def _label(el: dict) -> str:
    return " ".join(str(el.get(k) or "") for k in ("label", "title", "value", "description", "placeholder"))


def find_element(win: dict, name: str, role: str | None = None) -> dict | None:
    _, els, _ = driver.window_elements(win["pid"], win["window_id"], query=name, max_elements=300)
    return match_element(els, name, role)


def match_element(els: list[dict], name: str, role: str | None = None) -> dict | None:
    n = name.replace(" ", "").lower()
    cands = []
    for el in els:
        if role and el.get("role") != role:
            continue
        if el.get("role") in ("AXMenuBar", "AXMenuBarItem", "AXMenuItem", "AXMenu", "AXWindow", "AXWebArea"):
            continue
        fr = el.get("frame") or {}
        if fr.get("w", 0) <= 0 or fr.get("h", 0) <= 0:
            continue
        lab = _label(el).replace(" ", "").lower()
        if n in lab:
            cands.append((len(lab), el))
    return min(cands, key=lambda c: c[0])[1] if cands else None


# (창, 찾는 글자) → 마지막으로 찾은 줄. 같은 대상을 다시 찾을 때 그 자리만 먼저 읽는다.
_LAST_HIT: dict[tuple[int, str], dict] = {}
_HIT_PAD_X = 40


def _find_near(png: bytes, text: str, last: dict) -> dict | None:
    """지난번 자리만 잘라 읽는다. 같은 줄이 그대로 있을 때만 인정하고, 아니면 None(전체를 다시 읽는다)."""
    x0, y0, x1, y1 = last["box"]
    pad_y = y1 - y0
    part = io.BytesIO()
    with Image.open(io.BytesIO(png)) as im:
        left, top = max(0, x0 - _HIT_PAD_X), max(0, y0 - pad_y)
        im.crop((left, top, min(im.width, x1 + _HIT_PAD_X), min(im.height, y1 + pad_y))).save(part, "PNG", compress_level=1)
    hit = ocr.find_text(ocr.read_text(part.getvalue()), text)
    if not hit or hit["text"] != last["text"]:
        return None
    bx0, by0, bx1, by1 = hit["box"]
    return {**hit, "box": [bx0 + left, by0 + top, bx1 + left, by1 + top]}


def find_text_on_screen(win: dict, text: str) -> tuple[float, float] | None:
    # relay 가 마지막 조작 뒤에 받아 둔 PNG 가 있으면 그것을 읽는다(Android 는 캡처 한 번에 0.4초쯤 든다).
    # Mac 스트림 프레임은 JPEG 이라 작은 한글을 놓칠 수 있어 새로 캡처한다.
    f = relay.frame_now(win, png_only=True) or capture(win)
    key = (win.get("window_id"), text)
    last = _LAST_HIT.get(key)
    hit = last and _find_near(f.png, text, last)
    if not hit:
        # 빠른 인식은 25배쯤 빠르지만 한글을 읽지 못한다. 영문·숫자 대상만 먼저 빠르게 보고, 없으면 정확 인식으로 다시 읽는다.
        hit = text.isascii() and ocr.find_text(ocr.read_text(f.png, fast=True), text)
        hit = hit or ocr.find_text(ocr.read_text(f.png), text)
    if not hit:
        _LAST_HIT.pop(key, None)
        return None
    _LAST_HIT[key] = {"text": hit.get("text"), "box": hit["box"]}
    x0, y0, x1, y1 = hit["box"]
    return window_to_screen(f.win, f.scale, (x0 + x1) / 2, (y0 + y1) / 2)


# ---- Android: OCR 먼저, 확실하지 않을 때만 접근성 트리 (기본 끔) ------------------------
# FAST_DEVICE_USE_ANDROID_TEXT=ocr 로 켠다. 기본값에서는 이름·글자 찾기와 wait_for 를 기기 에이전트가 한다(위 run_one).
# 접근성 트리는 기기 에이전트로 실기 약 10ms(0.2.x 의 uiautomator 덤프는 2.30초)라 기본값으로는 OCR 을 쓰지 않는다. 켜면 OCR 이 한 자리를 확실히 찾았을 때만
# 그 자리를 쓰고(screen_text.locate 의 unique), 못 찾음·후보 둘 이상·신뢰도 낮음·어둡게 덮임·대비 3:1 미만·같은 그림 반복이면
# 접근성 트리로 넘어간다. 옅은 막 뒤 글자를 누를 수 있어(합성 확인용 14질의 중 1회) 기본으로 켜지 않는다.
# 근거와 합성 화면 측정: docs/PERFORMANCE_RESEARCH.md 6.4절.

ANDROID_TEXT = os.environ.get("FAST_DEVICE_USE_ANDROID_TEXT", "tree")  # "tree"(기본, 기기 에이전트) | "ocr"
ANDROID_OCR = ANDROID_TEXT == "ocr"


def android_ocr(win: dict) -> bool:
    return bool(win.get("serial")) and win.get("platform") != "ios" and ANDROID_OCR and sys.platform == "darwin"


def _text_key(win: dict) -> tuple:
    return ("android", win.get("window_id"))


def _android_frame(win: dict):
    return relay.frame_now(win, png_only=True) or capture(win)


def _uia_elements(win: dict, f) -> list[dict]:
    """같은 프레임이면 접근성 트리 결과를 다시 쓴다."""
    slot = screen_text.extra(_text_key(win), f)
    if "uia" not in slot:
        _, els, _ = driver.window_elements(win["pid"], win["window_id"], max_elements=300)
        slot["uia"] = els
    return slot["uia"]


def android_find(win: dict, text: str, role: str | None = None) -> tuple[tuple[float, float] | None, dict]:
    """Android 화면에서 text 를 누를 자리. (화면 좌표 또는 None, 정보)"""
    f = _android_frame(win)
    info: dict = {}
    if role is None:  # OCR 은 역할을 모른다
        r = screen_text.read(_text_key(win), f)
        status, hit, cands = screen_text.locate(r.items, text, gray=f.gray, png=f.png)
        info.update(ocr=status, ocr_ms=round(r.ms), ocr_read=r.how)
        if status == "unique":
            x0, y0, x1, y1 = hit["box"]
            info["via"] = "ocr"
            return window_to_screen(f.win, f.scale, (x0 + x1) / 2, (y0 + y1) / 2), info
    t = time.perf_counter()
    el = match_element(_uia_elements(win, f), text, role)
    info.update(via="tree", uia_ms=round((time.perf_counter() - t) * 1000))
    if not el:
        return None, info
    fr = el["frame"]
    info["element"] = {"role": el.get("role"), "label": _label(el).strip()[:60]}
    return (fr["x"] + fr["w"] / 2, fr["y"] + fr["h"] / 2), info


def android_text_visible(win: dict, text: str) -> str | None:
    f = _android_frame(win)
    r = screen_text.read(_text_key(win), f)
    status, _, _ = screen_text.locate(r.items, text, gray=f.gray, png=f.png)
    if status in ("unique", "ambiguous", "repeated"):  # 보이기만 하면 된다(어느 자리인지는 묻지 않는다)
        return "ocr"
    n = text.replace(" ", "").lower()
    els = _uia_elements(win, f)
    return "tree" if any(n in _label(e).replace(" ", "").lower() for e in els) else None


def android_seen(win: dict, text: str):
    """입력 확인용: 화면에 text 가 몇 번 보이는지 센다. since 를 주면 그 뒤에 멈춘 화면을 본다. 못 보면 None."""
    def seen(since: float | None = None) -> int | None:
        r, _ = relay.use(win)
        if r is None:
            return None
        if since is None:
            f = relay.frame_now(win, png_only=True)
        else:
            f, _ = r.settled(since, time.perf_counter(), timeout=1.0)
            f = relay.fit(f, win) if f is not None else None
        if f is None or f.fmt != "png":
            return None
        return screen_text.count(screen_text.read(_text_key(win), f).items, text)
    return seen


# ---- iPhone: 이름 찾기와 글자 인식을 함께 시작 ----------------------------------------------
# 이름이 없는 칸(예: 이름표 없는 검색란)은 /source(실기 0.6~1.0초)를 읽고 실패한 뒤에야 글자 인식을 했다.
# 이제 둘을 함께 시작하고, 글자 인식은 relay 가 받아 둔 최신 화면(JPEG)을 읽는다. 가려진 단추를 누르지 않도록
# Android 와 같은 확인 규칙(screen_text.locate: 어둡게 덮임·대비 부족·낮은 신뢰도면 누르지 않음)을 쓴다.

def _ios_frame(win: dict):
    f = relay.frame_now(win)
    return f if f is not None else capture(win)


def ios_ocr_find(win: dict, text: str) -> tuple[tuple[float, float] | None, dict]:
    """(화면 좌표 또는 None, 정보). 한 자리로 확실할 때만 좌표를 준다."""
    f = _ios_frame(win)
    r = screen_text.read(("ios", win.get("window_id")), f)
    status, hit, cands = screen_text.locate(r.items, text, gray=f.gray, png=f.png)
    info = {"ocr": status, "ocr_ms": round(r.ms), "ocr_read": r.how}
    if status == "unique":
        x0, y0, x1, y1 = hit["box"]
        return window_to_screen(f.win, f.scale, (x0 + x1) / 2, (y0 + y1) / 2), info
    return None, info


def ios_find(win: dict, name: str, role: str | None, fallback_ocr: bool) -> tuple[tuple[float, float] | None, dict, dict | None]:
    """(좌표, 정보, 찾은 요소). 요소를 찾으면 그것을, 못 찾으면 함께 돌린 글자 인식 결과를 쓴다."""
    import concurrent.futures as cf
    pool = cf.ThreadPoolExecutor(max_workers=1)
    fut = pool.submit(ios_ocr_find, win, name) if fallback_ocr else None
    pool.shutdown(wait=False)
    el = find_element(win, name, role)
    if el:
        fr = el["frame"]
        return (fr["x"] + fr["w"] / 2, fr["y"] + fr["h"] / 2), {"via": "ax"}, el
    if fut is None:
        return None, {}, None
    try:
        pt, info = fut.result(timeout=20)
    except Exception as e:  # noqa: BLE001 - 글자 인식 실패는 아래 옛 방식으로 넘긴다
        pt, info = None, {"ocr": f"error: {type(e).__name__}"}
    if pt:
        return pt, {**info, "via": "ocr"}, None
    if info.get("ocr") in ("dimmed", "faded", "low_conf"):
        raise ActionError(f"'{name}' 글자가 막·흐림 뒤에 있거나 흐려서(판정 {info['ocr']}) 누르지 않았습니다.")
    if info.get("ocr") in ("ambiguous", "repeated"):  # 0.3.0 과 같은 방식(가장 잘 맞는 줄)으로 고른다
        pt = find_text_on_screen(win, name)
        if pt:
            return pt, {**info, "via": "ocr"}, None
    return None, info, None


def text_visible(win: dict, text: str) -> str | None:
    """접근성 트리 → OCR 순으로 글자가 보이는지 확인한다. 찾은 경로를 돌려준다.

    Android 는 기기 에이전트로 찾는다(wait_for). FAST_DEVICE_USE_ANDROID_TEXT=ocr 이면 OCR → 접근성 트리 순서다.
    """
    if android_ocr(win):
        return android_text_visible(win, text)
    return _ax_visible(win, text) or ("ocr" if find_text_on_screen(win, text) else None)


def _ax_visible(win: dict, text: str) -> str | None:
    try:
        # 있는지만 보므로 첫 요소에서 멈춘다(둘러보는 상한은 전과 같은 1,600개). 큰 웹 문서에서 매번 끝까지 돌지 않는다.
        if getattr(driver, "AX_BATCH", False):
            _, els, _ = driver.window_elements(win["pid"], win["window_id"], query=text, max_elements=1, max_seen=1600)
        else:
            _, els, _ = driver.window_elements(win["pid"], win["window_id"], query=text, max_elements=200)
        n = text.replace(" ", "").lower()
        if any(n in _label(e).replace(" ", "").lower() for e in els
               if e.get("role") not in ("AXMenuItem", "AXMenuBarItem")):
            return "ax"
    except driver.DriverError:
        pass
    return None


# OCR 을 화면이 바뀐 뒤에만 다시 돌린다(FAST_DEVICE_USE_WAIT_OCR_GATE=0 이면 예전처럼 0.25초마다).
# 창 전체 정밀 인식은 가상 머신(vCPU 2개)에서 한 번에 1초 넘게 CPU 를 쓰므로, 바뀌지 않은 화면을 거듭 읽으면 그동안
# 대상 앱(페이지 그리기)과 접근성 트리 확인이 함께 느려진다. 첫 OCR 은 접근성 트리가 먼저 찾을 틈을 조금 둔 뒤 시작한다.
WAIT_OCR_GATE = os.environ.get("FAST_DEVICE_USE_WAIT_OCR_GATE", "1") != "0"
WAIT_OCR_FIRST_S = 0.3   # 첫 OCR 전에 접근성 트리만 보는 시간
WAIT_OCR_MAX_GAP_S = 1.5  # 스트림이 작은 변화를 보내지 않는 경우를 위해, 바뀐 프레임이 없어도 이만큼 지나면 다시 읽는다


class _OcrWatch:
    """Mac wait_for 동안 화면 글자 읽기(OCR)를 따로 돌린다.

    창 전체 캡처와 정밀 인식은 한 번에 몇 초가 걸린다(가상 머신에서 2~6초). 같은 줄에서 돌리면 그동안
    접근성 트리를 다시 보지 못해, 페이지가 이미 떴어도 OCR 이 끝날 때까지 기다린다(Safari 검색 결과 대기 10초 안팎).
    """

    def __init__(self, win: dict, text: str, r=None):
        self.found: str | None = None
        self.passes = 0
        self._relay = r
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(win, text), name="fdu-wait-ocr", daemon=True)
        self._thread.start()

    def _gate(self, seq: int) -> int:
        """다음 OCR 까지 기다린다. 바뀐 프레임이 오거나 WAIT_OCR_MAX_GAP_S 가 지나면 돌아온다."""
        r = self._relay
        if not (WAIT_OCR_GATE and r is not None and r.alive):
            self._stop.wait(0.25)
            return seq
        end = time.monotonic() + WAIT_OCR_MAX_GAP_S
        while not self._stop.is_set() and r.seq == seq and time.monotonic() < end:
            r.wait_change(seq, min(0.2, max(0.0, end - time.monotonic())))
        return r.seq

    def _run(self, win: dict, text: str) -> None:
        r = self._relay
        seq = r.seq if r is not None else -1
        if WAIT_OCR_GATE and self._stop.wait(WAIT_OCR_FIRST_S):
            return
        while not self._stop.is_set():
            try:
                self.passes += 1
                if find_text_on_screen(win, text):
                    self.found = "ocr"
                    return
            except Exception:  # 캡처 실패(창이 닫힘 등)는 다음 차례에 다시 본다
                pass
            seq = self._gate(seq)

    def stop(self) -> None:
        self._stop.set()


# ---- 실행 ----------------------------------------------------------------------

def _log(entry: dict) -> None:
    with LOG.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _guard_typing(win: dict, spec: dict, baseline_title: str) -> None:
    text = spec.get("text", "")
    if spec.get("secret") or safety.looks_secret(text):
        raise ActionError("비밀번호·토큰으로 보이는 입력은 하지 않습니다. 로그인은 사람이 직접 해야 합니다.")
    title = current_title(win)
    # 사고 교훈: 클릭 직후 창 내용이 다른 공간으로 바뀐 채 입력된 적이 있다 → 매번 제목을 다시 본다.
    if spec.get("expect_title") and spec["expect_title"] not in title:
        raise ActionError(f"입력 대상 창 제목이 예상과 다릅니다. 지금: '{title}', 예상: '{spec['expect_title']}'")
    if baseline_title and title and title != baseline_title and not spec.get("allow_title_change"):
        raise ActionError(f"입력 직전에 창 제목이 바뀌었습니다('{baseline_title}' → '{title}'). 입력하지 않았습니다.")
    if safety.is_sensitive(win.get("app_name"), title):
        want = spec.get("confirm_target")
        if not want:
            raise ActionError(f"'{win.get('app_name')}' 은 잘못 보내면 사고가 나는 앱입니다. "
                              f"지금 창 제목은 '{title}' 입니다. 받는 방 이름을 confirm_target 으로 넘겨 확인해야 입력합니다.")
        if want not in title and not find_element(win, want):
            raise ActionError(f"확인한 방 이름 '{want}' 이 지금 화면(창 제목 '{title}')에서 보이지 않아 입력하지 않았습니다.")


WAIT_RECHECK_S = 1.0
WAIT_AX_RECHECK_S = 0.25  # OCR 을 따로 돌릴 때 접근성 트리를 다시 보는 간격
BASELINE_S = 1.5  # relay 를 막 띄웠을 때 조작 전 첫 프레임을 기다리는 상한
FX_GLIDE_MS = int(__import__("os").environ.get("FAST_DEVICE_USE_FX_GLIDE_MS", "220"))
FX_LINGER_S = 1.0  # 조작이 끝난 뒤 창 빛을 남겨 두는 시간(이어지는 act 사이에 깜박이지 않게)
_LAST_FOCUS: list = [None]


def _el_rect(el: dict | None) -> tuple | None:
    if not el or "frame" not in el:
        return None
    fr = el["frame"]
    return (fr["x"], fr["y"], fr["x"] + fr["w"], fr["y"] + fr["h"])


def _win_rect(win: dict) -> tuple:
    b = win.get("bounds") or {}
    x, y = b.get("x", 0), b.get("y", 0)
    return (x, y, x + b.get("width", 0), y + b.get("height", 0))


def _step_text(info: dict, spec: dict) -> str:
    if info.get("via") == "ax":
        return "클릭: " + (info.get("element", {}).get("label") or spec.get("element", ""))[:24]
    if "text" in spec:
        return "클릭: " + str(spec["text"])[:24]
    return "클릭"


def run_one(win: dict, step: dict, baseline_title: str) -> dict:
    safety.checkpoint()
    _fx_alive(win)
    kind = next(iter(step))
    spec = step[kind]
    t0 = time.perf_counter()
    info: dict = {"kind": kind}
    if kind == "click":
        spec = spec if isinstance(spec, dict) else {"text": str(spec)}
        agent_hit = None
        if (win.get("serial") and win.get("platform") != "ios" and ("element" in spec or "text" in spec)
                and not spec.get("role")):
            # 기기 에이전트: 찾기(접근성 트리)와 누르기를 기기 안에서 한 번에. 대상이 나타날 때까지 spec 의 wait 초 기다린다.
            agent_hit = driver.android.click_text(win["serial"], spec.get("element") or spec["text"],
                                                  float(spec.get("wait", 2)), pkg=spec.get("app_package", ""))
            # None 이면 에이전트를 쓸 수 없다(띄우지 못했거나 끊겼다). 아래 화면 트리(dump)·OCR 갈래로 찾는다.
            if agent_hit is not None and not agent_hit.get("ok"):
                if agent_hit.get("error") == "wrong_pkg":
                    raise ActionError(f"앞 화면이 {spec.get('app_package')} 가 아니라 {agent_hit.get('pkg')} 라 누르지 않았습니다.")
                raise ActionError(f"화면에서 '{spec.get('element') or spec['text']}' 을 찾지 못했습니다(에이전트).")
        if agent_hit is not None:
            b = agent_hit["node"]["b"]
            pt = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            info.update(via="agent", element={"role": agent_hit["node"]["cls"].rsplit(".", 1)[-1],
                                              "label": (agent_hit["node"]["text"] or agent_hit["node"]["desc"])[:60]},
                        agent_ms=agent_hit.get("agent_ms"))
        elif android_ocr(win) and ("element" in spec or "text" in spec):
            name = spec.get("element") or spec["text"]
            pt, found = android_find(win, name, spec.get("role"))
            if not pt:
                raise ActionError(f"화면에서 '{name}' 을 찾지 못했습니다(OCR·접근성 트리 모두).")
            info.update(found)
        elif "element" in spec and win.get("platform") == "ios":
            pt, found, el = ios_find(win, spec["element"], spec.get("role"), spec.get("fallback_ocr", True))
            if not pt:
                raise ActionError(f"요소 '{spec['element']}' 을 찾지 못했습니다(접근성 트리·OCR 모두).")
            info.update(found)
            if el:
                info["element"] = {"role": el.get("role"), "label": _label(el).strip()[:60]}
        elif "element" in spec:
            el = find_element(win, spec["element"], spec.get("role"))
            if not el:
                if spec.get("fallback_ocr", True):
                    pt = find_text_on_screen(win, spec["element"])
                    if not pt:
                        raise ActionError(f"요소 '{spec['element']}' 을 찾지 못했습니다(접근성 트리·OCR 모두).")
                    info["via"] = "ocr"
                else:
                    raise ActionError(f"요소 '{spec['element']}' 을 찾지 못했습니다.")
            else:
                fr = el["frame"]
                pt = (fr["x"] + fr["w"] / 2, fr["y"] + fr["h"] / 2)
                info["via"] = "ax"
                info["element"] = {"role": el.get("role"), "label": _label(el).strip()[:60]}
        elif "text" in spec:
            pt = find_text_on_screen(win, spec["text"])
            if not pt:
                raise ActionError(f"화면에서 '{spec['text']}' 글자를 찾지 못했습니다.")
            info["via"] = "ocr"
        else:
            f = OBSERVER.reported or OBSERVER.latest
            if not f or f.win["window_id"] != win["window_id"]:
                f = capture(win)
            pt = window_to_screen(f.win, f.scale, spec["x"], spec["y"])
            info["via"] = "xy"
        info["screen_point"] = [round(pt[0]), round(pt[1])]
        _LAST_FOCUS[0] = _el_rect(el) if info.get("via") == "ax" else (pt[0] - 90, pt[1] - 16, pt[0] + 90, pt[1] + 16)
        if win.get("serial"):  # 폰에는 그리지 않고, 조작 화면(viewer)이 폰 틀에 누른 자리를 보여 준다
            b = win.get("bounds") or {}
            if b.get("width") and b.get("height"):
                fx.phone_mark(win["serial"], active=True, x=(pt[0] - b.get("x", 0)) / b["width"],
                              y=(pt[1] - b.get("y", 0)) / b["height"])
        elif fx.enabled():
            fx.step(_step_text(info, spec))
            fx.move(*pt, ms=FX_GLIDE_MS)
            fx.click(*pt)  # 기다리지 않는다. 도우미가 커서가 닿을 때 고리를 그린다
        if agent_hit is None:
            driver.click_screen_point(win, *pt, count=spec.get("count", 1))
    elif kind == "type":
        spec = spec if isinstance(spec, dict) else {"text": str(spec)}
        _guard_typing(win, spec, baseline_title)
        if fx.enabled() and not win.get("serial"):  # Android 좌표는 기기 화소라 Mac 화면에 그리면 엉뚱한 곳이다
            fx.step("입력: " + safety.redact(spec["text"])[:24])
            fx.focus(*(_LAST_FOCUS[0] or _win_rect(win)))
        seen = android_seen(win, spec["text"]) if android_ocr(win) else None
        if driver.type_text(win, spec["text"], seen=seen) is False:
            info["verified"] = False  # 입력란을 읽을 수 없어(비밀번호란·게임 화면 등) 결과를 확인하지 못했다
        info["text"] = safety.redact(spec["text"])
    elif kind == "key":
        spec = spec if isinstance(spec, dict) else {"key": str(spec)}
        if spec["key"].lower() in ("return", "enter") or spec.get("modifiers"):
            _guard_typing(win, {**spec, "text": ""}, baseline_title)
        driver.press_key(win, spec["key"], spec.get("modifiers"))
        info["key"] = "+".join([*(spec.get("modifiers") or []), spec["key"]])
    elif kind == "scroll":
        driver.scroll(win, spec.get("direction", "down"), int(spec.get("amount", 3)))
    elif kind == "wait":
        time.sleep(float(spec))
    elif kind == "wait_title":
        spec = spec if isinstance(spec, dict) else {"contains": str(spec)}
        deadline = time.monotonic() + float(spec.get("timeout", 8))
        while time.monotonic() < deadline:
            safety.checkpoint()
            _fx_alive(win)
            if spec["contains"] in current_title(win):
                break
            time.sleep(0.1)
        else:
            raise ActionError(f"창 제목에 '{spec['contains']}' 이 {spec.get('timeout', 8)}초 안에 나오지 않았습니다.")
    elif kind == "wait_for":
        spec = spec if isinstance(spec, dict) else {"text": str(spec)}
        deadline = time.monotonic() + float(spec.get("timeout", 8))
        found = None
        if win.get("serial") and win.get("platform") != "ios":
            hit = driver.android.wait_text(win["serial"], spec["text"], float(spec.get("timeout", 8)))
            if hit is None:  # 에이전트를 쓸 수 없다. 남은 시간이 없으면 아래 반복이 한 번은 보도록 조금 준다
                deadline = max(deadline, time.monotonic() + 1.0)
            else:
                if not hit.get("ok"):
                    raise ActionError(f"'{spec['text']}' 이 {spec.get('timeout', 8)}초 안에 나타나지 않았습니다.")
                found = "agent"
                deadline = 0  # 아래 반복을 건너뛴다
        r, _ = relay.use(win) if deadline else (None, None)
        seq = r.seq if r else -1
        # Mac 창은 접근성 트리를 이 줄에서 계속 보고, 느린 OCR 은 따로 돌린다. iOS·Android 는 전과 같다.
        watch = _OcrWatch(win, spec["text"], r) if deadline and not win.get("serial") and not android_ocr(win) else None
        try:
            while time.monotonic() < deadline:
                safety.checkpoint()
                _fx_alive(win)
                found = (_ax_visible(win, spec["text"]) or watch.found) if watch else text_visible(win, spec["text"])
                if found:
                    break
                recheck = WAIT_AX_RECHECK_S if watch else WAIT_RECHECK_S
                if r and r.alive:
                    # 화면이 바뀌면 바로 다시 보고, 바뀌지 않으면 recheck 마다 다시 본다(바뀐 양이 작아 relay 가 못 잡는 경우).
                    seq = r.wait_change(seq, min(recheck, max(0.0, deadline - time.monotonic())))
                else:
                    time.sleep(0.25)
        finally:
            if watch:
                watch.stop()
        if not found:
            raise ActionError(f"'{spec['text']}' 이 {spec.get('timeout', 8)}초 안에 나타나지 않았습니다.")
        info["via"] = found
        if watch:
            info["ocr_passes"] = watch.passes
    else:
        raise ActionError(f"모르는 동작입니다: {kind}")
    info["ms"] = round((time.perf_counter() - t0) * 1000)
    _log({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "window": win.get("title"), **info})
    return info


_FX_ALIVE_AT = [0.0]


def _fx_alive(win: dict, force: bool = False) -> None:
    """오래 걸리는 단계 중에도 효과가 켜져 있게 알린다(scu_fx·viewer 는 30초 동안 소식이 없으면 끈다). 5초에 한 번만 보낸다."""
    now = time.monotonic()
    if not force and now - _FX_ALIVE_AT[0] < 5:
        return
    _FX_ALIVE_AT[0] = now
    if win.get("serial"):
        fx.phone_mark(win["serial"], active=True)
    elif win and fx.enabled():
        fx.frame(win)


def _fx_end(win: dict, ok: bool) -> None:
    if win.get("serial"):
        fx.phone_mark(win["serial"], active=False)
    elif win and fx.enabled():
        fx.unfocus()
        fx.unframe(after=FX_LINGER_S if ok else 0.0)  # 멈춤·실패는 바로 끈다


# 조작 전 기준 프레임을 기다리지 않는 조건(FAST_DEVICE_USE_LAZY_BASELINE=0 이면 예전처럼 늘 기다린다).
# 새 창의 화면 스트림은 첫 프레임까지 가상 머신에서 약 1초가 걸린다. 결과 화면을 함께 보지 않는 조작(observe=false)은
# 기준이 필요 없고, 같은 창을 이미 보고한 적이 있으면 relay 의 no_baseline 경로가 그 보고 화면과 비교해 답한다.
LAZY_BASELINE = os.environ.get("FAST_DEVICE_USE_LAZY_BASELINE", "1") != "0"


def _needs_baseline(win: dict, observe: bool | None) -> bool:
    if not LAZY_BASELINE or observe is None:
        return True
    if not observe:
        return False
    rep = OBSERVER.reported
    return not (rep is not None and rep.win.get("window_id") == win.get("window_id"))


def _typing_follows(steps: list[dict], i: int) -> bool:
    """i 번째 단계 뒤에 입력 전 창 제목을 확인하는 단계(type·key)가 있는가."""
    return any(next(iter(s), None) in ("type", "key") for s in steps[i + 1:] if isinstance(s, dict))


def run_actions(target: dict | None, steps: list[dict], *, prefetch: bool = True,
                observe: bool | None = None) -> dict:
    """여러 동작을 한 번에 실행한다. 첫 실패에서 멈추고 결과를 돌려준다.

    observe 는 MCP act 가 결과 화면을 함께 볼지 알려 준다. None(시나리오 등)이면 늘 조작 전 기준 프레임을 기다린다.
    """
    safety.overlay_start()
    done, t0, win = [], time.perf_counter(), {}
    ok = False  # 아래에서 못 잡는 예외로 빠져나가도 효과는 끈다
    try:
        try:
            win = resolve_window(target)
            _fx_alive(win, force=True)  # 조작 중인 창 둘레 빛(Android 는 viewer 표시). 끝나면 _fx_end 가 끈다
            r, _ = relay.use(win)  # 조작 전 화면을 기준으로 받아 두어야 조작 뒤 바뀐 것을 알 수 있다
            if r is not None and r.latest is None and _needs_baseline(win, observe):
                r.current(float("-inf"), timeout=BASELINE_S)
            relay.begin_action(win)
            baseline = current_title(win)
            for i, step in enumerate(steps):
                try:
                    info = run_one(win, step, baseline)
                finally:
                    relay.note_action(win)  # 다음 단계의 글자 찾기·기다림은 이 단계 뒤의 화면만 본다
                done.append(info)
                # 클릭은 창 내용을 바꿀 수 있으므로 다음 입력의 기준 제목을 갱신한다. 기준 제목은 입력·키 단계만 쓰므로
                # 뒤에 그런 단계가 없으면 기다리지도 읽지도 않는다. Android 는 제목이 일련번호라 바뀌지 않는다
                if info["kind"] == "click" and not win.get("serial") and _typing_follows(steps, i):
                    time.sleep(0.05)
                    baseline = current_title(win) or baseline
            ok, err = True, None
        except (ActionError, driver.DriverError, safety.Stopped, RuntimeError) as e:
            ok, err = False, f"{type(e).__name__}: {e}"
    finally:
        _fx_end(win, ok)
    _LAST_FOCUS[0] = None
    if win:
        if prefetch and relay.get(win) is None:  # relay 가 없을 때만 다음 프레임을 미리 캡처한다
            OBSERVER.prefetch(win)
    return {"ok": ok, "error": err, "done": done, "failed_index": None if ok else len(done),
            "window": {k: win.get(k) for k in ("pid", "window_id", "app_name", "title")},
            "ms": round((time.perf_counter() - t0) * 1000)}
