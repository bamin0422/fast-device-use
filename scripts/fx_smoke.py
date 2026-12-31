"""조작 효과 실기 확인(Windows 데스크톱, Linux Xvfb). 효과가 AI 가 보는 화면과 조작을 바꾸지 않는지 본다.

  uv run python scripts/fx_smoke.py                       # Windows
  xvfb-run -a sh -c 'openbox & sleep 2; uv run python scripts/fx_smoke.py'                 # 합성기 없는 X11
  xvfb-run -a sh -c 'openbox & xcompmgr & sleep 2; uv run python scripts/fx_smoke.py'      # 합성기가 있는 X11

시험 창을 띄우고, 효과 도우미에 창 빛·커서·누름을 보낸 뒤 다음을 확인한다.
- 창 캡처(AI 가 받는 화면)가 효과를 켜기 전과 같다
- 누를 자리의 가림 판정(is_top)이 그대로 시험 창이다(효과 창이 클릭을 가로채지 않는다)
- 앞 창(포커스)이 바뀌지 않는다
- Windows: 효과 창의 확장 스타일(클릭 통과·활성화 안 함·작업 표시줄 없음)과 캡처 제외(WDA_EXCLUDEFROMCAPTURE),
  화면 전체 캡처(BitBlt)에도 효과가 찍히지 않는다
- Linux: 합성기가 없으면 도우미가 창을 만들지 않고 종료 코드 3 으로 끝난다. 있으면 효과 창의 입력 영역이 비어 있다
- 켬·끔 시간: 클릭 경로(fx.move + fx.click)가 부르는 쪽에 더하는 시간. 켬은 실제 도우미가 그리는 중에 잰다
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
HELPER = [sys.executable, "-P", "-m", "fast_device_use", "fx"]  # 제품과 같은 실행 명령(fx._command)


def diff(a, b) -> float:
    return float(np.abs(np.asarray(a, np.int16) - np.asarray(b, np.int16)).mean())


def start_window():
    app = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "testinput_tk.py")], stdout=subprocess.PIPE,
                           text=True, encoding="utf-8")
    app.stdout.readline()  # ready
    if sys.platform == "win32":
        from fast_device_use import _win32 as plat
    else:
        from fast_device_use import _x11 as plat
    for _ in range(50):
        for w in plat.windows():
            if "fast-device-use testinput" in w["title"]:
                time.sleep(1.0)  # 처음 그리기를 기다린다
                return app, plat, w
        time.sleep(0.2)
    app.kill()
    raise SystemExit("시험 창을 찾지 못했습니다")


def click_cost(on: bool, n: int = 200) -> dict:
    """actions 의 클릭 경로와 같은 호출(fx.enabled → fx.move → fx.click)이 걸리는 시간(µs).

    켬은 도우미가 테두리·조명·커서를 모두 그리는 중에 잰다(화면 왼쪽 위 640x400 을 대상 창으로 준다).
    """
    from fast_device_use import fx
    saved = os.environ.get("FAST_DEVICE_USE_FX")
    os.environ["FAST_DEVICE_USE_FX"] = "1" if on else "0"
    try:
        fx.stop()
        fx.flush(2)
        if on:
            fx.frame({"window_id": 0, "bounds": {"x": 0, "y": 0, "width": 640, "height": 400}})
            fx.move(50, 50, ms=0)
            fx.flush(10)  # 도우미를 미리 띄운다
            time.sleep(1.0)
            if not fx.enabled():
                return {"error": "도우미가 떠 있지 않습니다"}
        ts = []
        for i in range(n):
            t = time.perf_counter()
            if fx.enabled():
                fx.move(200 + i % 50, 200, ms=220)
                fx.click(200 + i % 50, 200)
            ts.append((time.perf_counter() - t) * 1e6)
            time.sleep(0.01)  # 도우미가 그리는 동안 이어서 부른다
        alive = fx.enabled()
        fx.flush(5)
        fx.stop()
    finally:
        if saved is None:
            os.environ.pop("FAST_DEVICE_USE_FX", None)
        else:
            os.environ["FAST_DEVICE_USE_FX"] = saved
    ts.sort()
    out = {"median_us": round(ts[n // 2], 1), "p95_us": round(ts[int(n * 0.95)], 1), "max_us": round(ts[-1], 1)}
    if on and not alive:
        out["error"] = "재는 동안 도우미가 죽었습니다"
    return out


def probe() -> tuple[int, dict]:
    p = subprocess.run([*HELPER, "--probe"], capture_output=True, text=True, encoding="utf-8", timeout=60)
    lines = p.stdout.strip().splitlines()
    return p.returncode, (json.loads(lines[-1]) if lines else {})


def helper_windows_win() -> list[int]:
    """보이는 효과 창. 프로세스 번호로 찾지 않고 창 클래스 이름으로 찾는다.

    venv 의 python.exe 는 실제 파이썬을 자식 프로세스로 띄우므로 Popen 의 pid 와 창 주인 pid 가 다르다.
    """
    import ctypes
    from ctypes import wintypes as W
    from fast_device_use.fx_win import CLASS_NAME
    user32 = ctypes.windll.user32
    out = []
    proc = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)

    def visit(hwnd, _):
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, name, 64)
        if name.value == CLASS_NAME and user32.IsWindowVisible(hwnd):
            out.append(int(hwnd))
        return True

    user32.EnumWindows(proc(visit), 0)
    return out


def check_windows_styles(hwnds: list[int]) -> dict:
    import ctypes
    from ctypes import wintypes as W
    user32 = ctypes.windll.user32
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [W.HWND, ctypes.c_int]
    need = 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000 | 0x00000008  # LAYERED TRANSPARENT TOOLWINDOW NOACTIVATE TOPMOST
    build = sys.getwindowsversion().build
    report = {"windows": len(hwnds), "build": build, "styles_ok": True, "affinity": []}
    for h in hwnds:
        ex = user32.GetWindowLongPtrW(h, -20)
        if ex & need != need or ex & 0x00040000:  # WS_EX_APPWINDOW 이면 작업 표시줄에 나온다
            report["styles_ok"] = False
        aff = W.DWORD()
        user32.GetWindowDisplayAffinity(h, ctypes.byref(aff))
        report["affinity"].append(aff.value)
    return report


def check_input_shape_x11(helper_pid: int, target_id: int) -> dict:
    """효과 창(시험 창도 창 관리자 창도 아닌 override-redirect ARGB 창)의 입력 영역이 비었는가."""
    from Xlib import X, display
    from Xlib.ext import shape
    d = display.Display()
    root = d.screen().root
    found, empty = 0, 0
    for child in root.query_tree().children:
        a = child.get_attributes()
        if not a.override_redirect or a.map_state != X.IsViewable or child.get_geometry().depth != 32:
            continue
        found += 1
        if not child.shape_get_rectangles(shape.SK.Input).rectangles:
            empty += 1
    d.close()
    return {"effect_windows": found, "input_empty": empty}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    code, info = probe()
    print("probe", code, json.dumps(info, ensure_ascii=False))
    if sys.platform == "linux" and not info.get("ok"):
        assert code == 3, code  # 그릴 수 없는 화면: 창을 만들지 않고 3 으로 끝난다
        print("효과를 그릴 수 없는 화면이므로 효과 없이 끝납니다(정상)")
        return
    assert code == 0 and info.get("ok"), (code, info)

    app, plat, w = start_window()
    report: dict = {}
    helper = None
    try:
        wid = w["window_id"]
        b = w["bounds"]
        x, y = b["x"] + 300, b["y"] + 110  # Click 버튼 가운데(창 내용 영역 기준 300, 110)
        plat.activate(wid)
        time.sleep(0.5)
        front = plat.active_window()
        before, _ = plat.capture(wid)
        if sys.platform == "win32":
            from PIL import ImageGrab
            screen_before = ImageGrab.grab(bbox=(int(b["x"]), int(b["y"]), int(b["x"] + b["width"]), int(b["y"] + b["height"])))
        helper = subprocess.Popen(HELPER, stdin=subprocess.PIPE, text=True, encoding="utf-8",
                                  env={**os.environ, "PYTHONUNBUFFERED": "1"})
        send = lambda m: (helper.stdin.write(json.dumps(m) + "\n"), helper.stdin.flush())  # noqa: E731
        send({"k": "frame", "wid": wid, "x0": b["x"], "y0": b["y"], "x1": b["x"] + b["width"], "y1": b["y"] + b["height"]})
        send({"k": "move", "x": x - 120, "y": y + 80, "ms": 0})
        time.sleep(0.6)
        send({"k": "move", "x": x, "y": y, "ms": 220})
        send({"k": "click", "x": x, "y": y})
        time.sleep(0.45)  # 물결이 한창일 때
        report["helper_alive"] = helper.poll() is None
        after, _ = plat.capture(wid)
        report["capture_diff"] = round(diff(before, after), 3)
        report["is_top"] = bool(plat.is_top(wid, x, y))
        report["is_top_on_ring"] = bool(plat.is_top(wid, x + 30, y))
        report["focus_kept"] = plat.active_window() == front
        if sys.platform == "win32":
            screen_after = ImageGrab.grab(bbox=(int(b["x"]), int(b["y"]), int(b["x"] + b["width"]), int(b["y"] + b["height"])))
            report["screen_diff"] = round(diff(screen_before, screen_after), 3)
            report.update(check_windows_styles(helper_windows_win()))
        else:
            report.update(check_input_shape_x11(helper.pid, wid))
        send({"k": "quit"})
        helper.wait(timeout=10)
        report["helper_exit"] = helper.returncode
    finally:
        if helper and helper.poll() is None:
            helper.kill()
        app.kill()
    report["click_cost_off"] = click_cost(False)
    report["click_cost_on"] = click_cost(True)
    print("fx", json.dumps(report, ensure_ascii=False))
    fails = []
    if "error" in report["click_cost_on"]:
        fails.append(f"켬 측정 실패: {report['click_cost_on']}")
    elif report["click_cost_on"]["median_us"] > 2000:
        fails.append(f"효과가 클릭 경로를 늦춥니다: {report['click_cost_on']}")
    if not report["helper_alive"]:
        fails.append("도우미가 죽었습니다")
    if report["capture_diff"] > 0.5:
        fails.append(f"창 캡처에 효과가 섞였습니다(평균 차이 {report['capture_diff']})")
    if not (report["is_top"] and report["is_top_on_ring"]):
        fails.append("효과 창이 가림 판정을 바꿨습니다")
    if not report["focus_kept"]:
        fails.append("효과가 앞 창을 바꿨습니다")
    if sys.platform == "win32":
        if not report["windows"]:
            fails.append("효과 창이 없습니다")
        if not report["styles_ok"]:
            fails.append("효과 창 스타일이 다릅니다")
        if report["build"] >= 19041:
            if any(a != 0x11 for a in report["affinity"]):
                fails.append(f"캡처 제외가 걸리지 않았습니다: {report['affinity']}")
            if report["screen_diff"] > 0.5:
                fails.append(f"화면 캡처에 효과가 찍혔습니다(평균 차이 {report['screen_diff']})")
    else:
        if not report["effect_windows"] or report["input_empty"] != report["effect_windows"]:
            fails.append(f"입력 영역이 빈 효과 창이 아닙니다: {report}")
    if fails:
        raise SystemExit("; ".join(fails))


if __name__ == "__main__":
    main()
