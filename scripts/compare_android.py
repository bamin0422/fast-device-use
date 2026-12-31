"""Compare fast-device-use with other Android tools on the same device, the same screens and the same tasks.

    python scripts/compare_android.py --serial emulator-5554 --rounds 5 --out compare-android.jsonl
    python scripts/compare_android.py --summary compare-android.jsonl

Each round runs every tool once, in a rotating order, through four tasks in the Settings app:
  search  tap "Search settings", then type "battery" (results appear while typing; no Enter, because
          appium-mcp's key tool has no Enter key on Android)
  menu    tap "Battery"
  scroll  scroll the main list down once
  multi   tap "Apps", tap "Default apps", go back twice

A step ends when the tool has handed back a screen that has stopped changing after the action.
- fast-device-use returns the settled screen itself (act with observe=true).
- Tools that return at once are polled with their own screenshot call until the screen differs from the one
  before the action and has not changed for 0.35 s (the quiet time fast-device-use uses on Android).
  Every poll counts as a tool call and an image.
- The "screenshot after every action" baseline follows Anthropic's computer-use reference implementation:
  act with adb, wait 2.0 s, take one screencap.
Targets are found by their text, the way each tool's documentation suggests. The baseline gets the coordinates
from a uiautomator dump taken outside the timed part, standing in for the model reading the screenshot.

Checks outside the timed part, after every step:
- arrived: the expected text is on screen (adb uiautomator dump, or the tool's own hierarchy call when its
  UI automation service holds the device).
- transitional: the returned screen differs from the same tool's screen taken 1.5 s later in more than 0.4% of
  pixels (grayscale, 1/4 size, status bar excluded, difference above 18).
A run succeeds when every step arrived and no returned screen differed from the one 1.5 s later by 2% of pixels
or more (--summary also prints the count at 0.4%; parts that load late, such as icons and search results, move
0.6-1.1% of the screen on every tool). Times are medians over runs that completed every step, successful or not.
Model response time is not included anywhere. The load average of the host is recorded with every run.

fast-device-use runs twice: with its defaults ("fast-device-use") and with FAST_DEVICE_USE_ANDROID_TEXT=ocr
("fast-device-use-ocr"). When one of its steps hands back a wrong screen, --summary splits the cause in two:
  reported moving   the tool answered changed_unsettled, i.e. it said the screen was still changing
  claimed settled   the tool answered changed, changed_moving, unchanged or no_baseline for a wrong screen

Before every task the runner waits while the host's 1-minute load average is above --max-load (default: twice
the CPU count), checking every 15 s for up to --max-wait seconds (default 300). A task that still starts above
the limit is recorded with "load_gate": "timeout" so it can be told apart. If the device shows its lock screen
the runner waits for a person to unlock it (it never unlocks the device itself) and stops after --max-wait.
The installed package list is compared before and after the measurement; a new package stops the run.

--profile FILE replaces the Settings task list for a device whose labels differ from a Pixel in English:
  {"settings": "com.android.settings/.Settings", "reset_pkgs": [...], "swipe": [x0, y0, x1, y1],
   "tasks": {"search": [["tap", "Search", ["..."]], ["type", "wifi", ["Wi-Fi"]]], ...}}
--check runs every task once with the screenshot baseline and prints what it saw, without recording.
--resume skips (round, tool) pairs that already have all their tasks in --out.

Tool locations come from environment variables so nothing here depends on one machine:
  FDU_BIN          fast-device-use executable (release build)
  MOBILE_MCP_JS    @mobilenext/mobile-mcp lib/index.js
  APPIUM_MCP_JS    appium-mcp dist/index.js (needs JAVA_HOME and ANDROID_HOME)
  uiautomator2 is imported from the running Python.
Telemetry: mobile-mcp is started with MOBILEMCP_DISABLE_TELEMETRY=1 and DO_NOT_TRACK=1,
fast-device-use with FAST_DEVICE_USE_AUTO_UPDATE=0. Screens are kept in memory only.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time

import numpy as np
from PIL import Image

SERIAL = "emulator-5554"
SETTINGS = "com.android.settings/.Settings"
RESET_PKGS = ["com.android.settings", "com.google.android.settings.intelligence",
              "com.google.android.permissioncontroller", "com.android.permissioncontroller"]

# (kind, argument, texts that must be on screen afterwards: any one of them)
TASKS = {
    "search": [("tap", "Search settings", ["battery", "Search settings"]),
               ("type", "battery", ["Battery percentage", "Battery Saver"])],
    "menu": [("tap", "Battery", ["Battery usage"])],
    "scroll": [("scroll", None, ["Display & touch", "Wallpaper & style", "Accessibility", "Security & privacy",
                                 "Location", "Safety & emergency", "Passwords, passkeys & accounts"])],
    "multi": [("tap", "Apps", ["Default apps"]), ("tap", "Default apps", ["Browser app"]),
              ("back", None, ["Default apps"]), ("back", None, ["Network & internet"])],
}
SWIPE = (540, 1800, 540, 900)  # the same 900 px upward drag for every tool that takes coordinates
SETTLE_POLL_TIMEOUT = 10.0
QUIET_S = 0.35  # a polled screen counts as settled once it has not changed for this long (fast-device-use's Android value)
CU_DELAY = 2.0  # anthropic-quickstarts computer-use-demo: _screenshot_delay = 2.0
MAX_LOAD = 2.0 * (os.cpu_count() or 4)
MAX_WAIT = 300.0


def adb(*args, binary=False, timeout=30):
    r = subprocess.run(["adb", "-s", SERIAL, *args], capture_output=True, timeout=timeout)
    return r.stdout if binary else r.stdout.decode(errors="replace")


def reset_settings():
    adb("shell", "input keyevent 3; " + "; ".join(f"am force-stop {p}" for p in RESET_PKGS)
        + f"; am start -W -n {SETTINGS}")
    time.sleep(2.0)


def unescape(s: str) -> str:
    return s.replace("&amp;", "&").replace("&gt;", ">").replace("&lt;", "<").replace("&quot;", '"')


def dump_nodes(xml: str):
    """(name, x, y) for every node with text or content-desc, from uiautomator XML."""
    out = []
    for node in re.findall(r"<[\w.]+ [^>]*>", xml):
        t = re.search(r' text="([^"]*)"', node)
        d = re.search(r' content-desc="([^"]*)"', node)
        b = re.search(r' bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node)
        name = unescape((t.group(1) if t else "") or (d.group(1) if d else ""))
        if name and b:
            a, c, e, f = map(int, b.groups())
            out.append((name, (a + e) // 2, (c + f) // 2))
    return out


def adb_texts():
    return [n for n, _, _ in dump_nodes(adb("exec-out", "uiautomator", "dump", "/dev/tty"))]


def agent_texts():
    """Screen text through the fast-device-use device agent, if one is running.

    The agent holds the device's only UiAutomation connection, so `uiautomator dump` fails while it runs.
    This sends one read-only dump over the agent's own socket instead. Outside the timed part of a step.
    """
    import socket
    m = re.search(r"fdu-agent ready (\S+)", adb("shell", "cat /data/local/tmp/fdu-agent.log 2>/dev/null"))
    if not m:
        return adb_texts()
    try:
        port = int(adb("forward", "tcp:0", f"localabstract:{m.group(1)}").strip())
    except ValueError:
        return adb_texts()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
            f = s.makefile("rwb")
            f.write(b'{"op":"dump"}\n')
            f.flush()
            res = json.loads(f.readline() or b"{}")
    except (OSError, ValueError):
        res = {}  # stale log from an agent that has ended
    finally:
        adb("forward", "--remove", f"tcp:{port}")
    out = []
    for n in res.get("nodes") or []:
        for t in (n.get("text"), n.get("desc")):
            if t and t.strip():
                out.append(t.strip())
    return out or adb_texts()


def gray(img: Image.Image) -> np.ndarray:
    g = img.convert("L").resize((270, round(270 * img.height / img.width)))
    a = np.asarray(g, dtype=np.int16)
    return a[round(a.shape[0] * 0.04):]  # status bar (clock, icons) excluded


def diff(a: Image.Image, b: Image.Image) -> float:
    x, y = gray(a), gray(b)
    if x.shape != y.shape:
        return 1.0
    return float((np.abs(x - y) > 18).mean())


def api_tokens(w: int, h: int) -> int:
    """Anthropic vision documentation: images over 1568 px on the long edge or about 1.15 MP are scaled down,
    then tokens = width * height / 750."""
    s = min(1.0, 1568 / max(w, h), math.sqrt(1_150_000 / (w * h)))
    return math.ceil(round(w * s) * round(h * s) / 750)


def load_avg() -> float:
    return round(os.getloadavg()[0], 1)


def wait_for_load() -> dict:
    """Wait while the 1-minute load average is above MAX_LOAD, up to MAX_WAIT seconds."""
    t0 = time.monotonic()
    while os.getloadavg()[0] > MAX_LOAD and time.monotonic() - t0 < MAX_WAIT:
        time.sleep(15)
    gate = "timeout" if os.getloadavg()[0] > MAX_LOAD else "ok"
    return {"load_gate": gate, "load_wait_s": round(time.monotonic() - t0), "max_load": MAX_LOAD}


def locked() -> bool:
    out = adb("shell", "dumpsys window")
    return bool(re.search(r"(mDreamingLockscreen=true|isKeyguardShowing=true|mShowingLockscreen=true|"
                          r"KeyguardShowing=true)", out))


def wait_unlocked():
    """Wake the screen and wait for a person to unlock it. The device is never unlocked from here."""
    adb("shell", "input keyevent 224")  # KEYCODE_WAKEUP: turns the screen on, does not unlock
    t0 = time.monotonic()
    while locked():
        if time.monotonic() - t0 > MAX_WAIT:
            raise SystemExit("device is locked; unlock it and run again with --resume")
        print("device is locked: waiting for a person to unlock it", file=sys.stderr, flush=True)
        time.sleep(15)


def packages() -> set[str]:
    return set(re.findall(r"package:(\S+)", adb("shell", "pm list packages")))


class Step:
    def __init__(self):
        self.calls = 0
        self.images: list[tuple[int, int]] = []
        self.polls = 0
        self.first_poll_transitional = None
        self.extra: dict = {}
        self.t0 = time.perf_counter()


# ---------------------------------------------------------------- tools

class McpTool:
    name = "mcp"

    def __init__(self, cmd, args, env):
        from mcp import StdioServerParameters
        self.params = StdioServerParameters(command=cmd, args=args, env={**os.environ, **env})

    async def __aenter__(self):
        from mcp import ClientSession
        from mcp.client.stdio import stdio_client
        self._cm = stdio_client(self.params, errlog=open(os.devnull, "w"))
        r, w = await self._cm.__aenter__()
        self._sess_cm = ClientSession(r, w)
        self.s = await self._sess_cm.__aenter__()
        await self.s.initialize()
        return self

    async def __aexit__(self, *exc):
        await self._sess_cm.__aexit__(*exc)
        await self._cm.__aexit__(*exc)

    async def call(self, step: Step | None, tool, args):
        if step:
            step.calls += 1
        r = await self.s.call_tool(tool, args)
        texts = [c.text for c in r.content if c.type == "text"]
        imgs = [Image.open(io.BytesIO(base64.b64decode(c.data))) for c in r.content if c.type == "image"]
        if step:
            step.images += [i.size for i in imgs]
        if r.isError:
            raise RuntimeError(f"{tool}: {' '.join(texts)[:300]}")
        return texts, imgs


class PollingMixin:
    """For tools that return as soon as the action is sent: poll the tool's screenshot until settled."""

    async def settle(self, step: Step, before: Image.Image) -> Image.Image:
        end = time.perf_counter() + SETTLE_POLL_TIMEOUT
        prev = first = None
        since = 0.0
        while time.perf_counter() < end:
            img = await self.screenshot(step)
            now = time.perf_counter()
            step.polls += 1
            if first is None:
                first = img
            if prev is None or diff(prev, img) >= 0.004:
                since = now  # this screen first seen now
            elif diff(before, img) >= 0.004 and now - since >= QUIET_S:
                step.first_poll_transitional = diff(first, img) >= 0.004
                return img
            prev = img
        raise TimeoutError("screen did not settle")


class Fdu(McpTool):
    name = "fast-device-use"
    env: dict = {}

    def __init__(self):
        super().__init__(os.environ["FDU_BIN"], ["mcp"], {"FAST_DEVICE_USE_AUTO_UPDATE": "0", **self.env})
        self.wid = -1
        self.full = None  # the full frame the agent holds; cropped results are pasted onto it

    async def start(self):
        texts, _ = await self.call(None, "observe", {"window_id": -1, "full": True})
        if json.loads(texts[-1])["window"]["title"] != SERIAL:
            raise RuntimeError("fast-device-use window -1 is not the measured device")

    async def stop(self):
        pass

    async def first_screen(self):
        _, imgs = await self.call(None, "observe", {"window_id": self.wid, "full": True})
        self.full = imgs[0].convert("RGB")
        return self.full

    def _paste(self, meta, imgs):
        if imgs:
            img = imgs[0].convert("RGB")
            if img.size == self.full.size:
                self.full = img
            else:
                bbox = meta.get("image_offset") or meta.get("changed_bbox") or [0, 0]
                self.full = self.full.copy()
                self.full.paste(img, (int(bbox[0]), int(bbox[1])))

    async def run_step(self, step, kind, arg, before):
        if kind == "tap":
            acts = [{"click": {"element": arg}}]
        elif kind == "type":
            acts = [{"type": {"text": arg}}]
        elif kind == "scroll":
            acts = [{"scroll": {"direction": "down", "amount": 5}}]
        else:
            acts = [{"key": "back"}]
        texts, imgs = await self.call(step, "act", {"window_id": self.wid, "observe": True, "steps": acts})
        res = json.loads(texts[0])
        if not res.get("ok"):
            raise RuntimeError(texts[0][:300])
        meta = json.loads(texts[-1]) if len(texts) > 1 else {}
        self._paste(meta, imgs)
        step.extra = {"relay": (meta.get("relay") or {}).get("state"), "changed": meta.get("changed"),
                      "via": [d.get("via") for d in res.get("done", [])], "note": meta.get("note"),
                      "hint": (meta.get("relay") or {}).get("hint"),
                      "hint_wait_ms": (meta.get("relay") or {}).get("hint_wait_ms"),
                      "relay_info": meta.get("relay") if os.environ.get("FAST_DEVICE_USE_SETTLE_TRACE") else None}
        return self.full

    async def reference(self):
        _, imgs = await self.call(None, "observe", {"window_id": self.wid, "full": True})
        return imgs[0].convert("RGB")

    async def texts(self):
        return agent_texts()


class FduBase(Fdu):
    """The same tool built from another source tree (FDU_BIN_BASE), to compare two versions in the same session."""
    name = "fast-device-use-base"

    def __init__(self):
        McpTool.__init__(self, os.environ["FDU_BIN_BASE"], ["mcp"], {"FAST_DEVICE_USE_AUTO_UPDATE": "0", **self.env})
        self.wid = -1
        self.full = None


class FduOcr(Fdu):
    name = "fast-device-use-ocr"
    env = {"FAST_DEVICE_USE_ANDROID_TEXT": "ocr"}


class MobileMcp(McpTool, PollingMixin):
    name = "mobile-mcp"

    def __init__(self):
        super().__init__("node", [os.environ["MOBILE_MCP_JS"]], {"MOBILEMCP_DISABLE_TELEMETRY": "1", "DO_NOT_TRACK": "1"})

    async def start(self):
        # mobile-mcp names an emulator by its AVD name and a USB device by its serial
        self.dev = SERIAL
        if SERIAL.startswith("emulator-"):
            self.dev = adb("emu", "avd", "name").split()[0]

    async def stop(self):
        # mobilecli leaves its on-device server (mobilecli.dex run with app_process) holding UI automation for
        # 30 minutes, which blocks the next tool. End it between tools.
        adb("shell", "pkill -f com.mobilenext.mobilecli.DeviceServer")

    async def screenshot(self, step):
        _, imgs = await self.call(step, "mobile_take_screenshot", {"device": self.dev})
        return imgs[0].convert("RGB")

    async def first_screen(self):
        return await self.screenshot(None)

    async def run_step(self, step, kind, arg, before):
        d = {"device": self.dev}
        if kind == "tap":
            texts, _ = await self.call(step, "mobile_list_elements_on_screen", d)
            ref = None
            for line in "\n".join(texts).splitlines():
                m = re.match(r"\s*(@e\d+)\s", line)
                names = [unescape(v) for v in re.findall(r'\b(?:text|label)="([^"]*)"', line)]
                if m and arg in names:
                    ref = m.group(1)
                    break
            if ref is None:
                raise RuntimeError(f"element {arg!r} not listed: {' '.join(texts)[:300]}")
            await self.call(step, "mobile_click_on_screen_at_coordinates", {**d, "ref": ref})
        elif kind == "type":
            await self.call(step, "mobile_type_keys", {**d, "text": arg, "submit": False})
        elif kind == "scroll":
            await self.call(step, "mobile_swipe_on_screen", {**d, "direction": "up", "x": SWIPE[0], "y": SWIPE[1],
                                                              "distance": SWIPE[1] - SWIPE[3]})
        else:
            await self.call(step, "mobile_press_button", {**d, "button": "BACK"})
        return await self.settle(step, before)

    async def reference(self):
        return await self.screenshot(None)

    async def texts(self):
        texts, _ = await self.call(None, "mobile_list_elements_on_screen", {"device": self.dev})
        return [unescape("\n".join(texts))]


class AppiumMcp(McpTool, PollingMixin):
    name = "appium-mcp"

    def __init__(self):
        super().__init__("node", [os.environ["APPIUM_MCP_JS"]], {})

    async def start(self):
        await self.call(None, "select_device", {"platform": "android", "deviceUdid": SERIAL})
        caps = {"platformName": "Android", "appium:automationName": "UiAutomator2", "appium:udid": SERIAL,
                "appium:noReset": True, "appium:newCommandTimeout": 300}
        await self.call(None, "appium_session_management", {"action": "create", "platform": "android",
                                                            "capabilities": json.dumps(caps)})

    async def stop(self):
        try:
            await self.call(None, "appium_session_management", {"action": "delete"})
        finally:
            adb("shell", "am force-stop io.appium.uiautomator2.server; am force-stop io.appium.uiautomator2.server.test")

    async def screenshot(self, step):
        texts, imgs = await self.call(step, "appium_screenshot", {"returnRawBase64": True})
        if imgs:
            return imgs[0].convert("RGB")
        m = re.search(r"[A-Za-z0-9+/=]{1000,}", "".join(texts))
        if not m:
            raise RuntimeError("".join(texts)[:300])
        img = Image.open(io.BytesIO(base64.b64decode(m.group(0)))).convert("RGB")
        if step:
            step.images.append(img.size)
        return img

    async def first_screen(self):
        return await self.screenshot(None)

    @staticmethod
    def _uuid(texts):
        m = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", " ".join(texts))
        if not m:
            m = re.search(r'element(?:UUID|Id)"?\s*[:=]\s*"?([\w-]{6,})', " ".join(texts))
        if not m:
            raise RuntimeError(" ".join(texts)[:300])
        return m.group(1)

    async def run_step(self, step, kind, arg, before):
        if kind == "tap":
            texts, _ = await self.call(step, "appium_find_element", {"strategy": "-android uiautomator",
                                                                    "selector": f'new UiSelector().text("{arg}")'})
            await self.call(step, "appium_gesture", {"action": "tap", "elementUUID": self._uuid(texts)})
        elif kind == "type":
            texts, _ = await self.call(step, "appium_get_active_element", {})
            await self.call(step, "appium_set_value", {"elementUUID": self._uuid(texts), "text": arg})
        elif kind == "scroll":
            await self.call(step, "appium_gesture", {"action": "scroll", "x": SWIPE[0], "y": SWIPE[1],
                                                     "endX": SWIPE[2], "endY": SWIPE[3]})
        else:
            await self.call(step, "appium_gesture", {"action": "back"})
        return await self.settle(step, before)

    async def reference(self):
        return await self.screenshot(None)

    async def texts(self):
        texts, _ = await self.call(None, "appium_get_page_source", {})
        return [n for n, _, _ in dump_nodes("".join(texts))] or ["".join(texts)]


class Uiautomator2(PollingMixin):
    name = "uiautomator2"

    async def __aenter__(self):
        import uiautomator2 as u2
        # On some adb server versions the library's own push of u2.apk fails; pushing it with adb first lets
        # the library find it in place (it only compares the size). Nothing is installed as an app.
        apk = os.path.join(os.path.dirname(u2.__file__), "assets", "u2.apk")
        if adb("shell", "stat -c %s /data/local/tmp/u2.apk").strip() != str(os.path.getsize(apk)):
            subprocess.run(["adb", "-s", SERIAL, "push", apk, "/data/local/tmp/u2.apk"], capture_output=True)
        self.d = u2.connect(SERIAL)
        return self

    async def __aexit__(self, *exc):
        try:
            self.d.stop_uiautomator()
        except Exception:  # noqa: BLE001
            pass

    async def start(self):
        self.d.info  # starts the on-device server outside the timed part

    async def stop(self):
        pass

    async def screenshot(self, step):
        if step:
            step.calls += 1
        img = await asyncio.to_thread(self.d.screenshot)
        if step:
            step.images.append(img.size)
        return img.convert("RGB")

    async def first_screen(self):
        return await self.screenshot(None)

    async def run_step(self, step, kind, arg, before):
        step.calls += 1
        if kind == "tap":
            # the library's documented selectors: text first, then content-desc (Samsung's search button has no text)
            def click():
                el = self.d(text=arg)
                if not el.exists:
                    el = self.d(description=arg)
                el.click(timeout=10)
            await asyncio.to_thread(click)
        elif kind == "type":
            await asyncio.to_thread(self.d.send_keys, arg)
        elif kind == "scroll":
            await asyncio.to_thread(self.d.swipe, *SWIPE, 0.3)
        else:
            await asyncio.to_thread(self.d.press, "back")
        return await self.settle(step, before)

    async def reference(self):
        return await self.screenshot(None)

    async def texts(self):
        return [n for n, _, _ in dump_nodes(await asyncio.to_thread(self.d.dump_hierarchy))]


class ScreencapEveryStep:
    """Computer-use style: act, wait 2.0 s, send a full screenshot. Target coordinates come from the screen."""
    name = "screencap-every-step"

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        pass

    async def start(self):
        pass

    async def stop(self):
        pass

    def shot(self):
        return Image.open(io.BytesIO(adb("exec-out", "screencap", "-p", binary=True))).convert("RGB")

    async def first_screen(self):
        return self.shot()

    async def run_step(self, step, kind, arg, before):
        if kind == "tap":
            t0 = time.perf_counter()
            nodes = dump_nodes(adb("exec-out", "uiautomator", "dump", "/dev/tty"))  # stands in for the model, not timed
            step.t0 += time.perf_counter() - t0
            hit = [(x, y) for n, x, y in nodes if n == arg]
            if not hit:
                raise RuntimeError(f"{arg!r} not on screen")
            adb("shell", "input", "tap", str(hit[0][0]), str(hit[0][1]))
        elif kind == "type":
            adb("shell", "input", "text", arg)
        elif kind == "scroll":
            adb("shell", "input", "swipe", *map(str, SWIPE), "300")
        else:
            adb("shell", "input", "keyevent", "4")
        step.calls += 1
        await asyncio.sleep(CU_DELAY)
        img = self.shot()
        step.calls += 1
        step.images.append(img.size)
        return img

    async def reference(self):
        return self.shot()

    async def texts(self):
        return adb_texts()


TOOLS = {"fast-device-use": Fdu, "fast-device-use-base": FduBase, "fast-device-use-ocr": FduOcr, "mobile-mcp": MobileMcp, "appium-mcp": AppiumMcp,
         "uiautomator2": Uiautomator2, "screencap-every-step": ScreencapEveryStep}


# ---------------------------------------------------------------- runner

async def run_task(tool, task, rnd):
    gate = wait_for_load()
    wait_unlocked()
    reset_settings()
    screen = await tool.first_screen()
    rows, ok, why = [], True, None
    t_task = 0.0
    for kind, arg, expect in TASKS[task]:
        st = Step()
        try:
            screen_after = await tool.run_step(st, kind, arg, screen)
            took = time.perf_counter() - st.t0
        except Exception as e:  # noqa: BLE001
            rows.append({"kind": kind, "arg": arg, "error": str(e)[:300], "calls": st.calls})
            ok, why = False, f"{kind} {arg}: {str(e)[:200]}"
            break
        t_task += took
        await asyncio.sleep(1.5)
        ref = await tool.reference()
        trans = diff(screen_after, ref)
        names = await tool.texts()
        arrived = any(x == e or (len(names) == 1 and e in x) for x in names for e in expect)
        rows.append({"kind": kind, "arg": arg, "s": round(took, 3), "calls": st.calls, "polls": st.polls,
                     "images": len(st.images), "image_tokens": sum(api_tokens(*s) for s in st.images),
                     "last_image_tokens": api_tokens(*st.images[-1]) if st.images else 0,
                     "image_sizes": sorted(set(st.images)), "arrived": arrived, "vs_1_5s_later": round(trans, 4),
                     "transitional": trans >= 0.004, "first_poll_transitional": st.first_poll_transitional, **st.extra})
        screen = ref
        if not arrived:
            ok, why = False, f"{kind} {arg}: expected one of {expect}, saw {[n[:40] for n in names[:8]]}"
            break
    ok = ok and not any(r.get("transitional") for r in rows)
    return {"round": rnd, "tool": tool.name, "task": task, "ok": ok, "why": why, "total_s": round(t_task, 3),
            "calls": sum(r["calls"] for r in rows), "images": sum(r.get("images", 0) for r in rows),
            "image_tokens": sum(r.get("image_tokens", 0) for r in rows),
            "last_image_tokens": sum(r.get("last_image_tokens", 0) for r in rows), "load": load_avg(), **gate,
            "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "steps": rows}


def emit(path, rec):
    line = json.dumps(rec, ensure_ascii=False)
    print(line, flush=True)
    with open(path, "a") as f:
        f.write(line + "\n")


def done_pairs(path) -> set[tuple[int, str]]:
    if not os.path.exists(path):
        return set()
    seen: dict[tuple[int, str], set[str]] = {}
    for line in open(path):
        if line.strip():
            r = json.loads(line)
            if "task" in r:
                seen.setdefault((r["round"], r["tool"]), set()).add(r["task"])
    return {k for k, v in seen.items() if set(TASKS) <= v}


async def run(args):
    names = args.tools.split(",")
    skip = done_pairs(args.out) if args.resume else set()
    before = packages()
    for rnd in range(1, args.rounds + 1):
        k = (rnd - 1) % len(names)
        for name in names[k:] + names[:k]:
            if (rnd, name) in skip:
                continue
            added = packages() - before
            if added:
                raise SystemExit(f"new packages on the device: {sorted(added)}; stopping")
            tool = TOOLS[name]()
            t0 = time.perf_counter()
            try:
                async with tool:
                    await tool.start()
                    start_s = round(time.perf_counter() - t0, 2)
                    for task in TASKS:
                        rec = await run_task(tool, task, rnd)
                        rec["session_start_s"] = start_s
                        emit(args.out, rec)
                    await tool.stop()
            except Exception as e:  # noqa: BLE001
                while isinstance(e, BaseExceptionGroup) and e.exceptions:
                    e = e.exceptions[0]
                emit(args.out, {"round": rnd, "tool": name, "error": f"session: {str(e)[:500]}", "load": load_avg()})
    added = packages() - before
    if added:
        raise SystemExit(f"new packages on the device: {sorted(added)}")


async def check():
    """Run every task once with the screenshot baseline and print what was on screen. Nothing is recorded."""
    tool = ScreencapEveryStep()
    for task, steps in TASKS.items():
        wait_unlocked()
        reset_settings()
        print(f"[{task}] start screen: {adb_texts()[:30]}")
        screen = await tool.first_screen()
        for kind, arg, expect in steps:
            try:
                screen = await tool.run_step(Step(), kind, arg, screen)
            except Exception as e:  # noqa: BLE001
                print(f"  {kind} {arg!r}: FAILED {e}")
                break
            names = adb_texts()
            hit = [e for e in expect if e in names]
            print(f"  {kind} {arg!r}: {'ok ' + str(hit) if hit else 'MISSING ' + str(expect)}; saw {names[:30]}")
            if not hit:
                break


def summary(path, late=0.02):
    """Median per tool and task. A run counts as a success when every step arrived and no returned screen differed
    from the same tool's screen 1.5 s later by `late` (share of pixels) or more. The strict count uses 0.4%."""
    recs = [json.loads(x) for x in open(path) if x.strip()]
    errors = [r for r in recs if "error" in r]
    recs = [r for r in recs if "task" in r]
    def med(xs):
        if not xs:
            return "-"
        m = statistics.median(xs)
        return f"{m:,.0f}" if m >= 100 else f"{m:g}" if m == int(m) else f"{m:.2f}"

    def good(r, th):
        st = r["steps"]
        return len(st) == len(TASKS[r["task"]]) and all(x.get("arrived") and x.get("vs_1_5s_later", 1) < th for x in st)

    print(f"| tool | task | success (<{late:.0%}) | success (<0.4%) | median total s | median step s | "
          "median calls | median images | median image tokens (all / last per step) | load |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for t in dict.fromkeys(r["tool"] for r in recs):
        for task in TASKS:
            rs = [r for r in recs if r["tool"] == t and r["task"] == task]
            if not rs:
                continue
            ok = [r for r in rs if good(r, late)]
            done = [r for r in rs if len(r["steps"]) == len(TASKS[task]) and "error" not in r["steps"][-1]]
            steps = [x["s"] for r in done for x in r["steps"]]
            loads = [r["load"] for r in rs]
            print(f"| {t} | {task} | {len(ok)}/{len(rs)} | {sum(good(r, 0.004) for r in rs)}/{len(rs)} | "
                  f"{med([r['total_s'] for r in done])} | {med(steps)} | {med([r['calls'] for r in done])} | "
                  f"{med([r['images'] for r in done])} | {med([r['image_tokens'] for r in done])} / "
                  f"{med([r.get('last_image_tokens', 0) for r in done])} | {min(loads)}–{max(loads)} |")
    print()
    print("| tool | wrong screens | reported moving (changed_unsettled) | claimed settled | "
          "changed_unsettled on a right screen | runs started above the load limit |")
    print("|---|---|---|---|---|---|")
    for t in dict.fromkeys(r["tool"] for r in recs):
        rs = [r for r in recs if r["tool"] == t]
        steps = [x for r in rs for x in r["steps"] if "error" not in x]
        wrong = [x for x in steps if not x.get("arrived") or x.get("vs_1_5s_later", 1) >= late]
        if t.startswith("fast-device-use"):
            moving = sum(x.get("relay") == "changed_unsettled" for x in wrong)
            right = sum(x.get("relay") == "changed_unsettled" for x in steps if x not in wrong)
            cols = f"{moving} | {len(wrong) - moving} | {right}"
        else:
            cols = "- | - | -"
        gated = [r for r in rs if "load_gate" in r]
        high = f"{sum(r['load_gate'] == 'timeout' for r in gated)} of {len(gated)}" if gated else "- (no gate)"
        print(f"| {t} | {len(wrong)} of {len(steps)} steps | {cols} | {high} |")
    for e in errors:
        print("error:", e["tool"], e.get("round"), e["error"][:200])


def load_profile(path):
    global SETTINGS, RESET_PKGS, SWIPE, TASKS
    prof = json.load(open(path))
    SETTINGS = prof.get("settings", SETTINGS)
    RESET_PKGS = prof.get("reset_pkgs", RESET_PKGS)
    SWIPE = tuple(prof.get("swipe", SWIPE))
    TASKS = {k: [(kind, arg, list(expect)) for kind, arg, expect in v] for k, v in prof["tasks"].items()}


def main():
    global SERIAL, TASKS, MAX_LOAD, MAX_WAIT
    p = argparse.ArgumentParser()
    p.add_argument("--serial", default=SERIAL)
    p.add_argument("--rounds", type=int, default=5)
    p.add_argument("--tools", default=",".join(TOOLS))
    p.add_argument("--tasks", help="comma-separated task names (default: all)")
    p.add_argument("--out", default="compare-android.jsonl")
    p.add_argument("--summary")
    p.add_argument("--profile")
    p.add_argument("--check", action="store_true")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--max-load", type=float, default=MAX_LOAD)
    p.add_argument("--max-wait", type=float, default=MAX_WAIT)
    a = p.parse_args()
    if a.profile:
        load_profile(a.profile)
    if a.summary:
        return summary(a.summary)
    SERIAL, MAX_LOAD, MAX_WAIT = a.serial, a.max_load, a.max_wait
    if a.tasks:
        TASKS = {k: v for k, v in TASKS.items() if k in a.tasks.split(",")}
    if a.check:
        return asyncio.run(check())
    asyncio.run(run(a))


if __name__ == "__main__":
    sys.exit(main())
