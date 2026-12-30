"""YAML 시나리오 실행기: 단계별 합격·불합격, 영상, 조작 기록, 보고서.

형식 (scenarios/*.yaml 참고)
  name: 이름
  setup:
    launch_browser: {url: ..., frame: [x, y, w, h]}   # 별도 프로필 브라우저를 띄운다
  target: {app: "Google Chrome"}                   # launch_browser 를 쓰면 생략(띄운 pid 로 고정)
  manual_preconditions: [사람이 미리 해 둘 일]      # 로그인 등. 도구는 로그인하지 않는다
  steps:
    - name: 단계 이름
      do: [ {click: ...}, {type: ...}, {key: return} ]   # actions.py 형식
      expect: {title_contains: ..., text: ..., text_absent: ...}
  teardown: {quit_launched: true}
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

import yaml

from fast_device_use import actions, driver, relay, safety
from fast_device_use.recorder import ScreenRecorder

ROOT = safety.ROOT
RUNS = safety.WORK / "runs"
BROWSER = os.environ.get("FAST_DEVICE_USE_BROWSER", "Google Chrome")
PROFILE = safety.WORK / ".browser-profile"


def launch_browser(url: str, frame: list[int] | None = None, timeout: float = 15,
                   extra_args: list[str] | None = None) -> dict:
    """크롬 계열 브라우저를 별도 프로필로 한 번 더 띄운다. 로그인 없는 빈 프로필이라 평소 창과 섞이지 않는다."""
    x, y, w, h = frame or [60, 40, 1300, 880]
    PROFILE.mkdir(exist_ok=True)
    for old in _browser_pids():  # 같은 프로필이 떠 있으면 새 창이 그쪽에 붙으므로 먼저 닫는다
        quit_browser(old)
    for _ in range(30):
        if not _browser_pids():
            break
        time.sleep(0.2)
    subprocess.run(["open", "-na", BROWSER, "--args", f"--user-data-dir={PROFILE}", "--no-first-run",
                    "--no-default-browser-check", f"--window-position={x},{y}", f"--window-size={w},{h}",
                    *(extra_args or []), "--new-window", url], check=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for pid in _browser_pids():
            wins = [w_ for w_ in driver.list_windows(pid=pid)
                    if w_["layer"] == 0 and w_["bounds"]["width"] > 300]
            if wins:
                return {"pid": pid, "window_id": wins[0]["window_id"]}
        time.sleep(0.4)
    raise RuntimeError(f"{BROWSER} 시연 창이 뜨지 않았습니다")


def _browser_pids() -> list[int]:
    out = subprocess.run(["pgrep", "-f", f"user-data-dir={PROFILE}"], capture_output=True, text=True).stdout
    pids = []
    for p in out.split():
        cmd = subprocess.run(["ps", "-p", p, "-o", "command="], capture_output=True, text=True).stdout
        if f"/Contents/MacOS/{BROWSER}" in cmd and "--type=" not in cmd:
            pids.append(int(p))
    return pids


def quit_browser(pid: int) -> None:
    cmd = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
    if str(PROFILE) in cmd:  # 내가 띄운 별도 프로필 인스턴스만 끈다
        os.kill(pid, signal.SIGTERM)


def check_expect(win: dict, exp: dict) -> list[str]:
    fails = []
    if not exp:
        return fails
    title = actions.current_title(win)
    if "title_contains" in exp and exp["title_contains"] not in title:
        fails.append(f"창 제목에 '{exp['title_contains']}' 없음 (지금: '{title}')")
    for t in ([exp["text"]] if isinstance(exp.get("text"), str) else exp.get("text", [])):
        if not actions.text_visible(win, t):
            fails.append(f"화면에 '{t}' 없음")
    for t in ([exp["text_absent"]] if isinstance(exp.get("text_absent"), str) else exp.get("text_absent", [])):
        if actions.text_visible(win, t):
            fails.append(f"화면에 '{t}' 가 남아 있음")
    return fails


def run(path: str, *, record: bool = True, keep_open: bool = False) -> dict:
    spec = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    run_dir = RUNS / f"{time.strftime('%Y%m%d-%H%M%S')}-{Path(path).stem}"
    (run_dir / "shots").mkdir(parents=True, exist_ok=True)
    shutil.copy(path, run_dir / "scenario.yaml")
    report: dict = {"name": spec.get("name"), "scenario": str(path), "run_dir": str(run_dir),
                    "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "steps": []}
    if spec.get("manual_preconditions") and not spec.get("ready"):
        report.update(status="skipped", reason="사람이 먼저 할 일(manual_preconditions)이 있어 실행하지 않았습니다. "
                      "로그인 등을 마친 뒤 ready: true 로 실행하십시오.", preconditions=spec["manual_preconditions"])
        (run_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report

    safety.overlay_start()
    launched = None
    target = spec.get("target") or {}
    if (spec.get("setup") or {}).get("launch_browser"):
        le = spec["setup"]["launch_browser"]
        launched = launch_browser(le["url"], le.get("frame"))
        target = {"pid": launched["pid"]}
        time.sleep(float(le.get("settle_s", 2.0)))
    rec = ScreenRecorder(str(run_dir / "recording.mp4")) if record else None
    if rec:
        rec.start()
    t_all = time.perf_counter()
    status = "passed"
    try:
        for i, st in enumerate(spec.get("steps", []), 1):
            t0 = time.perf_counter()
            res = actions.run_actions(target, st.get("do", []), prefetch=False)
            win = actions.resolve_window(target)
            fails = [] if res["ok"] else [res["error"]]
            if res["ok"]:
                fails += check_expect(win, st.get("expect") or {})
            # 단계 화면은 relay 가 조작 뒤에 받아 둔 프레임을 쓴다. 없으면 새로 캡처한다.
            frame = relay.frame_now(win)
            shot = run_dir / "shots" / f"{i:02d}.{'jpg' if frame and frame.fmt == 'jpeg' else 'png'}"
            try:
                if frame:
                    shot.write_bytes(frame.png)
                else:
                    driver.window_screenshot(win["pid"], win["window_id"], str(shot), max_dim=1280)
            except (driver.DriverError, OSError):
                shot = None
            step = {"index": i, "name": st.get("name", f"단계 {i}"), "passed": not fails, "fails": fails,
                    "ms": round((time.perf_counter() - t0) * 1000), "action_ms": res["ms"],
                    "actions": res["done"], "screenshot": str(shot) if shot else None}
            report["steps"].append(step)
            if fails:
                status = "failed"
                if not st.get("continue_on_fail"):
                    break
    except safety.Stopped as e:
        status = "stopped"
        report["stop_reason"] = str(e)
    finally:
        report["total_ms"] = round((time.perf_counter() - t_all) * 1000)
        if rec:
            time.sleep(0.6)
            report["video"] = rec.stop()
        if launched and not keep_open and (spec.get("teardown") or {}).get("quit_launched", True):
            quit_browser(launched["pid"])
    steps = report["steps"]
    report["status"] = status
    report["passed"] = sum(s["passed"] for s in steps)
    report["failed"] = sum(not s["passed"] for s in steps)
    report["avg_step_ms"] = round(sum(s["ms"] for s in steps) / len(steps)) if steps else None
    report["driver_calls"] = driver.TIMING.calls
    (run_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "report.md").write_text(_markdown(report), encoding="utf-8")
    return report


def _markdown(r: dict) -> str:
    lines = [f"# 시나리오 실행 결과: {r.get('name')}", "",
             f"- 판정: **{ {'passed': '합격', 'failed': '불합격', 'stopped': '중지됨'}.get(r['status'], r['status']) }**",
             f"- 시작: {r['started']} · 전체 {r.get('total_ms', 0) / 1000:.1f}초 · 단계 평균 {(r.get('avg_step_ms') or 0) / 1000:.2f}초",
             f"- 영상: `{(r.get('video') or {}).get('path', '없음')}`", "",
             "| # | 단계 | 판정 | 시간 | 비고 |", "|---|---|---|---|---|"]
    for s in r["steps"]:
        note = "; ".join(s["fails"]) or ", ".join(f"{a['kind']}({a.get('via', '')})" for a in s["actions"])
        lines.append(f"| {s['index']} | {s['name']} | {'합격' if s['passed'] else '불합격'} | {s['ms'] / 1000:.2f}초 | {note} |")
    return "\n".join(lines) + "\n"
