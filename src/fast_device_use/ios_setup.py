"""iPhone 준비 명령: WDA 내려받기, 서명 팀 고르기, 빌드·설치, 실행, 상태 확인.

  fast-device-use ios devices                       케이블 iPhone·켜진 시뮬레이터·실행 중인 WDA
  fast-device-use ios setup [--sim]                 WDA 받기(시뮬레이터: 미리 빌드된 앱, 실기: 소스)
  fast-device-use ios teams                         서명 팀 목록(번호만 고른다. 저장하지 않는다)
  fast-device-use ios build --team <팀ID>           실기용 빌드(서명). --sim 이면 서명 없이 시뮬레이터용
  fast-device-use ios start <UDID|booted>           WDA 실행(127.0.0.1 에서만 듣는다)
  fast-device-use ios stop [UDID]                   이 도구가 띄운 WDA 를 끝낸다
  fast-device-use ios check [UDID]                  무엇이 막혔는지 한 문장으로 알려 준다

WDA 는 appium/WebDriverAgent 의 고정 버전을 받는다(저장소에 넣지 않는다). 받은 파일은 sha256·커밋으로 확인한다.
서명 계정은 사용자가 고른다. 이 도구는 팀 ID 와 계정 이름을 자기 설정·로그에 적지 않고, 화면에 보이는 빌드 오류에서도 가린다.
다만 Xcode 가 만든 빌드 결과(~/.fast-device-use/ios/build/device 의 프로비저닝 프로파일)에는 팀 정보가 들어 있고,
빌드하는 동안에는 xcodebuild 인자(DEVELOPMENT_TEAM)가 프로세스 목록에 보인다.
자세한 설명과 실기 확인 순서: docs/IOS.md
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fast_device_use import ios, safety

WDA_VERSION = "16.15.3"
WDA_COMMIT = "02cb92f0e93c8b021443bcbb8eeb80932c113220"  # 태그 v16.15.3
WDA_REPO = "https://github.com/appium/WebDriverAgent"
SIM_ASSETS = {  # 릴리스 v16.15.3 의 미리 빌드된 시뮬레이터 앱(2026-12-30 확인)
    "arm64": ("WebDriverAgentRunner-Build-Sim-arm64.zip",
              "02f22b68338bd9c63b30626bb0c639f9e7d6fb260d3b9e30e72c3eb2dd710e1e"),
    "x86_64": ("WebDriverAgentRunner-Build-Sim-x86_64.zip",
               "3afe526c18fdd3100228af60d8149edfcbb41feb1fd8f8a7e81738aabe54a50c"),
}
RUNNER_BUNDLE = "com.facebook.WebDriverAgentRunner.xctrunner"
DEVICE_PORT, DEVICE_MJPEG = 8100, 9100
SIM_PORT_BASE = 18100  # 시뮬레이터는 Mac 의 포트를 쓰므로 기기마다 다른 번호(18100, 18101, …)
LOAD_LIMIT = float(os.environ.get("FAST_DEVICE_USE_BUILD_LOAD_LIMIT", "40"))  # 5분 부하가 이보다 높으면 빌드를 미룬다
READY_S = 120.0

SRC = ios.HOME / f"wda-{WDA_VERSION}"
SIM_APP_DIR = ios.HOME / f"wda-{WDA_VERSION}-sim"
BUILD = ios.HOME / "build"
CONFIG = ios.HOME / "config.json"

# 실패 원인 → 한 문장 안내. 위에서부터 먼저 맞는 것을 쓴다.
HINTS = [
    (r"Developer Mode|developer mode|DeveloperMode",
     "iPhone 설정 > 개인정보 보호 및 보안 > 개발자 모드를 켜고, 재시동 뒤 뜨는 창에서 켬을 누르십시오."),
    (r"not been explicitly trusted|Untrusted Developer|untrusted|invalid code signature|0xe8008015|0xe8008016",
     "iPhone 설정 > 일반 > VPN 및 기기 관리에서 이 개발자 앱을 신뢰한 뒤 다시 start 하십시오."),
    (r"[Pp]rofile has expired|certificate has expired|expired",
     "서명이 만료되었습니다(무료 Apple 계정은 7일). fast-device-use ios build --team <팀ID> 로 다시 빌드하십시오."),
    (r"maximum number of apps|0xe800802b",
     "무료 Apple 계정은 기기에 개발 앱을 3개까지 둡니다. 다른 개발 앱을 지운 뒤 다시 시도하십시오."),
    (r"[Pp]airing|not paired|pair record|trust this computer|InvalidHostID",
     "iPhone 잠금을 풀고 '이 컴퓨터를 신뢰하겠습니까?'에서 신뢰를 누르십시오."),
    (r"[Ll]ocked|passcode",
     "iPhone 잠금을 풀어 두십시오. 잠긴 동안에는 WDA 를 띄우거나 조작할 수 없습니다."),
    (r"[Nn]o [Aa]ccount|requires a development team|No signing certificate|No profiles for|Signing for .* requires",
     "Xcode > 설정 > 계정에서 Apple 계정을 추가하고, fast-device-use ios teams 에서 고른 팀으로 다시 빌드하십시오."),
    (r"is not available|Unable to find a destination|Device .* is not connected|not found",
     "기기를 찾지 못했습니다. 케이블을 다시 꽂고 fast-device-use ios devices 로 UDID 를 확인하십시오."),
    (r"DeviceSupport|Copying shared cache|Preparing",
     "Xcode 가 이 iPhone 용 준비 파일을 받는 중입니다. 끝난 뒤(수 분) 다시 시도하십시오."),
]


class SetupError(RuntimeError):
    pass


def hint(text: str) -> str | None:
    for pattern, msg in HINTS:
        if re.search(pattern, text):
            return msg
    return None


def redact(text: str, secrets: tuple[str, ...] = ()) -> str:
    """빌드 출력에서 팀 ID·인증서 이름·계정 메일을 가린다."""
    for s in secrets:
        if s:
            text = text.replace(s, "<팀>")
    text = re.sub(r"(Apple Development|iPhone Developer|Apple Distribution|iPhone Distribution)(:)[^\n\"')]*",
                  r"\1\2 <가림>", text)
    text = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "<메일>", text)
    text = re.sub(r"DEVELOPMENT_TEAM\s*=\s*\S+", "DEVELOPMENT_TEAM=<팀>", text)
    text = re.sub(r"\b[0-9A-Z]{10}\b(?=[^\n]*(team|Team|TEAM|팀))", "<팀>", text)
    return text


def _say(msg: str) -> None:
    print(msg, flush=True)


# ---- 받기 ----------------------------------------------------------------------------

def _sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _fetch(url: str, out: Path) -> None:
    """macOS 의 curl 로 받는다. 시스템 키체인의 인증서를 믿으므로 회사 프록시가 있는 망에서도 받힌다.
    내용은 sha256 으로 따로 확인한다."""
    r = subprocess.run(["curl", "-fsSL", "--proto", "=https", "--max-filesize", str(200 << 20), "--max-time", "600",
                        "-A", "fast-device-use", "-o", str(out), url], capture_output=True, text=True)
    if r.returncode != 0:
        raise SetupError(f"내려받지 못했습니다(curl {r.returncode}): {r.stderr.strip()[:200]}")


def setup_sim() -> Path:
    """미리 빌드된 시뮬레이터용 WDA 를 받아 푼다. 이미 있으면 그대로 쓴다."""
    app = SIM_APP_DIR / "WebDriverAgentRunner-Runner.app"
    if app.is_dir():
        return app
    arch = "arm64" if platform.machine() == "arm64" else "x86_64"
    name, digest = SIM_ASSETS[arch]
    ios.HOME.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ios.HOME) as tmp:
        z = Path(tmp) / name
        _say(f"WDA {WDA_VERSION} 시뮬레이터 앱을 받습니다: {name}")
        _fetch(f"{WDA_REPO}/releases/download/v{WDA_VERSION}/{name}", z)
        got = _sha256(z)
        if got != digest:
            raise SetupError(f"받은 파일의 sha256 이 다릅니다({got[:12]}…). 내려받기를 다시 시도하고, 계속 다르면 보고해 주십시오.")
        dest = Path(tmp) / "out"
        r = subprocess.run(["ditto", "-x", "-k", str(z), str(dest)], capture_output=True, text=True)  # 실행 권한 유지
        if r.returncode != 0 or not (dest / app.name).is_dir():
            raise SetupError(f"압축을 풀지 못했습니다: {r.stderr.strip()[:200]}")
        if SIM_APP_DIR.exists():
            shutil.rmtree(SIM_APP_DIR)
        dest.rename(SIM_APP_DIR)
    return app


def setup_source() -> Path:
    """실기 빌드용 소스. 고정 커밋을 받아 확인한다(git 은 Xcode 명령행 도구에 들어 있다)."""
    if (SRC / "WebDriverAgent.xcodeproj").is_dir():
        return SRC
    ios.HOME.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=ios.HOME, prefix="wda-src-"))
    try:
        _say(f"WDA {WDA_VERSION} 소스를 받습니다(커밋 {WDA_COMMIT[:10]}).")
        r = subprocess.run(["git", "-c", "advice.detachedHead=false", "clone", "--quiet", "--depth", "1",
                            "--branch", f"v{WDA_VERSION}", f"{WDA_REPO}.git", str(tmp)], capture_output=True, text=True)
        if r.returncode != 0:
            raise SetupError(f"소스를 받지 못했습니다: {r.stderr.strip()[:200]}")
        head = subprocess.run(["git", "-C", str(tmp), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if head != WDA_COMMIT:
            raise SetupError(f"받은 소스의 커밋이 고정값과 다릅니다({head[:10]}). 태그가 바뀌었을 수 있어 멈췄습니다.")
        shutil.rmtree(tmp / ".git", ignore_errors=True)
        if SRC.exists():
            shutil.rmtree(SRC)
        tmp.rename(SRC)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
    return SRC


# ---- 서명 팀 -----------------------------------------------------------------------------

def parse_identities(find_identity: str) -> list[str]:
    """`security find-identity -v -p codesigning` → 인증서 이름 목록(SHA-1 순서 그대로)."""
    return re.findall(r'^\s*\d+\)\s+[0-9A-F]{40}\s+"([^"]+)"', find_identity, re.M)


def teams() -> list[dict]:
    """이 Mac 의 서명 인증서에서 팀을 읽는다. 키체인을 바꾸지 않고 읽기만 한다. 결과는 저장하지 않는다."""
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    r = subprocess.run(["security", "find-identity", "-v", "-p", "codesigning"], capture_output=True, text=True)
    out, seen = [], set()
    for name in parse_identities(r.stdout):
        if not name.startswith(("Apple Development", "iPhone Developer")):
            continue
        pem = subprocess.run(["security", "find-certificate", "-c", name, "-p"], capture_output=True, text=True).stdout
        try:
            cert = x509.load_pem_x509_certificate(pem.encode())
        except ValueError:
            continue
        ou = cert.subject.get_attributes_for_oid(NameOID.ORGANIZATIONAL_UNIT_NAME)
        org = cert.subject.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
        team = ou[0].value if ou else ""
        if team and team not in seen:
            seen.add(team)
            out.append({"team": team, "org": org[0].value if org else "", "cert": name,
                        "expires": cert.not_valid_after_utc.strftime("%Y-%m-%d")})
    return out


def _bundle_prefix() -> str:
    """무료 계정은 com.facebook… 번들 ID 를 등록할 수 없어, 기기마다 겹치지 않는 접두어를 한 번 만들어 둔다."""
    try:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    if not cfg.get("bundle_prefix"):
        cfg["bundle_prefix"] = f"io.fastdeviceuse.wda{os.urandom(4).hex()}"
        ios.HOME.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(cfg), encoding="utf-8")
    return cfg["bundle_prefix"]


# ---- 빌드 -----------------------------------------------------------------------------------

def wait_for_load(limit: float = LOAD_LIMIT, max_wait_s: float = 1800) -> None:
    """5분 부하가 limit 을 넘으면 빌드를 시작하지 않고 기다린다."""
    t0 = time.monotonic()
    while (load := os.getloadavg()[1]) > limit:
        if time.monotonic() - t0 > max_wait_s:
            raise SetupError(f"5분 부하가 {load:.0f} 로 높아 빌드를 시작하지 않았습니다. 부하가 내려간 뒤 다시 실행하십시오.")
        _say(f"5분 부하 {load:.0f} > {limit:g}: 빌드를 미루고 30초 뒤 다시 봅니다.")
        time.sleep(30)


def build_command(*, sim: bool, team: str | None, derived: Path, prefix: str | None = None,
                  udid: str | None = None) -> list[str]:
    cmd = ["nice", "-n", "15", "xcodebuild", "build-for-testing", "-project", str(SRC / "WebDriverAgent.xcodeproj"),
           "-scheme", "WebDriverAgentRunner", "-derivedDataPath", str(derived), "-jobs", "4", "-quiet"]
    if sim:
        return [*cmd, "-destination", "generic/platform=iOS Simulator", "CODE_SIGNING_ALLOWED=NO"]
    if not team:
        raise SetupError("서명 팀을 고르지 않았습니다. fast-device-use ios teams 로 목록을 보고 --team 으로 하나를 고르십시오.")
    # 기기를 지정해야 그 iPhone 이 팀의 기기 목록과 프로파일에 들어간다. generic 이면 새 기기에는 설치되지 않는다.
    return [*cmd, "-destination", f"id={udid}" if udid else "generic/platform=iOS", "-allowProvisioningUpdates",
            *(["-allowProvisioningDeviceRegistration"] if udid else []),
            f"DEVELOPMENT_TEAM={team}", "CODE_SIGN_STYLE=Automatic",
            f"PRODUCT_BUNDLE_IDENTIFIER={prefix or _bundle_prefix()}.WebDriverAgentRunner"]


def build(*, sim: bool, team: str | None) -> Path:
    """xcodebuild build-for-testing. 출력은 파일에 남기지 않고, 실패하면 가린 마지막 줄과 안내 한 문장만 보인다."""
    if shutil.which("xcodebuild") is None:
        raise SetupError("xcodebuild 가 없습니다. App Store 에서 Xcode 를 설치하십시오.")
    setup_source()
    derived = BUILD / ("sim" if sim else "device")
    udid = None
    if not sim and team:
        try:
            usb = [d["udid"] for d in ios.usb_devices()]
        except ios.IosError:
            usb = []
        if len(usb) != 1:
            raise SetupError("케이블로 연결한 iPhone 이 " + ("여럿입니다. 한 대만 꽂고" if usb else "없습니다. 꽂고 잠금을 푼 뒤")
                             + " 다시 빌드하십시오. 빌드할 때 그 iPhone 을 서명 팀에 등록합니다.")
        udid = usb[0]
        _say("이 iPhone 을 고른 팀의 개발 기기로 등록합니다(유료 팀은 한 해 기기 수 제한에 1대가 들어갑니다).")
    cmd = build_command(sim=sim, team=team, derived=derived, udid=udid)
    wait_for_load()
    _say("빌드합니다(nice 15, -jobs 4). 몇 분 걸립니다.")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        out = redact(r.stdout + r.stderr, (team or "",))
        lines = [ln for ln in out.splitlines() if "error" in ln.lower()][-6:] or out.splitlines()[-6:]
        raise SetupError("빌드에 실패했습니다.\n  " + "\n  ".join(ln[:240] for ln in lines)
                         + "\n" + (hint(out) or "위 오류를 확인하십시오."))
    found = xctestrun(derived)
    if not found:
        raise SetupError("빌드는 끝났으나 .xctestrun 파일을 찾지 못했습니다.")
    _say("빌드했습니다.")
    return found


def xctestrun(derived: Path) -> Path | None:
    runs = sorted((derived / "Build" / "Products").glob("*.xctestrun"), key=lambda p: p.stat().st_mtime)
    return runs[-1] if runs else None


def signing_expiry(derived: Path = BUILD / "device") -> str | None:
    """빌드한 앱의 프로비저닝 프로파일 만료일(YYYY-MM-DD). 무료 계정은 7일 뒤다."""
    import plistlib
    for prof in (derived / "Build" / "Products").glob("*-iphoneos/WebDriverAgentRunner-Runner.app/embedded.mobileprovision"):
        raw = prof.read_bytes()
        i, j = raw.find(b"<?xml"), raw.find(b"</plist>")
        if i >= 0 and j > i:
            try:
                return plistlib.loads(raw[i:j + 8])["ExpirationDate"].strftime("%Y-%m-%d")
            except (ValueError, KeyError):
                return None
    return None


# ---- 기기 찾기 ------------------------------------------------------------------------------

def simulators(booted_only: bool = True) -> list[dict]:
    r = subprocess.run(["xcrun", "simctl", "list", "devices", "-j"], capture_output=True, text=True)
    out = []
    for runtime, devs in (json.loads(r.stdout or "{}").get("devices") or {}).items():
        if "iOS" not in runtime:
            continue
        for d in devs:
            if d.get("isAvailable") and (d.get("state") == "Booted" or not booted_only):
                out.append({"udid": d["udid"], "name": d["name"], "state": d["state"]})
    return out


def resolve(udid: str | None) -> tuple[str, str]:
    """(udid, 'sim'|'usb'). 'booted' 나 생략은 기기가 하나일 때만 받는다."""
    sims = {d["udid"]: d for d in simulators()}
    try:
        usb = [d["udid"] for d in ios.usb_devices()]
    except ios.IosError:
        usb = []
    if udid and udid not in ("booted", "usb"):
        if udid in sims:
            return udid, "sim"
        if udid in usb:
            return udid, "usb"
        raise SetupError("그 UDID 의 켜진 시뮬레이터나 케이블 iPhone 이 없습니다. fast-device-use ios devices 로 확인하십시오.")
    pool = [(u, "sim") for u in sims] if udid == "booted" else [(u, "usb") for u in usb] if udid == "usb" \
        else [(u, "usb") for u in usb] + [(u, "sim") for u in sims]
    if len(pool) != 1:
        raise SetupError("기기가 없거나 여럿입니다. UDID 를 지정하십시오(fast-device-use ios devices)." if pool
                         else "케이블 iPhone 이나 켜진 시뮬레이터가 없습니다. 케이블을 꽂고 잠금을 푸십시오.")
    return pool[0]


# ---- 실행 ------------------------------------------------------------------------------------

def _wait_ready(target: dict, proc: subprocess.Popen | None, log: Path | None, timeout: float = READY_S) -> dict:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        st = ios.status(target, timeout=2)
        if st:
            return st
        if proc is not None and proc.poll() is not None:
            text = log.read_text(errors="replace") if log and log.exists() else ""
            raise SetupError("WDA 가 시작 중에 끝났습니다. " + (hint(text) or "fast-device-use ios check 로 원인을 확인하십시오."))
        time.sleep(1)
    text = log.read_text(errors="replace") if log and log.exists() else ""
    raise SetupError(f"{timeout:.0f}초 안에 WDA 가 응답하지 않았습니다. " + (hint(text) or "iPhone 잠금을 풀고 다시 시도하십시오."))


def _free_sim_port(reg: dict) -> int:
    used = {t.get("port") for t in reg.values()} | {t.get("mjpeg") for t in reg.values()}
    port = SIM_PORT_BASE
    while port in used or port + 1000 in used:
        port += 1
    return port


def start(udid: str | None) -> dict:
    """WDA 를 띄우고 targets.json 에 적는다. 이미 응답하면 그대로 둔다."""
    udid, kind = resolve(udid)
    reg = ios.read_registry()
    old = reg.get(udid)
    if old and ios.status({**old, "udid": udid}):
        _say(f"이미 실행 중입니다: ios:{udid}")
        return old
    if old and old.get("pid"):  # 응답하지 않는 예전 runner 가 포트를 붙잡지 않게 먼저 끝낸다
        _kill_group(old["pid"])
    if kind == "sim":
        app = setup_sim() if not (BUILD / "sim").exists() else _built_sim_app() or setup_sim()
        port = old["port"] if old else _free_sim_port(reg)
        mjpeg = port + 1000
        r = subprocess.run(["xcrun", "simctl", "install", udid, str(app)], capture_output=True, text=True)
        if r.returncode != 0:
            raise SetupError(f"시뮬레이터에 WDA 를 설치하지 못했습니다: {r.stderr.strip()[:200]}")
        env = {**os.environ, "SIMCTL_CHILD_USE_IP": "127.0.0.1", "SIMCTL_CHILD_USE_PORT": str(port),
               "SIMCTL_CHILD_MJPEG_SERVER_PORT": str(mjpeg)}
        r = subprocess.run(["xcrun", "simctl", "launch", "--terminate-running-process", udid, RUNNER_BUNDLE],
                           capture_output=True, text=True, env=env)
        if r.returncode != 0:
            raise SetupError(f"WDA 를 실행하지 못했습니다: {r.stderr.strip()[:200]}")
        entry = {"kind": "sim", "port": port, "mjpeg": mjpeg, "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
        _wait_ready({**entry, "udid": udid}, None, None)
    else:
        run = xctestrun(BUILD / "device")
        if not run:
            raise SetupError("실기용 WDA 빌드가 없습니다. fast-device-use ios build --team <팀ID> 를 먼저 실행하십시오.")
        exp = signing_expiry()
        if exp and exp < time.strftime("%Y-%m-%d"):
            raise SetupError(f"서명이 {exp} 에 만료되었습니다. fast-device-use ios build --team <팀ID> 로 다시 빌드하십시오.")
        log = ios.HOME / "logs" / f"runner-{ios.short(udid).replace('…', '-')}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.Popen(safety.self_command("ios_setup") + ["_runner", udid, str(run), str(log)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        entry = {"kind": "usb", "port": DEVICE_PORT, "mjpeg": DEVICE_MJPEG, "pid": proc.pid,
                 "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
        try:
            _wait_ready({**entry, "udid": udid}, proc, log)
        except BaseException:
            _kill_group(proc.pid)  # 레지스트리에 적지 않은 runner 가 남지 않게
            raise
    reg = ios.read_registry()
    reg[udid] = entry
    ios.write_registry(reg)
    _say(f"WDA 를 띄웠습니다: ios:{udid} (127.0.0.1 에서만 듣습니다)")
    return entry


def _kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGTERM)
    except OSError:
        pass


def _built_sim_app() -> Path | None:
    apps = list((BUILD / "sim" / "Build" / "Products").glob("*-iphonesimulator/WebDriverAgentRunner-Runner.app"))
    return apps[0] if apps else None


QUOTED = re.compile(r"'[^'\n]*'|\"[^\"\n]*\"|‘[^’\n]*’|“[^”\n]*”")
RUNNER_KEEP = re.compile(r"error|Error|fail|Fail|denied|trust|locked|Developer Mode|expired|ServerURLHere")


def run_runner(udid: str, xctestrun_path: str, log_path: str) -> int:
    """실기 WDA 를 xcodebuild test-without-building 으로 띄우고 끝날 때까지 붙어 있는다(start 가 따로 띄운다).

    출력에는 입력한 글자(XCTest 활동 기록)가 섞일 수 있어, 시작될 때까지만 원인을 찾을 만한 줄을 가려 적고
    시작된 뒤에는 오류 줄만 적는다. 기록은 1MB 를 넘기지 않는다.
    """
    env = {**os.environ, "TEST_RUNNER_USE_IP": "127.0.0.1", "TEST_RUNNER_USE_PORT": str(DEVICE_PORT),
           "TEST_RUNNER_MJPEG_SERVER_PORT": str(DEVICE_MJPEG)}
    cmd = ["xcodebuild", "test-without-building", "-xctestrun", xctestrun_path, "-destination", f"id={udid}"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, text=True, errors="replace")

    def stop(*_):
        if p.poll() is None:
            p.terminate()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    written, ready = 0, False
    with os.fdopen(fd, "w", encoding="utf-8") as log:
        for line in p.stdout:
            if not RUNNER_KEEP.search(line) or written > 1 << 20:
                continue
            if "ServerURLHere" in line:
                line, ready = "WDA ready\n", True
            elif ready:  # 시작된 뒤의 오류 줄에는 입력한 글자가 들어 있을 수 있어 분류만 남긴다
                line = f"오류: {hint(line) or '분류되지 않음'}\n"
            else:
                line = QUOTED.sub("'…'", safety.redact(redact(line))).replace(udid, ios.short(udid))
            log.write(line)
            log.flush()
            written += len(line)
    return p.wait()


def stop(udid: str | None) -> list[str]:
    """이 도구가 띄운 WDA 만 끝낸다(시뮬레이터는 앱 종료, 실기는 붙어 있는 xcodebuild 종료)."""
    reg = ios.read_registry()
    done = []
    for u in [udid] if udid else list(reg):
        t = reg.pop(u, None)
        if t is None:
            continue
        if t["kind"] == "sim":
            subprocess.run(["xcrun", "simctl", "terminate", u, RUNNER_BUNDLE], capture_output=True)
        elif t.get("pid"):
            try:
                os.killpg(t["pid"], signal.SIGTERM)
            except OSError:
                pass
        done.append(u)
    ios.write_registry(reg)
    ios.close_all()
    return done


# ---- 상태 확인 ---------------------------------------------------------------------------------

def check(udid: str | None = None) -> tuple[bool, str]:
    """(준비됨, 한 문장). 먼저 막힌 곳 하나만 알린다."""
    if sys.platform != "darwin":
        return False, "iPhone 조작은 macOS 에서만 됩니다(Xcode 가 필요합니다)."
    if shutil.which("xcodebuild") is None:
        return False, "Xcode 가 없습니다. App Store 에서 Xcode 를 설치하십시오."
    try:
        udid, kind = resolve(udid)
    except SetupError as e:
        return False, str(e)
    if kind == "usb":
        try:
            if not ios.paired(udid):
                return False, hint("trust this computer")
        except ios.IosError as e:
            return False, str(e)
        dev = _devicectl_info(udid)
        if dev.get("developerModeStatus") not in (None, "enabled"):
            return False, hint("Developer Mode")
        exp = signing_expiry()
        if exp is None and xctestrun(BUILD / "device") is None:
            return False, "실기용 WDA 빌드가 없습니다. fast-device-use ios teams 로 팀을 고른 뒤 ios build --team <팀ID> 를 실행하십시오."
        if exp and exp < time.strftime("%Y-%m-%d"):
            return False, hint("expired")
    t = ios.read_registry().get(udid)
    if not t:
        return False, f"WDA 가 실행 중이 아닙니다. fast-device-use ios start {udid} 를 실행하십시오."
    st = ios.status({**t, "udid": udid})
    if not st:
        log = ios.HOME / "logs" / f"runner-{ios.short(udid).replace('…', '-')}.log"
        text = log.read_text(errors="replace") if log.exists() else ""
        return False, hint(text) or f"WDA 가 응답하지 않습니다. iPhone 잠금을 풀고 fast-device-use ios start {udid} 를 다시 실행하십시오."
    exp = signing_expiry() if kind == "usb" else None
    msg = f"준비되었습니다: ios:{udid} (WDA {st.get('build', {}).get('version', '?')}" + (f", 서명 만료 {exp})" if exp else ")")
    try:
        fps, n = ios.stream_fps(udid, 1.5)
        msg += f"\n화면 흐름(MJPEG, relay 가 쓰는 방식): 1.5초 동안 {n}장, 초당 {fps:.1f}장"
    except ios.IosError as e:
        msg += f"\n화면 흐름(MJPEG)을 받지 못했습니다. 조작은 되지만 결과 화면은 한 장씩 찍습니다: {e}"
    return True, msg


def _devicectl_info(udid: str) -> dict:
    """xcrun devicectl 로 개발자 모드 상태를 읽는다. 읽지 못하면 빈 사전."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "info.json"
        r = subprocess.run(["xcrun", "devicectl", "device", "info", "details", "--device", udid,
                            "--json-output", str(out), "--quiet"], capture_output=True, text=True, timeout=30)
        if r.returncode != 0 or not out.exists():
            return {}
        try:
            data = json.loads(out.read_text())
        except ValueError:
            return {}
    props = (data.get("result") or {}).get("deviceProperties") or {}
    return {"developerModeStatus": props.get("developerModeStatus")}


# ---- 명령행 ----------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="fast-device-use ios", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("devices")
    p = sub.add_parser("setup")
    p.add_argument("--sim", action="store_true", help="시뮬레이터용 미리 빌드된 앱만 받는다")
    sub.add_parser("teams")
    p = sub.add_parser("build")
    p.add_argument("--team", help="서명 팀 ID(ios teams 에서 고른다). 저장하지 않는다")
    p.add_argument("--sim", action="store_true", help="서명 없이 시뮬레이터용으로 빌드한다")
    for name in ("start", "stop", "check"):
        sub.add_parser(name).add_argument("udid", nargs="?")
    p = sub.add_parser("_runner")
    p.add_argument("udid")
    p.add_argument("xctestrun")
    p.add_argument("log")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "devices":
            reg = ios.read_registry()
            for d in ios.usb_devices():
                print(f"usb  {d['udid']}  {'WDA 등록됨' if d['udid'] in reg else ''}")
            for d in simulators():
                print(f"sim  {d['udid']}  {d['name']}  {'WDA 등록됨' if d['udid'] in reg else ''}")
            for d in ios.list_devices(fresh=True):
                print(f"WDA 응답  {d['title']}  {d['bounds']['width']:.0f}x{d['bounds']['height']:.0f}pt  window_id={d['window_id']}")
        elif a.cmd == "setup":
            setup_sim()
            if not a.sim:
                setup_source()
            _say(f"받았습니다: {ios.HOME}")
        elif a.cmd == "teams":
            rows = teams()
            if not rows:
                _say("서명 인증서가 없습니다. Xcode > 설정 > 계정에서 Apple 계정을 추가하십시오.")
            for i, t in enumerate(rows, 1):
                print(f"{i}) 팀 {t['team']}  {t['org']}  (인증서 만료 {t['expires']})")
            if rows:
                _say("쓸 팀을 직접 고르십시오: fast-device-use ios build --team <팀>. 회사 계정이면 쓰기 전에 확인하십시오.")
        elif a.cmd == "build":
            build(sim=a.sim, team=a.team)
        elif a.cmd == "start":
            start(a.udid)
        elif a.cmd == "stop":
            done = stop(a.udid)
            _say(f"멈췄습니다: {', '.join('ios:' + u for u in done)}" if done else "이 도구가 띄운 WDA 가 없습니다.")
        elif a.cmd == "check":
            ok, msg = check(a.udid)
            _say(msg)
            sys.exit(0 if ok else 1)
        elif a.cmd == "_runner":
            sys.exit(run_runner(a.udid, a.xctestrun, a.log))
    except (SetupError, ios.IosError) as e:
        _say(str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
