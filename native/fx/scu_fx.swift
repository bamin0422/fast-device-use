// fast-device-use 조작 효과 오버레이(macOS 설치본용): 흐르는 색 테두리, 조명, AI 커서, 입력란 테두리, 단계 말풍선.
// 화면마다 투명 창을 하나씩 띄우고, 좌표가 들어 있는 화면에만 커서를 그린다.
// 빌드: swiftc -O -swift-version 5 scu_fx.swift -o ../scu_fx
// stdin 한 줄 JSON (좌표는 전역 화면 포인트, 주 화면 왼쪽 위 원점 = CG·AX 좌표계)
//   {"k":"move","x":..,"y":..,"ms":220}  {"k":"click","x":..,"y":..}
//   {"k":"focus","x0":..,"y0":..,"x1":..,"y1":..}  {"k":"unfocus"}  {"k":"step","text":".."}  {"k":"quit"}
//   {"k":"frame","wid":..,"x0":..,"y0":..,"x1":..,"y1":..}  조작 중인 창 둘레에 색이 흐르는 테두리를 두르고
//       창 안에 조명을 켠다. wid 가 있으면 1/30초마다 그 창 위치를 다시 읽어 따라간다. 창이 사라지면 숨기고,
//       그 앱이 맨 앞이 아니면 잠시 숨긴다.
//   {"k":"unframe","after":1.0}  after 초 뒤 테두리와 조명을 숨긴다(그 사이 frame 이 오면 취소).
//   click 이 커서가 미끄러지는 중에 오면 커서가 닿을 때 누름 효과를 시작한다(부르는 쪽은 기다리지 않는다).
// 모습(Windows·Linux 의 fx_paint.py 와 같은 값):
//   테두리: 네 색 원뿔 그라데이션이 창 둘레를 돈다(0.8 rad/s). 넓게 번진 빛·중간 빛·가는 선 세 겹.
//   조명: 창 안을 옅게(7%) 어둡게 하고 빛 둘레(반지름 56pt)만 밝게 둔다. 빛은 커서를 늦게 따라간다.
//   누름: 1.15초 동안 밝은 원이 46pt 로 좁아지고 둘레가 47%까지 어두워지며, 원 둘레에 흐르는 색 고리가 생긴다.
//   커서: 검은 화살표, 흰 테두리, 옅은 그림자. 누르는 순간 12% 작아진다.
//   색: FAST_DEVICE_USE_FX_COLORS="#08a7bf,#4fe3cf,#a5f0e2,#3aa8f0"(흐르는 색), FAST_DEVICE_USE_FX_SHADE="6,40,50"
//   (어두워지는 색). 값이 없거나 틀리면 이 기본값(mint)을 쓴다.
//   시스템 설정의 '동작 줄이기'가 켜져 있으면 색이 거의 돌지 않고(0.15배) 누를 때 밝은 원의 크기가 바뀌지 않는다.
// scu_fx --render-preview <폴더> [누른 뒤 초] [회전 rad] [--dark]: 창을 띄우지 않고 한 장면을 PNG 로 그려 확인한다(개발용).
// 마지막 명령 뒤 4초가 지나면 커서·입력란 테두리·말풍선을 숨긴다. 창 효과는 unframe 또는 frame 뒤 30초에 숨긴다.
// stdin 이 닫히면 끝난다.
// 창은 마우스를 통과시키고, observe 는 대상 창 하나만 찍으므로(CGWindowListCreateImage IncludingWindow,
// SCContentFilter desktopIndependentWindow) 이 창들은 AI 가 받는 화면에 들어가지 않는다.
import AppKit
import Metal
import QuartzCore

let MINT = NSColor(srgbRed: 0x08 / 255.0, green: 0xa7 / 255.0, blue: 0xbf / 255.0, alpha: 1).cgColor
let INK = NSColor(srgbRed: 0x1c / 255.0, green: 0x1c / 255.0, blue: 0x1c / 255.0, alpha: 0.92).cgColor
let FONT = NSFont.systemFont(ofSize: 13, weight: .medium)
// macOS 26 부터 창 모서리가 크게 둥글다
let WINDOW_RADIUS: CGFloat = ProcessInfo.processInfo.operatingSystemVersion.majorVersion >= 26 ? 26 : 10
let CURSOR_BOX: CGFloat = 32  // 커서를 그리는 정사각 캔버스(pt). 끝(클릭 지점)은 (CURSOR_TIP, CURSOR_TIP)
let CURSOR_TIP: CGFloat = 5

// fx_paint.py 와 같은 값
let BORDER_STROKES: [(width: CGFloat, blur: CGFloat, alpha: Float)] = [(18, 14, 0.5), (7, 5, 0.8), (2.2, 0.5, 1)]
let BORDER_PRESS: (width: CGFloat, alpha: Float) = (8, 0.2)
let BORDER_OUT: CGFloat = 1     // 창보다 1pt 바깥에 선을 둔다
let BORDER_TURN = 0.8           // rad/s
let RING_TURN = 1.6
let REDUCE_TURN = 0.15
let SPOT_R: CGFloat = 56
let SPOT_PRESS_R: CGFloat = 10
let SPOT_IN: CGFloat = 0.8, SPOT_OUT: CGFloat = 2.3
let SHADE_BASE: CGFloat = 0.07, SHADE_PRESS: CGFloat = 0.40
let LIGHT_FOLLOW = 11.0
let PRESS_S = 1.15
let CURSOR_PRESS: CGFloat = 0.12
let ARROW: [(CGFloat, CGFloat)] = [(0, 0), (0, 19), (5.2, 14.6), (8.6, 22), (12, 20.4), (8.7, 13.4), (15, 13)]
// CALayer 그림자의 흐림(shadowRadius)과 가우스 표준편차의 비. --render-preview 의 측정으로 맞췄다.
let SHADOW_PER_SIGMA: CGFloat = 1.04  // --render-preview 의 blur-probe 로 잰 값(shadowRadius 20 → 표준편차 19.3)
// 원뿔 그라데이션의 시작 방향. fx_paint 처럼 +x 에서 시작해 시계 방향으로 색이 이어지게 한다(--render-preview 로 확인).
let CONIC_END = CGPoint(x: 1, y: 0.5)

func hexColor(_ s: String) -> CGColor? {
    var t = s.trimmingCharacters(in: .whitespaces)
    if t.hasPrefix("#") { t.removeFirst() }
    guard t.count == 6, let v = UInt32(t, radix: 16) else { return nil }
    return CGColor(srgbRed: CGFloat((v >> 16) & 255) / 255, green: CGFloat((v >> 8) & 255) / 255,
                   blue: CGFloat(v & 255) / 255, alpha: 1)
}

let FLOW: [CGColor] = {
    let env = ProcessInfo.processInfo.environment["FAST_DEVICE_USE_FX_COLORS"] ?? ""
    let parsed = env.split(separator: ",").compactMap { hexColor(String($0)) }
    if parsed.count >= 2 { return parsed }
    return ["#08a7bf", "#4fe3cf", "#a5f0e2", "#3aa8f0"].compactMap { hexColor($0) }
}()

let SHADE: CGColor = {
    let env = ProcessInfo.processInfo.environment["FAST_DEVICE_USE_FX_SHADE"] ?? ""
    let v = env.replacingOccurrences(of: " ", with: "").split(separator: ",").compactMap { Double($0) }.filter { $0.isFinite }
    let c = v.count == 3 ? v.map { min(max($0, 0), 255) / 255 } : [6.0 / 255, 40.0 / 255, 50.0 / 255]
    return CGColor(srgbRed: c[0], green: c[1], blue: c[2], alpha: 1)
}()

func reduceMotion() -> Bool { NSWorkspace.shared.accessibilityDisplayShouldReduceMotion }

/// 누른 뒤 age 초의 세기(0~1). 0.14초에 오르고 0.7초부터 0.45초 동안 내려간다.
func pressLevel(_ age: Double) -> CGFloat {
    if age < 0 || age >= PRESS_S { return 0 }
    var q = min(1, age / 0.14)
    if age > 0.7 { q *= 1 - (age - 0.7) / 0.45 }
    return CGFloat(max(0, q))
}

/// 색이 이어지게 첫 색을 끝에 한 번 더 둔 원뿔 그라데이션.
func conicLayer() -> CAGradientLayer {
    let g = CAGradientLayer()
    g.type = .conic
    g.colors = FLOW + [FLOW[0]]
    g.startPoint = CGPoint(x: 0.5, y: 0.5)
    g.endPoint = CONIC_END
    return g
}

/// 마스크 안에서 쓰는 층. 내용 없이 그림자(shadowPath)만 그려 흐린 선이 된다.
func blurredStroke(alpha: Float) -> CALayer {
    let l = CALayer()
    l.shadowColor = CGColor(gray: 0, alpha: 1)
    l.shadowOffset = .zero
    l.shadowOpacity = alpha
    return l
}

/// 경로를 굵기 width 로 그린 모양을 흐림 blur(가우스 표준편차, pt)로 번지게 한다.
func setStroke(_ l: CALayer, _ path: CGPath, width: CGFloat, blur: CGFloat) {
    l.shadowPath = path.copy(strokingWithWidth: width, lineCap: .butt, lineJoin: .round, miterLimit: 10)
    l.shadowRadius = blur * SHADOW_PER_SIGMA
}

func spin(_ l: CALayer, speed: Double) {
    let a = CABasicAnimation(keyPath: "transform.rotation.z")
    a.fromValue = 0; a.toValue = 2 * Double.pi
    a.duration = 2 * Double.pi / speed; a.repeatCount = .infinity
    l.add(a, forKey: "spin")
}

/// 창 둘레의 흐르는 색. 원뿔 그라데이션(돈다)을 흐린 선 세 겹의 마스크로 잘라 낸다.
final class Border {
    let layer = CALayer()
    let grad = conicLayer()
    let mask = CALayer()
    let strokes = BORDER_STROKES.map { blurredStroke(alpha: $0.alpha) }
    var rect = CGRect.zero
    var path: CGPath?
    var q: CGFloat = -1
    let margin: CGFloat = 70

    init() {
        layer.opacity = 0
        layer.addSublayer(grad)
        strokes.forEach { mask.addSublayer($0) }
        layer.mask = mask
    }

    func setMotion(reduce: Bool) { spin(grad, speed: BORDER_TURN * (reduce ? REDUCE_TURN : 1)) }

    func setScale(_ k: CGFloat) { ([layer, grad, mask] + strokes).forEach { $0.contentsScale = k } }

    func place(_ r: CGRect) {
        guard r != rect else { return }
        rect = r
        CATransaction.begin(); CATransaction.setDisableActions(true)
        layer.frame = r.insetBy(dx: -margin, dy: -margin)
        mask.frame = layer.bounds
        let side = hypot(layer.bounds.width, layer.bounds.height)
        grad.bounds = CGRect(x: 0, y: 0, width: side, height: side)
        grad.position = CGPoint(x: layer.bounds.midX, y: layer.bounds.midY)
        let box = CGRect(x: margin - BORDER_OUT, y: margin - BORDER_OUT,
                         width: r.width + 2 * BORDER_OUT, height: r.height + 2 * BORDER_OUT)
        let rad = max(0, min(WINDOW_RADIUS + BORDER_OUT, box.width / 2, box.height / 2))  // 넘으면 CGPath 가 프로세스를 끝낸다
        let p = CGPath(roundedRect: box, cornerWidth: rad, cornerHeight: rad, transform: nil)
        path = p
        for (l, s) in zip(strokes, BORDER_STROKES) { l.frame = mask.bounds; setStroke(l, p, width: s.width, blur: s.blur) }
        q = -1
        setPress(0)
        CATransaction.commit()
    }

    /// 누름 세기에 따라 넓은 빛을 굵고 진하게 한다.
    func setPress(_ v: CGFloat) {
        guard abs(v - q) > 0.01, let path = path else { return }
        q = v
        let s = BORDER_STROKES[0]
        CATransaction.begin(); CATransaction.setDisableActions(true)
        setStroke(strokes[0], path, width: s.width + BORDER_PRESS.width * v, blur: s.blur)
        strokes[0].shadowOpacity = s.alpha + BORDER_PRESS.alpha * Float(v)
        CATransaction.commit()
    }
}

/// 창 안의 조명. 창보다 넉넉히 큰 방사형 그라데이션 한 장을 빛 자리에 두고 창 모양으로 잘라 낸다.
/// (Windows·Linux 는 그림을 보내는 양을 줄이려고 빛 둘레 정사각과 한 색 띠 넷으로 나누지만 보이는 모습은 같다.)
final class Spot {
    let layer = CALayer()
    let radial = CAGradientLayer()
    let ringBox = CALayer()
    let ringGrad = conicLayer()
    let ringMask = CALayer()
    let wide = blurredStroke(alpha: 0.75)
    let thin = blurredStroke(alpha: 0.9)
    var half: CGFloat = 400          // 방사형 그라데이션의 반지름(창 대각선보다 길게)
    let ringHalf: CGFloat = SPOT_R + 4 + 4.5 + 3 * 7 + 4
    var reduce = false
    var lastQ: CGFloat = -1

    init() {
        layer.opacity = 0
        layer.masksToBounds = true
        layer.cornerRadius = WINDOW_RADIUS
        radial.type = .radial
        radial.startPoint = CGPoint(x: 0.5, y: 0.5)
        radial.endPoint = CGPoint(x: 1, y: 1)
        layer.addSublayer(radial)
        ringBox.bounds = CGRect(x: 0, y: 0, width: 2 * ringHalf, height: 2 * ringHalf)
        ringGrad.frame = ringBox.bounds
        ringMask.frame = ringBox.bounds
        [wide, thin].forEach { $0.frame = ringMask.bounds; ringMask.addSublayer($0) }
        ringBox.addSublayer(ringGrad)
        ringBox.mask = ringMask
        ringBox.opacity = 0
        layer.addSublayer(ringBox)
    }

    func setMotion(reduce r: Bool) { reduce = r; spin(ringGrad, speed: RING_TURN * (r ? REDUCE_TURN : 1)) }

    func setScale(_ k: CGFloat) { [layer, radial, ringBox, ringGrad, ringMask, wide, thin].forEach { $0.contentsScale = k } }

    func place(_ r: CGRect) {
        CATransaction.begin(); CATransaction.setDisableActions(true)
        layer.frame = r
        let need = hypot(r.width, r.height) + SPOT_OUT * SPOT_R
        if need > half || radial.bounds.isEmpty {
            half = need
            radial.bounds = CGRect(x: 0, y: 0, width: 2 * half, height: 2 * half)
            lastQ = -1
        }
        CATransaction.commit()
    }

    /// light 는 이 층(창) 좌표의 빛 가운데, q 는 누름 세기.
    func update(light p: CGPoint, q: CGFloat) {
        CATransaction.begin(); CATransaction.setDisableActions(true)
        radial.position = p
        ringBox.position = p
        if abs(q - lastQ) > 0.002 {
            lastQ = q
            let shade = SHADE.copy(alpha: SHADE_BASE + SHADE_PRESS * q)!
            let R = SPOT_R - (reduce ? 0 : SPOT_PRESS_R * q)
            radial.colors = [SHADE.copy(alpha: 0)!, SHADE.copy(alpha: 0)!, shade, shade]
            radial.locations = [0, NSNumber(value: Double(SPOT_IN * R / half)),
                                NSNumber(value: Double(SPOT_OUT * R / half)), 1]
            ringBox.opacity = Float(q)
            if q > 0.005 {
                let c = CGPoint(x: ringHalf, y: ringHalf)
                func circle(_ r: CGFloat) -> CGPath {
                    CGPath(ellipseIn: CGRect(x: c.x - r, y: c.y - r, width: 2 * r, height: 2 * r), transform: nil)
                }
                setStroke(wide, circle(R + 4), width: 9, blur: 7)
                setStroke(thin, circle(R), width: 1.6, blur: 0.5)
            }
        }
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

func arrowPath() -> CGPath {
    let p = CGMutablePath()
    p.addLines(between: ARROW.map { CGPoint(x: $0.0 + CURSOR_TIP, y: $0.1 + CURSOR_TIP) })
    p.closeSubpath()
    return p
}

/// 검은 화살표, 흰 테두리(2.6pt, 둥근 이음), 옅은 그림자. 끝이 position 에 오도록 anchorPoint 를 끝 자리로 둔다.
func makeCursor(scale k: CGFloat) -> CALayer {
    let path = arrowPath()
    let cursor = CALayer()
    cursor.bounds = CGRect(x: 0, y: 0, width: CURSOR_BOX, height: CURSOR_BOX)
    cursor.anchorPoint = CGPoint(x: CURSOR_TIP / CURSOR_BOX, y: CURSOR_TIP / CURSOR_BOX)
    cursor.contentsScale = k
    let outline = CAShapeLayer()
    outline.path = path
    outline.fillColor = nil
    outline.strokeColor = CGColor(gray: 1, alpha: 1)
    outline.lineWidth = 2.6
    outline.lineJoin = .round
    outline.contentsScale = k
    outline.shadowPath = path.copy(strokingWithWidth: 2.6, lineCap: .round, lineJoin: .round, miterLimit: 10)
    outline.shadowColor = CGColor(gray: 0, alpha: 1)
    outline.shadowOpacity = 0.28; outline.shadowRadius = 2; outline.shadowOffset = CGSize(width: 0, height: 1.5)
    let fill = CAShapeLayer()
    fill.path = path
    fill.fillColor = CGColor(srgbRed: 0x11 / 255.0, green: 0x11 / 255.0, blue: 0x11 / 255.0, alpha: 1)
    fill.contentsScale = k
    cursor.addSublayer(outline)
    cursor.addSublayer(fill)
    return cursor
}

final class FlippedView: NSView {
    override var isFlipped: Bool { true }
}

final class Pane {
    let window: NSWindow
    let origin: CGPoint   // 이 화면의 왼쪽 위, 전역 CG 좌표
    let size: CGSize
    let root = CALayer()
    let cursor: CALayer
    let focus = CAShapeLayer()
    let bubble = CALayer()
    let bubbleText = CATextLayer()
    let border = Border()
    let spot = Spot()
    var pos = CGPoint(x: -100, y: -100)
    var glideEnd = Date.distantPast  // 커서가 목적지에 닿는 시각
    var pressAt = -1e9               // 누름 효과를 시작한 시각(CACurrentMediaTime)
    var light: CGPoint?
    var windowRect: CGRect?          // 이 화면 좌표의 대상 창
    var shown = false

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
        let k = screen.backingScaleFactor
        root.contentsScale = k
        cursor = makeCursor(scale: k)
        cursor.position = pos
        cursor.opacity = 0
        let calm = reduceMotion()
        spot.setScale(k); spot.setMotion(reduce: calm)
        border.setScale(k); border.setMotion(reduce: calm)
        root.addSublayer(spot.layer)
        root.addSublayer(border.layer)

        focus.contentsScale = k
        focus.fillColor = nil
        focus.strokeColor = MINT
        focus.lineWidth = 3
        focus.opacity = 0
        root.addSublayer(focus)
        root.addSublayer(cursor)

        bubble.backgroundColor = INK
        bubble.cornerRadius = 8
        bubble.opacity = 0
        bubbleText.fontSize = 13
        bubbleText.font = FONT
        bubbleText.foregroundColor = NSColor.white.cgColor
        bubbleText.contentsScale = k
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

    func press() { pressAt = CACurrentMediaTime() }

    /// 창 효과를 rect(이 화면 좌표)에 둔다.
    func placeWindow(_ r: CGRect) {
        windowRect = r
        border.place(r)
        spot.place(r)
    }

    func showWindow(_ on: Bool) {
        guard on != shown else { return }
        shown = on
        CATransaction.begin(); CATransaction.setAnimationDuration(on ? 0.2 : 0.35)
        border.layer.opacity = on ? 1 : 0
        spot.layer.opacity = on ? 1 : 0
        CATransaction.commit()
    }

    /// 1/60초마다: 빛이 커서를 따라가고, 누름 세기를 테두리·조명·커서에 반영한다.
    func tick(dt: Double) {
        let now = CACurrentMediaTime()
        let q = pressLevel(now - pressAt)
        CATransaction.begin(); CATransaction.setDisableActions(true)
        let s = 1 - CURSOR_PRESS * q
        cursor.transform = CATransform3DMakeScale(s, s, 1)
        CATransaction.commit()
        guard let r = windowRect, shown else { light = nil; return }
        let cur = (cursor.presentation() ?? cursor).position
        var target = cursor.opacity > 0 && cur.x > -50
            ? CGPoint(x: cur.x - r.minX, y: cur.y - r.minY) : CGPoint(x: r.width / 2, y: r.height / 2)
        // 빛은 창에서 어두움이 끝나는 거리까지만 나간다. 더 나가면 조명 층이 창을 다 덮지 못한다
        let ext = SPOT_OUT * SPOT_R
        target.x = min(max(target.x, -ext), r.width + ext)
        target.y = min(max(target.y, -ext), r.height + ext)
        if var l = light {
            let z = CGFloat(1 - exp(-dt * LIGHT_FOLLOW))
            l.x += (target.x - l.x) * z; l.y += (target.y - l.y) * z
            light = l
        } else {
            light = target
        }
        spot.update(light: light!, q: q)
        border.setPress(q)
    }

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
    var lastTick = CACurrentMediaTime()

    init() { rebuild() }

    /// 창 효과를 rect(전역)에 둔다. 창이 다른 화면으로 넘어가면 그 화면의 창으로 옮긴다.
    func placeFrame(_ g: CGRect) {
        frameRect = g
        let p = pane(for: CGPoint(x: g.midX, y: g.midY))
        if p !== framePane { framePane?.showWindow(false); framePane = p }
        guard let p = p else { return }
        let l = p.local(g.origin)
        p.placeWindow(CGRect(x: l.x, y: l.y, width: g.width, height: g.height))
        p.showWindow(true)
    }

    func clearFrame() {
        panes.forEach { $0.showWindow(false) }
        frameRect = nil; framePane = nil; frameWid = 0; unframeAt = nil
    }

    /// 1/30초마다: 창을 따라가고, 예약된 숨김을 처리한다.
    /// 대상 창의 앱이 맨 앞이 아니면 다른 창이 그 위를 덮고 있을 수 있다. 효과는 화면 맨 위 층에 그려지므로
    /// 덮은 창 위로 떠 보이지 않게 그동안은 숨겼다가 다시 앞에 오면 보인다.
    func followFrame() {
        if let t = unframeAt, Date() >= t { clearFrame(); return }
        guard frameRect != nil, frameWid != 0 else { return }
        guard let w = windowInfo(frameWid) else { clearFrame(); return }
        if w.rect != frameRect && w.rect.width > 1 && w.rect.height > 1 { placeFrame(w.rect) }
        let front = NSWorkspace.shared.frontmostApplication?.processIdentifier
        framePane?.showWindow(front == nil || front == w.pid)
    }

    func tick() {
        let now = CACurrentMediaTime()
        let dt = min(0.1, now - lastTick)
        lastTick = now
        panes.forEach { $0.tick(dt: dt) }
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
        if frameRect != nil { frameAt = lastAt }  // 조작이 이어지는 동안은 창 효과의 30초 시한을 늘린다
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
                let wait = p.glideEnd.timeIntervalSinceNow  // 커서가 아직 가는 중이면 닿을 때 시작한다
                if wait > 0.005 {
                    DispatchQueue.main.asyncAfter(deadline: .now() + wait) { p.press() }
                } else {
                    p.press()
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
            // 틀린 좌표로 큰 층을 만들지 않게 화면 좌표 상한(±32768, 한 변 16384) 안으로 자른다(fx_host 와 같다)
            let g0 = (frameWid != 0 ? windowBounds(frameWid) : nil)
                ?? CGRect(x: d("x0"), y: d("y0"), width: d("x1") - d("x0"), height: d("y1") - d("y0"))
            if g0.width > 1 && g0.height > 1 {  // 너비·높이가 음수인 사각형은 뒤집지 않고 버린다
                var g = g0.intersection(CGRect(x: -32768, y: -32768, width: 65536, height: 65536))
                g.size = CGSize(width: min(g.width, 16384), height: min(g.height, 16384))
                if !g.isNull && g.width > 1 && g.height > 1 { placeFrame(g) }
            }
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
        // 창 효과는 조작이 끝날 때(unframe) 끈다. 오래 기다리는 단계(wait_for 등) 동안은 켜 두되,
        // 끄라는 말 없이 30초가 지나면(부른 쪽이 죽는 등) 스스로 끈다.
        if frameRect != nil && Date().timeIntervalSince(frameAt) > 30 { clearFrame() }
    }
}

/// 창을 띄우지 않고 한 장면을 PNG 로 그린다(개발용). scripts/fx_preview.py 의 가짜 창과 같은 자리·상태다.
/// 화면 합성과 같은 CARenderer(Metal 오프스크린)로 그린다. CALayer.render(in:) 는 마스크를 그리지 않는다.
/// 회전은 애니메이션 대신 transform 으로 직접 둔다.
/// blur-probe.png 는 굵기 2pt 가로선을 흐림 표준편차 10pt 로 그린 것이다(SHADOW_PER_SIGMA 를 맞추는 데 쓴다).
func renderPreview(_ dir: String, age: Double, turn: Double, dark: Bool) {
    let k: CGFloat = 2
    let size = CGSize(width: 480, height: 300)
    let win = CGRect(x: 44, y: 34, width: 392, height: 232)
    func base() -> CALayer {
        let root = CALayer()
        root.frame = CGRect(origin: .zero, size: size)
        root.isGeometryFlipped = true  // 효과 창의 뒤집힌 뷰와 같은 좌표(왼쪽 위 원점)
        root.contentsScale = k
        return root
    }
    let root = base()
    root.backgroundColor = CGColor(srgbRed: 213 / 255, green: 221 / 255, blue: 231 / 255, alpha: 1)
    let page = CALayer()
    page.frame = win; page.cornerRadius = 12
    page.backgroundColor = dark ? CGColor(srgbRed: 29 / 255, green: 32 / 255, blue: 38 / 255, alpha: 1) : CGColor(gray: 1, alpha: 1)
    root.addSublayer(page)
    let spot = Spot(), border = Border()
    spot.setScale(k); border.setScale(k)
    spot.layer.cornerRadius = 12
    spot.place(win); border.place(win)
    spot.layer.opacity = 1; border.layer.opacity = 1
    let q = pressLevel(age)
    spot.update(light: CGPoint(x: 352 - win.minX, y: 222 - win.minY), q: q)
    border.setPress(q)
    border.grad.setValue(turn, forKeyPath: "transform.rotation.z")
    spot.ringGrad.setValue(turn * RING_TURN / BORDER_TURN, forKeyPath: "transform.rotation.z")
    let cursor = makeCursor(scale: k)
    cursor.position = CGPoint(x: 352, y: 222)
    let s = 1 - CURSOR_PRESS * q
    cursor.transform = CATransform3DMakeScale(s, s, 1)
    root.addSublayer(spot.layer); root.addSublayer(border.layer); root.addSublayer(cursor)
    let probe = base()
    let line = blurredStroke(alpha: 1)
    line.frame = probe.bounds
    let lp = CGMutablePath(); lp.move(to: CGPoint(x: 20, y: 150)); lp.addLine(to: CGPoint(x: 460, y: 150))
    setStroke(line, lp, width: 2, blur: 10)
    let holder = CALayer(); holder.frame = probe.bounds; holder.backgroundColor = CGColor(gray: 1, alpha: 1)
    holder.addSublayer(line); probe.addSublayer(holder)  // 흰 바탕 위 검은 그림자: 1 - 밝기 = 진하기
    guard let device = MTLCreateSystemDefaultDevice() else { print("Metal 없음"); return }
    let w = Int(size.width * k), h = Int(size.height * k)
    for (layer, name) in [(root, "scene"), (probe, "blur-probe")] {
        let desc = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .bgra8Unorm, width: w, height: h, mipmapped: false)
        desc.usage = [.renderTarget, .shaderRead]
        desc.storageMode = .shared
        let tex = device.makeTexture(descriptor: desc)!
        let queue = device.makeCommandQueue()!
        let r = CARenderer(mtlTexture: tex, options: [kCARendererColorSpace as String: CGColorSpace(name: CGColorSpace.sRGB)!,
                                                      kCARendererMetalCommandQueue as String: queue])
        CATransaction.begin(); CATransaction.setDisableActions(true)
        // 렌더러는 화소 단위다. 왼쪽 위 원점을 기준으로 k 배 키운다(sublayerTransform 은 층 중심 기준이라 쓰지 않는다)
        layer.anchorPoint = .zero
        layer.bounds = CGRect(origin: .zero, size: size)
        layer.position = .zero
        layer.transform = CATransform3DMakeScale(k, k, 1)
        CATransaction.commit()
        CATransaction.flush()
        r.layer = layer
        r.bounds = CGRect(x: 0, y: 0, width: w, height: h)
        // 렌더러에 층을 붙인 뒤 한 번 더 커밋해야 층 트리가 렌더러 쪽으로 넘어간다(앞에서만 커밋하면 빈 그림이 나온다)
        CATransaction.begin(); layer.setNeedsDisplay(); CATransaction.commit(); CATransaction.flush()
        for _ in 0..<3 {  // 첫 장면은 층 트리를 올리는 데 쓰인다
            r.beginFrame(atTime: CACurrentMediaTime(), timeStamp: nil)
            r.addUpdate(r.bounds)
            r.render()
            r.endFrame()
            let done = queue.makeCommandBuffer()!  // 같은 큐의 빈 명령이 끝나면 앞의 그리기도 끝났다
            done.commit(); done.waitUntilCompleted()
        }
        var px = [UInt8](repeating: 0, count: w * h * 4)
        tex.getBytes(&px, bytesPerRow: w * 4, from: MTLRegionMake2D(0, 0, w, h), mipmapLevel: 0)
        let ctx = CGContext(data: &px, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                            space: CGColorSpace(name: CGColorSpace.sRGB)!,
                            bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
        // 텍스처는 아래 행부터 담겨 있으므로 위아래를 뒤집어 저장한다
        let out = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                            space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        out.translateBy(x: 0, y: CGFloat(h)); out.scaleBy(x: 1, y: -1)
        out.draw(ctx.makeImage()!, in: CGRect(x: 0, y: 0, width: w, height: h))
        let rep = NSBitmapImageRep(cgImage: out.makeImage()!)
        try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: "\(dir)/\(name).png"))
    }
}

if let i = CommandLine.arguments.firstIndex(of: "--render-preview"), i + 1 < CommandLine.arguments.count {
    let a = CommandLine.arguments
    renderPreview(a[i + 1], age: a.count > i + 2 ? Double(a[i + 2]) ?? 0.3 : 0.3,
                  turn: a.count > i + 3 ? Double(a[i + 3]) ?? 0.8 : 0.8, dark: a.contains("--dark"))
    exit(0)
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let fx = FX()
NotificationCenter.default.addObserver(forName: NSApplication.didChangeScreenParametersNotification, object: nil, queue: .main) { _ in fx.rebuild() }
Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { _ in fx.idleCheck() }
Timer.scheduledTimer(withTimeInterval: 1.0 / 30, repeats: true) { _ in fx.followFrame() }
Timer.scheduledTimer(withTimeInterval: 1.0 / 60, repeats: true) { _ in fx.tick() }
DispatchQueue.global().async {
    while let line = readLine() {
        guard let data = line.data(using: .utf8),
              let m = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { continue }
        DispatchQueue.main.async { fx.handle(m) }
    }
    DispatchQueue.main.async { exit(0) }
}
app.run()
