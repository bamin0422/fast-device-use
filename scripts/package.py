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

# pynput 는 실행할 때 OS 에 맞는 백엔드를 importlib 로 고른다. PyInstaller 는 이것을 따라가지 못하고,
# --collect-submodules 는 모듈을 실제로 import 해 보므로 화면(DISPLAY)이 없는 빌드 기계에서는 X11 백엔드를
# 하나도 찾지 못한다(0.2.0·0.3.0 의 linux-x64 설치본에서 누르기·키·스크롤이 실패한 원인). 그래서 이름으로 넣고,
# 빌드 뒤에 실행 파일 안에 들어갔는지 확인한다.
# 조작 효과 도우미(fast-device-use fx). 함수 안에서 import 하므로 이름으로 묶는다.
FX = ["fast_device_use.fx_host", "fast_device_use.fx_paint", "numpy.ctypeslib"]
BACKENDS = {
    "linux": ["pynput.keyboard._xorg", "pynput.mouse._xorg", "pynput._util.xorg", "pynput._util.xorg_keysyms",
              "Xlib.ext.xtest", "Xlib.ext.shape", "Xlib.ext.xfixes", "Xlib.ext.res", "jeepney.io.blocking",  # xfixes·jeepney: 조작 신호와 AT-SPI
              *FX, "fast_device_use.fx_x11"],
    "win32": ["pynput.keyboard._win32", "pynput.mouse._win32", "pynput._util.win32", "pynput._util.win32_vks",
              *FX, "fast_device_use.fx_win"],
    "darwin": [],  # macOS 는 pynput 을 쓰지 않고 Quartz·AppKit 을 정적으로 import 한다
}


def asset_name() -> str:
    system = {"darwin": "macos", "win32": "windows", "linux": "linux"}[sys.platform]
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    return f"{NAME}-{system}-{arch}"


def pyinstaller_args(system: str = sys.platform) -> list[str]:
    args = ["--noconfirm", "--clean", "--onedir", "--console", "--name", NAME,
            "--distpath", str(ROOT / "dist" / "app"), "--workpath", str(ROOT / "dist" / "build"),
            "--specpath", str(ROOT / "dist" / "build"), "--paths", str(ROOT / "src"),
            "--collect-submodules", "fast_device_use",
            "--add-data", f"{ROOT / 'src' / 'fast_device_use' / 'viewer.html'}{os.pathsep}fast_device_use",
            # Android 비 ASCII 입력 도우미. dex 는 OS 와 무관한 파일이라 네 배포본에 같은 것이 들어간다.
            "--add-data", f"{ROOT / 'src' / 'fast_device_use' / 'fdu_paste.dex'}{os.pathsep}fast_device_use",
            # Android 기기 에이전트. 없으면 설치본에서 Android 화면 읽기와 입력이 모두 안 된다.
            "--add-data", f"{ROOT / 'src' / 'fast_device_use' / 'assets' / 'fdu-agent.dex'}{os.pathsep}fast_device_use/assets",
            "--add-data", f"{ROOT / 'LICENSE'}{os.pathsep}.",
            "--add-data", f"{ROOT / 'docs' / 'THIRD_PARTY.md'}{os.pathsep}."]
    if system == "darwin":
        for helper in ("fast_device_use_stream", "fast_device_use_h264", "scu_fx"):
            path = ROOT / "native" / "bin" / helper
            if not path.exists():
                raise SystemExit(f"{path} 가 없습니다. 먼저 sh scripts/build.sh 를 실행하십시오.")
            args += ["--add-binary", f"{path}{os.pathsep}native/bin"]
    else:
        args += ["--collect-submodules", "pynput"]
    for module in BACKENDS[system]:
        args += ["--hidden-import", module]
    return args


def bundled_modules(exe: Path) -> set[str]:
    """실행 파일에 묶인 PYZ 의 모듈 이름들."""
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(str(exe))
    names: set[str] = set()
    for name, entry in archive.toc.items():
        if entry[-1] == "z":
            names |= set(archive.open_embedded_archive(name).toc)
    return names


def missing_backends(modules: set[str], system: str = sys.platform) -> list[str]:
    return [m for m in BACKENDS[system] if m not in modules]


def main() -> None:
    args = pyinstaller_args()
    subprocess.run([sys.executable, "-m", "PyInstaller", *args, str(ROOT / "packaging" / "entry.py")], check=True)
    if BACKENDS[sys.platform]:
        exe = ROOT / "dist" / "app" / NAME / (NAME + (".exe" if sys.platform == "win32" else ""))
        missing = missing_backends(bundled_modules(exe))
        if missing:
            raise SystemExit(f"실행 파일에 입력 백엔드·효과 모듈이 빠졌습니다: {', '.join(missing)}")
        print("입력 백엔드", len(BACKENDS[sys.platform]), "개 확인")

    OUT.mkdir(parents=True, exist_ok=True)
    fmt = "zip" if sys.platform == "win32" else "gztar"
    archive = Path(shutil.make_archive(str(OUT / asset_name()), fmt, ROOT / "dist" / "app", NAME))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    Path(f"{archive}.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii", newline="\n")
    print(archive, digest)


if __name__ == "__main__":
    main()
