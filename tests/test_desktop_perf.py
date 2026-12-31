"""데스크톱(Mac) 성능 개선 시험: 접근성 속성 한꺼번에 읽기, 조작 전 기준 프레임 생략. 화면 없이 돈다."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fast_device_use import actions

MAC = sys.platform == "darwin"


@unittest.skipUnless(MAC, "macOS 전용")
class AxBatch(unittest.TestCase):
    def setUp(self):
        from fast_device_use import driver_mac
        self.d = driver_mac

    def test_batch_read_maps_errors_to_none(self):
        err = object()
        with mock.patch.object(self.d, "AX_BATCH", True), \
                mock.patch.object(self.d.AS, "AXUIElementCopyMultipleAttributeValues", return_value=(0, ["AXButton", err])), \
                mock.patch.object(self.d, "_is_ax_error", side_effect=lambda v: v is err), \
                mock.patch.object(self.d, "_attr") as single:
            self.assertEqual(self.d._attrs("el", ("AXRole", "AXTitle")), {"AXRole": "AXButton", "AXTitle": None})
        single.assert_not_called()

    def test_failed_batch_falls_back_to_single_reads(self):
        with mock.patch.object(self.d, "AX_BATCH", True), \
                mock.patch.object(self.d.AS, "AXUIElementCopyMultipleAttributeValues", return_value=(-25204, None)), \
                mock.patch.object(self.d, "_attr", side_effect=lambda el, n: n + "!"):
            self.assertEqual(self.d._attrs("el", ("AXRole",)), {"AXRole": "AXRole!"})

    def test_batch_off_reads_one_by_one(self):
        with mock.patch.object(self.d, "AX_BATCH", False), \
                mock.patch.object(self.d.AS, "AXUIElementCopyMultipleAttributeValues") as batch, \
                mock.patch.object(self.d, "_attr", return_value=None):
            self.d._attrs("el", ("AXRole", "AXTitle"))
        batch.assert_not_called()

    def walk(self, **kw):
        # 앱 아래 단추 50개. 이름이 「찾기」인 단추는 3번째와 40번째다.
        tree = {"app": {"AXRole": "AXApplication", "AXChildren": [f"b{i}" for i in range(50)]}}
        for i in range(50):
            tree[f"b{i}"] = {"AXRole": "AXButton", "AXTitle": "찾기" if i in (2, 39) else f"단추{i}"}
        seen = []

        def attrs(el, names):
            seen.append(el)
            return {n: tree[el].get(n) for n in names}
        with mock.patch.object(self.d, "_ax_window", return_value="app"), \
                mock.patch.object(self.d, "_attrs", side_effect=attrs), \
                mock.patch.object(self.d, "_frame_of", return_value={"x": 0, "y": 0, "w": 1, "h": 1}):
            _, els, _ = self.d.window_elements(3, 7, query="찾기", **kw)
        return els, seen

    def test_existence_check_stops_at_the_first_match(self):
        els, seen = self.walk(max_elements=1, max_seen=1600)
        self.assertEqual(len(els), 1)
        self.assertEqual(len(seen), 4)  # 앱 + 단추 3개

    def test_default_walk_still_collects_every_match(self):
        els, seen = self.walk(max_elements=200)
        self.assertEqual(len(els), 2)
        self.assertEqual(len(seen), 51)


class LazyBaseline(unittest.TestCase):
    WIN = {"pid": 3, "window_id": 7}

    def test_rules(self):
        frame = mock.Mock(win={"window_id": 7})
        other = mock.Mock(win={"window_id": 8})
        with mock.patch.object(actions, "LAZY_BASELINE", True):
            self.assertTrue(actions._needs_baseline(self.WIN, None))   # 시나리오 등: 예전처럼 기다림
            self.assertFalse(actions._needs_baseline(self.WIN, False))  # 결과 화면을 보지 않는 act
            with mock.patch.object(actions.OBSERVER, "reported", frame):
                self.assertFalse(actions._needs_baseline(self.WIN, True))  # 같은 창을 보고한 적 있음
            with mock.patch.object(actions.OBSERVER, "reported", other):
                self.assertTrue(actions._needs_baseline(self.WIN, True))
            with mock.patch.object(actions.OBSERVER, "reported", None):
                self.assertTrue(actions._needs_baseline(self.WIN, True))
        with mock.patch.object(actions, "LAZY_BASELINE", False):
            self.assertTrue(actions._needs_baseline(self.WIN, False))

    def test_act_without_observe_does_not_wait_for_the_first_frame(self):
        relay_obj = mock.Mock(latest=None)
        with mock.patch.object(actions, "LAZY_BASELINE", True), \
                mock.patch.object(actions, "resolve_window", return_value={**self.WIN, "title": "t"}), \
                mock.patch.object(actions.relay, "use", return_value=(relay_obj, None)), \
                mock.patch.object(actions, "current_title", return_value="t"), \
                mock.patch.object(actions, "_fx_alive"), mock.patch.object(actions, "_fx_end"), \
                mock.patch.object(actions, "_log"), mock.patch.object(actions.safety, "overlay_start"):
            r = actions.run_actions(None, [{"wait": 0}], prefetch=False, observe=False)
            self.assertTrue(r["ok"], r)
            relay_obj.current.assert_not_called()
            actions.run_actions(None, [{"wait": 0}], prefetch=False)
            relay_obj.current.assert_called_once()


@unittest.skipUnless(MAC and shutil.which("swiftc"), "macOS·swiftc 필요")
class StreamLocalRule(unittest.TestCase):
    """스트림 도우미의 작은 구역 변화 판정(글자 하나는 보내고, 캐럿 깜박임·흩어진 잡음은 보내지 않음)."""

    def test_selftest(self):
        src = Path(__file__).resolve().parents[1] / "native" / "fast_device_use_stream.swift"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "stream"
            subprocess.run(["swiftc", "-O", "-swift-version", "5", str(src), "-o", str(out)], check=True,
                           capture_output=True, timeout=300)
            r = subprocess.run([str(out), "--selftest"], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("selftest ok", r.stdout)


if __name__ == "__main__":
    unittest.main()
