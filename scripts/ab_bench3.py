"""3차 개선의 전후를 번갈아 잰다(macOS). 포인터·키보드를 쓰지 않는다.

  uv run python scripts/ab_bench3.py [--rounds 5]

- 창 캡처·제목 읽기: before 는 전체 창 목록에서 제목을 찾고, after 는 그 창만 묻는다.
- 한글 대상 다시 찾기: before 는 매번 전체를 읽고, after 는 지난번 자리만 먼저 읽는다(합성한 글자 화면).
- 조작 뒤 확인: before 는 act 다음 observe(도구 호출 2번), after 는 act(observe=true) 1번.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFont

from fast_device_use import actions, driver, driver_mac, observe, server

ROOT = Path(__file__).resolve().parents[1]
NEW_TITLE, NEW_NEAR = driver_mac.window_title, actions._find_near


def old_title(window_id: int) -> str:
    wins = driver.list_windows(on_screen_only=False, devices=False)
    return next((w["title"] for w in wins if w["window_id"] == window_id), "")


def korean_screen(path: Path) -> None:
    font = ImageFont.truetype("/System/Library/Fonts/AppleSDGothicNeo.ttc", 18)
    im = Image.new("RGB", (1280, 850), "white")
    draw = ImageDraw.Draw(im)
    words = "설정 저장 취소 알림 계정 검색 목록 보기 편집 삭제 공유 도움말 다음 이전 확인".split()
    for i in range(45):
        draw.text((30 + i % 3 * 400, 20 + i // 3 * 50), f"{words[i % 15]} 항목 {i}", font=font, fill="black")
    draw.text((1000, 800), "제출하기", font=font, fill="black")
    im.save(path)


def timed(fn) -> float:
    t0 = time.perf_counter()
    fn()
    return (time.perf_counter() - t0) * 1000


def measure(arm: str, win: dict, screen: str, n: int) -> dict:
    before = arm == "before"
    driver_mac.window_title = old_title if before else NEW_TITLE
    actions._find_near = (lambda *a: None) if before else NEW_NEAR
    target = {"pid": win["pid"], "window_id": win["window_id"]}
    row = {"capture_ms": statistics.median(timed(lambda: observe.capture(win)) for _ in range(n)),
           "title_ms": statistics.median(timed(lambda: actions.current_title(win)) for _ in range(n))}

    frame = SimpleNamespace(png=screen.read_bytes(), win={"bounds": {"x": 0, "y": 0}}, scale=1.0)
    real_capture, actions.capture = actions.capture, lambda w: frame
    try:
        actions._LAST_HIT.clear()
        row["korean_first_ms"] = timed(lambda: actions.find_text_on_screen(win, "제출하기"))
        points = []
        row["korean_again_ms"] = statistics.median(
            timed(lambda: points.append(actions.find_text_on_screen(win, "제출하기"))) for _ in range(3))
        row["korean_found"] = all(p and 1000 < p[0] < 1100 and 795 < p[1] < 830 for p in points)
    finally:
        actions.capture = real_capture

    def act_then_check() -> None:
        observe.OBSERVER.reported = observe.OBSERVER.latest = None
        if before:
            server.act([{"wait": 0}], **target)
            server.observe(include_ax=False, **target)
        else:
            server.act([{"wait": 0}], observe=True, **target)

    row["act_and_check_ms"] = statistics.median(timed(act_then_check) for _ in range(n))
    row["tool_calls"] = 2 if before else 1
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--n", type=int, default=5)
    args = ap.parse_args()
    binary = ROOT / "native" / "bin" / "testwin"
    binary.parent.mkdir(exist_ok=True)
    subprocess.run(["swiftc", "-O", "-swift-version", "5", str(ROOT / "scripts" / "testwin.swift"), "-o", str(binary)],
                   check=True)
    app = subprocess.Popen([str(binary), "600"], stdout=subprocess.PIPE, text=True)
    results: dict[str, list[dict]] = {"before": [], "after": []}
    loads = []
    try:
        wid = int(app.stdout.readline().split()[1])
        for _ in range(300):
            if win := next((w for w in driver.list_windows(on_screen_only=False) if w["window_id"] == wid and w["bounds"]["width"] > 300), None):
                break
            time.sleep(0.1)
        else:
            raise SystemExit("시험 창이 뜨지 않았습니다")
        time.sleep(1)
        with tempfile.TemporaryDirectory() as tmp:
            screen = str(Path(tmp) / "ko.png")
            korean_screen(Path(screen))
            for i in range(args.rounds):
                for arm in ("before", "after") if i % 2 == 0 else ("after", "before"):
                    loads.append(os.getloadavg()[0])
                    results[arm].append(measure(arm, win, screen, args.n))
                    print(i, arm, round(loads[-1], 1), results[arm][-1], flush=True)
    finally:
        app.kill()
        app.wait()
    summary = {arm: {k: (all(r[k] for r in rows) if k == "korean_found"
                         else round(statistics.median(r[k] for r in rows), 1)) for k in rows[0]}
               for arm, rows in results.items()}
    summary["load_average"] = [round(min(loads), 1), round(max(loads), 1)]
    out = ROOT / "runs" / "ab_bench3.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "rounds": results}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
