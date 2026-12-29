"""내장 화면 영상 녹화(ffmpeg avfoundation). 실제 포인터와 클릭 표시가 영상에 찍힌다.

화면 번호는 FAST_COMPUTER_USE_SCREEN(기본 0)이다.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

FFMPEG = os.environ.get("FAST_COMPUTER_USE_FFMPEG", "/opt/homebrew/bin/ffmpeg")
SCREEN = int(os.environ.get("FAST_COMPUTER_USE_SCREEN", "0"))


def _device_index(screen: int) -> str:
    out = subprocess.run([FFMPEG, "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
                         capture_output=True, text=True).stderr
    m = re.search(rf"\[(\d+)\] Capture screen {screen}\b", out)
    if not m:
        raise RuntimeError(f"Capture screen {screen} 장치를 찾지 못했습니다")
    return m.group(1)


class ScreenRecorder:
    def __init__(self, out_path: str, fps: int = 15, width: int = 1512):
        self.out = out_path
        self.fps, self.width = fps, width
        self.proc: subprocess.Popen | None = None
        self.t0 = 0.0

    def start(self) -> None:
        idx = _device_index(SCREEN)
        Path(self.out).parent.mkdir(parents=True, exist_ok=True)
        self.proc = subprocess.Popen(
            [FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
             "-f", "avfoundation", "-capture_cursor", "1", "-capture_mouse_clicks", "1",
             "-framerate", str(self.fps), "-pixel_format", "nv12", "-i", f"{idx}:none",
             "-vf", f"scale={self.width}:-2", "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "30", "-pix_fmt", "yuv420p", "-movflags", "+faststart", self.out],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.t0 = time.time()
        time.sleep(0.8)  # 장치가 열릴 때까지

    def stop(self) -> dict:
        if not self.proc:
            return {}
        try:
            self.proc.communicate(input=b"q", timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
        ok = Path(self.out).exists() and Path(self.out).stat().st_size > 1000
        return {"path": self.out, "ok": ok, "seconds": round(time.time() - self.t0, 1),
                "bytes": Path(self.out).stat().st_size if ok else 0}
