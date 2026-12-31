// fast-device-use 조작 효과 오버레이(설치본용): AI 커서 이동, 클릭 물결, 입력란 테두리, 단계 말풍선.
// e2e/scu_fx.swift 를 여러 화면용으로 고친 것이다. 화면마다 투명 창을 하나씩 띄우고,
// 좌표가 들어 있는 화면에만 커서를 그린다.
// 빌드: swiftc -O -swift-version 5 scu_fx.swift -o ../scu_fx
// stdin 한 줄 JSON (좌표는 전역 화면 포인트, 주 화면 왼쪽 위 원점 = CG·AX 좌표계)
//   {"k":"move","x":..,"y":..,"ms":220}  {"k":"click","x":..,"y":..}
//   {"k":"focus","x0":..,"y0":..,"x1":..,"y1":..}  {"k":"unfocus"}  {"k":"step","text":".."}  {"k":"quit"}
//   {"k":"frame","wid":..,"x0":..,"y0":..,"x1":..,"y1":..}  조작 중인 창 둘레에 파랑·보라 빛을 돌린다(overlay.py 배너와 같은 색).
//       wid 가 있으면 1/30초마다 그 창 위치를 다시 읽어 따라간다. 창이 사라지면 숨기고, 그 앱이 맨 앞이 아니면 잠시 숨긴다.
//   {"k":"unframe","after":1.0}  after 초 뒤 테두리 빛을 숨긴다(그 사이 frame 이 오면 취소).
//   click 이 커서가 미끄러지는 중에 오면 커서가 닿을 때 고리를 그린다(부르는 쪽은 기다리지 않는다).
// 반짝임: 창 빛 머리에 흰 줄기가 흐르고 그 근처에 작은 별빛이 생겼다 사라진다. 누름 고리는 흰 심을 넣은 보라 고리가
// 퍼지며 고리를 따라 밝은 빛이 돌고 별빛 여섯 개가 밖으로 퍼진다. 시스템 설정의 '동작 줄이기'가 켜져 있으면
// 빛이 돌지 않고 별빛이 없으며 고리는 크기를 바꾸지 않고 옅어지기만 한다. Windows·Linux 의 fx_paint.py 와 같은 색·시간이다.
// scu_fx --render-preview <폴더>: 창을 띄우지 않고 창 빛과 고리를 PNG 로 그려 확인한다(개발용).
// 마지막 명령 뒤 4초가 지나면 커서·테두리·말풍선을 숨긴다. 창 빛은 unframe 또는 frame 뒤 30초에 숨긴다. stdin 이 닫히면 끝난다.
// 창은 마우스를 통과시키고, observe 는 대상 창 하나만 찍으므로(CGWindowListCreateImage IncludingWindow,
// SCContentFilter desktopIndependentWindow) 이 창들은 AI 가 받는 화면에 들어가지 않는다.
import AppKit
import QuartzCore

let MINT = NSColor(srgbRed: 0x08 / 255.0, green: 0xa7 / 255.0, blue: 0xbf / 255.0, alpha: 1).cgColor
let INK = NSColor(srgbRed: 0x1c / 255.0, green: 0x1c / 255.0, blue: 0x1c / 255.0, alpha: 0.92).cgColor
let FONT = NSFont.systemFont(ofSize: 13, weight: .medium)
let VIOLET = NSColor(srgbRed: 0x8b / 255.0, green: 0x5c / 255.0, blue: 0xf6 / 255.0, alpha: 1).cgColor
let BLUE = NSColor(srgbRed: 0x3b / 255.0, green: 0x82 / 255.0, blue: 0xf6 / 255.0, alpha: 1).cgColor
// overlay.py 배너 테두리 빛과 같은 두 색
let GLOW_BLUE = NSColor(srgbRed: 0.30, green: 0.55, blue: 1.0, alpha: 1).cgColor
let GLOW_VIOLET = NSColor(srgbRed: 0.66, green: 0.40, blue: 1.0, alpha: 1).cgColor
let GLOW_CLEAR = NSColor(srgbRed: 0.4, green: 0.5, blue: 1.0, alpha: 0).cgColor
let GLOW_WIDTH: CGFloat = 3
// 빛 띠의 안쪽 가장자리가 창 경계에 바로 닿게 한다(예전 6pt 띄움은 창과 따로 노는 것처럼 보였다).
let GLOW_PAD: CGFloat = GLOW_WIDTH / 2 + 0.5
// 창 모서리 반경. macOS 26(Tahoe)부터 창 모서리가 크게 둥글어졌다. 빛 띠는 창 바깥으로 PAD 만큼 나가므로 그만큼 더한다.
let WINDOW_RADIUS: CGFloat = ProcessInfo.processInfo.operatingSystemVersion.majorVersion >= 26 ? 26 : 10
let CURSOR_BOX: CGFloat = 32  // 커서를 그리는 정사각 캔버스(pt). 끝(클릭 지점)은 (CURSOR_TIP, CURSOR_TIP)
let STREAK = NSColor(srgbRed: 1, green: 1, blue: 1, alpha: 0.95).cgColor
let SHINE = NSColor(srgbRed: 0.62, green: 0.86, blue: 1.0, alpha: 1).cgColor  // 고리를 도는 빛(흰 바탕에서도 보이게)
let STAR_EDGE = NSColor(srgbRed: 0.35 * 0.30 + 0.65 * 0x8b / 255.0, green: 0.35 * 0.55 + 0.65 * 0x5c / 255.0,
                        blue: 0.35 * 1.0 + 0.65 * 0xf6 / 255.0, alpha: 1).cgColor
let STREAK_AT = 0.235         // 원뿔 그라데이션 위의 흰 줄기 자리(fx_paint.STREAK_AT)
// 원뿔 그라데이션의 시작 각도와 도는 방향(grad 로컬 좌표, 라디안). --render-preview 로 그려서 확인한 값이다.
let STREAK_BASE = Double.pi / 2
let STREAK_TURN = -1.0
let SPIN_S = 4.0              // 창 빛이 한 바퀴 도는 시간
let SPARKLE_LIFE = 0.7
let SPARKLE_EVERY = 0.32
let RIPPLE_S = 0.6
let RIPPLE_R: CGFloat = 22

/// 시스템 설정 > 손쉬운 사용 > 디스플레이 > 동작 줄이기
func reduceMotion() -> Bool { NSWorkspace.shared.accessibilityDisplayShouldReduceMotion }

/// 네 갈래 별빛 모양. 끝이 (0,±s), (±s,0) 이고 변은 가운데로 오목하다.
func starPath(_ s: CGFloat) -> CGPath {
    let p = CGMutablePath()
    let w = s * 0.12
    p.move(to: CGPoint(x: 0, y: -s))
    p.addQuadCurve(to: CGPoint(x: s, y: 0), control: CGPoint(x: w, y: -w))
    p.addQuadCurve(to: CGPoint(x: 0, y: s), control: CGPoint(x: w, y: w))
    p.addQuadCurve(to: CGPoint(x: -s, y: 0), control: CGPoint(x: -w, y: w))
    p.addQuadCurve(to: CGPoint(x: 0, y: -s), control: CGPoint(x: -w, y: -w))
    p.closeSubpath()
    return p
}

/// 별빛 하나: 보라 바깥선 위에 흰 심(밝은 바탕과 짙은 바탕 모두에서 보이게). position 이 가운데다.
func makeStar(_ s: CGFloat, scale k: CGFloat) -> CALayer {
    let box = CALayer()
    box.bounds = CGRect(x: -s * 1.3, y: -s * 1.3, width: s * 2.6, height: s * 2.6)
    let outer = CAShapeLayer()
    outer.path = starPath(s * 1.08)
    outer.fillColor = STAR_EDGE
    outer.shadowColor = GLOW_VIOLET; outer.shadowOpacity = 0.8; outer.shadowRadius = 2; outer.shadowOffset = .zero
    let inner = CAShapeLayer()
    inner.path = starPath(s * 0.78)
    inner.fillColor = NSColor.white.cgColor
    [box, outer, inner].forEach { $0.contentsScale = k }
    box.addSublayer(outer); box.addSublayer(inner)
    box.opacity = 0
    return box
}

/// 별빛을 0.7초 동안 키웠다 줄이며 나타났다 사라지게 하고 끝나면 지운다.
func twinkle(_ star: CALayer, life: Double, delay: Double = 0, from: CGPoint? = nil, to: CGPoint? = nil) {
    let begin = CACurrentMediaTime() + delay
    let fade = CAKeyframeAnimation(keyPath: "opacity")
    fade.values = [0, 1, 0]; fade.keyTimes = [0, 0.45, 1]
    let grow = CAKeyframeAnimation(keyPath: "transform.scale")
    grow.values = [0.45, 1, 0.45]; grow.keyTimes = [0, 0.5, 1]
    var anims: [CAAnimation] = [fade, grow]
    if let a = from, let b = to {
        let fly = CABasicAnimation(keyPath: "position")
        fly.fromValue = NSValue(point: a); fly.toValue = NSValue(point: b)
        fly.timingFunction = CAMediaTimingFunction(name: .easeOut)
        anims.append(fly)
        star.position = b
    }
    let g = CAAnimationGroup()
    g.animations = anims; g.duration = life; g.beginTime = begin
    g.isRemovedOnCompletion = false; g.fillMode = .both
    star.add(g, forKey: "twinkle")
    DispatchQueue.main.asyncAfter(deadline: .now() + delay + life + 0.05) { star.removeFromSuperlayer() }
}

/// 창 둘레를 도는 그라데이션 빛. 바탕은 옅은 고정 띠, 위에 원뿔 그라데이션이 4초에 한 바퀴 돈다.
/// 빛 머리에는 흰 줄기가 흐르고, 그 근처에 별빛이 생겼다 사라진다(tick).
final class Glow {
    let layer = CALayer()
    let base = CAShapeLayer()
    let spinBox = CALayer()
    let grad = CAGradientLayer()
    let mask = CAShapeLayer()
    let sparkles = CALayer()
    var rect = CGRect.zero
    var spinning = false
    var nextSparkle = 0.0
    var k: CGFloat = 2

    init() {
        layer.opacity = 0
        base.fillColor = nil
        base.strokeColor = GLOW_BLUE.copy(alpha: 0.35)
        base.lineWidth = GLOW_WIDTH
        layer.addSublayer(base)
        grad.type = .conic
        grad.startPoint = CGPoint(x: 0.5, y: 0.5)
        grad.endPoint = CGPoint(x: 0.5, y: 0)
        grad.colors = [GLOW_CLEAR, GLOW_BLUE, GLOW_VIOLET, STREAK, GLOW_VIOLET, GLOW_CLEAR, GLOW_CLEAR]
        grad.locations = [0.0, 0.12, 0.215, NSNumber(value: STREAK_AT), 0.255, 0.40, 1.0]
        setMotion(!reduceMotion())
        spinBox.addSublayer(grad)
        mask.fillColor = nil
        mask.strokeColor = NSColor.black.cgColor
        mask.lineWidth = GLOW_WIDTH + 1
        spinBox.mask = mask
        spinBox.shadowColor = GLOW_VIOLET
        spinBox.shadowOpacity = 0.9; spinBox.shadowRadius = 6; spinBox.shadowOffset = .zero
        layer.addSublayer(spinBox)
        layer.addSublayer(sparkles)
    }

    /// 빛을 돌리거나(기본) 멈춘다(동작 줄이기). 멈추면 띠 전체를 고르게 밝힌다.
    func setMotion(_ on: Bool) {
        if on == spinning && (!on || grad.animation(forKey: "spin") != nil) { return }
        spinning = on
        CATransaction.begin(); CATransaction.setDisableActions(true)
        if on {
            let spin = CABasicAnimation(keyPath: "transform.rotation.z")
            spin.fromValue = 0; spin.toValue = -2 * Double.pi
            spin.duration = SPIN_S; spin.repeatCount = .infinity
            grad.add(spin, forKey: "spin")
            grad.isHidden = false
            base.strokeColor = GLOW_BLUE.copy(alpha: 0.35)
        } else {
            grad.removeAnimation(forKey: "spin")
            grad.isHidden = true
            base.strokeColor = GLOW_BLUE.copy(alpha: 0.8)
            sparkles.sublayers?.forEach { $0.removeFromSuperlayer() }
        }
        CATransaction.commit()
    }

    /// 그라데이션 위 STREAK_AT + du 자리가 지금 띠 위 어디에 있는가(layer 좌표, du > 0 은 흰 줄기 뒤의 보라 꼬리 쪽).
    /// 원뿔 그라데이션은 STREAK_BASE 각도에서 시작해 STREAK_TURN 방향으로 칠해지고, 뒤집힌 좌표에서는
    /// transform.rotation.z 와 반대로 돈다(--render-preview 로 0°, 90°, 200° 에서 흰 줄기 자리와 맞춰 봄).
    func headPoint(du: Double = 0) -> CGPoint {
        let rot = ((grad.presentation() ?? grad).value(forKeyPath: "transform.rotation.z") as? NSNumber)?.doubleValue ?? 0
        let a = STREAK_BASE + STREAK_TURN * 2 * Double.pi * (STREAK_AT + du) - rot
        let b = layer.bounds
        let dx = cos(a), dy = sin(a)
        let hx = Double(rect.width - GLOW_WIDTH) / 2, hy = Double(rect.height - GLOW_WIDTH) / 2  // 띠 가운데 선
        let t = min(hx / max(abs(dx), 1e-6), hy / max(abs(dy), 1e-6))
        return CGPoint(x: Double(b.midX) + dx * t, y: Double(b.midY) + dy * t)
    }

    /// 1/30초마다: 빛 머리 근처에 별빛을 하나씩 띄운다.
    func tick() {
        guard spinning, layer.opacity > 0 else { return }
        let now = CACurrentMediaTime()
        guard now >= nextSparkle else { return }
        nextSparkle = now + SPARKLE_EVERY * Double.random(in: 0.7...1.3)
        var p = headPoint(du: Double.random(in: 0...0.12))  // 흰 줄기와 그 뒤 꼬리 쪽
        let j = GLOW_WIDTH + 3
        p.x += CGFloat.random(in: -j...j); p.y += CGFloat.random(in: -j...j)
        let star = makeStar(CGFloat.random(in: 7...10) * 0.6, scale: k)  // 끝이 또렷한 모양이라 fx_paint 의 0.6 배
        star.position = p
        sparkles.addSublayer(star)
        twinkle(star, life: SPARKLE_LIFE)
    }

    /// 고해상도 화면에서 선이 흐려지지 않게 모든 하위 레이어를 화면 배율로 그린다.
    func setScale(_ k: CGFloat) {
        self.k = k
        [layer, base, spinBox, grad, mask, sparkles].forEach { $0.contentsScale = k }
    }

    func place(_ r: CGRect) {
        let o = r.insetBy(dx: -GLOW_PAD, dy: -GLOW_PAD)
        guard o != rect else { return }
        rect = o
        CATransaction.begin(); CATransaction.setDisableActions(true)
        layer.frame = o
        spinBox.frame = layer.bounds
        sparkles.frame = layer.bounds
        let rad = WINDOW_RADIUS + GLOW_PAD - GLOW_WIDTH / 2
        let path = CGPath(roundedRect: layer.bounds.insetBy(dx: GLOW_WIDTH / 2, dy: GLOW_WIDTH / 2),
                          cornerWidth: rad, cornerHeight: rad, transform: nil)
        base.path = path; mask.path = path
        let side = hypot(o.width, o.height)
        grad.frame = CGRect(x: (o.width - side) / 2, y: (o.height - side) / 2, width: side, height: side)
        CATransaction.commit()
    }

    func show(_ on: Bool) {
        if on { setMotion(!reduceMotion()) }
        CATransaction.begin(); CATransaction.setAnimationDuration(on ? 0.2 : 0.35)
        layer.opacity = on ? 1 : 0
        CATransaction.commit()
    }
}

/// 창 번호로 지금 위치(전역 CG 좌표)를 읽는다. 창이 없으면 nil.
func windowBounds(_ wid: CGWindowID) -> CGRect? { windowInfo(wid)?.rect }

/// 창 위치와 주인 pid. 창이 없거나 화면에 없으면 nil.
func windowInfo(_ wid: CGWindowID) -> (rect: CGRect, pid: pid_t)? {
    guard let list = CGWindowListCopyWindowInfo([.optionIncludingWindow], wid) as? [[String: Any]],
          let info = list.first, let b = info[kCGWindowBounds as String] as? NSDictionary,
          let r = CGRect(dictionaryRepresentation: b as CFDictionary) else { return nil }
    if let onscreen = info[kCGWindowIsOnscreen as String] as? Bool, !onscreen { return nil }
    let pid = (info[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value ?? 0
    return (r, pid)
}

let CURSOR_TIP: CGFloat = 4  // 캔버스 안에서 끝이 놓이는 자리(외곽선·그림자가 잘리지 않게 띄운다)

// 끝이 클릭 지점인 화살표(약 16x25pt, macOS 기본 화살표 비율). 꼭짓점 반경은 변 길이의 절반을 넘지 않게
// 작게 둔다. 예전 값(3~3.5pt)은 짧은 꼬리 변보다 커서 모양이 뭉개지고 끝이 뭉툭하게 찌그러져 보였다.
func roundedArrow() -> CGPath {
    let t = CURSOR_TIP
    let pts: [(CGFloat, CGFloat, CGFloat)] = [
        (t, t, 1.2), (t, t + 22, 1.2), (t + 5.2, t + 17.2, 0.8), (t + 9, t + 25.4, 1.2),
        (t + 12.6, t + 23.8, 1.2), (t + 8.9, t + 15.8, 0.8), (t + 15.8, t + 15.8, 1.2)]
    let p = CGMutablePath()
    let n = pts.count
    let mid = { (a: (CGFloat, CGFloat, CGFloat), b: (CGFloat, CGFloat, CGFloat)) in
        CGPoint(x: (a.0 + b.0) / 2, y: (a.1 + b.1) / 2) }
    p.move(to: mid(pts[n - 1], pts[0]))
    for i in 0..<n {
        let c = pts[i], nx = pts[(i + 1) % n]
        p.addArc(tangent1End: CGPoint(x: c.0, y: c.1), tangent2End: mid(c, nx), radius: c.2)
    }
    p.closeSubpath()
    return p
}

/// 누름 고리: 흰 심을 넣은 보라 고리가 퍼지며 옅어지고, 고리를 따라 밝은 빛이 반 바퀴 돌고, 별빛 여섯 개가 밖으로 퍼진다.
/// 선 굵기는 커지지 않게 경로(path)를 키운다. 동작 줄이기면 제 크기에서 옅어지기만 한다.
func addRipple(to parent: CALayer, at q: CGPoint, below: CALayer?) {
    let k = parent.contentsScale
    let calm = reduceMotion()
    let box = CALayer()
    box.position = q
    box.contentsScale = k
    if let b = below { parent.insertSublayer(box, below: b) } else { parent.addSublayer(box) }
    func circle(_ r: CGFloat) -> CGPath { CGPath(ellipseIn: CGRect(x: -r, y: -r, width: 2 * r, height: 2 * r), transform: nil) }
    let r0 = calm ? RIPPLE_R : RIPPLE_R * 0.25, r1 = calm ? RIPPLE_R : RIPPLE_R * 1.6
    let dur = calm ? 0.4 : RIPPLE_S
    let disc = CAShapeLayer(); disc.fillColor = BLUE.copy(alpha: 0.16); disc.strokeColor = nil
    let edge = CAShapeLayer(); edge.fillColor = nil; edge.strokeColor = VIOLET; edge.lineWidth = 4.4
    let core = CAShapeLayer(); core.fillColor = nil; core.strokeColor = NSColor.white.withAlphaComponent(0.95).cgColor
    core.lineWidth = 1.6
    var rings = [disc, edge, core]
    if !calm {
        let shine = CAShapeLayer(); shine.fillColor = nil; shine.strokeColor = SHINE; shine.lineWidth = 4.4
        shine.strokeStart = 0; shine.strokeEnd = 0.14; shine.lineCap = .round; shine.opacity = 0.8
        let turn = CABasicAnimation(keyPath: "transform.rotation.z")
        turn.fromValue = 0; turn.toValue = -Double.pi; turn.duration = dur
        shine.add(turn, forKey: "turn")
        rings.append(shine)
    }
    for l in rings {
        l.contentsScale = k
        l.path = circle(r1)
        box.addSublayer(l)
        if !calm {
            let grow = CABasicAnimation(keyPath: "path")
            grow.fromValue = circle(r0); grow.toValue = circle(r1)
            grow.duration = dur; grow.timingFunction = CAMediaTimingFunction(name: .easeOut)
            l.add(grow, forKey: "grow")
        }
    }
    let fade = CABasicAnimation(keyPath: "opacity")
    fade.fromValue = 1; fade.toValue = 0; fade.duration = dur
    fade.timingFunction = CAMediaTimingFunction(name: calm ? .linear : .easeOut)
    fade.isRemovedOnCompletion = false; fade.fillMode = .forwards
    box.add(fade, forKey: "fade")
    if !calm {
        let reach = RIPPLE_R * 1.6 + 20
        let base = Double.random(in: 0..<1)
        for i in 0..<6 {
            let a = (base + Double(i) / 6 + Double.random(in: -0.04...0.04)) * 2 * Double.pi
            let delay = Double.random(in: 0...0.12)
            let star = makeStar(CGFloat.random(in: 7.5...10.5) * 0.6, scale: k)
            let d0 = RIPPLE_R * 0.5, d1 = reach - 18
            star.position = CGPoint(x: q.x + CGFloat(sin(a)) * d0, y: q.y - CGFloat(cos(a)) * d0)
            parent.insertSublayer(star, above: box)
            twinkle(star, life: RIPPLE_S + 0.2 - delay, delay: delay, from: star.position,
                    to: CGPoint(x: q.x + CGFloat(sin(a)) * d1, y: q.y - CGFloat(cos(a)) * d1))
        }
    }
    DispatchQueue.main.asyncAfter(deadline: .now() + dur + 0.05) { box.removeFromSuperlayer() }
}

final class FlippedView: NSView {
    override var isFlipped: Bool { true }
}

final class Pane {
    let window: NSWindow
    let origin: CGPoint   // 이 화면의 왼쪽 위, 전역 CG 좌표
    let size: CGSize
    let root = CALayer()
    let cursor = CALayer()
    let focus = CAShapeLayer()
    let bubble = CALayer()
    let bubbleText = CATextLayer()
    let glow = Glow()
    var pos = CGPoint(x: -100, y: -100)
    var glideEnd = Date.distantPast  // 커서가 목적지에 닿는 시각

    init(screen: NSScreen, mainHeight: CGFloat) {
        let f = screen.frame
        origin = CGPoint(x: f.origin.x, y: mainHeight - f.origin.y - f.height)
        size = f.size
        window = NSWindow(contentRect: f, styleMask: .borderless, backing: .buffered, defer: false)
        window.setFrame(f, display: false)
        window.isOpaque = false
        window.backgroundColor = .clear
        window.ignoresMouseEvents = true
        window.level = .screenSaver
        window.hasShadow = false
        window.sharingType = .readOnly
        window.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle, .fullScreenAuxiliary]
        // 뒤집힌 뷰의 바탕 레이어에 root 를 얹는다. 레이어 호스팅(view.layer = root)으로 두면
        // AppKit 이 isGeometryFlipped 를 되돌려 y 축이 거꾸로 그려진다(0.1.0 시험에서 확인).
        let view = FlippedView(frame: NSRect(origin: .zero, size: f.size))
        view.wantsLayer = true
        window.contentView = view
        root.frame = view.bounds
        view.layer!.addSublayer(root)

        // AI 커서: 모서리를 모두 둥글린 통통한 화살표, 보라→파랑 대각선 그라데이션, 흰색 2px 외곽선
        let path = roundedArrow()
        let k = screen.backingScaleFactor
        root.contentsScale = k
        // 정사각 캔버스에 그리고, 끝이 position 에 오도록 anchorPoint 를 끝 자리로 둔다.
        cursor.bounds = CGRect(x: 0, y: 0, width: CURSOR_BOX, height: CURSOR_BOX)
        cursor.anchorPoint = CGPoint(x: CURSOR_TIP / CURSOR_BOX, y: CURSOR_TIP / CURSOR_BOX)
        cursor.contentsScale = k
        let fill = CAGradientLayer()
        fill.colors = [VIOLET, BLUE]
        fill.startPoint = CGPoint(x: 0, y: 0)
        fill.endPoint = CGPoint(x: 1, y: 1)
        fill.frame = cursor.bounds
        fill.contentsScale = k
        let fillMask = CAShapeLayer()
        fillMask.path = path
        fillMask.contentsScale = k
        fill.mask = fillMask
        let outline = CAShapeLayer()
        outline.contentsScale = k
        outline.path = path
        outline.fillColor = nil
        outline.strokeColor = NSColor.white.cgColor
        outline.lineWidth = 2
        outline.lineJoin = .round
        cursor.addSublayer(fill)
        cursor.addSublayer(outline)
        cursor.shadowPath = path
        cursor.shadowColor = NSColor.black.cgColor
        cursor.shadowOpacity = 0.22; cursor.shadowRadius = 3; cursor.shadowOffset = CGSize(width: 0, height: 1)
        cursor.position = pos
        cursor.opacity = 0
        glow.setScale(k)
        root.addSublayer(glow.layer)
        root.addSublayer(cursor)

        focus.contentsScale = k
        focus.fillColor = nil
        focus.strokeColor = MINT
        focus.lineWidth = 3
        focus.opacity = 0
        root.addSublayer(focus)

        bubble.backgroundColor = INK
        bubble.cornerRadius = 8
        bubble.opacity = 0
        bubbleText.fontSize = 13
        bubbleText.font = FONT
        bubbleText.foregroundColor = NSColor.white.cgColor
        bubbleText.contentsScale = screen.backingScaleFactor
        bubbleText.alignmentMode = .left
        bubble.addSublayer(bubbleText)
        root.addSublayer(bubble)
        window.orderFrontRegardless()
    }

    func contains(_ g: CGPoint) -> Bool {
        g.x >= origin.x && g.x < origin.x + size.width && g.y >= origin.y && g.y < origin.y + size.height
    }
    func local(_ g: CGPoint) -> CGPoint { CGPoint(x: g.x - origin.x, y: g.y - origin.y) }

    func placeBubble() {
        let s = (bubbleText.string as? NSString)?.size(withAttributes: [.font: FONT]) ?? .zero
        let w = s.width + 20, h: CGFloat = 26
        var x = pos.x + 20, y = pos.y + 28
        if x + w > size.width - 4 { x = pos.x - w - 8 }
        if y + h > size.height - 4 { y = pos.y - h - 8 }
        bubble.frame = CGRect(x: x, y: y, width: w, height: h)
        bubbleText.frame = CGRect(x: 10, y: 5, width: w - 20, height: 18)
    }

    func move(to q: CGPoint, ms: Double, appear: Bool) {
        if appear {  // 다른 화면에서 넘어오면 애니메이션 없이 그 자리에 나타난다
            CATransaction.begin(); CATransaction.setDisableActions(true)
            cursor.position = q; pos = q; placeBubble()
            CATransaction.commit()
        }
        glideEnd = Date().addingTimeInterval(ms / 1000)
        CATransaction.begin()
        CATransaction.setAnimationDuration(ms / 1000)
        CATransaction.setAnimationTimingFunction(CAMediaTimingFunction(name: .easeInEaseOut))
        cursor.position = q
        cursor.opacity = 1
        pos = q
        placeBubble()
        CATransaction.commit()
    }

    func ripple(at q: CGPoint) { addRipple(to: root, at: q, below: cursor) }

    func setFocus(_ rect: CGRect?) {
        CATransaction.begin()
        CATransaction.setAnimationDuration(0.15)
        if let rect = rect {
            focus.path = CGPath(roundedRect: rect.insetBy(dx: -4, dy: -4), cornerWidth: 8, cornerHeight: 8, transform: nil)
            focus.opacity = 1
        } else {
            focus.opacity = 0
        }
        CATransaction.commit()
    }

    func step(_ text: String) {
        CATransaction.begin(); CATransaction.setDisableActions(true)
        bubbleText.string = text
        placeBubble()
        CATransaction.commit()
        bubble.opacity = text.isEmpty ? 0 : 1
    }

    func hideAll() {
        CATransaction.begin(); CATransaction.setAnimationDuration(0.3)
        cursor.opacity = 0; focus.opacity = 0; bubble.opacity = 0
        CATransaction.commit()
    }
}

final class FX {
    var panes: [Pane] = []
    var current: Pane?
    var stepText = ""
    var lastAt = Date()
    var frameWid: CGWindowID = 0
    var frameRect: CGRect?      // 전역 CG 좌표
    var framePane: Pane?
    var unframeAt: Date?
    var frameAt = Date()

    init() { rebuild() }

    /// 창 빛을 rect(전역)에 둔다. 창이 다른 화면으로 넘어가면 그 화면의 창으로 옮긴다.
    func placeFrame(_ g: CGRect) {
        frameRect = g
        let p = pane(for: CGPoint(x: g.midX, y: g.midY))
        if p !== framePane { framePane?.glow.show(false); framePane = p }
        guard let p = p else { return }
        let l = p.local(g.origin)
        p.glow.place(CGRect(x: l.x, y: l.y, width: g.width, height: g.height))
        if p.glow.layer.opacity == 0 { p.glow.show(true) }
    }

    func clearFrame() {
        panes.forEach { $0.glow.show(false) }
        frameRect = nil; framePane = nil; frameWid = 0; unframeAt = nil
    }

    /// 1/30초마다: 창을 따라가고, 예약된 숨김을 처리한다.
    /// 대상 창의 앱이 맨 앞이 아니면 다른 창이 그 위를 덮고 있을 수 있다. 빛은 화면 맨 위 층에 그려지므로
    /// 덮은 창 위로 테두리가 떠 보이지 않게 그동안은 숨겼다가 다시 앞에 오면 보인다.
    func followFrame() {
        if let t = unframeAt, Date() >= t { clearFrame(); return }
        guard frameRect != nil, frameWid != 0 else { return }
        guard let w = windowInfo(frameWid) else { clearFrame(); return }
        if w.rect != frameRect { placeFrame(w.rect) }
        let front = NSWorkspace.shared.frontmostApplication?.processIdentifier
        let visible = front == nil || front == w.pid
        if let p = framePane, (p.glow.layer.opacity > 0) != visible { p.glow.show(visible) }
        framePane?.glow.tick()
    }

    func rebuild() {
        panes.forEach { $0.window.orderOut(nil) }
        let mainH = NSScreen.screens.first?.frame.height ?? 0
        panes = NSScreen.screens.map { Pane(screen: $0, mainHeight: mainH) }
        current = nil
        framePane = nil
        if let r = frameRect { placeFrame(r) }
    }

    func pane(for g: CGPoint) -> Pane? { panes.first { $0.contains(g) } ?? panes.first }

    func handle(_ m: [String: Any]) {
        func d(_ k: String) -> CGFloat { CGFloat((m[k] as? NSNumber)?.doubleValue ?? 0) }
        lastAt = Date()
        if frameRect != nil { frameAt = lastAt }  // 조작이 이어지는 동안은 창 빛의 30초 시한을 늘린다
        switch m["k"] as? String ?? "" {
        case "move", "click":
            let g = CGPoint(x: d("x"), y: d("y"))
            guard let p = pane(for: g) else { return }
            let switched = p !== current
            if switched {
                current?.hideAll()
                current = p
                p.step(stepText)
            }
            let q = p.local(g)
            if (m["k"] as? String) == "click" {
                if switched || p.cursor.opacity == 0 { p.move(to: q, ms: 0, appear: true) }
                let wait = p.glideEnd.timeIntervalSinceNow  // 커서가 아직 가는 중이면 닿을 때 그린다
                if wait > 0.005 {
                    DispatchQueue.main.asyncAfter(deadline: .now() + wait) { p.ripple(at: q) }
                } else {
                    p.ripple(at: q)
                }
            } else {
                p.move(to: q, ms: (m["ms"] as? Double) ?? 220, appear: switched || p.cursor.opacity == 0)
            }
        case "focus":
            let g0 = CGPoint(x: d("x0"), y: d("y0"))
            guard let p = pane(for: CGPoint(x: (d("x0") + d("x1")) / 2, y: (d("y0") + d("y1")) / 2)) else { return }
            let l = p.local(g0)
            p.setFocus(CGRect(x: l.x, y: l.y, width: d("x1") - d("x0"), height: d("y1") - d("y0")))
        case "unfocus":
            panes.forEach { $0.setFocus(nil) }
        case "frame":
            frameWid = CGWindowID((m["wid"] as? NSNumber)?.uint32Value ?? 0)
            unframeAt = nil
            frameAt = Date()
            let g = (frameWid != 0 ? windowBounds(frameWid) : nil)
                ?? CGRect(x: d("x0"), y: d("y0"), width: d("x1") - d("x0"), height: d("y1") - d("y0"))
            if g.width > 1 && g.height > 1 { placeFrame(g) }
        case "unframe":
            let after = (m["after"] as? Double) ?? 0
            if after <= 0 { clearFrame() } else { unframeAt = Date().addingTimeInterval(after) }
        case "step":
            stepText = m["text"] as? String ?? ""
            current?.step(stepText)
        case "quit":
            exit(0)
        default:
            break
        }
    }

    func idleCheck() {
        if Date().timeIntervalSince(lastAt) > 4 {
            panes.forEach { $0.hideAll() }
            current = nil
            lastAt = .distantFuture
        }
        // 창 빛은 조작이 끝날 때(unframe) 끈다. 오래 기다리는 단계(wait_for 등) 동안은 켜 두되,
        // 끄라는 말 없이 30초가 지나면(부른 쪽이 죽는 등) 스스로 끈다.
        if frameRect != nil && Date().timeIntervalSince(frameAt) > 30 { clearFrame() }
    }
}

/// 창을 띄우지 않고 창 빛과 고리를 PNG 로 그린다(개발용). 회전 각도마다 흰 줄기 자리와 headPoint 를 함께 적는다.
func renderPreview(_ dir: String) {
    let k: CGFloat = 2
    let size = CGSize(width: 520, height: 360)
    func save(_ root: CALayer, _ name: String) -> [UInt8] {
        let w = Int(size.width * k), h = Int(size.height * k)
        var px = [UInt8](repeating: 0, count: w * h * 4)
        let cs = CGColorSpace(name: CGColorSpace.sRGB)!
        px.withUnsafeMutableBytes { buf in
            let ctx = CGContext(data: buf.baseAddress, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                                space: cs, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
            ctx.setFillColor(CGColor(srgbRed: 0.12, green: 0.13, blue: 0.18, alpha: 1))
            ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
            ctx.scaleBy(x: k, y: k)
            root.render(in: ctx)
            let img = ctx.makeImage()!
            let rep = NSBitmapImageRep(cgImage: img)
            try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: "\(dir)/\(name).png"))
        }
        return px
    }
    for (i, deg) in [0.0, 90.0, 200.0].enumerated() {
        let root = CALayer()
        root.frame = CGRect(origin: .zero, size: size)
        root.isGeometryFlipped = true  // 효과 창의 뒤집힌 뷰와 같은 좌표(왼쪽 위 원점)
        let g = Glow()
        g.setScale(k)
        g.setMotion(false); g.spinning = true; g.grad.isHidden = false
        g.base.strokeColor = GLOW_BLUE.copy(alpha: 0.35)
        g.place(CGRect(x: 60, y: 50, width: 400, height: 260))
        g.layer.opacity = 1
        g.grad.setValue(-deg * Double.pi / 180, forKeyPath: "transform.rotation.z")
        root.addSublayer(g.layer)
        let head = root.convert(g.headPoint(), from: g.layer)
        let px = save(root, "glow-\(i)")
        // 흰 줄기: 가장 밝은(세 채널 합이 가장 큰) 화소. 비트맵은 아래쪽이 첫 줄이 아니라 위쪽이 첫 줄이다.
        let w = Int(size.width * k), h = Int(size.height * k)
        var best = (0, 0, 0)
        for y in 0..<h { for x in 0..<w {
            let o = (y * w + x) * 4
            let v = Int(px[o]) + Int(px[o + 1]) + Int(px[o + 2])
            if v > best.0 { best = (v, x, y) }
        } }
        // render(in:) 의 문맥은 아래 왼쪽 원점이므로 root(뒤집힌) 좌표 y 는 위에서부터 센 비트맵 줄과 같다
        print(String(format: "rot=%.0f streak=(%.1f, %.1f) head=(%.1f, %.1f)", deg,
                     Double(best.1) / Double(k), Double(best.2) / Double(k), head.x, head.y))
    }
    let root = CALayer()
    root.frame = CGRect(origin: .zero, size: size)
    root.isGeometryFlipped = true
    root.contentsScale = k
    addRipple(to: root, at: CGPoint(x: 260, y: 180), below: nil)
    root.sublayers?.forEach { l in  // 애니메이션이 없는 render(in:) 에서 별빛이 보이게
        l.opacity = 1
        l.sublayers?.forEach { $0.opacity = 1 }
    }
    _ = save(root, "ripple")
}

if let i = CommandLine.arguments.firstIndex(of: "--render-preview"), i + 1 < CommandLine.arguments.count {
    renderPreview(CommandLine.arguments[i + 1])
    exit(0)
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let fx = FX()
NotificationCenter.default.addObserver(forName: NSApplication.didChangeScreenParametersNotification, object: nil, queue: .main) { _ in fx.rebuild() }
Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { _ in fx.idleCheck() }
Timer.scheduledTimer(withTimeInterval: 1.0 / 30, repeats: true) { _ in fx.followFrame() }
DispatchQueue.global().async {
    while let line = readLine() {
        guard let data = line.data(using: .utf8),
              let m = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { continue }
        DispatchQueue.main.async { fx.handle(m) }
    }
    DispatchQueue.main.async { exit(0) }
}
app.run()
