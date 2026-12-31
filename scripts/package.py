"""단독 실행 파일을 만들어 dist/release/ 에 압축과 SHA-256 파일로 남긴다(현재 OS·아키텍처용).

  sh scripts/build.sh                                      # macOS 만: Swift 도우미
  uv run --with pyinstaller python scripts/package.py
"""
from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "fast-device-use"
OUT = ROOT / "dist" / "release"


def asset_name() -> str:
    system = {"darwin": "macos", "win32": "windows", "linux": "linux"}[sys.platform]
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    return f"{NAME}-{system}-{arch}"


def main() -> None:
    args = ["--noconfirm", "--clean", "--onedir", "--console", "--name", NAME,
            "--distpath", str(ROOT / "dist" / "app"), "--workpath", str(ROOT / "dist" / "build"),
            "--specpath", str(ROOT / "dist" / "build"), "--paths", str(ROOT / "src"),
            "--collect-submodules", "fast_device_use",
            "--add-data", f"{ROOT / 'src' / 'fast_device_use' / 'viewer.html'}{os.pathsep}fast_device_use",
            # Android 비 ASCII 입력 도우미. dex 는 OS 와 무관한 파일이라 네 배포본에 같은 것이 들어간다.
            "--add-data", f"{ROOT / 'src' / 'fast_device_use' / 'fdu_paste.dex'}{os.pathsep}fast_device_use",
            "--add-data", f"{ROOT / 'LICENSE'}{os.pathsep}.",
            "--add-data", f"{ROOT / 'docs' / 'THIRD_PARTY.md'}{os.pathsep}."]
    if sys.platform == "darwin":
        for helper in ("fast_device_use_stream", "fast_device_use_h264", "scu_fx"):
            path = ROOT / "native" / "bin" / helper
            if not path.exists():
                raise SystemExit(f"{path} 가 없습니다. 먼저 sh scripts/build.sh 를 실행하십시오.")
            args += ["--add-binary", f"{path}{os.pathsep}native/bin"]
    else:
        args += ["--collect-submodules", "pynput"]
    subprocess.run([sys.executable, "-m", "PyInstaller", *args, str(ROOT / "packaging" / "entry.py")], check=True)

    OUT.mkdir(parents=True, exist_ok=True)
    fmt = "zip" if sys.platform == "win32" else "gztar"
    archive = Path(shutil.make_archive(str(OUT / asset_name()), fmt, ROOT / "dist" / "app", NAME))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    Path(f"{archive}.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii", newline="\n")
    print(archive, digest)


if __name__ == "__main__":
    main()
