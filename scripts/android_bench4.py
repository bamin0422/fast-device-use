"""Android 미션 4개 × 방식 3개 측정(2026-12-31).

  ANDROID_SERIAL=<일련번호> python android_bench4.py <mission> <method> <n>   # method: agent | scrcpy
  phone-harness 안에서: exec 후 run(mission, lambda m: Harness(m, globals()), n, "harness")

방식
  agent    fast-device-use 기기 에이전트: 기기 안 find/click(이벤트 대기), dump, set_text
  harness  phone-harness: ui()(접근성 트리), tap, shell, current_app, type_text
  scrcpy   scrcpy 3.3.4 서버의 제어 채널(터치·키·클립보드 붙여넣기) + 화면은 screencap + macOS Vision OCR

안전: 누르기 전에 앞 화면 앱이 미션 앱인지 확인하고, 아니면 아무것도 누르지 않고 뒤로·홈 후 그 회차를 실패로 적는다.
입력: 먼저 입력란을 비우고(에이전트는 SET_TEXT 로 통째 교체, 나머지는 끝으로 + DEL 반복), 넣은 뒤 입력란 글자가 정확히 같은지 확인한다.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import socket
import struct
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT + "/src")
S = os.environ.get("ANDROID_SERIAL", "")  # adb -s 로 쓸 기기 일련번호
ADB = "/opt/homebrew/bin/adb" if os.path.exists("/opt/homebrew/bin/adb") else "adb"
OUT = os.environ.get("BENCH_OUT", os.path.join(os.getcwd(), "bench", "results.jsonl"))  # scrcpy 고정 좌표 coords.json 도 같은 폴더에서 읽는다
W, H = 1080, 2340

MISSIONS = {
    "chrome": {"comp": "com.android.chrome/com.google.android.apps.chrome.Main", "pkgs": {"com.android.chrome"},
               "stop": ["com.android.chrome"]},
    "settings": {"comp": "com.android.settings/.Settings",
                 "pkgs": {"com.android.settings", "com.android.settings.intelligence", "com.samsung.android.lool"},
                 "stop": ["com.android.settings", "com.android.settings.intelligence", "com.samsung.android.lool"]},
    "calc": {"comp": "com.sec.android.app.popupcalculator/.Calculator", "pkgs": {"com.sec.android.app.popupcalculator"},
             "stop": ["com.sec.android.app.popupcalculator"]},
    "store": {"comp": "com.android.vending/.AssetBrowserActivity", "pkgs": {"com.android.vending"},
              "stop": ["com.android.vending"]},
}

# 삼성 키보드(두벌식) 글쇠 중심. 1080×2340 기준, 한글 자판이 켜져 있어야 맞는다.
_R1, _R2, _R3 = 1644, 1806, 1956
KEYPOS = {"ㅂ": (60, _R1), "ㅈ": (171, _R1), "ㄷ": (276, _R1), "ㄱ": (381, _R1), "ㅅ": (486, _R1), "ㅛ": (591, _R1),
          "ㅕ": (696, _R1), "ㅑ": (801, _R1), "ㅐ": (906, _R1), "ㅔ": (1011, _R1),
          "ㅁ": (120, _R2), "ㄴ": (225, _R2), "ㅇ": (330, _R2), "ㄹ": (435, _R2), "ㅎ": (540, _R2), "ㅗ": (645, _R2),
          "ㅓ": (750, _R2), "ㅏ": (855, _R2), "ㅣ": (960, _R2),
          "⇧": (66, _R3), "ㅋ": (225, _R3), "ㅌ": (330, _R3), "ㅊ": (435, _R3), "ㅍ": (540, _R3), "ㅠ": (645, _R3),
          "ㅜ": (750, _R3), "ㅡ": (855, _R3), " ": (585, 2100)}
JAMO = {"오늘 날씨": "ㅇㅗㄴㅡㄹ ㄴㅏㄹ⇧ㅅㅣ", "배터리": "ㅂㅐㅌㅓㄹㅣ", "카카오맵": "ㅋㅏㅋㅏㅇㅗㅁㅐㅂ"}


def norm(s):
    return (s or "").replace(" ", "").replace("\n", "").lower()


def adb(*a, timeout=20):
    return subprocess.run([ADB, "-s", S, *a], capture_output=True, timeout=timeout)


def sh(cmd):
    return adb("shell", cmd).stdout.decode(errors="replace")


class Fail(Exception):
    pass


class WrongApp(Fail):
    pass


# ---- 공통 뼈대 -----------------------------------------------------------------

class Base:
    name = "?"
    ocr = False

    def __init__(self, mission):
        self.m = MISSIONS[mission]
        self.ph = {"read": 0.0, "input": 0.0, "wait": 0.0}
        self.steps = 0

    def _t(self, k, t):
        self.ph[k] += time.perf_counter() - t

    def nodes(self):  # -> (노드 목록, 앞 화면 패키지)
        raise NotImplementedError

    def tap(self, x, y): raise NotImplementedError
    def key(self, code): raise NotImplementedError
    def raw_text(self, text): raise NotImplementedError
    def fg(self): raise NotImplementedError

    def launch(self):
        self.steps += 1
        t = time.perf_counter()
        sh("am start -n " + shlex.quote(self.m["comp"]))
        self._t("input", t)

    def _check_pkg(self, pkg):
        if pkg and pkg not in self.m["pkgs"]:
            raise WrongApp(f"다른 앱이 앞에 있음: {pkg}")

    def find(self, match, timeout=10.0):
        """match(nodes) → 노드 또는 None. 나올 때까지 화면을 다시 읽는다(대기)."""
        t = time.perf_counter()
        end = t + timeout
        while True:
            ns, pkg = self.nodes()
            if pkg and pkg not in self.m["pkgs"] and pkg != "com.sec.android.app.launcher":
                self._t("wait", t)
                raise WrongApp(f"다른 앱이 앞에 있음: {pkg}")
            if pkg in self.m["pkgs"] or self.ocr:
                n = match(ns)
                if n is not None:
                    self._t("wait", t)
                    return n
            if time.perf_counter() > end:
                self._t("wait", t)
                raise Fail("시간 초과")
            time.sleep(0.05)

    def click(self, match, timeout=10.0):
        self.steps += 1
        n = self.find(match, timeout)
        t = time.perf_counter()
        self._check_pkg(self.fg())  # 누르기 직전 확인
        self._t("read", t)
        x0, y0, x1, y1 = n["b"]
        t = time.perf_counter()
        self.tap((x0 + x1) / 2, (y0 + y1) / 2)
        self._t("input", t)
        return n

    def wait(self, match, timeout=10.0):
        self.steps += 1
        return self.find(match, timeout)

    def press(self, code):
        self.steps += 1
        t = time.perf_counter()
        self.key(code)
        self._t("input", t)

    def clear(self):
        self.key(123)  # MOVE_END
        for _ in range(20):
            self.key(67)

    def focused_text(self):
        ns, _ = self.nodes()
        f = [n for n in ns if n.get("focus") and n.get("edit")]
        return f[0]["text"] if f else None

    def type(self, text):
        self.steps += 1
        t = time.perf_counter()
        self.clear()
        self.raw_text(text)
        self._t("input", t)
        t = time.perf_counter()
        got = self.focused_text()
        for _ in range(2):  # 앱이 입력란을 늦게 갱신하는 경우(Play 스토어) 두 번까지 다시 읽는다
            if got == text:
                break
            time.sleep(0.2)
            got = self.focused_text()
        self._t("read", t)
        if got != text:
            raise Fail(f"입력 불일치: {got!r}")

    def keyboard_taps(self, text):
        # 사람이 화면을 보고 자판을 누르듯, 자판이 다 올라온 뒤에 누른다(올라오기 전 탭은 사라진다)
        end = time.perf_counter() + 3
        while time.perf_counter() < end and "mInputShown=true" not in sh("dumpsys input_method | grep mInputShown"):
            time.sleep(0.05)
        time.sleep(0.3)  # 올라오는 움직임이 끝날 때까지
        for j in JAMO[text]:
            self.tap(*KEYPOS[j])


# ---- agent: 기기 상주 에이전트 -----------------------------------------------

class Agent(Base):
    name = "agent"

    def __init__(self, mission):
        super().__init__(mission)
        from fast_device_use import android_agent
        self.a = android_agent.get(S)
        if self.a is None:
            raise Fail("에이전트를 띄우지 못함")
        self.pk = sorted(self.m["pkgs"])

    def nodes(self):
        r = self.a.call("dump")
        pkg = self.a.call("pkg")["pkg"]
        return [{**n, "b": tuple(n["b"]), "focus": n.get("focus", False), "edit": n.get("edit", False)} for n in r["nodes"]], pkg

    def fg(self):
        return self.a.call("pkg")["pkg"]

    def tap(self, x, y):
        self.a.call("tap", x=x, y=y)

    def key(self, code):
        self.a.call("key", code=code)

    def clear(self):
        pass  # set_text 가 글자 전체를 바꾼다

    def raw_text(self, text):
        r = self.a.call("set_text", text=text, timeout=3000)
        if not r.get("ok"):
            raise Fail("set_text 실패: " + str(r.get("error")))

    def focused_text(self):
        r = self.a.call("dump")
        f = [n for n in r["nodes"] if n.get("focus") and n.get("edit")]
        return f[0]["text"] if f else None

    def _dev(self, op, text, exact, timeout):
        """기기 안에서 찾기(·누르기). 앞 화면 패키지가 미션 앱이 아니면 누르지 않는다."""
        last = None
        t = time.perf_counter()
        end = t + timeout
        while time.perf_counter() < end:
            for pkg in self.pk:
                r = self.a.call(op, sock_timeout=timeout + 5, text=text, exact=exact, pkg=pkg, timeout=150)
                if r.get("ok"):
                    self._t("wait", t)
                    return r["node"]
                last = r.get("pkg")
            if last and last not in self.m["pkgs"] and last != "com.sec.android.app.launcher":
                self._t("wait", t)
                raise WrongApp(f"다른 앱이 앞에 있음: {last}")
        self._t("wait", t)
        seen = [(n["text"] or n["desc"] or n["id"].split("/")[-1])[:18] for n in self.a.call("dump")["nodes"]][:12]
        raise Fail(f"시간 초과: {text} (앞 화면 {last}) 보이는 것 {seen}")


# ---- phone-harness ---------------------------------------------------------

class Harness(Base):
    name = "harness"

    def __init__(self, mission, g):
        super().__init__(mission)
        self.g = g

    def nodes(self):
        ns = self.g["ui"]()
        out = []
        for n in ns:
            b = n.get("bounds") or n.get("frame")
            if isinstance(b, dict):
                b = (b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]) if "w" in b else (b["left"], b["top"], b["right"], b["bottom"])
            elif b is None:  # phone-harness 노드는 가운데(x, y)와 크기(w, h)를 준다
                w, h = n.get("w", 2), n.get("h", 2)
                b = (n["x"] - w // 2, n["y"] - h // 2, n["x"] + w // 2, n["y"] + h // 2)
            cls = n.get("class") or ""
            out.append({"text": n.get("text") or "", "desc": n.get("desc") or "", "id": n.get("id") or "", "b": tuple(b),
                        "focus": bool(n.get("focused")), "edit": bool(n.get("editable")) or "EditText" in cls or "AutoComplete" in cls,
                        "pkg": n.get("package", "")})
        return out, self.g["current_app"]()

    def focused_text(self):
        # phone-harness 트리에는 포커스 표시가 없다. 화면의 입력란(EditText 계열)이 하나면 그 글자를 본다
        ns, _ = self.nodes()
        e = [n for n in ns if n["edit"]]
        return e[0]["text"] if len(e) == 1 else (None if not e else "|".join(n["text"] for n in e))

    def fg(self):
        return self.g["current_app"]()

    def tap(self, x, y):
        self.g["tap"](round(x), round(y))

    def key(self, code):
        self.g["shell"](f"input keyevent {code}")

    def clear(self):
        self.g["shell"]("input keyevent 123 " + " ".join(["67"] * 20))

    def raw_text(self, text):
        if text.isascii():
            self.g["type_text"](text)
        else:
            self.keyboard_taps(text)


# ---- scrcpy: 제어 채널 + screencap/Vision OCR ---------------------------------

SCRCPY_JAR = "/opt/homebrew/share/scrcpy/scrcpy-server"
SCRCPY_VER = "3.3.4"


class Scrcpy(Base):
    name = "scrcpy"
    ocr = True
    _sock = None
    COORDS: dict = {}

    def __init__(self, mission):
        super().__init__(mission)
        from fast_device_use import ocr
        self.ocrmod = ocr
        if Scrcpy._sock is None:
            Scrcpy._sock = self._connect()
        self.s = Scrcpy._sock

    @staticmethod
    def _connect():
        adb("push", SCRCPY_JAR, "/data/local/tmp/scrcpy-server.jar")
        subprocess.Popen([ADB, "-s", S, "shell", "CLASSPATH=/data/local/tmp/scrcpy-server.jar app_process / "
                          f"com.genymobile.scrcpy.Server {SCRCPY_VER} scid=1234abcd tunnel_forward=true video=false audio=false "
                          "control=true cleanup=false send_device_meta=false send_dummy_byte=false clipboard_autosync=false"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        port = int(adb("forward", "tcp:0", "localabstract:scrcpy_1234abcd").stdout.decode().strip())
        for _ in range(50):
            time.sleep(0.1)
            try:
                s = socket.create_connection(("127.0.0.1", port), timeout=2)
                s.settimeout(0.3)
                try:
                    if s.recv(1, socket.MSG_PEEK) == b"":
                        s.close()
                        continue
                except socket.timeout:
                    pass
                s.settimeout(None)
                return s
            except OSError:
                pass
        raise Fail("scrcpy 서버에 연결하지 못함")

    def _touch(self, action, x, y):
        down = action != 1
        self.s.sendall(struct.pack(">BBqiiHHHII", 2, action, -1, int(x), int(y), W, H, 0xFFFF if down else 0, 1, 1 if down else 0))

    def tap(self, x, y):
        self._touch(0, x, y)
        self._touch(1, x, y)

    def key(self, code):
        for act in (0, 1):
            self.s.sendall(struct.pack(">BBiii", 0, act, code, 0, 0))

    def raw_text(self, text):
        b = text.encode()
        self.s.sendall(struct.pack(">BqBI", 9, 0, 1, len(b)) + b)  # SET_CLIPBOARD + 붙여넣기
        time.sleep(0.15)

    def shot(self):
        return adb("exec-out", "screencap", "-p").stdout

    def nodes(self):
        items = self.ocrmod.read_text(self.shot())
        out = []
        for it in items:
            x0, y0, x1, y1 = it["box"]
            out.append({"text": it["text"], "desc": "", "id": "", "b": (x0, y0, x1, y1), "focus": False, "edit": False})
        return out, ""

    def fg(self):
        m = re.search(r"mCurrentFocus=Window\{\S+ \S+ ([\w.]+)/", sh("dumpsys window | grep mCurrentFocus"))
        return m.group(1) if m else ""

    def find(self, match, timeout=10.0):
        n = super().find(match, timeout)
        t = time.perf_counter()
        self._check_pkg(self.fg())
        self._t("read", t)
        return n

    def type(self, text):
        self.steps += 1
        t = time.perf_counter()
        self.clear()
        self.raw_text(text)
        self._t("input", t)
        t = time.perf_counter()
        ns, _ = self.nodes()  # OCR 로 화면에 그 글자 줄이 정확히 보이는지 확인
        self._t("read", t)
        if not any(n["text"].strip() == text for n in ns):
            raise Fail("입력 불일치(OCR): " + str([n["text"] for n in ns if norm(text)[:2] in norm(n["text"])][:3]))


# ---- 미션(방식과 무관한 판정) ---------------------------------------------------

def has(want, exact=False, field=("text", "desc", "id"), below=0):
    w = norm(want)

    def f(ns):
        hits = [n for n in ns if n["b"][1] >= below and n["b"][2] > n["b"][0]
                and any((norm(n.get(k)) == w) if exact else (w in norm(n.get(k))) for k in field)]
        return hits[0] if hits else None
    return f


def lowest(want, exact=True):
    w = norm(want)

    def f(ns):
        hits = [n for n in ns if any((norm(n.get(k)) == w) if exact else (w in norm(n.get(k))) for k in ("text", "desc"))]
        return max(hits, key=lambda n: n["b"][1]) if hits else None
    return f


def after(anchor, want):
    """anchor 글자 아래에서 want 와 똑같은 첫 줄(설정 검색 결과의 「배터리」 항목)."""
    def f(ns):
        a = [n for n in ns if norm(anchor) in norm(n["text"])]
        if not a:
            return None
        y = a[0]["b"][3]
        hits = sorted([n for n in ns if norm(n["text"]) == norm(want) and n["b"][1] > y + 100], key=lambda n: n["b"][1])
        if not hits:
            return None
        near = [n for n in hits if n["b"][1] < hits[0]["b"][1] + 250]
        return near[-1]  # 분류 제목 「배터리」 바로 아래의 항목 「배터리」
    return f


def m_chrome(m):
    m.launch()
    # Chrome 은 지난 탭을 되살리므로 홈 버튼으로 새 탭 페이지를 연다
    if m.ocr:
        m.find(has("google", field=("text",)), 10)
        m.steps += 1
        t = time.perf_counter()
        m.tap(*Scrcpy.COORDS["chrome_home"])
        m._t("input", t)
    elif isinstance(m, Agent):
        m.steps += 1
        m._dev("click", "home_button", False, 10)
    else:
        m.click(has("home_button", field=("id",)))
    if m.ocr:
        m.click(has("URL 입력", field=("text",)))
    elif isinstance(m, Agent):
        m.steps += 1
        m._dev("click", "search_box_text", False, 10)
    else:
        m.click(has("search_box_text", field=("id",)))
    m.type("오늘 날씨")
    m.press(66)
    # 2026-12-31 실기에서 Chrome 웹 내용이 접근성 트리에 나오지 않았다(uiautomator dump·에이전트 모두 「웹 보기」 노드만).
    # 그래서 결과 확인과 첫 결과 읽기는 모든 방식이 같은 screencap + Vision OCR 로 한다.
    if True:
        m.steps += 1
        from fast_device_use import ocr as _ocr
        t = time.perf_counter()
        end = t + 15
        n = None
        while time.perf_counter() < end:
            ns = [{"text": it["text"], "b": tuple(it["box"])} for it in
                  _ocr.read_text(adb("exec-out", "screencap", "-p").stdout)]
            n = has("전체", exact=True, field=("text",))(ns)
            if n:
                break
        m._t("wait", t)
        if not n:
            raise Fail("시간 초과: 결과 화면(전체 탭)")
        t = time.perf_counter()
        self_fg = m.fg()
        m._t("read", t)
        m._check_pkg(self_fg)
        first = sorted([x for x in ns if x["b"][1] > n["b"][3] + 20 and len(x["text"].strip()) >= 2], key=lambda x: x["b"][1])
        return first[0]["text"] if first else None
    if isinstance(m, Agent):
        m.steps += 1
        m._dev("find", "전체", True, 15)
    else:
        m.wait(has("전체", exact=True, field=("text",)), 15)
    t = time.perf_counter()
    ns, _ = m.nodes()
    m._t("read", t)
    a = [n for n in ns if norm(n["text"]) == "검색결과"] or [n for n in ns if norm(n["text"]) == "전체"]
    first = [n for n in ns if a and n["b"][1] > a[0]["b"][1] + 150 and len(n["text"].strip()) >= 2]
    return first[0]["text"] if first else None


CALC = ["calc_keypad_btn_clear", "calc_keypad_btn_01", "calc_keypad_btn_02", "calc_keypad_btn_08", "calc_keypad_btn_mul",
        "calc_keypad_btn_03", "calc_keypad_btn_07", "calc_keypad_btn_equal"]


def m_calc(m):
    m.launch()
    for b in CALC:
        if m.ocr:  # 글쇠가 한 글자라 OCR 이 놓친다. 화면을 보고 정한 고정 좌표로 누른다
            if b == CALC[0]:  # 글쇠판이 그려졌는지: 아래쪽에 OCR 글자가 5개 이상
                m.find(lambda ns: ns[0] if len([n for n in ns if n["b"][1] > 1200]) >= 5 else None, 10)
            m.steps += 1
            t = time.perf_counter()
            m.tap(*Scrcpy.COORDS[b])
            m._t("input", t)
        elif isinstance(m, Agent):
            m.steps += 1
            m._dev("click", b, False, 10)
        else:
            m.click(has(b, field=("id",)))
    if isinstance(m, Agent):
        m.steps += 1
        n = m._dev("find", "4,736", False, 10)
        return n["text"] or n["desc"]
    n = m.wait(lambda ns: has("4,736")(ns) or (has("4736")(ns) if m.ocr else None))
    return n["text"] or n["desc"]


def m_settings(m):
    m.launch()
    if m.ocr:
        m.find(lambda ns: ns[0] if len([n for n in ns if n["b"][1] > 900]) >= 5 else None, 10)
        m.steps += 1
        t = time.perf_counter()
        m.tap(*Scrcpy.COORDS["settings_search"])
        m._t("input", t)
    elif isinstance(m, Agent):
        m.steps += 1
        m._dev("click", "설정 검색", True, 10)
    else:
        m.click(has("설정 검색", exact=True, field=("desc",)))
    m.type("배터리")
    m.press(4)  # 키보드를 내려 결과 목록을 보이게 한다
    m.click(after("결과(", "배터리"))
    if isinstance(m, Agent):
        m.steps += 1
        m._dev("find", "일일 사용량", True, 10)
    else:
        m.wait(has("일일 사용량", exact=True))
    return "배터리 화면"


def m_store(m):
    m.launch()
    if isinstance(m, Agent):
        m.steps += 1
        m._dev("click", "검색", True, 10)  # 하단 탭(글자가 정확히 「검색」인 것)
        m.steps += 1
        m._dev("click", "앱 및 게임 검색", False, 10)
    else:
        m.click(lowest("검색"))
        m.click(has("앱 및 게임 검색"))
    m.type("카카오맵")
    m.press(66)
    if isinstance(m, Agent):
        m.steps += 1
        n = m._dev("find", "카카오맵 -", False, 15)
    else:
        m.steps += 1
        n = m.find(has("카카오맵 -", field=("text", "desc")), 15)
    return (n["text"] or n["desc"])[:40]


FNS = {"chrome": m_chrome, "calc": m_calc, "settings": m_settings, "store": m_store}


def reset(mission):
    sh("input keyevent 4; input keyevent 3; " + "; ".join(f"am force-stop {p}" for p in MISSIONS[mission]["stop"]))
    time.sleep(1.0)


def recover():
    sh("input keyevent 4; input keyevent 4; input keyevent 3")


def record(rec):
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False), flush=True)


def run(mission, make, n, method_name):
    for i in range(n):
        reset(mission)
        try:
            m = make(mission)
        except Exception as e:  # noqa: BLE001
            record({"mission": mission, "method": method_name, "i": i, "ok": False, "err": f"준비 실패: {e}"})
            continue
        t = time.perf_counter()
        ok, err, val = True, None, None
        try:
            val = FNS[mission](m)
        except WrongApp as e:
            ok, err = False, str(e)
            recover()
        except Exception as e:  # noqa: BLE001
            ok, err = False, f"{type(e).__name__}: {e}"
        tot = time.perf_counter() - t
        record({"mission": mission, "method": method_name, "i": i, "ok": ok, "err": err, "value": val,
                "total": round(tot, 3), "steps": m.steps, **{k: round(v, 3) for k, v in m.ph.items()}})
    sh("input keyevent 3")


if __name__ == "__main__" and len(sys.argv) >= 4:
    mission, method, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
    make = {"agent": Agent, "scrcpy": Scrcpy}[method]
    if method == "scrcpy":
        Scrcpy.COORDS.update(json.load(open(os.path.dirname(OUT) + "/coords.json")))
    run(mission, make, n, method)
