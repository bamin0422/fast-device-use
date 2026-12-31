"""자동 업데이트: 설치 스크립트(install.sh·install.ps1)로 설치한 단독 실행 파일만 스스로 바꾼다.

  fast-device-use update            지금 확인하고 새 버전이 있으면 받아 바꾼다
  fast-device-use update --check    확인만 한다

설치 폴더(macOS·Linux: ~/.local/share/fast-device-use, Windows: %LOCALAPPDATA%\\Programs\\fast-device-use)
  versions/<버전>/      버전마다 한 폴더. 실행 중인 프로세스는 자기 폴더의 .leases/<pid>.lock 을 잠가 둔다
  current               지금 버전을 가리키는 링크(Windows 는 디렉터리 정션). PATH·~/.local/bin 은 이것을 거친다
  pending               (Windows) 받아 두었지만 다른 프로세스가 돌고 있어 아직 바꾸지 않은 버전
0.2.0 까지의 설치(폴더 바로 아래 실행 파일과 _internal)는 그것을 쓰는 프로세스가 없을 때 지운다.

serve·mcp 를 시작하면 백그라운드에서 하루 한 번 이 저장소의 GitHub 최신 릴리스를 확인한다.
새 버전은 같은 릴리스의 .sha256 과 맞고 --version 이 그 버전을 말할 때만 쓰며, 다음 실행부터 적용된다.
Homebrew·pip·uv·소스 실행은 바꾸지 않고 올리는 명령만 stderr 와 로그에 남긴다. stdout 에는 쓰지 않는다(MCP stdio).
FAST_DEVICE_USE_AUTO_UPDATE=0 이면 자동 확인을 하지 않는다(update 명령은 그대로 동작).

HTTPS 인증서는 운영체제가 믿는 것(macOS 키체인, Windows 인증서 저장소, Linux 배포판의 묶음)으로 검증한다.
회사가 추가한 루트 인증서도 운영체제에 들어 있으면 그대로 통한다. SSL_CERT_FILE·SSL_CERT_DIR 를 주면 그것만 쓴다.
자동 확인의 결과는 ~/.fast-device-use/update-check.json 에 남고, 연달아 실패하면 update --check 와 시작 때 stderr 에 보인다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from fast_device_use import __version__

REPO = "bamin0422/fast-device-use"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD = f"https://github.com/{REPO}/releases/download"
ENV_OFF = "FAST_DEVICE_USE_AUTO_UPDATE"
# 시험용 주소. 루프백(127.0.0.1·localhost·::1)의 http 만 받는다: 환경 변수만으로 원격 서버를 가리킬 수 없다.
ENV_URL = "FAST_DEVICE_USE_UPDATE_URL"
CHECK_EVERY_S = 24 * 3600
START_DELAY_S = 5.0       # 시작 직후의 import·초기화와 겹치지 않게 잠시 뒤에 확인한다
TIMEOUT_S = 20            # 연결·읽기 한 번의 제한
DOWNLOAD_MAX_S = 600      # 내려받기 전체 제한
MAX_BYTES = 400 * 1024 * 1024
IS_WIN = sys.platform == "win32"
EXE = "fast-device-use.exe" if IS_WIN else "fast-device-use"
VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
OFF_VALUES = ("0", "false", "no", "off")


def parse_version(s: str) -> tuple[int, int, int] | None:
    m = VERSION_RE.match((s or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None  # type: ignore[return-value]


def state_dir() -> Path:
    return Path.home() / ".fast-device-use"


def default_app() -> Path:
    if IS_WIN:
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs" / "fast-device-use"
    return Path.home() / ".local" / "share" / "fast-device-use"


def default_bin_link() -> Path | None:
    return None if IS_WIN else Path.home() / ".local" / "bin" / "fast-device-use"


def _log(line: str) -> None:
    try:
        d = state_dir()
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "update.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line[:500] + "\n")
    except OSError:
        pass


def say(msg: str) -> None:
    """stderr 와 로그 파일에 한 줄. stdout 은 MCP stdio 라 쓰지 않는다."""
    line = f"fast-device-use update: {msg}"
    try:
        sys.stderr.write(line + "\n")
        sys.stderr.flush()
    except Exception:  # noqa: BLE001 - stderr 가 닫혀 있어도 동작은 그대로
        pass
    _log(line)


# ── 설치 종류 ─────────────────────────────────────────────────────────────

@dataclass
class Install:
    kind: str                        # managed | brew | source | other
    app: Path | None = None          # managed: 설치 폴더
    version_dir: Path | None = None  # managed: 지금 프로세스의 versions/<버전> (0.2.0 까지의 구조면 None)
    hint: str = ""                   # managed 가 아닐 때 올리는 방법


def detect(frozen: bool | None = None, exe: str | None = None) -> Install:
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if not frozen:
        root = Path(__file__).resolve().parents[2]
        if (root / ".git").exists():
            return Install("source", hint="git pull && uv sync (in the source folder)")
        return Install("source", hint="pip install -U 'git+https://github.com/bamin0422/fast-device-use' "
                                      "(or: uv tool upgrade fast-device-use)")
    real = Path(exe or sys.executable).resolve()
    if "/Cellar/fast-device-use/" in real.as_posix():
        return Install("brew", hint="brew upgrade fast-device-use")
    d = real.parent
    if d.parent.name == "versions" and parse_version(d.name):
        return Install("managed", app=d.parent.parent, version_dir=d)
    if d == default_app().resolve():
        return Install("managed", app=d)
    return Install("other", hint=f"download the new release from https://github.com/{REPO}/releases/latest "
                                 "and replace this copy")


# ── 잠금: 갱신은 한 번에 하나, 버전 폴더를 쓰는 프로세스 표시 ─────────────

def _try_lock(f) -> bool:
    try:
        if IS_WIN:
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


class FileLock:
    """다른 프로세스가 같은 파일을 잠그고 있으면 acquire() 가 False. 프로세스가 죽으면 OS 가 푼다."""

    def __init__(self, path: Path):
        self.path, self.f = path, None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        f = open(self.path, "a+")
        if _try_lock(f):
            self.f = f
            return True
        f.close()
        return False

    def release(self) -> None:
        if self.f:
            self.f.close()  # 닫으면 잠금도 풀린다
            self.f = None


_LEASE = None


def take_lease(version_dir: Path) -> None:
    """이 프로세스가 version_dir 을 쓰고 있다고 표시한다. 정리할 때 잠긴 폴더는 지우지 않는다."""
    global _LEASE
    leases = version_dir / ".leases"
    leases.mkdir(exist_ok=True)
    final = leases / f"{os.getpid()}.lock"
    if IS_WIN:  # Windows 는 열린 파일의 이름을 바꿀 수 없어 바로 만든다
        f = open(final, "a+")
        if _try_lock(f):
            _LEASE = f
        else:
            f.close()
        return
    # 임시 이름으로 잠근 뒤 바꾼다: 정리하는 쪽이 아직 잠기지 않은 lease 를 죽은 것으로 보고 지우지 않게
    tmp = leases / f".{os.getpid()}.{time.monotonic_ns()}.tmp"
    f = open(tmp, "a+")
    if _try_lock(f):
        os.replace(tmp, final)
        _LEASE = f
    else:
        f.close()


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def in_use(version_dir: Path) -> bool:
    """다른 프로세스(또는 이 프로세스)가 lease 를 잠그고 있으면 True. 죽은 프로세스의 lease 파일은 지운다."""
    leases = version_dir / ".leases"
    if not leases.is_dir():
        return False
    busy = False
    own = f"{os.getpid()}.lock"
    for p in leases.iterdir():
        if p.name == own and _LEASE is not None:
            busy = True
            continue
        if p.suffix == ".tmp" and time.time() - _mtime(p) < 60:
            busy = True  # 막 잠그는 중
            continue
        try:
            f = open(p, "a+")
        except OSError:
            busy = True
            continue
        if _try_lock(f):
            f.close()
            try:
                p.unlink()
            except OSError:
                pass
        else:
            f.close()
            busy = True
    return busy


def _proc_exe_paths() -> list[str] | None:
    """실행 중인 프로세스의 실행 파일 경로. 알 수 없으면 None."""
    try:
        if sys.platform == "darwin":
            import ctypes
            lib = ctypes.CDLL("/usr/lib/libproc.dylib")
            n = lib.proc_listallpids(None, 0)
            if n <= 0:
                return None
            buf = (ctypes.c_int * (n * 2))()
            n = lib.proc_listallpids(buf, ctypes.sizeof(buf))
            out, path = [], ctypes.create_string_buffer(4096)
            for pid in buf[:n]:
                if pid > 0 and lib.proc_pidpath(pid, path, 4096) > 0:
                    out.append(path.value.decode("utf-8", "replace"))
            return out
        if sys.platform.startswith("linux"):
            out = []
            for d in Path("/proc").iterdir():
                if d.name.isdigit():
                    try:
                        out.append(os.readlink(d / "exe"))
                    except OSError:
                        pass
            return out
    except Exception:  # noqa: BLE001
        return None
    return None


def legacy_in_use(app: Path) -> bool:
    """0.2.0 까지의 구조(설치 폴더 바로 아래 실행 파일)로 돌고 있는 프로세스가 있는가. 모르면 True."""
    exe = app / EXE
    if not exe.exists() or exe.is_symlink():
        return False
    if IS_WIN:
        try:  # 실행 중인 exe 는 쓰기로 열리지 않는다
            with open(exe, "r+b"):
                return False
        except OSError:
            return True
    paths = _proc_exe_paths()
    if paths is None:
        return True
    target = os.path.realpath(exe)
    return any(os.path.realpath(p) == target for p in paths if p)


# ── 최신 릴리스 확인과 내려받기 ──────────────────────────────────────────

def endpoints() -> tuple[str, str]:
    """(최신 릴리스 JSON 주소, 내려받기 기준 주소). 시험용 주소는 루프백 http 만 받는다."""
    override = os.environ.get(ENV_URL, "").strip().rstrip("/")
    if override:
        from urllib.parse import urlsplit
        u = urlsplit(override)
        if u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost", "::1") and not u.username:
            return f"{override}/latest.json", f"{override}/download"
        _log(f"ignored {ENV_URL}: only http on 127.0.0.1, localhost or ::1 is accepted")
    return API_LATEST, DOWNLOAD


def https_context() -> ssl.SSLContext:
    """운영체제가 믿는 인증서로 검증하는 TLS 설정. 검증을 끄거나 느슨하게 하지 않는다.

    묶인 실행 파일의 OpenSSL 은 빌드 기계의 인증서 경로(예: /Library/Frameworks/Python.framework/.../cert.pem)를
    기본값으로 들고 있어, 그 경로가 없는 컴퓨터에서는 아무 인증서도 믿지 못한다(0.3.0·0.4.0 macOS 설치본).
    """
    if os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR"):
        return ssl.create_default_context()  # OpenSSL 이 두 변수를 읽는다: 사용자가 준 것만 쓴다
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception as e:  # noqa: BLE001 - 아래 기본 경로로 계속한다
        _log(f"system trust store unavailable, using bundled defaults: {type(e).__name__}: {e}")
    ctx = ssl.create_default_context()
    paths = ssl.get_default_verify_paths()
    if not paths.cafile and not paths.capath:
        try:  # 마지막 수단: 함께 묶인 certifi 의 공개 루트 인증서
            import certifi
            ctx.load_verify_locations(cafile=certifi.where())
        except Exception:  # noqa: BLE001
            pass
    return ctx


def _opener(url: str):
    import urllib.error
    import urllib.request
    loopback = not url.startswith("https://")

    class HttpsOnly(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if loopback or not newurl.startswith("https://"):
                raise urllib.error.URLError(f"refused redirect to {newurl}")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    # 요청에는 프로그램 이름 하나만 싣는다(버전·기기·사용자 정보 없음)
    handlers = [HttpsOnly]
    if not loopback:
        handlers.append(urllib.request.HTTPSHandler(context=https_context()))
    op = urllib.request.build_opener(*handlers)
    op.addheaders = [("User-Agent", "fast-device-use-updater"), ("Accept", "application/vnd.github+json")]
    return op


def fetch_latest() -> tuple[str, tuple[int, int, int]]:
    """(태그, 버전). 초안·시험판·형식이 다른 태그면 ValueError."""
    api, _ = endpoints()
    with _opener(api).open(api, timeout=TIMEOUT_S) as r:
        data = json.loads(r.read(1024 * 1024))
    tag = str(data.get("tag_name", ""))
    ver = parse_version(tag)
    if data.get("draft") or data.get("prerelease") or not ver or not tag.startswith("v"):
        raise ValueError(f"latest release is not a usable stable release: {tag!r}")
    return tag, ver


def asset_name() -> str:
    import platform
    system = {"darwin": "macos", "win32": "windows"}.get(sys.platform, "linux")
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    return f"fast-device-use-{system}-{arch}" + (".zip" if IS_WIN else ".tar.gz")


def _download(url: str, out: Path, limit: int = MAX_BYTES) -> None:
    deadline = time.monotonic() + DOWNLOAD_MAX_S
    with _opener(url).open(url, timeout=TIMEOUT_S) as r, open(out, "wb") as f:
        expected = r.headers.get("Content-Length")
        got = 0
        while chunk := r.read(1 << 20):
            got += len(chunk)
            if got > limit or time.monotonic() > deadline:
                raise OSError(f"download too large or too slow: {url}")
            f.write(chunk)
    if expected is not None and int(expected) != got:
        raise OSError(f"download cut short: {got} of {expected} bytes")


def _extract(archive: Path, dest: Path) -> Path:
    if archive.name.endswith(".zip"):
        import zipfile
        with zipfile.ZipFile(archive) as z:
            for n in z.namelist():
                if n.startswith(("/", "\\")) or ".." in Path(n).parts or ":" in n:
                    raise ValueError(f"unsafe path in archive: {n}")
            z.extractall(dest)
    else:
        import tarfile
        with tarfile.open(archive, "r:gz") as t:
            t.extractall(dest, filter="data")  # 바깥을 가리키는 경로·링크를 거절한다
    root = dest / "fast-device-use"
    if not (root / EXE).is_file():
        raise ValueError(f"archive does not contain fast-device-use/{EXE}")
    return root


def exe_version(version_dir: Path) -> str | None:
    """실행 파일이 이 시스템에서 시작되는지 --version 으로 본다."""
    env = {**os.environ, ENV_OFF: "0"}
    env.pop(ENV_URL, None)
    try:
        r = subprocess.run([str(version_dir / EXE), "--version"], capture_output=True, text=True,
                           timeout=60, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def _rmtree(p: Path) -> None:
    """먼저 이름을 바꿔, 반쯤 지운 폴더가 정상 버전으로 보이지 않게 한다."""
    if not p.exists() and not p.is_symlink():
        return
    trash = p.parent.parent / f".trash-{p.name}-{os.getpid()}-{time.monotonic_ns()}" \
        if p.parent.name == "versions" else p.with_name(f".trash-{p.name}-{os.getpid()}-{time.monotonic_ns()}")
    try:
        os.replace(p, trash)
    except OSError:
        trash = p
    shutil.rmtree(trash, ignore_errors=True)


def stage(app: Path, tag: str, ver: str) -> Path:
    """versions/<ver> 를 받아 두고 확인한다. 실패하면 받은 것을 지우고 예외. 지금 버전은 건드리지 않는다."""
    versions = app / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    dest = versions / ver
    if dest.is_dir() and exe_version(dest) == ver:
        return dest
    _, base = endpoints()
    name = asset_name()
    tmp = app / f".staging-{os.getpid()}-{time.monotonic_ns()}"
    tmp.mkdir()
    try:
        _download(f"{base}/{tag}/{name}.sha256", tmp / "sum", limit=4096)
        _download(f"{base}/{tag}/{name}", tmp / name)
        fields = (tmp / "sum").read_text(encoding="ascii", errors="replace").split()
        if len(fields) < 2 or fields[1].lstrip("*") != name or not re.fullmatch(r"[0-9a-f]{64}", fields[0]):
            raise ValueError("checksum file does not match the asset name")
        h = hashlib.sha256()
        with open(tmp / name, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != fields[0]:
            raise ValueError(f"checksum mismatch for {name}")
        root = _extract(tmp / name, tmp / "x")
        if not IS_WIN:
            (root / EXE).chmod(0o755)
        if dest.exists() and not in_use(dest):
            _rmtree(dest)  # 전에 받다 만 것
        if dest.exists():
            raise OSError(f"{dest} exists and is in use")
        os.replace(root, dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    got = exe_version(dest)
    if got != ver:
        _rmtree(dest)
        raise ValueError(f"the downloaded program did not start or reported {got!r} instead of {ver}")
    return dest


# ── 바꾸기와 정리 ─────────────────────────────────────────────────────────

def _replace_symlink(link: Path, target: str) -> None:
    tmp = link.with_name(f".{link.name}.{os.getpid()}.tmp")
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    os.symlink(target, tmp)
    os.replace(tmp, link)  # 같은 폴더 안에서 원자적으로 바뀐다


def _inside(path: str, folder: Path) -> bool:
    """path 가 folder 안을 가리키는가(링크를 따라가지 않은 경로 기준, /var 와 /private/var 같은 차이는 맞춘다)."""
    parent = os.path.realpath(os.path.dirname(path))
    target = os.path.join(parent, os.path.basename(path))
    root = os.path.realpath(folder)
    return target == root or target.startswith(root + os.sep)


def current_version_dir(app: Path) -> Path | None:
    cur = app / "current"
    try:
        return cur.resolve() if cur.exists() else None
    except OSError:
        return None


def _switch_junction(app: Path, version_dir: Path) -> None:
    import _winapi
    cur, new, old = app / "current", app / "current.new", app / "current.old"
    for p in (new, old):
        if os.path.lexists(p):
            os.rmdir(p)  # 정션만 지운다(대상은 그대로)
    _winapi.CreateJunction(str(version_dir), str(new))
    if os.path.lexists(cur):
        os.rename(cur, old)
    os.rename(new, cur)
    if os.path.lexists(old):
        os.rmdir(old)


def activate(app: Path, version_dir: Path, bin_link: Path | None = None) -> bool:
    """current 를 version_dir 로 바꾼다. Windows 에서 다른 프로세스가 지금 버전을 쓰고 있으면 pending 으로 남기고 False."""
    if IS_WIN:
        cur = current_version_dir(app)
        if cur and cur != version_dir.resolve() and in_use(cur):
            (app / "pending").write_text(version_dir.name, encoding="ascii")
            return False
        _switch_junction(app, version_dir)
        try:
            (app / "pending").unlink()
        except OSError:
            pass
        return True
    _replace_symlink(app / "current", f"versions/{version_dir.name}")
    bin_link = default_bin_link() if bin_link is None else bin_link
    if bin_link is not None:
        # 설치 스크립트가 만든 링크(또는 빈 자리)만 바꾼다. 사용자가 둔 다른 파일은 건드리지 않는다
        ours = bin_link.is_symlink() and _inside(os.path.join(bin_link.parent, os.readlink(bin_link)), app)
        if ours or not os.path.lexists(bin_link):
            bin_link.parent.mkdir(parents=True, exist_ok=True)
            _replace_symlink(bin_link, str(app / "current" / EXE))
    return True


def cleanup(app: Path, keep: set) -> list[str]:
    """쓰이지 않는 옛 버전, 받다 만 폴더, 0.2.0 까지의 구조를 지운다. 지운 것의 이름을 돌려준다."""
    removed: list[str] = []
    keep = {p.resolve() for p in keep if p}
    cur = current_version_dir(app)
    if cur:
        keep.add(cur)
    versions = app / "versions"
    if versions.is_dir():
        for d in sorted(versions.iterdir()):
            if d.resolve() in keep or not d.is_dir() or in_use(d):
                continue
            _rmtree(d)
            removed.append(f"versions/{d.name}")
    for p in (app.iterdir() if app.is_dir() else ()):
        if p.name.startswith((".staging-", ".trash-")) and time.time() - _mtime(p) > 3600:
            shutil.rmtree(p, ignore_errors=True)
            removed.append(p.name)
    exe = app / EXE
    legacy = (exe.exists() and not exe.is_symlink()) or (app / "_internal").is_dir()
    if legacy and cur and not legacy_in_use(app):
        if exe.exists() and not exe.is_symlink():
            exe.unlink()
        _rmtree(app / "_internal")
        if not IS_WIN:  # 예전 절대 경로(설정 파일 등)도 계속 동작하게
            _replace_symlink(exe, f"current/{EXE}")
        removed.append("0.2.0-style install")
    return removed


# ── 흐름 ──────────────────────────────────────────────────────────────────

def run_update(inst: Install, check_only: bool = False, auto: bool = False) -> dict:
    tag, latest = fetch_latest()
    ver = ".".join(map(str, latest))
    mine = parse_version(__version__) or (0, 0, 0)
    if latest <= mine:  # 같거나 낮은 버전으로는 바꾸지 않는다
        return {"status": "up_to_date", "version": __version__, "latest": ver}
    if inst.kind != "managed" or not inst.app:
        if auto:
            say(f"{ver} is available (this is {__version__}). Update with: {inst.hint}")
        return {"status": "available", "latest": ver, "hint": inst.hint}
    if check_only:
        return {"status": "available", "latest": ver}
    lock = FileLock(inst.app / ".update.lock")
    if not lock.acquire():
        return {"status": "busy", "latest": ver}
    try:
        dest = stage(inst.app, tag, ver)
        if not activate(inst.app, dest):
            say(f"{ver} is downloaded. It takes over when no fast-device-use is running.")
            return {"status": "pending", "latest": ver}
        removed = cleanup(inst.app, {dest, inst.version_dir} if inst.version_dir else {dest})
        say(f"updated to {ver}. " + ("It applies from the next start." if auto else "Done.")
            + (f" Removed: {', '.join(removed)}" if removed else ""))
        return {"status": "updated", "latest": ver, "removed": removed}
    finally:
        lock.release()


FAIL_NOTICE_AFTER = 2  # 자동 확인이 이만큼 연달아 실패하면 알린다(한 번은 일시적인 망 문제일 수 있다)


def _check_file() -> Path:
    return state_dir() / "update-check.json"


def read_check_state() -> dict:
    try:
        d = json.loads(_check_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_check_state(d: dict) -> bool:
    p = _check_file()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{os.getpid()}")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, p)
        return True
    except OSError:
        return False


def record_check(error: str | None) -> None:
    """확인 결과를 남긴다. 실패는 연달아 몇 번인지와 마지막 오류를 센다."""
    d = read_check_state()
    now = time.time()
    if error is None:
        d.update(ok_at=now, failures=0)
        d.pop("error", None)
        d.pop("failing_since", None)
    else:
        n = int(d.get("failures", 0) or 0)
        d.update(failures=n + 1, error=error[:300])
        if not n:
            d["failing_since"] = now
    _write_check_state(d)


def failure_notice(d: dict | None = None) -> str | None:
    """자동 확인이 연달아 실패하고 있으면 한 줄 설명, 아니면 None."""
    d = read_check_state() if d is None else d
    n = int(d.get("failures", 0) or 0)
    if n < FAIL_NOTICE_AFTER:
        return None
    since = d.get("failing_since")
    when = time.strftime("%Y-%m-%d", time.localtime(float(since))) if since else "?"
    return (f"automatic update checks have failed {n} times in a row since {when} "
            f"(last error: {d.get('error', '?')}). Run: fast-device-use update")


def _due() -> bool:
    d = read_check_state()
    try:
        last = float(d.get("checked_at", 0))
    except (TypeError, ValueError):
        last = 0.0
    now = time.time()
    if 0 <= now - last < CHECK_EVERY_S:
        return False
    # 실패해도 오늘은 다시 묻지 않는다(오프라인에서 시작할 때마다 기다리지 않게)
    d["checked_at"] = now
    return _write_check_state(d)


def _auto(delay: float = START_DELAY_S) -> None:
    time.sleep(delay)
    try:
        inst = detect()
        if inst.kind == "managed" and inst.app and (inst.app / "versions").is_dir():
            lock = FileLock(inst.app / ".update.lock")
            if lock.acquire():  # 지난번에 쓰이던 옛 버전 정리(네트워크 없음)
                try:
                    removed = cleanup(inst.app, {inst.version_dir} if inst.version_dir else set())
                    if removed:
                        say(f"removed unused {', '.join(removed)}")
                finally:
                    lock.release()
        notice = failure_notice()
        if notice:
            say(notice)  # stderr 와 로그에만. 화면을 가리는 알림은 띄우지 않는다
        if _due():
            try:
                run_update(inst, auto=True)
            except Exception as e:  # noqa: BLE001
                record_check(f"{type(e).__name__}: {e}")
                raise
            record_check(None)
    except Exception as e:  # noqa: BLE001 - 오프라인·느린 망·권한 문제: 동작은 그대로 두고 기록만
        _log(f"check failed: {type(e).__name__}: {e}")


def auto_enabled() -> bool:
    return os.environ.get(ENV_OFF, "1").strip().lower() not in OFF_VALUES


def start_background() -> threading.Thread | None:
    """serve·mcp 시작 때 부른다. 바로 돌아오며, 확인과 내려받기는 데몬 스레드에서 한다."""
    if not auto_enabled():
        return None
    t = threading.Thread(target=_auto, args=(START_DELAY_S,), name="fast-device-use-update", daemon=True)
    t.start()
    return t


def startup(argv: list[str]) -> None:
    """모든 명령의 시작: 이 버전 폴더에 lease 를 잡는다(Windows 는 받아 둔 버전을 먼저 적용)."""
    try:
        if not getattr(sys, "frozen", False):
            return
        inst = detect()
        if inst.kind != "managed" or not inst.version_dir:
            return
        if IS_WIN and _apply_pending(inst, argv):
            return
        take_lease(inst.version_dir)
    except Exception:  # noqa: BLE001 - 업데이트 장치가 실행을 막지 않게
        pass


def _apply_pending(inst: Install, argv: list[str]) -> bool:
    """(Windows) 받아 둔 버전이 있고 아무도 지금 버전을 쓰지 않으면 바꾸고 새 버전으로 다시 실행한다."""
    pending = inst.app / "pending"
    if not pending.is_file():
        return False
    ver = pending.read_text(encoding="ascii", errors="replace").strip()
    dest = inst.app / "versions" / ver
    if not parse_version(ver) or not (dest / EXE).is_file():
        pending.unlink()
        return False
    lock = FileLock(inst.app / ".update.lock")
    if not lock.acquire():
        return False
    try:
        if in_use(inst.version_dir) or not activate(inst.app, dest):
            return False
    finally:
        lock.release()
    # 이 프로세스는 정션을 거쳐 옛 버전으로 시작했으므로, 새 버전으로 다시 띄워 그 결과를 돌려준다
    rc = subprocess.call([str(dest / EXE), *argv])
    os._exit(rc)


def main() -> None:
    ap = argparse.ArgumentParser(prog="fast-device-use update", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="check only, change nothing")
    ap.add_argument("--activate", action="store_true", help=argparse.SUPPRESS)  # 설치 스크립트가 부른다
    a = ap.parse_args()
    inst = detect()
    if a.activate:
        if inst.kind != "managed" or not inst.version_dir:
            raise SystemExit("--activate runs from an installed versions/<version> folder only")
        lock = FileLock(inst.app / ".update.lock")
        for _ in range(300):
            if lock.acquire():
                break
            time.sleep(0.1)
        else:
            raise SystemExit("another update is running; try again")
        try:
            if not activate(inst.app, inst.version_dir):
                print(f"Installed {inst.version_dir.name}. It takes over when no fast-device-use is running.")
                return
            removed = cleanup(inst.app, {inst.version_dir})
            if removed:
                print("Removed: " + ", ".join(removed))
        finally:
            lock.release()
        return
    before = int(read_check_state().get("failures", 0) or 0)
    try:
        r = run_update(inst, check_only=a.check)
    except Exception as e:  # noqa: BLE001
        record_check(f"{type(e).__name__}: {e}")
        hint = ""
        if isinstance(e, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in str(e):
            hint = ("\nThe HTTPS certificate could not be verified. If this network uses its own root "
                    "certificate, add it to the system's trusted certificates, or point SSL_CERT_FILE at a PEM bundle.")
        raise SystemExit(f"update check failed: {type(e).__name__}: {e}{hint}")
    record_check(None)
    if before >= FAIL_NOTICE_AFTER:
        print(f"Note: the previous {before} update checks had failed; this check worked.")
    if r["status"] == "up_to_date":
        print(f"fast-device-use {__version__} is the latest version.")
    elif r["status"] == "available":
        print(f"fast-device-use {r['latest']} is available (this is {__version__})."
              + (f" Update with: {r['hint']}" if r.get("hint") else " Run: fast-device-use update"))
    elif r["status"] == "busy":
        raise SystemExit("another update is running; try again")
    elif r["status"] == "pending":
        print(f"Downloaded {r['latest']}. It takes over when no fast-device-use is running.")
    else:
        print(f"Updated to {r['latest']}.")


if __name__ == "__main__":
    main()
