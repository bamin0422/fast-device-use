"""자동 업데이트 시험: 로컬 HTTP 서버와 임시 HOME 의 가짜 설치 폴더로 돈다(GitHub 에 묻지 않는다).

가짜 실행 파일은 버전을 출력하는 셸 스크립트라 macOS·Linux 에서만 돈다.
"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from fast_device_use import update

POSIX = sys.platform != "win32"


def bundle(version: str, ok: bool = True) -> bytes:
    """fast-device-use/fast-device-use(버전을 출력하는 스크립트)와 _internal 을 담은 tar.gz."""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "fast-device-use"
        (root / "_internal").mkdir(parents=True)
        (root / "_internal" / "marker").write_text(version)
        exe = root / "fast-device-use"
        exe.write_text(f"#!/bin/sh\necho {version}\n" if ok else "#!/bin/sh\necho broken >&2\nexit 3\n")
        exe.chmod(0o755)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            t.add(root, arcname="fast-device-use")
        return buf.getvalue()


def place(app: Path, version: str) -> Path:
    """versions/<version> 에 가짜 버전을 풀어 둔다."""
    dest = app / "versions" / version
    with tempfile.TemporaryDirectory() as d:
        with tarfile.open(fileobj=io.BytesIO(bundle(version)), mode="r:gz") as t:
            t.extractall(d, filter="data")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(Path(d) / "fast-device-use"), dest)
    return dest


class Server:
    """routes: 경로 → bytes, 또는 handler 를 받는 함수."""

    def __init__(self):
        self.routes: dict = {}
        self.hits: list[str] = []
        self.headers: list[dict] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.hits.append(self.path)
                outer.headers.append(dict(self.headers))
                r = outer.routes.get(self.path)
                if callable(r):
                    return r(self)
                if r is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(r)))
                self.end_headers()
                self.wfile.write(r)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.closed = False

    def release(self, version: str, data: bytes | None = None, digest: str | None = None, **meta):
        name = update.asset_name()
        data = bundle(version) if data is None else data
        digest = digest or hashlib.sha256(data).hexdigest()
        self.routes["/latest.json"] = json.dumps({"tag_name": f"v{version}", "draft": False, "prerelease": False,
                                                  **meta}).encode()
        self.routes[f"/download/v{version}/{name}"] = data
        self.routes[f"/download/v{version}/{name}.sha256"] = f"{digest}  {name}\n".encode()

    def close(self):
        if not self.closed:
            self.closed = True
            self.httpd.shutdown()
            self.httpd.server_close()


@unittest.skipUnless(POSIX, "가짜 실행 파일이 셸 스크립트")
class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.srv = Server()
        for p in (mock.patch.dict(os.environ, {"HOME": str(self.home), update.ENV_URL: self.srv.url,
                                             update.ENV_OFF: "1"}),
                  mock.patch.object(update, "__version__", "0.2.0"),
                  mock.patch.object(update, "_LEASE", None)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.srv.close)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.app = update.default_app()
        self.bin = update.default_bin_link()

    def install(self, version="0.2.0") -> update.Install:
        """install.sh 가 만드는 새 구조: versions/<v>, current, ~/.local/bin 링크."""
        d = place(self.app, version)
        update.activate(self.app, d)
        return update.Install("managed", app=self.app, version_dir=d)

    def current(self) -> str:
        return update.current_version_dir(self.app).name

    def leftovers(self):
        return [p.name for p in self.app.iterdir() if p.name.startswith((".staging-", ".trash-"))]


class Updates(Base):
    def test_updates_versions_layout_and_keeps_the_running_version(self):
        inst = self.install()
        self.srv.release("0.2.1")
        err, out = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            r = update.run_update(inst, auto=True)
        self.assertEqual(r["status"], "updated")
        self.assertEqual(self.current(), "0.2.1")
        self.assertEqual(out.getvalue(), "")  # MCP stdio 를 더럽히지 않는다
        self.assertIn("updated to 0.2.1", err.getvalue())
        self.assertTrue((self.app / "versions/0.2.0/_internal/marker").exists())  # 이 프로세스가 쓰는 중
        self.assertEqual(subprocess.run([str(self.bin), "--version"], capture_output=True, text=True).stdout.strip(),
                         "0.2.1")
        self.assertEqual(self.leftovers(), [])
        self.assertEqual({h.get("User-Agent") for h in self.srv.headers}, {"fast-device-use-updater"})
        self.assertEqual(update.cleanup(self.app, set()), ["versions/0.2.0"])  # 다음 실행에서 정리

    def test_version_with_a_live_lease_is_not_removed(self):
        self.install()
        (self.app / "versions/0.2.0/.leases").mkdir()
        holder = subprocess.Popen([sys.executable, "-c", (
            "import fcntl, sys, time; f = open(sys.argv[1], 'a+'); fcntl.flock(f, fcntl.LOCK_EX); "
            "print('ok', flush=True); time.sleep(60)"), str(self.app / "versions/0.2.0/.leases/4242.lock")],
            stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "ok")
        self.srv.release("0.2.1")
        update.run_update(update.Install("managed", app=self.app, version_dir=None))
        self.assertEqual(self.current(), "0.2.1")
        self.assertEqual(update.cleanup(self.app, set()), [])
        self.assertTrue((self.app / "versions/0.2.0/_internal/marker").exists())
        holder.kill()
        holder.wait()
        holder.stdout.close()
        self.assertEqual(update.cleanup(self.app, set()), ["versions/0.2.0"])

    def test_own_lease_is_taken_and_counted(self):
        inst = self.install()
        update.take_lease(inst.version_dir)
        self.addCleanup(lambda: update._LEASE and update._LEASE.close())
        self.assertTrue((inst.version_dir / ".leases" / f"{os.getpid()}.lock").exists())
        self.assertTrue(update.in_use(inst.version_dir))

    def test_dead_lease_file_is_removed(self):
        inst = self.install()
        (inst.version_dir / ".leases").mkdir()
        (inst.version_dir / ".leases" / "99999.lock").write_text("")
        self.assertFalse(update.in_use(inst.version_dir))
        self.assertEqual(list((inst.version_dir / ".leases").iterdir()), [])


class Legacy(Base):
    def legacy(self):
        """0.2.0 까지의 구조: 설치 폴더 바로 아래 실행 파일과 _internal, ~/.local/bin 링크."""
        (self.app / "_internal").mkdir(parents=True)
        # 실제로 돌릴 수 있는 실행 파일. macOS 는 복사한 /bin/sleep 을 서명 문제로 죽이므로 Python 을 복사한다
        shutil.copy(os.path.realpath(sys.executable), self.app / "fast-device-use")
        self.bin.parent.mkdir(parents=True)
        os.symlink(self.app / "fast-device-use", self.bin)

    def test_migrates_when_nothing_runs_the_old_install(self):
        self.legacy()
        d = place(self.app, "0.2.1")
        update.activate(self.app, d)
        self.assertEqual(os.readlink(self.bin), str(self.app / "current" / "fast-device-use"))
        self.assertEqual(update.cleanup(self.app, {d}), ["0.2.0-style install"])
        self.assertFalse((self.app / "_internal").exists())
        # 예전 절대 경로도 새 버전을 가리킨다
        self.assertEqual(os.readlink(self.app / "fast-device-use"), "current/fast-device-use")
        self.assertEqual(subprocess.run([str(self.app / "fast-device-use")], capture_output=True, text=True)
                         .stdout.strip(), "0.2.1")  # 링크를 따라 새 버전의 스크립트가 돈다

    @unittest.skipUnless(sys.platform in ("darwin", "linux"), "프로세스 실행 파일 경로를 읽는 방법")
    def test_old_install_is_kept_while_it_runs(self):
        self.legacy()
        old = subprocess.Popen([str(self.app / "fast-device-use"), "-c", "import time; time.sleep(60)"],
                               env={**os.environ, "PYTHONHOME": sys.base_prefix})
        self.addCleanup(old.kill)
        time.sleep(0.3)
        self.assertTrue(update.legacy_in_use(self.app))
        d = place(self.app, "0.2.1")
        update.activate(self.app, d)
        self.assertEqual(update.cleanup(self.app, {d}), [])
        self.assertTrue((self.app / "_internal").is_dir())
        self.assertIsNone(old.poll())  # 옛 프로세스는 그대로
        old.kill()
        old.wait()
        self.assertEqual(update.cleanup(self.app, {d}), ["0.2.0-style install"])

    def test_user_file_in_bin_is_not_replaced(self):
        self.bin.parent.mkdir(parents=True)
        self.bin.write_text("#!/bin/sh\necho mine\n")
        update.activate(self.app, place(self.app, "0.2.1"))
        self.assertEqual(self.bin.read_text(), "#!/bin/sh\necho mine\n")


class Failures(Base):
    def assert_unchanged(self):
        self.assertEqual(self.current(), "0.2.0")
        self.assertFalse((self.app / "versions/0.2.1").exists())
        self.assertEqual(self.leftovers(), [])

    def test_checksum_mismatch(self):
        inst = self.install()
        self.srv.release("0.2.1", digest="0" * 64)
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            update.run_update(inst)
        self.assert_unchanged()

    def test_checksum_for_another_file(self):
        inst = self.install()
        self.srv.release("0.2.1")
        name = update.asset_name()
        digest = hashlib.sha256(self.srv.routes[f"/download/v0.2.1/{name}"]).hexdigest()
        self.srv.routes[f"/download/v0.2.1/{name}.sha256"] = f"{digest}  other.tar.gz\n".encode()
        with self.assertRaisesRegex(ValueError, "asset name"):
            update.run_update(inst)
        self.assert_unchanged()

    def test_broken_program(self):
        inst = self.install()
        self.srv.release("0.2.1", data=bundle("0.2.1", ok=False))
        with self.assertRaisesRegex(ValueError, "did not start"):
            update.run_update(inst)
        self.assert_unchanged()

    def test_program_reporting_another_version(self):
        inst = self.install()
        self.srv.release("0.2.1", data=bundle("0.2.9"))
        with self.assertRaisesRegex(ValueError, "0.2.9"):
            update.run_update(inst)
        self.assert_unchanged()

    def test_download_cut_short(self):
        inst = self.install()
        self.srv.release("0.2.1")
        path = f"/download/v0.2.1/{update.asset_name()}"
        data = self.srv.routes[path]

        def cut(h):
            h.send_response(200)
            h.send_header("Content-Length", str(len(data)))
            h.end_headers()
            h.wfile.write(data[: len(data) // 2])
            h.wfile.flush()
            h.close_connection = True

        self.srv.routes[path] = cut
        with self.assertRaises(Exception):
            update.run_update(inst)
        self.assert_unchanged()

    def test_unsafe_archive(self):
        inst = self.install()
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            info = tarfile.TarInfo("../escape")
            info.size = 1
            t.addfile(info, io.BytesIO(b"x"))
        self.srv.release("0.2.1", data=buf.getvalue())
        with self.assertRaises(Exception):
            update.run_update(inst)
        self.assert_unchanged()
        self.assertFalse((self.app / "escape").exists())

    def test_lower_same_draft_prerelease_and_odd_tags_are_ignored(self):
        inst = self.install()
        self.srv.release("0.1.9")
        self.assertEqual(update.run_update(inst)["status"], "up_to_date")
        self.srv.release("0.2.0")
        self.assertEqual(update.run_update(inst)["status"], "up_to_date")
        for meta in ({"draft": True}, {"prerelease": True}):
            self.srv.release("0.3.0", **meta)
            with self.assertRaises(ValueError):
                update.run_update(inst)
        self.srv.routes["/latest.json"] = json.dumps({"tag_name": "0.3.0-rc1", "draft": False,
                                                      "prerelease": False}).encode()
        with self.assertRaises(ValueError):
            update.run_update(inst)
        self.assertEqual(self.current(), "0.2.0")
        self.assertEqual([h for h in self.srv.hits if h.startswith("/download")], [])

    def test_offline_logs_and_changes_nothing(self):
        self.install()
        self.srv.close()
        with mock.patch.object(update, "detect", return_value=update.Install(
                "managed", app=self.app, version_dir=self.app / "versions/0.2.0")):
            update._auto(delay=0)
        self.assertIn("check failed", (self.home / ".fast-device-use/update.log").read_text())
        self.assertEqual(self.current(), "0.2.0")

    def test_slow_network_does_not_delay_start(self):
        self.install()
        gate = threading.Event()

        def slow(h):
            gate.wait(10)
            h.send_response(500)
            h.end_headers()

        self.srv.routes["/latest.json"] = slow
        with mock.patch.object(update, "START_DELAY_S", 0), mock.patch.object(update, "detect", return_value=update.Install(
                "managed", app=self.app, version_dir=self.app / "versions/0.2.0")):
            t0 = time.perf_counter()
            th = update.start_background()
            self.assertLess(time.perf_counter() - t0, 0.05)
            self.assertTrue(th.daemon)
            deadline = time.time() + 5
            while "/latest.json" not in self.srv.hits and time.time() < deadline:
                time.sleep(0.05)
            self.assertIn("/latest.json", self.srv.hits)
            self.assertTrue(th.is_alive())  # 아직 응답을 기다리는 중
            gate.set()
            th.join(10)
        self.assertEqual(self.current(), "0.2.0")

    def test_two_updates_at_once(self):
        inst = self.install()
        self.srv.release("0.2.1")
        lock = update.FileLock(self.app / ".update.lock")
        self.assertTrue(lock.acquire())
        try:
            self.assertEqual(update.run_update(inst)["status"], "busy")
        finally:
            lock.release()
        self.assertEqual(self.current(), "0.2.0")
        self.assertEqual(update.run_update(inst)["status"], "updated")


class Settings(Base):
    def test_off_switch(self):
        for v in ("0", "false", "off", "no"):
            with mock.patch.dict(os.environ, {update.ENV_OFF: v}):
                self.assertIsNone(update.start_background())
        self.assertEqual(self.srv.hits, [])

    def test_once_a_day(self):
        self.assertTrue(update._due())
        self.assertFalse(update._due())
        p = self.home / ".fast-device-use/update-check.json"
        p.write_text(json.dumps({"checked_at": time.time() - update.CHECK_EVERY_S - 1}))
        self.assertTrue(update._due())

    def test_test_url_is_loopback_only(self):
        for bad in ("https://example.com", "http://example.com", "http://10.0.0.1:8000", "file:///tmp",
                    "http://user@127.0.0.1:1", "ftp://127.0.0.1"):
            with mock.patch.dict(os.environ, {update.ENV_URL: bad}):
                self.assertEqual(update.endpoints(), (update.API_LATEST, update.DOWNLOAD))
        self.assertTrue(update.API_LATEST.startswith("https://api.github.com/repos/bamin0422/fast-device-use/"))
        self.assertTrue(update.DOWNLOAD.startswith("https://github.com/bamin0422/fast-device-use/"))

    def test_brew_pip_and_source_are_only_told(self):
        brew = update.detect(frozen=True, exe="/opt/homebrew/Cellar/fast-device-use/0.2.0/libexec/fast-device-use")
        self.assertEqual((brew.kind, brew.hint), ("brew", "brew upgrade fast-device-use"))
        self.assertEqual(update.detect(frozen=False).kind, "source")
        other = update.detect(frozen=True, exe=str(self.tmp / "unzipped" / "fast-device-use"))
        self.assertEqual(other.kind, "other")
        self.srv.release("0.2.1")
        err, out = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            r = update.run_update(brew, auto=True)
        self.assertEqual(r["status"], "available")
        self.assertIn("brew upgrade fast-device-use", err.getvalue())
        self.assertEqual(out.getvalue(), "")
        self.assertFalse(self.app.exists())  # 아무것도 받지 않았다
        self.assertEqual([h for h in self.srv.hits if h.startswith("/download")], [])

    def test_installed_layouts_are_detected(self):
        d = place(self.app, "0.2.0")
        inst = update.detect(frozen=True, exe=str(d / "fast-device-use"))
        self.assertEqual((inst.kind, inst.app, inst.version_dir), ("managed", self.app.resolve(), d.resolve()))
        legacy = update.detect(frozen=True, exe=str(self.app / "fast-device-use"))
        self.assertEqual((legacy.kind, legacy.version_dir), ("managed", None))


class Certificates(unittest.TestCase):
    """HTTPS 는 운영체제가 믿는 인증서로 검증한다. 묶인 OpenSSL 의 빌드 기계 경로에 기대지 않는다."""

    def setUp(self):
        p = mock.patch.dict(os.environ)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("SSL_CERT_FILE", None)
        os.environ.pop("SSL_CERT_DIR", None)

    def test_uses_the_system_trust_store(self):
        import ssl
        import truststore
        ctx = update.https_context()
        self.assertIsInstance(ctx, truststore.SSLContext)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)

    def test_ssl_cert_file_is_respected(self):
        import ssl
        import certifi
        import truststore
        os.environ["SSL_CERT_FILE"] = certifi.where()
        ctx = update.https_context()
        self.assertNotIsInstance(ctx, truststore.SSLContext)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
        self.assertGreater(ctx.cert_store_stats()["x509_ca"], 0)

    def test_without_trust_store_falls_back_to_bundled_roots(self):
        import ssl
        empty = ssl.DefaultVerifyPaths(None, None, "SSL_CERT_FILE", "/nowhere/cert.pem", "SSL_CERT_DIR", "/nowhere")
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, {"HOME": home}), \
                mock.patch.dict(sys.modules, {"truststore": None}), \
                mock.patch.object(ssl, "get_default_verify_paths", return_value=empty), \
                mock.patch.object(ssl.SSLContext, "load_default_certs"):
            ctx = update.https_context()
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertGreater(ctx.cert_store_stats()["x509_ca"], 0)

    def test_https_requests_carry_the_context(self):
        import urllib.request
        with mock.patch.object(update, "https_context", return_value="CTX") as made:
            op = update._opener("https://api.github.com/x")
        made.assert_called_once()
        https = [h for h in op.handlers if isinstance(h, urllib.request.HTTPSHandler)]
        self.assertEqual([h._context for h in https], ["CTX"])
        with mock.patch.object(update, "https_context") as made:
            update._opener("http://127.0.0.1:1/x")
        made.assert_not_called()


class FailureVisibility(Base):
    def managed(self):
        return mock.patch.object(update, "detect", return_value=update.Install(
            "managed", app=self.app, version_dir=self.app / "versions/0.2.0"))

    def run_auto(self):
        p = self.home / ".fast-device-use/update-check.json"
        d = update.read_check_state()
        d["checked_at"] = 0
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d))
        err = io.StringIO()
        with self.managed(), contextlib.redirect_stderr(err):
            update._auto(delay=0)
        return err.getvalue()

    def test_repeated_failures_are_counted_and_shown(self):
        self.install()
        self.srv.close()
        self.assertEqual(self.run_auto(), "")  # 첫 실패는 조용히 기록만
        self.assertEqual(update.read_check_state()["failures"], 1)
        self.assertIsNone(update.failure_notice())
        self.run_auto()
        st = update.read_check_state()
        self.assertEqual(st["failures"], 2)
        self.assertIn("URLError", st["error"])
        notice = update.failure_notice()
        self.assertIn("failed 2 times in a row", notice)
        self.assertIn("fast-device-use update", notice)
        self.assertIn("failed 2 times in a row", self.run_auto())  # 다음 시작 때 stderr 에 한 줄

    def test_check_command_reports_failure_and_exits_nonzero(self):
        self.install()
        self.srv.close()
        with self.managed(), mock.patch.object(sys, "argv", ["update", "--check"]), \
                self.assertRaises(SystemExit) as cm:
            update.main()
        self.assertIn("update check failed", str(cm.exception.code))
        self.assertEqual(update.read_check_state()["failures"], 1)

    def test_certificate_failure_explains_what_to_do(self):
        import ssl
        import urllib.error
        bad = urllib.error.URLError(ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] x"))
        with self.managed(), mock.patch.object(update, "fetch_latest", side_effect=bad), \
                mock.patch.object(sys, "argv", ["update", "--check"]), self.assertRaises(SystemExit) as cm:
            update.main()
        self.assertIn("SSL_CERT_FILE", str(cm.exception.code))

    def test_success_clears_the_failure_count(self):
        self.install()
        update.record_check("URLError: x")
        update.record_check("URLError: x")
        self.srv.release("0.2.0")
        out = io.StringIO()
        with self.managed(), mock.patch.object(sys, "argv", ["update", "--check"]), contextlib.redirect_stdout(out):
            update.main()
        self.assertIn("previous 2 update checks had failed", out.getvalue())
        self.assertEqual(update.read_check_state()["failures"], 0)
        self.assertIsNone(update.failure_notice())


if __name__ == "__main__":
    unittest.main()
