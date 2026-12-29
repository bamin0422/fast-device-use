"""속도 최적화 전후 측정 (같은 시연 흐름: DuckDuckGo 검색 → 결과 확인).

모델은 부르지 않는다. 모델에 '보냈을' 이미지·글자의 양과 호출 수를 센다.
- before: 매 동작마다 원해상도 전체 창 캡처 + 접근성 트리 전체를 '모델에 보낼 것'으로 만들고,
          동작은 한 번에 하나, 커서 이동 80ms.
- after : 차분(바뀐 영역만, 긴 변 1280), 접근성·OCR 로 대상이 확실하면 화면 없이 바로 조작,
          입력→Enter→확인을 한 번에 묶음, 조작 뒤 다음 프레임 미리 캡처, 커서 이동 80ms.
이미지 토큰 추정: ceil(w/28) * ceil(h/28) (공식 문서의 Opus 4.7+ 계산식). 텍스트 토큰 추정: UTF-8 바이트 / 3.
"""
from __future__ import annotations

import io
import json
import math
import sys
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fast_device_use import actions, driver, observe, ocr, safety, scenario  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "runs" / "bench"
OUT.mkdir(parents=True, exist_ok=True)
URL = "https://duckduckgo.com/?kl=kr-kr"
QUERY = "Claude computer use"


def img_tokens(src: str | bytes) -> int:
    w, h = Image.open(io.BytesIO(src) if isinstance(src, bytes) else src).size
    return math.ceil(w / 28) * math.ceil(h / 28)


def naive_observe(win, i) -> dict:
    """before: 원해상도 전체 창 캡처 + 전체 접근성 트리."""
    p = str(OUT / f"before_{i}.png")
    driver.window_screenshot(win["pid"], win["window_id"], p, max_dim=3000)
    tree = driver.window_state(win["pid"], win["window_id"], max_elements=400)["tree_markdown"]
    return {"img_tokens": img_tokens(p), "img_bytes": Path(p).stat().st_size, "text_tokens": len(tree.encode()) // 3}


def run_before() -> dict:
    info = scenario.launch_browser(URL)
    time.sleep(2.5)
    win = actions.resolve_window({"pid": info["pid"]})
    steps = []
    for i, (name, kind) in enumerate([("페이지 확인", "look"), ("검색창 클릭", "click"), ("검색어 입력", "type"),
                                      ("Enter", "key"), ("결과 확인", "verify")], 1):
        t0 = time.perf_counter()
        ob = naive_observe(win, i)  # 매번 모델이 화면 전체를 본다고 가정
        if kind == "click":  # 모델이 고른 좌표를 흉내: OCR 정답 좌표(모델 시간 0)
            f = observe.capture(win)
            box = ocr.find_text(ocr.read_text(f.png), "개인 정보 노출 없이 검색")["box"]
            driver.click_screen_point(win, *observe.window_to_screen(f.win, f.scale, (box[0] + box[2]) / 2,
                                                                     (box[1] + box[3]) / 2))
        elif kind == "type":
            driver.type_text(win, QUERY)
        elif kind == "key":
            driver.press_key(win, "return")
        elif kind == "verify":
            while QUERY not in actions.current_title(win):
                time.sleep(0.1)
            time.sleep(0.5)
            ob2 = naive_observe(win, 99)
            for k in ("img_tokens", "text_tokens", "img_bytes"):
                ob[k] += ob2[k]
        steps.append({"name": name, "ms": round((time.perf_counter() - t0) * 1000), "model_calls": 1, **ob})
    scenario.quit_browser(info["pid"])
    return {"mode": "before", "steps": steps}


def run_after() -> dict:
    info = scenario.launch_browser(URL)
    time.sleep(2.5)
    target = {"pid": info["pid"]}
    win = actions.resolve_window(target)
    O = observe.Observer()
    steps = []
    t0 = time.perf_counter()
    r0 = O.observe(win, include_ax=True)
    steps.append({"name": "페이지 확인(첫 관찰, 1280px)", "ms": round((time.perf_counter() - t0) * 1000), "model_calls": 1,
                  "img_tokens": img_tokens(r0["image"]), "img_bytes": len(r0["image"]),
                  "text_tokens": len(r0.get("ax_summary", "").encode()) // 3})
    t0 = time.perf_counter()
    r = actions.run_actions(target, [{"click": {"text": "개인 정보 노출 없이 검색"}},
                                     {"type": {"text": QUERY, "expect_title": "DuckDuckGo"}},
                                     {"key": "return"}, {"wait_title": {"contains": QUERY, "timeout": 10}}])
    assert r["ok"], r
    steps.append({"name": "검색창·입력·Enter 묶음(화면 안 보냄)", "ms": round((time.perf_counter() - t0) * 1000),
                  "model_calls": 0, "img_tokens": 0, "img_bytes": 0, "text_tokens": len(json.dumps(r).encode()) // 3,
                  "inner": [(d["kind"], d.get("via"), d["ms"]) for d in r["done"]]})
    time.sleep(0.5)
    t0 = time.perf_counter()
    vis = actions.text_visible(win, "Anthropic")
    r2 = O.observe(win, include_ax=False)
    steps.append({"name": "결과 확인(차분 영역만)", "ms": round((time.perf_counter() - t0) * 1000), "model_calls": 1,
                  "verified_via": vis, "changed_fraction": r2["changed_fraction"],
                  "img_tokens": img_tokens(r2["image"]) if r2.get("image") else 0,
                  "img_bytes": len(r2["image"]) if r2.get("image") else 0, "text_tokens": 0})
    t0 = time.perf_counter()
    r3 = O.observe(win, include_ax=False)
    steps.append({"name": "변화 없음 재관찰(이미지 생략)", "ms": round((time.perf_counter() - t0) * 1000), "model_calls": 0,
                  "img_tokens": 0, "img_bytes": 0, "text_tokens": 0, "changed": r3["changed"]})
    scenario.quit_browser(info["pid"])
    return {"mode": "after", "steps": steps}


def summarize(res: dict, logical_steps: int = 4) -> dict:
    s = res["steps"]
    tot = sum(x["ms"] for x in s)
    return {"mode": res["mode"], "total_ms": tot, "per_logical_step_ms": round(tot / logical_steps),
            "img_tokens": sum(x["img_tokens"] for x in s), "text_tokens": sum(x["text_tokens"] for x in s),
            "img_bytes": sum(x["img_bytes"] for x in s), "model_calls": sum(x["model_calls"] for x in s)}


if __name__ == "__main__":
    safety.clear_stop()
    b = run_before()
    a = run_after()
    out = {"before": b, "after": a, "summary": [summarize(b), summarize(a)],
           "note": "모델 응답 시간 제외(모델을 부르지 않음). 논리 단계 4개 = 페이지 확인·검색창·입력+Enter·결과 확인."}
    (OUT / "bench.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out["summary"], ensure_ascii=False, indent=1))
    for m in (b, a):
        for st in m["steps"]:
            print(m["mode"], st)
    safety.overlay_stop()
