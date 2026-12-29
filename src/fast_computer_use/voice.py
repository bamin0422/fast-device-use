"""음성 앞단(기본: Mac 안에서만 처리).

듣기  ffmpeg(avfoundation 마이크) → 20ms 프레임 에너지로 말소리 감지(VAD)
끼어들기  말소리가 시작되면 즉시 PAUSE 플래그를 세우고(조작 일시정지) 재생 중인 say 를 끊는다
글자로  발화 WAV → FastComputerUseSTT.app(macOS 기기 내 음성 인식, requiresOnDeviceRecognition)
판단  "멈춰/정지/그만/스톱" → STOP 플래그(즉시 중지), "재개/계속" → 재개, 그 밖 → inbox.jsonl
말하기  macOS say (speak). 대화 판단은 MCP 를 부르는 에이전트가 listen 으로 받아서 한다.

외부 실시간 음성 API(OpenAI Realtime 등)는 FAST_COMPUTER_USE_REALTIME=openai 로만 켜지는 선택 사항이며 기본은 끕니다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import time
import wave
from pathlib import Path

import numpy as np

from fast_computer_use import safety

FFMPEG = os.environ.get("FAST_COMPUTER_USE_FFMPEG", "/opt/homebrew/bin/ffmpeg")
MIC = os.environ.get("FAST_COMPUTER_USE_MIC", "MacBook Pro 마이크")
VOICE = os.environ.get("FAST_COMPUTER_USE_SAY_VOICE", "Yuna")
STT_APP = safety.ROOT / "native" / "bin" / "FastComputerUseSTT.app"
INBOX = safety.STATE / "voice_inbox.jsonl"
SAY_PID = safety.STATE / "say.pid"
VOICE_PID = safety.STATE / "voice.pid"
SR, FRAME = 16000, 320  # 20ms

STOP_WORDS = re.compile(r"(멈춰|멈추|정지|그만|스톱|stop)", re.I)
RESUME_WORDS = re.compile(r"(재개|다시 시작|계속해)")


# ---- 말하기 ------------------------------------------------------------------

def speak(text: str, wait: bool = False) -> dict:
    hush()
    p = subprocess.Popen(["say", "-v", VOICE, text])
    SAY_PID.write_text(str(p.pid))
    if wait:
        p.wait()
    return {"spoken": text, "voice": VOICE}


def hush() -> None:
    """말하는 중이면 끊는다(끼어들기)."""
    if SAY_PID.exists():
        try:
            os.kill(int(SAY_PID.read_text()), signal.SIGTERM)
        except (OSError, ValueError):
            pass
        SAY_PID.unlink(missing_ok=True)


# ---- 글자로 바꾸기 -------------------------------------------------------------

def stt_status() -> str:
    out = safety.STATE / "stt_status.json"
    out.unlink(missing_ok=True)
    subprocess.run(["open", "-W", "-n", str(STT_APP), "--args", "--status", "--out", str(out)], timeout=20)
    try:
        return json.loads(out.read_text())["auth"]
    except Exception:
        return "unknown"


def transcribe(wav_path: str, locale: str = "ko-KR") -> dict:
    out = Path(wav_path).with_suffix(".json")
    out.unlink(missing_ok=True)
    t0 = time.perf_counter()
    subprocess.run(["open", "-W", "-n", str(STT_APP), "--args", wav_path, locale, "--out", str(out)], timeout=40)
    try:
        res = json.loads(out.read_text())
    except Exception as e:  # noqa: BLE001
        res = {"error": f"결과 없음: {e}"}
    res["wall_ms"] = round((time.perf_counter() - t0) * 1000)
    return res


def write_wav(path: str, pcm: np.ndarray) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.astype(np.int16).tobytes())


def handle_text(text: str) -> str:
    """인식된 발화를 처리하고 분류를 돌려준다."""
    if STOP_WORDS.search(text):
        safety.request_stop(f"음성: {text}")
        safety.PAUSE.unlink(missing_ok=True)
        speak("멈췄습니다")
        return "stop"
    if RESUME_WORDS.search(text):
        safety.clear_stop()
        speak("다시 시작합니다")
        return "resume"
    with INBOX.open("a", encoding="utf-8") as fp:
        fp.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "text": text}, ensure_ascii=False) + "\n")
    safety.PAUSE.unlink(missing_ok=True)
    return "command"


def read_inbox(since_line: int = 0) -> dict:
    if not INBOX.exists():
        return {"items": [], "next": 0}
    lines = INBOX.read_text(encoding="utf-8").splitlines()
    return {"items": [json.loads(x) for x in lines[since_line:]], "next": len(lines)}


# ---- 듣기 루프 -----------------------------------------------------------------

def mic_index(name: str) -> str:
    out = subprocess.run([FFMPEG, "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
                         capture_output=True, text=True).stderr
    audio = out.split("audio devices", 1)[-1]
    for m in re.finditer(r"\[(\d+)\] (.+)", audio):
        if name in m.group(2):
            return m.group(1)
    return "0"


def listen_loop(log=print) -> None:
    if os.environ.get("FAST_COMPUTER_USE_REALTIME", "off") != "off":
        log("외부 실시간 음성 API 는 이 빌드에 연결 코드가 없어 켤 수 없습니다. 기본(Mac 안 처리)으로 동작합니다.")
    VOICE_PID.write_text(str(os.getpid()))
    test_input = os.environ.get("FAST_COMPUTER_USE_VOICE_INPUT")  # 시험용: 마이크 대신 오디오 파일을 실시간 속도로 흘린다
    if test_input:
        idx, src = "file", ["-re", "-i", test_input]
    else:
        idx = mic_index(MIC)
        src = ["-f", "avfoundation", "-i", f":{idx}"]
    proc = subprocess.Popen([FFMPEG, "-hide_banner", "-loglevel", "error", *src,
                             "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"], stdout=subprocess.PIPE)
    floor, speech, silence, buf, started = 120.0, 0, 0, [], None
    log(f"듣는 중(입력 {idx}: {test_input or MIC}). '정지' 또는 '그만'이라고 말하면 즉시 중지합니다.")
    try:
        while True:
            raw = proc.stdout.read(FRAME * 2)
            if not raw:
                break
            pcm = np.frombuffer(raw, dtype=np.int16)
            rms = float(np.sqrt((pcm.astype(np.float32) ** 2).mean()))
            thr = max(floor * 3.0, 350.0)
            if started is None:
                floor = 0.98 * floor + 0.02 * min(rms, floor * 2)  # 소음 바닥을 천천히 따라간다
                speech = speech + 1 if rms > thr else 0
                buf = (buf + [pcm])[-15:]  # 시작 직전 300ms 를 함께 담는다
                if speech >= 3:  # 60ms 연속 → 말 시작
                    started = time.monotonic()
                    safety.PAUSE.write_text("voice")  # 끼어들기: 진행 중 조작을 잠시 멈춘다
                    hush()
                    log("말소리 감지 → 일시정지")
            else:
                buf.append(pcm)
                silence = silence + 1 if rms < thr * 0.6 else 0
                if silence >= 35 or time.monotonic() - started > 10:  # 700ms 침묵 또는 10초
                    wav = str(safety.STATE / f"utt_{int(time.time())}.wav")
                    write_wav(wav, np.concatenate(buf))
                    res = transcribe(wav)
                    text = (res.get("text") or "").strip()
                    kind = handle_text(text) if text else "empty"
                    if not text:
                        safety.PAUSE.unlink(missing_ok=True)
                    log(f"인식: '{text}' ({kind}, {res.get('wall_ms')}ms, 기기 내={res.get('on_device')}) {res.get('error', '')}")
                    Path(wav).unlink(missing_ok=True)
                    started, speech, silence, buf = None, 0, 0, []
    finally:
        proc.terminate()
        safety.PAUSE.unlink(missing_ok=True)
        VOICE_PID.unlink(missing_ok=True)


def voice_running() -> bool:
    try:
        os.kill(int(VOICE_PID.read_text()), 0)
        return True
    except (OSError, ValueError):
        return False


def start_daemon() -> dict:
    if voice_running():
        return {"running": True}
    log = open(safety.STATE / "voice.log", "a", encoding="utf-8")
    import sys
    subprocess.Popen([sys.executable, "-m", "fast_computer_use.voice", "listen"], stdout=log, stderr=log,
                     start_new_session=True)
    time.sleep(0.5)
    return {"running": voice_running(), "log": str(safety.STATE / "voice.log")}


def stop_daemon() -> dict:
    if voice_running():
        os.kill(int(VOICE_PID.read_text()), signal.SIGTERM)
    return {"running": False}


def main() -> None:
    ap = argparse.ArgumentParser(prog="fast-computer-use-voice")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("listen")
    sub.add_parser("status")
    s = sub.add_parser("say"); s.add_argument("text")
    t = sub.add_parser("transcribe"); t.add_argument("wav")
    a = ap.parse_args()
    if a.cmd == "listen":
        listen_loop(lambda m: print(time.strftime("%H:%M:%S"), m, flush=True))
    elif a.cmd == "status":
        print(json.dumps({"stt_auth": stt_status(), "listening": voice_running()}, ensure_ascii=False))
    elif a.cmd == "say":
        print(speak(a.text, wait=True))
    elif a.cmd == "transcribe":
        print(json.dumps(transcribe(a.wav), ensure_ascii=False))


if __name__ == "__main__":
    main()
