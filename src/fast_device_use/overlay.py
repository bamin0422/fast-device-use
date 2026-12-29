"""화면 위쪽 가운데 "AI가 조작하고 있어요" 캡슐 배너 + Esc 길게 누르기(0.8초) 감시.

별도 프로세스로 뜬다(safety.overlay_start). 마우스 입력을 통과시키고 모든 Space 에 보인다.
모양: 반투명 블러 캡슐(NSVisualEffectView), 짙은 회색 틴트, 1px 흰색 10% 테두리, 옅은 그림자.
테두리에는 파랑·보라 그라데이션 빛이 천천히 돈다(Core Animation 레이어, 파이썬은 관여하지 않음).
Esc 상태와 중지·일시정지 파일은 1/60초마다 읽는다. SIGTERM 을 받으면 0.2초 페이드 후 끝난다.
"""
from __future__ import annotations

import argparse
import math
import os
import signal
import time

import AppKit
import objc
import Quartz
from PyObjCTools import AppHelper

from fast_device_use import safety

ESC_KEYCODE = 53
HOLD_S = 0.8
H = 44.0
TICK_S = 1 / 60
FADE_S = 0.2
SLIDE = 8.0

# (아이콘, 아이콘 색, 제목, 키캡, 보조 문구)
STATES = {
    "run": ("sparkles", (0.66, 0.74, 1.0), "AI가 조작하고 있어요", "Esc", "길게 눌러 중지"),
    "pause": ("waveform", (1.0, 0.72, 0.38), "듣고 있어요", "", "말이 끝나면 이어서 해요"),
    "stop": ("stop.circle.fill", (1.0, 0.45, 0.45), "AI 조작을 멈췄어요", "", "resume 으로 다시 시작"),
}

_quit = False


def orphaned() -> bool:
    """띄운 프로세스가 사라졌는가(강제 종료되면 정리 코드가 돌지 않는다)."""
    parent = os.environ.get("FAST_DEVICE_USE_PARENT")
    if not parent:
        return False
    try:
        os.kill(int(parent), 0)
        return False
    except (ProcessLookupError, ValueError):
        return True


def _on_term(*_):
    global _quit
    _quit = True


def _rgba(r, g, b, a):
    return AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(r, g, b, a)


def _label(text, size, weight, alpha):
    f = AppKit.NSTextField.labelWithString_(text)
    f.setFont_(AppKit.NSFont.systemFontOfSize_weight_(size, weight))
    f.setTextColor_(_rgba(1, 1, 1, alpha))
    f.sizeToFit()
    return f


def _capsule_path(w, h, inset=0.0):
    r = Quartz.CGRectMake(inset, inset, w - 2 * inset, h - 2 * inset)
    rad = (h - 2 * inset) / 2
    return Quartz.CGPathCreateWithRoundedRect(r, rad, rad, None)


class Banner(AppKit.NSObject):
    def setup(self):
        self.state = None
        self.esc_since = None
        self.closing = False
        win = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            AppKit.NSMakeRect(0, 0, 300, H), AppKit.NSWindowStyleMaskBorderless, AppKit.NSBackingStoreBuffered, False)
        win.setLevel_(AppKit.NSStatusWindowLevel + 1)
        win.setIgnoresMouseEvents_(True)
        win.setOpaque_(False)
        win.setBackgroundColor_(AppKit.NSColor.clearColor())
        win.setHasShadow_(True)
        win.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
                                   | AppKit.NSWindowCollectionBehaviorStationary
                                   | AppKit.NSWindowCollectionBehaviorIgnoresCycle
                                   | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary)
        win.setAppearance_(AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameDarkAqua))
        self.win = win
        self.apply_state("run")
        self.show()
        AppKit.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            TICK_S, self, "tick:", None, True)

    # ---- 그리기 ---------------------------------------------------------------
    @objc.python_method
    def build(self, key):
        icon, icol, title, cap, hint = STATES[key]
        t = _label(title, 15, AppKit.NSFontWeightBold, 1.0)
        hl = _label(hint, 13, AppKit.NSFontWeightRegular, 0.6)
        x = 16.0
        parts = []
        img = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(icon, None)
        conf = AppKit.NSImageSymbolConfiguration.configurationWithPointSize_weight_(15, AppKit.NSFontWeightSemibold)
        iv = AppKit.NSImageView.imageViewWithImage_(img.imageWithSymbolConfiguration_(conf))
        iv.setContentTintColor_(_rgba(*icol, 1))
        iv.setFrame_(AppKit.NSMakeRect(x, (H - 20) / 2, 20, 20))
        iv.setWantsLayer_(True)
        parts.append(iv)
        x += 20 + 8
        t.setFrameOrigin_((x, (H - t.frame().size.height) / 2))
        parts.append(t)
        x += t.frame().size.width + 10
        if cap:
            cl = _label(cap, 11, AppKit.NSFontWeightSemibold, 0.85)
            cw = cl.frame().size.width + 12
            chip = AppKit.NSView.alloc().initWithFrame_(AppKit.NSMakeRect(x, (H - 20) / 2, cw, 20))
            chip.setWantsLayer_(True)
            lay = chip.layer()
            lay.setCornerRadius_(5)
            lay.setBorderWidth_(1)
            lay.setBorderColor_(_rgba(1, 1, 1, 0.28).CGColor())
            lay.setBackgroundColor_(_rgba(1, 1, 1, 0.08).CGColor())
            cl.setFrameOrigin_((6, (20 - cl.frame().size.height) / 2))
            chip.addSubview_(cl)
            parts.append(chip)
            x += cw + 6
        hl.setFrameOrigin_((x, (H - hl.frame().size.height) / 2))
        parts.append(hl)
        x += hl.frame().size.width + 18
        return math.ceil(x), parts, iv

    @objc.python_method
    def apply_state(self, key):
        if key == self.state:
            return
        self.state = key
        w, parts, icon_view = self.build(key)
        root = AppKit.NSView.alloc().initWithFrame_(AppKit.NSMakeRect(0, 0, w, H))
        root.setWantsLayer_(True)

        # 블러 바탕: 모양은 maskImage 로 잘라야 뒤 창 블러까지 캡슐로 잘린다
        fx = AppKit.NSVisualEffectView.alloc().initWithFrame_(root.bounds())
        fx.setMaterial_(AppKit.NSVisualEffectMaterialHUDWindow)
        fx.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
        fx.setState_(AppKit.NSVisualEffectStateActive)

        def draw(rect):
            AppKit.NSColor.blackColor().set()
            AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, H / 2, H / 2).fill()
            return True

        fx.setMaskImage_(AppKit.NSImage.imageWithSize_flipped_drawingHandler_((w, H), False, draw))
        root.addSubview_(fx)

        deco = AppKit.NSView.alloc().initWithFrame_(root.bounds())
        deco.setWantsLayer_(True)
        dl = deco.layer()
        dl.setCornerRadius_(H / 2)
        dl.setMasksToBounds_(True)
        dl.setBackgroundColor_(_rgba(25 / 255, 31 / 255, 40 / 255, 0.55).CGColor())  # 블러 위 틴트 → 체감 0.72
        dl.setBorderWidth_(1)
        dl.setBorderColor_(_rgba(1, 1, 1, 0.10).CGColor())

        # 테두리를 도는 파랑·보라 빛
        glow = Quartz.CALayer.layer()
        glow.setFrame_(Quartz.CGRectMake(0, 0, w, H))
        ring = Quartz.CAShapeLayer.layer()
        ring.setPath_(_capsule_path(w, H, 0.75))
        ring.setFillColor_(None)
        ring.setStrokeColor_(AppKit.NSColor.blackColor().CGColor())
        ring.setLineWidth_(1.5)
        glow.setMask_(ring)
        side = w * 1.1
        grad = Quartz.CAGradientLayer.layer()
        grad.setType_(Quartz.kCAGradientLayerConic)
        grad.setFrame_(Quartz.CGRectMake((w - side) / 2, (H - side) / 2, side, side))
        grad.setStartPoint_((0.5, 0.5))
        grad.setEndPoint_((0.5, 0.0))
        clear = _rgba(0.4, 0.5, 1, 0).CGColor()
        grad.setColors_([clear, _rgba(0.30, 0.55, 1.0, 1).CGColor(), _rgba(0.66, 0.40, 1.0, 1).CGColor(),
                         clear, clear])
        grad.setLocations_([0.0, 0.12, 0.26, 0.40, 1.0])
        spin = Quartz.CABasicAnimation.animationWithKeyPath_("transform.rotation.z")
        spin.setFromValue_(0.0)
        spin.setToValue_(-2 * math.pi)
        spin.setDuration_(4.0)
        spin.setRepeatCount_(float("inf"))
        grad.addAnimation_forKey_(spin, "spin")
        glow.addSublayer_(grad)
        glow.setOpacity_(0.7 if key == "run" else 0.0)
        dl.addSublayer_(glow)
        root.addSubview_(deco)

        for p in parts:
            root.addSubview_(p)
        if key == "run":  # 아이콘이 숨쉬듯 밝아졌다 어두워진다
            br = Quartz.CABasicAnimation.animationWithKeyPath_("opacity")
            br.setFromValue_(1.0)
            br.setToValue_(0.45)
            br.setDuration_(1.1)
            br.setAutoreverses_(True)
            br.setRepeatCount_(float("inf"))
            icon_view.layer().addAnimation_forKey_(br, "breath")

        self.win.setContentView_(root)
        self.win.setFrame_display_(self.frame_for(w), True)
        self.win.invalidateShadow()

    @objc.python_method
    def frame_for(self, w, dy=0.0):
        scr = AppKit.NSScreen.screens()[0]  # 메뉴 막대가 있는 주 화면
        vf = scr.visibleFrame()
        x = vf.origin.x + (vf.size.width - w) / 2
        y = vf.origin.y + vf.size.height - H - 12 + dy
        return AppKit.NSMakeRect(round(x), round(y), w, H)

    @objc.python_method
    def show(self):
        w = self.win.frame().size.width
        self.win.setAlphaValue_(0.0)
        self.win.setFrame_display_(self.frame_for(w, SLIDE), False)
        self.win.orderFrontRegardless()
        AppKit.NSAnimationContext.beginGrouping()
        AppKit.NSAnimationContext.currentContext().setDuration_(FADE_S)
        self.win.animator().setAlphaValue_(1.0)
        self.win.animator().setFrame_display_(self.frame_for(w), True)
        AppKit.NSAnimationContext.endGrouping()

    @objc.python_method
    def hide_and_quit(self):
        self.closing = True
        w = self.win.frame().size.width
        AppKit.NSAnimationContext.beginGrouping()
        AppKit.NSAnimationContext.currentContext().setDuration_(FADE_S)
        self.win.animator().setAlphaValue_(0.0)
        self.win.animator().setFrame_display_(self.frame_for(w, -SLIDE), True)
        AppKit.NSAnimationContext.endGrouping()
        AppKit.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            FADE_S + 0.05, self, "quit:", None, False)

    def quit_(self, _):
        AppKit.NSApp().terminate_(None)

    # ---- 감시 -----------------------------------------------------------------
    def tick_(self, _):
        if self.closing:
            return
        if _quit or orphaned():
            self.hide_and_quit()
            return
        down = Quartz.CGEventSourceKeyState(Quartz.kCGEventSourceStateCombinedSessionState, ESC_KEYCODE)
        now = time.monotonic()
        if down:
            self.esc_since = self.esc_since or now
            if now - self.esc_since >= HOLD_S and not safety.STOP.exists():
                safety.request_stop("Esc 길게 누름")
        else:
            self.esc_since = None
        key = "stop" if safety.STOP.exists() else "pause" if safety.PAUSE.exists() else "run"
        self.apply_state(key)


def main():
    argparse.ArgumentParser(prog="fast-device-use overlay",
                            description="화면 조작 중 표시 배너를 띄운다(macOS).").parse_args()
    signal.signal(signal.SIGTERM, _on_term)
    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)  # Dock 아이콘 없음
    b = Banner.alloc().init()
    b.setup()
    AppHelper.runEventLoop()


if __name__ == "__main__":
    main()
