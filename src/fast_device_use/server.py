"""fast-device-use MCP 서버 (stdio).

도구: status, list_targets, observe, act, run_scenario, stop, resume, speak, listen, voice
판단은 이 서버를 부르는 에이전트(Claude Code 등)가 한다. API 자격 증명이 있으면 agent_task 로 모델 직접 판단도 쓸 수 있다.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP, Image

from fast_device_use import actions, driver, fx, relay, safety, scenario, update, voice
from fast_device_use.observe import OBSERVER

SETTLE_S = 0.15
mcp = FastMCP("fast-device-use", instructions=(
    "Mac 창, Android 기기, iPhone 미러링 창, 케이블로 연결한 iPhone(WDA)을 대신 조작합니다. 순서: list_targets → observe → act(여러 동작을 한 번에, observe=true 면 결과 화면까지 함께 받음). "
    "observe 는 대상마다 계속 도는 relay 의 최신 프레임에서 바뀐 영역만 잘라서 보내고, 바뀐 것이 없으면 이미지를 보내지 않습니다. "
    "접근성 트리 요약은 include_ax=true 로 요청할 때만 붙습니다. "
    "act 는 접근성 이름(element)이나 화면 글자(text)로 대상을 찾을 수 있으니, 확실하면 좌표 대신 그것을 쓰십시오. "
    "로그인·비밀번호 입력은 하지 않습니다. 메신저·메일 입력은 confirm_target(방 이름)이 필요합니다. "
    "중지 요청(Esc 길게, 음성 '정지', stop)이 있으면 모든 동작이 거부되며 resume 전까지 유지됩니다."))


def _target(app, pid, window_id, title_contains) -> dict:
    given = {"app": app, "pid": pid, "window_id": window_id, "title_contains": title_contains}
    return {k: v for k, v in given.items() if v is not None and v != ""}  # pid 0 은 Android 다


def _observation(res: dict) -> list:
    out: list = [json.dumps({k: v for k, v in res.items() if k not in ("image", "full_image")}, ensure_ascii=False)]
    if res.get("image"):
        out.append(Image(data=res["image"], format=res.get("image_format", "png")))
    return out


@mcp.tool()
def status() -> str:
    """준비 상태: 권한(읽기만), Android 기기, iPhone(WDA), 중지 여부, 표시창, 음성, API 자격 증명 유무(값은 보이지 않음)."""
    from fast_device_use import claude_loop
    info: dict = {"ready": driver.available(), "android": [d["serial"] for d in driver.android.list_devices()], "stopped": safety.stop_reason(),
                  "ios": [d["title"] for d in driver.ios.list_devices()] if hasattr(driver, "ios") else [],
                  "relays": relay.active(),
                  "overlay": safety.overlay_running(), "voice_listening": voice.voice_running(),
                  "api_credentials_present": claude_loop.has_credentials(),
                  "mode": "agent_task 가능" if claude_loop.has_credentials() else "MCP 전용(판단은 호출한 에이전트)"}
    try:
        p = driver.permissions()
        info["permissions"] = {"accessibility": p.get("accessibility"), "screen_recording": p.get("screen_recording")}
        if not (p.get("accessibility") and p.get("screen_recording")):
            info["ask_user"] = "손쉬운 사용·화면 기록 권한이 꺼져 있습니다. 사용자에게 이 서버를 띄운 앱(터미널 등)의 권한을 켜 달라고 요청하십시오(도구가 대신 누르지 않음)."
    except Exception as e:  # noqa: BLE001
        info["permissions_error"] = str(e)[:200]
    return json.dumps(info, ensure_ascii=False)


@mcp.tool()
def list_targets(app: str | None = None) -> str:
    """지금 화면에 보이는 창 목록(앞에서부터)."""
    wins = [w for w in driver.list_windows(app=app) if w["layer"] == 0 and w["bounds"]["width"] > 300]
    wins.sort(key=lambda w: w["z_index"])
    return json.dumps([{k: w.get(k) for k in ("app_name", "title", "pid", "window_id", "bounds")} for w in wins],
                      ensure_ascii=False)


@mcp.tool()
def observe(app: str | None = None, pid: int | None = None, window_id: int | None = None,
            title_contains: str | None = None, full: bool = False, include_ax: bool = False):
    """대상 창을 관찰한다. 대상마다 계속 도는 relay 의 최신 프레임을 쓰며, 이전 관찰 이후 바뀐 영역만 잘라 이미지로 준다.
    바뀐 것이 없으면 이미지 없이 changed=false 만 준다. full=true 면 전체 창 이미지를 준다.
    include_ax 기본값은 false 다(0.1.2 까지는 true). 접근성 트리 요약이 필요할 때만 true 로 준다.
    결과의 relay 항목: used=true 면 relay 프레임, false 면 단발 캡처로 돌아갔고 reason 에 이유가 있다.
    좌표는 전체 창 이미지 픽셀이다(잘린 이미지라면 image_offset 을 더한다)."""
    win = actions.resolve_window(_target(app, pid, window_id, title_contains))
    return _observation(OBSERVER.observe(win, include_ax=include_ax, full=full))


@mcp.tool()
def act(steps: list[dict], app: str | None = None, pid: int | None = None, window_id: int | None = None,
        title_contains: str | None = None, observe: bool = False, settle_timeout: float = relay.SETTLE_MAX_S):
    """동작 여러 개를 중간 관찰 없이 차례로 실행한다(첫 실패에서 멈춤). 실제 커서가 대상까지 움직인다.
    동작 형식: {"click": {"x":..,"y":..}} | {"click": {"element": "이름", "role": "AXButton"}} |
    {"click": {"text": "화면 글자"}} | {"type": {"text": "...", "expect_title": "...", "confirm_target": "방 이름"}} |
    {"key": "return"} | {"key": {"key": "l", "modifiers": ["cmd"]}} | {"scroll": {"direction": "down", "amount": 3}} |
    {"wait": 0.5} | {"wait_for": {"text": "...", "timeout": 8}}
    observe=true 면 조작 뒤 바뀐 영역 이미지까지 함께 돌려준다(결과 확인용 observe 를 따로 부를 필요가 없다).
    이때 조작이 끝난 뒤의 프레임만 쓰고, 화면이 바뀌면 멈출 때까지, 바뀌지 않으면 settle_timeout 초(기본 2)까지 기다린다.
    바뀌지 않았으면 changed_after_action=false 로 알린다. 접근성 트리 요약은 붙이지 않는다."""
    target = _target(app, pid, window_id, title_contains)
    result = actions.run_actions(target, steps, prefetch=not observe, observe=bool(observe))
    out = json.dumps(result, ensure_ascii=False)
    if not observe or not result["window"].get("window_id"):
        return out
    try:
        win = actions.resolve_window({k: result["window"][k] for k in ("pid", "window_id")})
        obs = OBSERVER.observe(win, include_ax=False, settle_s=max(0.0, min(float(settle_timeout), 30.0)),
                               fallback_sleep=SETTLE_S)
        return [out, *_observation(obs)]
    except (actions.ActionError, driver.DriverError) as e:  # 조작으로 창이 닫힌 경우: 조작 결과는 그대로 전한다
        return [out, f"관찰 실패: {e}"]


@mcp.tool()
def run_scenario(path: str, record: bool = True) -> str:
    """YAML 시나리오를 실행해 단계별 합격·불합격, 영상(mp4), 조작 기록, 보고서를 남긴다."""
    p = Path(path)
    if not p.is_absolute():
        p = safety.WORK / p
    r = scenario.run(str(p), record=record)
    return json.dumps({k: r.get(k) for k in ("status", "passed", "failed", "avg_step_ms", "total_ms", "run_dir",
                                             "video", "reason", "stop_reason")} |
                      {"steps": [{k: s[k] for k in ("index", "name", "passed", "fails", "ms")} for s in r["steps"]]},
                      ensure_ascii=False)


@mcp.tool()
def stop(reason: str = "사용자 요청") -> str:
    """즉시 중지. 이후 모든 조작이 거부된다(resume 으로 해제)."""
    safety.request_stop(reason)
    relay.stop_all("중지 요청")
    return json.dumps({"stopped": True, "reason": reason}, ensure_ascii=False)


@mcp.tool()
def resume() -> str:
    """중지·일시정지를 해제한다. 사용자가 재개를 원할 때만 부른다."""
    safety.clear_stop()
    return json.dumps({"stopped": False})


@mcp.tool()
def speak(text: str) -> str:
    """macOS say 로 말한다. 사용자가 말을 시작하면 끊긴다."""
    return json.dumps(voice.speak(text), ensure_ascii=False)


@mcp.tool()
def listen(since: int = 0) -> str:
    """음성 앞단이 받아 적은 사용자 발화(중지·재개 명령 제외). next 를 다음 since 로 넘긴다."""
    return json.dumps(voice.read_inbox(since), ensure_ascii=False)


@mcp.tool()
def voice_control(on: bool) -> str:
    """음성 앞단(Mac 안에서 듣기·인식) 켜기/끄기. 말하면 진행 중 조작이 잠시 멈춘다(끼어들기)."""
    return json.dumps(voice.start_daemon() if on else voice.stop_daemon(), ensure_ascii=False)


@mcp.tool()
def agent_task(goal: str, app: str | None = None, pid: int | None = None, effort: str = "low") -> str:
    """(API 자격 증명이 있을 때만) 모델이 직접 화면을 보며 목표를 수행한다. 없으면 거부한다."""
    from fast_device_use import claude_loop
    if not claude_loop.has_credentials():
        return json.dumps({"error": "API 자격 증명이 없습니다. 이 서버는 MCP 전용으로 동작하며, 판단은 호출한 에이전트가 합니다."},
                          ensure_ascii=False)
    return json.dumps(claude_loop.run_task(goal, _target(app, pid, None, None), effort=effort),
                      ensure_ascii=False, default=str)


def _cleanup() -> None:
    relay.stop_all()
    safety.stop_children()
    fx.stop()


def main() -> None:
    argparse.ArgumentParser(prog="fast-device-use mcp", description=__doc__,
                            formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()

    def on_term(*_):
        _cleanup()
        os._exit(0)  # 표준 입력을 읽는 스레드가 남아 있어 보통 종료는 멈춘다

    signal.signal(signal.SIGTERM, on_term)
    if hasattr(signal, "SIGHUP"):  # 터미널 · SSH 가 닫힐 때
        signal.signal(signal.SIGHUP, on_term)
    update.start_background()  # 하루 한 번 새 버전 확인(백그라운드, stdout 에는 쓰지 않는다)
    try:
        mcp.run()
    except KeyboardInterrupt:
        pass
    finally:
        _cleanup()
        # MCP 가 표준 출력의 버퍼를 닫고 끝난다. 종료 때 다시 flush 하면 ValueError 가 나므로 바꿔 둔다.
        sys.stdout = sys.__stdout__ = open(os.devnull, "w")


if __name__ == "__main__":
    main()
