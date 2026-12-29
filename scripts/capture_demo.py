"""조작 화면을 가짜 기기(데모 화면)로 띄워 docs/screenshots/v2/ 에 캡처한다. 실제 창은 읽지도 누르지도 않는다.

  uv run --with playwright python scripts/capture_demo.py     # 설치된 Google Chrome 을 쓴다
"""
import io
import threading
import time
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

from fast_computer_use import engine, web

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots" / "v2"
DEVICES = [
    {"id": "window:1", "name": "커피 주문 (데모)", "kind": "iphone", "width": 390, "height": 760},
    {"id": "window:2", "name": "메모 (데모)", "kind": "mac", "width": 760, "height": 520},
    {"id": "android:demo", "name": "Android 데모", "kind": "android", "width": 1080, "height": 2280},
]
DEMO = """<meta charset="utf-8"><style>
body{margin:0;padding:56px 24px;background:#fdf8f1;color:#241d17;font:17px -apple-system,"Apple SD Gothic Neo",sans-serif}
h1{margin:0 0 4px;font-size:32px}p{margin:0 0 24px;color:#8a8175}
div{display:flex;justify-content:space-between;background:#fff;border-radius:14px;padding:18px;margin-bottom:12px}
.on{box-shadow:inset 0 0 0 2px #a9723f;background:#faefe3}
.go{justify-content:center;background:#a9723f;color:#fff;font-weight:700;margin-top:24px}</style>
<h1>커피 주문</h1><p>데모 화면</p>
<div><span>아메리카노</span><b>4,000원</b></div><div class="on"><span>카페 라테</span><b>4,500원</b></div>
<div><span>바닐라 콜드브루</span><b>5,000원</b></div><div><span>덜 달게 해주세요</span></div><div class="go">주문하기</div>"""


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    mode = {"devices": DEVICES, "stall": False}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        demo = browser.new_page(viewport={"width": 390, "height": 760}, device_scale_factor=2)
        demo.set_content(DEMO)
        jpeg = io.BytesIO()
        Image.open(io.BytesIO(demo.screenshot())).convert("RGB").save(jpeg, "JPEG", quality=90)
        demo.close()

        def frames(device_id, **_):
            def stream():
                while True:
                    if not mode["stall"]:
                        yield jpeg.getvalue()
                    time.sleep(0.5)
            return stream()

        engine.devices_json = lambda: mode["devices"]
        engine.frames = frames
        engine.tap = lambda *a: None
        server, url = web.serve()
        threading.Thread(target=server.serve_forever, daemon=True).start()

        for theme in ("light", "dark"):
            page = browser.new_page(viewport={"width": 1180, "height": 760}, device_scale_factor=2, color_scheme=theme)
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            mode.update(devices=DEVICES, stall=False)
            page.goto(url)
            page.wait_for_selector(".device")
            page.screenshot(path=OUT / f"{theme}-1-devices.png")

            page.click(".device >> nth=0")
            page.wait_for_selector("#state[data-state=live]")
            time.sleep(2.5)  # 화면 갱신 칩이 값을 채울 시간
            box = page.locator("#screen").bounding_box()
            page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.44)
            time.sleep(0.4)  # 물결이 퍼지는 중간
            assert page.locator(".ripple").count() == 1, "누른 위치 표시 없음"
            assert page.locator("#latency").inner_text().endswith("ms"), "입력 지연 칩 비어 있음"
            page.screenshot(path=OUT / f"{theme}-2-operating.png")

            mode["stall"] = True
            page.click(".device >> nth=1")
            page.wait_for_selector("#state[data-state=connecting]")
            time.sleep(0.3)
            page.screenshot(path=OUT / f"{theme}-3-connecting.png")

            mode["devices"] = []
            page.reload()
            page.wait_for_selector("#again:visible")
            page.screenshot(path=OUT / f"{theme}-4-empty.png")
            assert not errors, errors
            page.close()
        server.shutdown()
        browser.close()
    print(*sorted(OUT.glob("*.png")), sep="\n")


if __name__ == "__main__":
    main()
