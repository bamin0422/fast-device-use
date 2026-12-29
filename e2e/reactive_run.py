"""반응 E2E 실행기 (uv run python e2e/reactive_run.py [--n 10] [--only toast,timer] [--profiles before,after,cdp]).

실제 포인터를 움직인다. 화면 캡처·OCR·클릭은 scu_native(Swift) 가, 브라우저 기록은 cdp_watch.mjs 가 맡는다.

설정 3가지
  before : 매 프레임 전체 화면을 정확 모드로 OCR, 차분 게이트 없음, 커서 이동 400ms
  after  : 차분 게이트(변화 없으면 OCR 생략) + 바뀐 영역만 OCR(영문 코드는 빠른 모드) + 커서 이동 80ms
  cdp    : after 에 브라우저 기록(CDP) 판정을 더함. DOM 변화가 오면 화면을 읽지 않고 바로 조작한다.
           프레임은 좌표 보정(‘시작’ 버튼 OCR)과 검증에만 쓴다.
반응 지연
  toast        : 도구가 코드를 읽어 낸 시각 − 토스트 표시 시각
  timer        : 버튼 클릭이 페이지에 닿은 시각(hit) − 버튼 표시 시각
  autocomplete : 정답 항목 클릭(hit) − 정답이 든 목록이 마지막으로 그려진 시각(list_ready)
놓침: 표시 중에 못 읽음·다르게 읽음(toast), 제한 시간 초과(timer), 오답 클릭·6초 초과(autocomplete).
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import re
import shutil
import signal
import statistics
import subprocess
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fast_computer_use import driver

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
PROFILE_DIR = HERE.parent / ".browser-profile-e2e"
BROWSER = os.environ.get("FAST_COMPUTER_USE_BROWSER", "Google Chrome")
LOGS: list[dict] = []
LOCK = threading.Lock()

PROFILES = {
    "before": {"gate": False, "region": "full", "fast_code": False, "glide": 400, "cdp": False},
    "after": {"gate": True, "region": "changed", "fast_code": True, "glide": 80, "cdp": False},
    "cdp": {"gate": True, "region": "changed", "fast_code": True, "glide": 80, "cdp": True},
}


def now_ms() -> float:
    return time.time() * 1000


# ---------- 로컬 페이지 서버 ----------
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(HERE), **kw)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n)
        try:
            ev = json.loads(body)
            ev["rt"] = now_ms()
            with LOCK:
                LOGS.append(ev)
        except Exception:
            pass
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


def start_server() -> int:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]


def events(run: str) -> list[dict]:
    with LOCK:
        return [e for e in LOGS if e.get("run") == run]


# ---------- 네이티브 도우미 ----------
class Native:
    def __init__(self):
        self.p = subprocess.Popen([str(HERE.parent / "native" / "bin" / "scu_native")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, bufsize=1)

    def __call__(self, op: str, **kw) -> dict:
        self.p.stdin.write(json.dumps({"op": op, **kw}) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())

    def close(self):
        try:
            self("quit")
        except Exception:
            pass
        self.p.kill()


def find(items: list[dict], needle: str, below: float | None = None) -> dict | None:
    """공백을 무시한 부분 일치 중 가장 짧은 줄."""
    n = needle.replace(" ", "")
    hits = [i for i in items if n in i["text"].replace(" ", "") and (below is None or i["box"][1] > below)]
    return min(hits, key=lambda i: len(i["text"])) if hits else None


def center(box) -> tuple:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


# ---------- 브라우저 ----------
def browser_pids() -> list[int]:
    out = subprocess.run(["pgrep", "-f", f"user-data-dir={PROFILE_DIR}"], capture_output=True, text=True).stdout
    pids = []
    for p in out.split():
        cmd = subprocess.run(["ps", "-p", p, "-o", "command="], capture_output=True, text=True).stdout
        if f"/Contents/MacOS/{BROWSER}" in cmd and "--type=" not in cmd:
            pids.append(int(p))
    return pids


def quit_browser():
    for pid in browser_pids():
        os.kill(pid, signal.SIGTERM)
    for _ in range(50):
        if not browser_pids():
            return
        time.sleep(0.2)


def launch_browser(url: str):
    quit_browser()
    PROFILE_DIR.mkdir(exist_ok=True)
    port_file = PROFILE_DIR / "DevToolsActivePort"
    if port_file.exists():
        port_file.unlink()
    subprocess.run(["open", "-na", BROWSER, "--args", f"--user-data-dir={PROFILE_DIR}", "--no-first-run",
                    "--no-default-browser-check", "--remote-debugging-port=0", "--window-position=0,30",
                    "--window-size=1024,730", "--new-window", url], check=True)


def wait_text(nat: Native, needle: str, timeout: float = 20) -> dict | None:
    end = time.time() + timeout
    while time.time() < end:
        nat("cap", scale=1.0)
        hit = find(nat("ocr", fast=False, region="full").get("items", []), needle)  # 창이 뜨기 전에는 비어 있다
        if hit:
            return hit
        time.sleep(0.5)
    return None


class CdpWatch:
    def __init__(self, url_part: str):
        self.q: "queue.Queue[dict]" = queue.Queue()
        node = shutil.which("node") or str(Path.home() / "node/bin/node")
        self.p = subprocess.Popen([node, str(HERE / "cdp_watch.mjs"), str(PROFILE_DIR), url_part],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        for line in self.p.stdout:
            try:
                ev = json.loads(line)
                ev["pt"] = now_ms()
                self.q.put(ev)
            except Exception:
                pass

    def get(self, timeout: float) -> dict | None:
        try:
            return self.q.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self):
        self.p.kill()


# ---------- 한 묶음(시나리오 × 설정) ----------
CODE_RE = re.compile(r"([A-HJ-NP-Z2-9]{4})")


def run_set(nat: Native, port: int, scen: str, prof_name: str, n: int) -> dict:
    prof = PROFILES[prof_name]

    def CLICK(pt, label):
        """시험 브라우저가 그 자리의 맨 앞 창일 때만 누른다(다른 앱을 누르지 않게)."""
        if driver.pid_at(*pt) not in browser_pids():
            raise SystemExit(f"시험 창이 가려져 중단합니다: {label}")
        nat("click", x=pt[0], y=pt[1], glide_ms=prof["glide"])

    def TYPE(rect, text):
        nat("type", text=text)

    run = f"{scen}-{prof_name}-{int(time.time())}"
    url = f"http://127.0.0.1:{port}/reactive.html?mode={scen}&n={n}&run={run}&visible=1500"
    launch_browser(url)
    nat("only", pid=browser_pids()[0])
    driver.activate(browser_pids()[0])
    start = wait_text(nat, "시험 시작")
    if not start:
        nat("save", path=str(OUT / f"{run}-nostart.png"))
        return {"scenario": scen, "profile": prof_name, "error": "시작 버튼을 찾지 못함"}
    q_box = None  # 자동완성 입력란은 '시작' 뒤에 나타나므로 그때 잡는다
    watch, offset = None, (0.0, 0.0)
    if prof["cdp"]:
        watch = CdpWatch(f"run={run}")
        ev = watch.get(15)
        while ev and ev.get("k") != "ready":
            ev = watch.get(15)
        if not ev:
            return {"scenario": scen, "profile": prof_name, "error": "CDP 감시자 준비 실패"}
    # 창이 자리 잡기 전에 잡은 좌표는 빗나갈 수 있다. 시작이 기록될 때까지 창을 다시 잡아 누른다.
    for _ in range(3):
        nat("cap", scale=1.0)  # 차분 기준 프레임
        CLICK(center(start["box"]), "시작 버튼 누르기")
        time.sleep(0.3)
        if any(e["ev"] == "start" for e in events(run)):
            break
        nat("only", pid=browser_pids()[0])
        start = wait_text(nat, "시험 시작") or start
    else:
        return {"scenario": scen, "profile": prof_name, "error": "시작 클릭이 페이지에 닿지 않음"}
    if watch:  # 뷰포트 → 화면 포인트 보정. 실제로 눌린 '시작' 좌표를 쓴다(앞서 잡은 좌표는 낡았을 수 있다).
        sx, sy = center(start["box"])
        offset = (sx - ev["start"]["x"], sy - ev["start"]["y"])
    detects: list[dict] = []
    stats = {"loops": 0, "ocr_calls": 0, "cap_ms": [], "ocr_ms": [], "skipped": 0}
    deadline = time.time() + n * 10 + 15
    state, target = "wait_prompt", None
    while time.time() < deadline:
        if any(e["ev"] == "done" for e in events(run)):
            break
        if watch:  # ---- 브라우저 기록 판정 ----
            ev = watch.get(0.5)
            if not ev:
                continue
            k = ev.get("k")
            if k == "toast":
                m = CODE_RE.search(ev["text"].split("코드")[-1])
                detects.append({"t": now_ms(), "code": m.group(1) if m else None, "via": "cdp"})
            elif k == "go":
                CLICK((ev["x"] + offset[0], ev["y"] + offset[1]), f"버튼 누르기 {ev['trial']}")
            elif k == "prompt":
                target = ev["text"].split(":")[-1].strip()
                qx, qy = ev["q"]["x"] + offset[0], ev["q"]["y"] + offset[1]
                CLICK((qx, qy), "입력란 누르기")
                TYPE((qx - 186, qy - 22, qx + 186, qy + 22), "seoul")
            elif k == "list" and target:
                hit = [i for i in ev["items"] if i["text"] == target]
                if hit:
                    CLICK((hit[0]["x"] + offset[0], hit[0]["y"] + offset[1]), f"항목 고르기: {target}")
                    target = None
            continue
        # ---- 프레임 판정 ----
        stats["loops"] += 1
        cap = nat("cap", scale=1.0)
        stats["cap_ms"].append(cap["ms"])
        if prof["gate"] and not cap["changed"]:
            stats["skipped"] += 1
            continue
        if scen == "toast" and prof["fast_code"]:
            r = nat("ocr", fast=True, region=prof["region"])
            stats["ocr_calls"] += 1
            stats["ocr_ms"].append(r["ms"])
            codes = [CODE_RE.fullmatch(t["text"].split()[-1]) for t in r["items"] if t["text"].split()]
            codes = [c.group(1) for c in codes if c]
            if codes:
                detects.append({"t": now_ms(), "code": codes[0], "via": "frame-fast"})
                continue
        r = nat("ocr", fast=False, region=prof["region"])
        stats["ocr_calls"] += 1
        stats["ocr_ms"].append(r["ms"])
        items = r["items"]
        if scen == "toast":
            line = find(items, "코드")
            if line:
                m = CODE_RE.search(line["text"].split("코드")[-1])
                detects.append({"t": now_ms(), "code": m.group(1) if m else None, "via": "frame"})
        elif scen == "timer":
            b = find(items, "누르세요")
            if b:
                CLICK(center(b["box"]), "버튼 누르기")
                prof_gate_reset(nat)
        elif scen == "autocomplete":
            p = find(items, "고를항목")
            if q_box is None:
                q_box = find(items, "지역검색")
                if q_box is None and p:  # 바뀐 영역 밖이면 전체를 한 번 읽는다
                    q_box = find(nat("ocr", fast=False, region="full")["items"], "지역검색")
            if state == "wait_prompt" and p and q_box:
                target = p["text"].split(":")[-1].strip()
                qx, qy = center(q_box["box"])
                CLICK((qx, qy), "입력란 누르기")
                b = q_box["box"]
                TYPE((b[0] - 14, b[1] - 12, b[0] + 360, b[3] + 12), "seoul")
                state, t_typed = "wait_list", time.time()
            elif state == "wait_list":
                district = target.split()[-1] if target else ""
                li = find(items, district, below=q_box["box"][3] + 4) if district else None
                if li:
                    CLICK(center(li["box"]), f"항목 고르기: {target}")
                    state = "wait_clear"
                elif time.time() - t_typed > 6:
                    state = "wait_clear"
            elif state == "wait_clear" and not p:
                state = "wait_prompt"
            if prof["gate"] and state != "wait_clear":
                prof_gate_reset(nat)
    if watch:
        watch.close()
    evs = events(run)
    quit_browser()
    return summarize(scen, prof_name, n, evs, detects, stats)


def prof_gate_reset(nat: Native):
    """조작 직후 다음 프레임이 '변화 있음'으로 잡히도록 기준 프레임을 새로 찍는다(조작 결과를 놓치지 않게)."""
    nat("cap", scale=1.0)


def summarize(scen, prof, n, evs, detects, stats) -> dict:
    lat, miss, detail = [], 0, []
    by_trial = {}
    for e in evs:
        by_trial.setdefault(e.get("trial"), []).append(e)
    for t in range(1, n + 1):
        es = by_trial.get(t, [])
        show = next((e for e in es if e["ev"] == "show"), None)
        if not show:
            miss += 1
            detail.append({"trial": t, "miss": "표시 기록 없음"})
            continue
        if scen == "toast":
            hide = next((e for e in es if e["ev"] == "hide"), None)
            end_t = hide["t"] if hide else show["t"] + 1500
            d = [x for x in detects if show["t"] - 50 <= x["t"] <= end_t + 300]
            ok = [x for x in d if x["code"] == show["code"]]
            if ok:
                lat.append(ok[0]["t"] - show["t"])
                detail.append({"trial": t, "ms": round(ok[0]["t"] - show["t"]), "via": ok[0]["via"]})
            else:
                miss += 1
                detail.append({"trial": t, "miss": "못 읽음" if not d else "다르게 읽음", "read": [x["code"] for x in d],
                               "truth": show["code"]})
        elif scen == "timer":
            hit = next((e for e in es if e["ev"] == "hit"), None)
            pos = {k: show[k] for k in ("bx", "by", "bh", "vh", "sy") if k in show}
            pos["pdown"] = [{k: e[k] for k in ("x", "y", "on")} for e in es if e["ev"] == "pdown"]
            if hit:
                lat.append(hit["t"] - show["t"])
                detail.append({"trial": t, "ms": round(hit["t"] - show["t"]), **pos})
            else:
                miss += 1
                detail.append({"trial": t, "miss": "제한 시간 초과", **pos})
        else:
            hit = next((e for e in es if e["ev"] == "hit"), None)
            wrong = [e for e in es if e["ev"] == "wrong"]
            if hit and not wrong:
                ready = [e for e in es if e["ev"] == "list_ready" and e["t"] <= hit["t"]]
                base = ready[-1]["t"] if ready else show["t"]
                lat.append(hit["t"] - base)
                detail.append({"trial": t, "ms": round(hit["t"] - base), "show_to_hit_ms": round(hit["t"] - show["t"])})
            else:
                miss += 1
                detail.append({"trial": t, "miss": "오답 클릭" if wrong else "6초 초과"})
    q = sorted(lat)
    mean = lambda xs: round(sum(xs) / len(xs)) if xs else None  # noqa: E731
    return {
        "scenario": scen, "profile": prof, "n": n, "miss": miss,
        "median_ms": round(statistics.median(q)) if q else None,
        "p90_ms": round(q[min(len(q) - 1, int(len(q) * 0.9))]) if q else None,
        "max_ms": round(q[-1]) if q else None,
        "loops": stats["loops"], "ocr_calls": stats["ocr_calls"], "skipped_frames": stats["skipped"],
        "cap_ms_avg": mean(stats["cap_ms"]), "ocr_ms_avg": mean(stats["ocr_ms"]),
        "trials": detail,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--only", default="toast,autocomplete,timer")
    ap.add_argument("--profiles", default="before,after,cdp")
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    port = start_server()
    nat = Native()
    info = nat("info")
    results = []
    try:
        for scen in a.only.split(","):
            for prof in a.profiles.split(","):
                r = run_set(nat, port, scen, prof, a.n)
                results.append(r)
                print(json.dumps({k: v for k, v in r.items() if k != "trials"}, ensure_ascii=False), flush=True)
    finally:
        nat.close()
        quit_browser()
    name = f"reactive{('-' + a.tag) if a.tag else ''}.json"
    OUT.mkdir(exist_ok=True)
    (OUT / name).write_text(json.dumps({"env": info, "profiles": PROFILES, "results": results,
                                        "at": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False, indent=1),
                            encoding="utf-8")
    print("저장:", OUT / name)


if __name__ == "__main__":
    main()
