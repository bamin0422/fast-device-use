"""설치본 빌드 설정: OS 별 입력 백엔드가 이름으로 묶이고, 빠지면 빌드가 실패해야 한다."""
import importlib.util
import os
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("package", Path(__file__).resolve().parents[1] / "scripts" / "package.py")
package = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(package)


class BackendBundling(unittest.TestCase):
    def test_x11_and_win32_backends_are_named_explicitly(self):
        # 화면이 없는 빌드 기계에서는 --collect-submodules pynput 이 X11 백엔드를 찾지 못한다.
        for system, needed in (("linux", "pynput.keyboard._xorg"), ("linux", "pynput.mouse._xorg"),
                               ("win32", "pynput.keyboard._win32"), ("win32", "pynput.mouse._win32")):
            args = package.pyinstaller_args(system)
            hidden = {args[i + 1] for i, a in enumerate(args) if a == "--hidden-import"}
            self.assertIn(needed, hidden, system)

    def test_bundle_like_0_3_0_linux_is_rejected(self):
        # 0.3.0 linux-x64 설치본에 실제로 들어 있던 pynput 모듈 전부
        shipped = {"pynput", "pynput._util", "pynput.keyboard", "pynput.mouse", "Xlib.ext.xtest"}
        self.assertIn("pynput.keyboard._xorg", package.missing_backends(shipped, "linux"))
        self.assertEqual(package.missing_backends(shipped | set(package.BACKENDS["linux"]), "linux"), [])


class AndroidHelpers(unittest.TestCase):
    def test_agent_and_paste_dex_are_bundled_where_the_code_looks(self):
        # --collect-submodules 는 .py 만 모은다. dex 는 --add-data 로 넣어야 하고, 넣는 자리가 코드가 찾는 자리와 같아야 한다.
        for system in ("linux", "win32", "darwin"):
            if system == "darwin" and not all((package.ROOT / "native" / "bin" / h).exists()
                                              for h in ("fast_device_use_stream", "fast_device_use_h264", "scu_fx")):
                continue
            args = package.pyinstaller_args(system)
            data = [args[i + 1] for i, a in enumerate(args) if a == "--add-data"]
            dests = {Path(src).name: dest for src, dest in (d.rsplit(os.pathsep, 1) for d in data)}
            self.assertEqual(dests.get("fdu-agent.dex"), "fast_device_use/assets", system)
            self.assertEqual(dests.get("fdu_paste.dex"), "fast_device_use", system)


if __name__ == "__main__":
    unittest.main()
