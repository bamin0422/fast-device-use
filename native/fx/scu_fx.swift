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

/// 창 둘레를 도는 그라데이션 빛. 바탕은 옅은 고정 띠, 위에 원뿔 그라데이션이 4초에 한 바퀴 돈다.
final class Glow {
    let layer = CALayer()
    let base = CAShapeLayer()
    let spinBox = CALayer()
    let grad = CAGradientLayer()
    let mask = CAShapeLayer()
    var rect = CGRect.zero

    init() {
        layer.opacity = 0
        base.fillColor = nil
        base.strokeColor = GLOW_BLUE.copy(alpha: 0.35)
        base.lineWidth = GLOW_WIDTH
        layer.addSublayer(base)
        grad.type = .conic
        grad.startPoint = CGPoint(x: 0.5, y: 0.5)
        grad.endPoint = CGPoint(x: 0.5, y: 0)
        grad.colors = [GLOW_CLEAR, GLOW_BLUE, GLOW_VIOLET, GLOW_CLEAR, GLOW_CLEAR]
        grad.locations = [0.0, 0.12, 0.26, 0.40, 1.0]
        let spin = CABasicAnimation(keyPath: "transform.rotation.z")
        spin.fromValue = 0; spin.toValue = -2 * Double.pi
        spin.duration = 4; spin.repeatCount = .infinity
        grad.add(spin, forKey: "spin")
        spinBox.addSublayer(grad)
        mask.fillColor = nil
        mask.strokeColor = NSColor.black.cgColor
        mask.lineWidth = GLOW_WIDTH + 1
        spinBox.mask = mask
        spinBox.shadowColor = GLOW_VIOLET
        spinBox.shadowOpacity = 0.9; spinBox.shadowRadius = 6; spinBox.shadowOffset = .zero
        layer.addSublayer(spinBox)
    }

    /// 고해상도 화면에서 선이 흐려지지 않게 모든 하위 레이어를 화면 배율로 그린다.
    func setScale(_ k: CGFloat) {
        [layer, base, spinBox, grad, mask].forEach { $0.contentsScale = k }
    }

    func place(_ r: CGRect) {
        let o = r.insetBy(dx: -GLOW_PAD, dy: -GLOW_PAD)
        guard o != rect else { return }
        rect = o
        CATransaction.begin(); CATransaction.setDisableActions(true)
        layer.frame = o
        spinBox.frame = layer.bounds
        let rad = WINDOW_RADIUS + GLOW_PAD - GLOW_WIDTH / 2
        let path = CGPath(roundedRect: layer.bounds.insetBy(dx: GLOW_WIDTH / 2, dy: GLOW_WIDTH / 2),
                          cornerWidth: rad, cornerHeight: rad, transform: nil)
        base.path = path; mask.path = path
        let side = hypot(o.width, o.height)
        grad.frame = CGRect(x: (o.width - side) / 2, y: (o.height - side) / 2, width: side, height: side)
        CATransaction.commit()
    }

    func show(_ on: Bool) {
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
        CATransaction.begin()
        CATransaction.setAnimationDuration(ms / 1000)
        CATransaction.setAnimationTimingFunction(CAMediaTimingFunction(name: .easeInEaseOut))
        cursor.position = q
        cursor.opacity = 1
        pos = q
        placeBubble()
        CATransaction.commit()
    }

    func ripple(at q: CGPoint) {
        let r = CAShapeLayer()
        r.path = CGPath(ellipseIn: CGRect(x: -22, y: -22, width: 44, height: 44), transform: nil)
        r.fillColor = BLUE.copy(alpha: 0.16)
        r.strokeColor = VIOLET
        r.lineWidth = 2.5
        r.position = q
        r.contentsScale = root.contentsScale
        root.insertSublayer(r, below: cursor)
        let scale = CABasicAnimation(keyPath: "transform.scale")
        scale.fromValue = 0.25; scale.toValue = 1.6
        let fade = CABasicAnimation(keyPath: "opacity")
        fade.fromValue = 1; fade.toValue = 0
        let g = CAAnimationGroup()
        g.animations = [scale, fade]
        g.duration = 0.6
        g.timingFunction = CAMediaTimingFunction(name: .easeOut)
        g.isRemovedOnCompletion = false
        g.fillMode = .forwards
        r.add(g, forKey: "ripple")
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.65) { r.removeFromSuperlayer() }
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
                p.ripple(at: q)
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
