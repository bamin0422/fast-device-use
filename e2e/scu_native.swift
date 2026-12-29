// fast-computer-use 반응 시험용 네이티브 도우미 (별도 macOS VM 안에서 빌드: swiftc -O -swift-version 5 scu_native.swift -o scu_native)
// VM 에는 numpy·pyobjc 가 없어, 호스트의 observe/ocr/driver 규칙(차분 게이트·바뀐 영역만 OCR·짧은 커서 이동)을
// 같은 값으로 옮겨 놓았다. stdin 한 줄 JSON 명령 → stdout 한 줄 JSON 응답.
//   {"op":"cap","scale":1.0}                          → {w,h,changed,frac,bbox,ms}   (bbox: 화면 포인트)
//   {"op":"ocr","fast":true,"region":"changed"|"full"} → {items:[{text,conf,box}],ms} (box: 화면 포인트 x0,y0,x1,y1)
//   {"op":"click","x":..,"y":..,"glide_ms":80}         → {ms}
//   {"op":"exclude","pid":N}  → 그 프로세스의 창(효과 오버레이)을 캡처에서 뺀다
//   {"op":"type","text":".."} / {"op":"key","name":"return"} / {"op":"save","path":".."} / {"op":"info"}
//   {"op":"model","path":"ScreenStateV3.mlmodelc"} → 화면 상태 분류 모델(ui-distill, 4상태)을 한 번 적재
//   {"op":"state"}  → 마지막 캡처 프레임의 {label,confidence,ms} (PNG 를 쓰지 않고 메모리에서 바로 분류)
import CoreGraphics
import CoreML
import Foundation
import ImageIO
import ScreenCaptureKit
import UniformTypeIdentifiers
import Vision

setvbuf(stdout, nil, _IOLBF, 0)

let PIX_DELTA = 18          // observe.py 와 같은 값
let CHANGE_MIN = 0.002      // 반응 시험은 토스트가 작아서 0.004 → 0.002
let PAD = 24.0
let displayID = CGMainDisplayID()
var filter: SCContentFilter?
var onlyPid: pid_t = 0      // 0 이 아니면 그 앱의 창만 캡처한다(다른 앱 화면이 측정에 섞이지 않게)
var area = CGRect.zero       // 지금 캡처하는 영역(화면 포인트)
var excludePid: pid_t = 0   // 효과 오버레이(scu_fx) 창은 캡처·차분에서 뺀다
var lastImage: CGImage?
var lastScale = 1.0
var prevThumb: [UInt8]?
var lastBBox: [Double]?     // 화면 포인트

func nowMs() -> Double { Date().timeIntervalSince1970 * 1000 }

func reply(_ obj: [String: Any]) {
    let data = try! JSONSerialization.data(withJSONObject: obj)
    print(String(data: data, encoding: .utf8)!)
}

func getFilter() async throws -> SCContentFilter {
    if let f = filter { return f }
    let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
    guard let d = content.displays.first(where: { $0.displayID == displayID }) ?? content.displays.first else {
        throw NSError(domain: "scu", code: 1, userInfo: [NSLocalizedDescriptionKey: "디스플레이 없음"])
    }
    let skip = excludePid == 0 ? [] : content.windows.filter { $0.owningApplication?.processID == excludePid }
    var f = SCContentFilter(display: d, excludingWindows: skip)
    area = CGDisplayBounds(displayID)
    if onlyPid != 0 {
        // 앱의 가장 큰 창 하나만 받는다. 좌표는 창 원점을 더해 화면 포인트로 돌려준다.
        guard let w = content.windows.filter({ $0.owningApplication?.processID == onlyPid && $0.windowLayer == 0 })
            .max(by: { $0.frame.width * $0.frame.height < $1.frame.width * $1.frame.height }) else {
            throw NSError(domain: "scu", code: 2, userInfo: [NSLocalizedDescriptionKey: "시험 창 없음"])
        }
        f = SCContentFilter(desktopIndependentWindow: w)
        area = w.frame
    }
    filter = f
    return f
}

func thumb(_ img: CGImage) -> ([UInt8], Int, Int) {
    let w = max(1, img.width / 4), h = max(1, img.height / 4)
    var buf = [UInt8](repeating: 0, count: w * h)
    buf.withUnsafeMutableBytes { p in
        let ctx = CGContext(data: p.baseAddress, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w,
                            space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue)!
        ctx.interpolationQuality = .low
        ctx.draw(img, in: CGRect(x: 0, y: 0, width: w, height: h))
    }
    return (buf, w, h)
}

func capture(scale: Double) async throws -> [String: Any] {
    let t0 = nowMs()
    let f = try await getFilter()
    let b = area
    let cfg = SCStreamConfiguration()
    cfg.width = Int(b.width * scale)
    cfg.height = Int(b.height * scale)
    cfg.showsCursor = false
    let img = try await SCScreenshotManager.captureImage(contentFilter: f, configuration: cfg)
    lastImage = img
    lastScale = Double(img.width) / Double(b.width)
    let (cur, w, h) = thumb(img)
    var changed = true, frac = 1.0
    var bbox: [Double]? = [0, 0, Double(b.width), Double(b.height)]
    if let prev = prevThumb, prev.count == cur.count {
        var n = 0, x0 = w, y0 = h, x1 = -1, y1 = -1
        for y in 0..<h {
            for x in 0..<w {
                let i = y * w + x
                if abs(Int(cur[i]) - Int(prev[i])) > PIX_DELTA {
                    n += 1
                    if x < x0 { x0 = x }; if x > x1 { x1 = x }; if y < y0 { y0 = y }; if y > y1 { y1 = y }
                }
            }
        }
        frac = Double(n) / Double(w * h)
        changed = frac >= CHANGE_MIN
        if n > 0 {
            let k = 4.0 / lastScale  // 썸네일 → 화면 포인트
            bbox = [Double(x0) * k, Double(y0) * k, Double(x1 + 1) * k, Double(y1 + 1) * k]
        } else { bbox = nil }
    }
    prevThumb = cur
    if changed { lastBBox = bbox }
    let screenBox = bbox.map { [$0[0] + Double(b.minX), $0[1] + Double(b.minY), $0[2] + Double(b.minX), $0[3] + Double(b.minY)] }
    return ["w": img.width, "h": img.height, "changed": changed, "frac": frac, "bbox": screenBox as Any, "ms": nowMs() - t0]
}

func ocr(fast: Bool, region: String) -> [String: Any] {
    let t0 = nowMs()
    guard let img = lastImage else { return ["error": "캡처 먼저"] }
    var src = img
    var ox = 0.0, oy = 0.0
    if region == "changed", let bb = lastBBox {
        let s = lastScale
        let x0 = max(0, (bb[0] - PAD) * s), y0 = max(0, (bb[1] - PAD) * s)
        let x1 = min(Double(img.width), (bb[2] + PAD) * s), y1 = min(Double(img.height), (bb[3] + PAD) * s)
        if x1 > x0 + 8, y1 > y0 + 8, let c = img.cropping(to: CGRect(x: x0, y: y0, width: x1 - x0, height: y1 - y0)) {
            src = c; ox = x0; oy = y0
        }
    }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = fast ? .fast : .accurate
    let langs = (try? req.supportedRecognitionLanguages()) ?? []
    req.recognitionLanguages = langs.contains("ko-KR") ? ["ko-KR", "en-US"] : ["en-US"]
    req.usesLanguageCorrection = !fast
    try? VNImageRequestHandler(cgImage: src).perform([req])
    let W = Double(src.width), H = Double(src.height), s = lastScale
    var items: [[String: Any]] = []
    for obs in req.results ?? [] {
        guard let top = obs.topCandidates(1).first else { continue }
        let r = obs.boundingBox
        let x0 = (r.minX * W + ox) / s, x1 = (r.maxX * W + ox) / s
        let y0 = ((1 - r.maxY) * H + oy) / s, y1 = ((1 - r.minY) * H + oy) / s
        let ax = Double(area.minX), ay = Double(area.minY)
        items.append(["text": top.string, "conf": top.confidence, "box": [x0 + ax, y0 + ay, x1 + ax, y1 + ay]])
    }
    return ["items": items, "ms": nowMs() - t0, "region": region, "src_w": src.width, "src_h": src.height]
}

func post(_ e: CGEvent?) { e?.post(tap: .cghidEventTap) }

func click(x: Double, y: Double, glideMs: Double) -> [String: Any] {
    let t0 = nowMs()
    let start = CGEvent(source: nil)?.location ?? CGPoint(x: x, y: y)
    let steps = max(1, Int(glideMs / 8))
    for i in 1...steps {
        let t = Double(i) / Double(steps)
        let e = t < 0.5 ? 2 * t * t : 1 - pow(-2 * t + 2, 2) / 2  // ease-in-out
        let p = CGPoint(x: start.x + (x - start.x) * e, y: start.y + (y - start.y) * e)
        post(CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: p, mouseButton: .left))
        if glideMs > 0 { usleep(useconds_t(glideMs * 1000 / Double(steps))) }
    }
    let p = CGPoint(x: x, y: y)
    for type in [CGEventType.leftMouseDown, .leftMouseUp] {
        let ev = CGEvent(mouseEventSource: nil, mouseType: type, mouseCursorPosition: p, mouseButton: .left)
        ev?.setIntegerValueField(.mouseEventClickState, value: 1)  // 0 이면 크롬이 클릭으로 보지 않는다
        post(ev)
        usleep(12000)
    }
    return ["ms": nowMs() - t0]
}

func typeText(_ s: String) -> [String: Any] {
    let t0 = nowMs()
    for ch in s.utf16 {
        var c = ch
        for down in [true, false] {
            let e = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: down)
            e?.keyboardSetUnicodeString(stringLength: 1, unicodeString: &c)
            post(e)
        }
        usleep(4000)
    }
    return ["ms": nowMs() - t0]
}

let KEYS: [String: CGKeyCode] = ["return": 36, "escape": 53, "tab": 48, "space": 49, "delete": 51]

var stateModel: VNCoreMLModel?

func loadStateModel(_ path: String) -> [String: Any] {
    let cfg = MLModelConfiguration()
    cfg.computeUnits = .all
    do {
        stateModel = try VNCoreMLModel(for: MLModel(contentsOf: URL(fileURLWithPath: path), configuration: cfg))
        return ["ok": true]
    } catch { return ["error": "\(error)"] }
}

func classifyState() -> [String: Any] {
    guard let m = stateModel, let img = lastImage else { return ["error": "모델 또는 캡처 없음"] }
    let t0 = nowMs()
    let req = VNCoreMLRequest(model: m)
    req.imageCropAndScaleOption = .scaleFill   // screenstate.swift 와 같은 전처리
    do { try VNImageRequestHandler(cgImage: img).perform([req]) } catch { return ["error": "\(error)"] }
    let top = (req.results as? [VNClassificationObservation])?.first
    return ["label": top?.identifier ?? "?", "confidence": Double(top?.confidence ?? 0), "ms": nowMs() - t0]
}

func savePNG(_ path: String) -> [String: Any] {
    guard let img = lastImage,
          let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: path) as CFURL, UTType.png.identifier as CFString, 1, nil)
    else { return ["error": "저장 실패"] }
    CGImageDestinationAddImage(dst, img, nil)
    CGImageDestinationFinalize(dst)
    return ["path": path]
}

while let line = readLine() {
    guard let data = line.data(using: .utf8),
          let cmd = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
          let op = cmd["op"] as? String else { reply(["error": "bad json"]); continue }
    switch op {
    case "cap":
        do { reply(try await capture(scale: cmd["scale"] as? Double ?? 1.0)) } catch { reply(["error": "\(error)"]) }
    case "ocr":
        reply(ocr(fast: cmd["fast"] as? Bool ?? true, region: cmd["region"] as? String ?? "full"))
    case "click":
        reply(click(x: cmd["x"] as! Double, y: cmd["y"] as! Double, glideMs: cmd["glide_ms"] as? Double ?? 80))
    case "type":
        reply(typeText(cmd["text"] as? String ?? ""))
    case "key":
        let k = KEYS[cmd["name"] as? String ?? ""] ?? 36
        post(CGEvent(keyboardEventSource: nil, virtualKey: k, keyDown: true))
        post(CGEvent(keyboardEventSource: nil, virtualKey: k, keyDown: false))
        reply(["ok": true])
    case "save":
        reply(savePNG(cmd["path"] as? String ?? "/tmp/scu.png"))
    case "model":
        reply(loadStateModel(cmd["path"] as? String ?? "ScreenStateV3.mlmodelc"))
    case "state":
        reply(classifyState())
    case "info":
        let req = VNRecognizeTextRequest()
        req.recognitionLevel = .fast
        let fastL = (try? req.supportedRecognitionLanguages()) ?? []
        req.recognitionLevel = .accurate
        let accL = (try? req.supportedRecognitionLanguages()) ?? []
        reply(["fast_ko": fastL.contains("ko-KR"), "accurate_ko": accL.contains("ko-KR"),
               "bounds": [CGDisplayBounds(displayID).width, CGDisplayBounds(displayID).height]])
    case "only":
        onlyPid = pid_t(cmd["pid"] as? Int ?? 0)
        filter = nil
        do { _ = try await getFilter(); reply(["ok": true]) } catch { reply(["error": "\(error)"]) }
    case "exclude":
        excludePid = pid_t(cmd["pid"] as? Int ?? 0)
        filter = nil
        do { _ = try await getFilter(); reply(["ok": true]) } catch { reply(["error": "\(error)"]) }
    case "quit":
        exit(0)
    default:
        reply(["error": "unknown op \(op)"])
    }
}
