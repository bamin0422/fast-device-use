"""설치본 빌드 설정: OS 별 입력 백엔드가 이름으로 묶이고, 빠지면 빌드가 실패해야 한다."""
import importlib.util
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


if __name__ == "__main__":
    unittest.main()
