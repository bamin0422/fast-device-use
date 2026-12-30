"""선택 경로: Anthropic API 자격 증명이 있을 때만, 모델이 직접 화면을 보고 판단한다.

자격 증명이 없으면(이 Mac 의 기본 상태) 쓰지 않는다. 그때는 MCP 서버만 동작하고,
판단은 MCP 를 부르는 Claude Code 에이전트가 한다.

확인한 값(claude-api 스킬 + 공식 computer use 문서, 2026-12-23)
- 모델: claude-opus-5-5 (스킬 모델 표와 공식 문서 지원 목록 양쪽에 있음)
  claude-opus-5-6 은 공식 문서 지원 목록에는 있으나 스킬 모델 표에 없어 기본값으로 쓰지 않는다(FAST_DEVICE_USE_MODEL 로 바꿀 수 있음).
- 도구: {"type": "computer_toolset_20260801"} (이름·화면 크기 없음, 베타 헤더 없음, 결과마다 toolset_name 되돌림)
- 거부 대비: server-side fallbacks(beta server-side-fallback-2026-07-01, fallbacks="default")

속도 장치: 낮은 effort(단순 단계), 시스템 프롬프트·도구 정의 prompt caching, 스트리밍 중
tool_use 블록이 끝나는 즉시 실행(응답 전체를 기다리지 않음), 쓰지 않는 멤버 도구는 configs 로 끔.
이 모듈은 API 키가 없는 환경에서 만들어져 실제 호출로 검증하지 못했다.
"""
from __future__ import annotations

import base64
import io
import os
import time

from fast_device_use import actions, driver, relay, safety
from fast_device_use.observe import capture, window_to_screen

MODEL = os.environ.get("FAST_DEVICE_USE_MODEL", "claude-opus-5-5")
SYSTEM = ("당신은 Mac 화면의 창 하나를 조작합니다. 스크린샷 좌표는 받은 이미지의 픽셀입니다. "
          "로그인·비밀번호 입력은 하지 말고 사람에게 넘기십시오. 메신저·메일에서 보내기 전에는 받는 대상을 말로 확인하십시오. "
          "알고 있는 동작은 한 턴에 여러 개를 이어서 요청하십시오.")
TOOLSET = {"type": "computer_toolset_20260801",
           "configs": {k: {"enabled": False} for k in
                       ("left_click_drag", "left_mouse_down", "left_mouse_up", "hold_key", "middle_click")},
           "cache_control": {"type": "ephemeral"}}
NOT_EXECUTED = "Not executed: an earlier computer action in this turn failed."


def has_credentials() -> bool:
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    d = os.path.expanduser("~/.config/anthropic")  # ant auth login 프로필(파일이 있어야 인정)
    return os.path.isdir(d) and any(os.scandir(d))


class Session:
    def __init__(self, target: dict):
        self.target = target
        self.win = actions.resolve_window(target)
        self.frame = None
        self.stats = {"model_calls": 0, "input_tokens": 0, "output_tokens": 0, "cache_read": 0, "actions": 0}

    def screenshot_block(self) -> list[dict]:
        # 대상의 relay 가 마지막 조작 뒤에 받은 프레임을 쓰고, 없으면 새로 캡처한다.
        self.frame = relay.frame_now(self.win) or capture(self.win)
        data = base64.b64encode(self.frame.png).decode()
        media = "image/jpeg" if self.frame.fmt == "jpeg" else "image/png"
        return [{"type": "image", "source": {"type": "base64", "media_type": media, "data": data}}]

    def _pt(self, xy):
        return window_to_screen(self.frame.win, self.frame.scale, xy[0], xy[1])

    def execute(self, name: str, inp: dict):
        safety.checkpoint()
        self.stats["actions"] += 1
        if name == "screenshot":
            return self.screenshot_block()
        if name == "zoom":
            from PIL import Image
            x0, y0, x1, y1 = inp["region"]
            out = io.BytesIO()
            Image.open(io.BytesIO(self.frame.png)).crop((x0, y0, x1, y1)).save(out, "PNG")
            data = base64.b64encode(out.getvalue()).decode()
            return [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}}]
        if name in ("left_click", "double_click", "triple_click", "right_click"):
            if "coordinate" not in inp:
                raise ValueError("coordinate 가 필요합니다")
            count = {"double_click": 2, "triple_click": 3}.get(name, 1)
            relay.begin_action(self.win)
            driver.click_screen_point(self.win, *self._pt(inp["coordinate"]), count=count)
            relay.note_action(self.win)
            return "OK"
        if name == "type":
            r = actions.run_actions(self.target, [{"type": {"text": inp["text"]}}], prefetch=False)
            if not r["ok"]:
                raise ValueError(r["error"])
            return "OK"
        if name == "key":
            parts = [p.strip() for p in inp["text"].split("+")]
            mods = [{"super": "cmd", "meta": "cmd", "alt": "option"}.get(m.lower(), m.lower()) for m in parts[:-1]]
            for _ in range(int(inp.get("repeat", 1))):
                r = actions.run_actions(self.target, [{"key": {"key": parts[-1].lower(), "modifiers": mods}}],
                                        prefetch=False)
                if not r["ok"]:
                    raise ValueError(r["error"])
            return "OK"
        if name == "scroll":
            relay.begin_action(self.win)
            driver.scroll(self.win, inp["scroll_direction"], int(inp.get("scroll_amount", 3)))
            relay.note_action(self.win)
            return "OK"
        if name == "wait":
            time.sleep(min(float(inp.get("duration", 1)), 10))
            return "OK"
        if name in ("mouse_move", "cursor_position"):
            return "OK"
        raise ValueError(f"지원하지 않는 동작: {name}")


def run_task(goal: str, target: dict, *, effort: str = "low", max_turns: int = 15) -> dict:
    try:
        import anthropic  # 선택 의존성: uv sync --extra api
    except ImportError:
        return {"done": False, "error": "anthropic 패키지가 없습니다. uv sync --extra api 로 설치하십시오."}

    client = anthropic.Anthropic()
    s = Session(target)
    safety.overlay_start()
    messages: list = [{"role": "user", "content": [{"type": "text", "text": goal}, *s.screenshot_block()]}]
    for _ in range(max_turns):
        results, failed = [], False
        with client.beta.messages.stream(
            model=MODEL, max_tokens=16000,
            system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            tools=[TOOLSET], messages=messages, output_config={"effort": effort},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        ) as stream:
            for event in stream:
                # tool_use 블록이 끝나는 즉시 실행한다(나머지 응답을 기다리지 않음).
                if event.type != "content_block_stop":
                    continue
                block = stream.current_message_snapshot.content[event.index]
                if block.type != "tool_use" or getattr(block, "toolset_name", None) != "computer":
                    continue
                res = {"type": "tool_result", "tool_use_id": block.id, "toolset_name": "computer"}
                if failed:
                    res.update(content=NOT_EXECUTED, is_error=True)
                else:
                    try:
                        res["content"] = s.execute(block.name, block.input)
                    except Exception as e:  # noqa: BLE001
                        res.update(content=f"Error: {e}", is_error=True)
                        failed = True
                results.append(res)
            msg = stream.get_final_message()
        s.stats["model_calls"] += 1
        u = msg.usage
        s.stats["input_tokens"] += u.input_tokens
        s.stats["output_tokens"] += u.output_tokens
        s.stats["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
        messages.append({"role": "assistant", "content": msg.content})
        if msg.stop_reason == "refusal" or not results:
            return {"done": msg.stop_reason != "refusal", "stop_reason": msg.stop_reason, "stats": s.stats,
                    "text": "".join(b.text for b in msg.content if b.type == "text")}
        if failed:
            effort = "medium"  # 실패한 뒤에는 한 단계 깊게 생각하게 한다
        messages.append({"role": "user", "content": results})
    return {"done": False, "stop_reason": "max_turns", "stats": s.stats}
