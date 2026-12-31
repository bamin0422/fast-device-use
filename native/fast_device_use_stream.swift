// fast_device_use_stream: 창 하나를 ScreenCaptureKit 스트림으로 받아, 화면이 바뀐 프레임만 내보낸다.
//   fast_device_use_stream <windowID> [maxWidth]
// stdout: 프레임마다 JSON 한 줄 {"seq","t","w","h","len","dirty":[[x,y,w,h]...]} 다음에 JPEG len 바이트.
// 바뀐 것이 없으면 아무것도 쓰지 않는다. 창 캡처는 내용이 같아도 .complete 프레임과 창 전체 dirtyRects 를
// 보내는 것을 macOS 26 에서 확인해, 4픽셀 간격으로 뽑은 화소를 직전에 보낸 프레임과 직접 비교한다. stdin 이 닫히면 끝난다.
// 바뀐 화소가 전체의 0.1% 미만이어도, 뽑은 격자 8×8칸 창(4칸씩 겹침) 하나에서 10칸 이상 바뀌면 보낸다(글자 하나·포커스 테두리).
// relay 의 작은 구역 변화 규칙(engine.TILE·STEP·TILE_CELLS)과 같다. FAST_DEVICE_USE_STREAM_LOCAL=0 이면 끈다.
//   fast_device_use_stream --selftest   판정 함수 자체 시험(화면 권한 없이 돈다)
import CoreImage
import Foundation
import ScreenCaptureKit

func die(_ msg: String) -> Never {
    FileHandle.standardError.write((msg + "\n").data(using: .utf8)!)
    exit(1)
}

let env = ProcessInfo.processInfo.environment
let localRule = env["FAST_DEVICE_USE_STREAM_LOCAL"] != "0"
let tileCells = Int(env["FAST_DEVICE_USE_TILE_CELLS"] ?? "") ?? 10
let tile = 8, step = 4

/// 뽑은 격자(cols×rows)에서 바뀐 칸 마스크를 받아, step 칸 간격 tile×tile 창 가운데 tileCells 칸 이상 바뀐 창이 있으면 true.
func localChange(_ mask: [Bool], cols: Int, rows: Int, need: Int = tileCells) -> Bool {
    if cols <= 0 || rows <= 0 { return false }
    // 누적 합(가장자리 0 한 줄)으로 창마다 O(1)에 센다
    var sum = [Int](repeating: 0, count: (cols + 1) * (rows + 1))
    for y in 0..<rows {
        var run = 0
        for x in 0..<cols {
            if mask[y * cols + x] { run += 1 }
            sum[(y + 1) * (cols + 1) + x + 1] = sum[y * (cols + 1) + x + 1] + run
        }
    }
    func at(_ x: Int, _ y: Int) -> Int { sum[min(y, rows) * (cols + 1) + min(x, cols)] }
    var y = 0
    while y < rows {
        var x = 0
        while x < cols {
            if at(x + tile, y + tile) - at(x, y + tile) - at(x + tile, y) + at(x, y) >= need { return true }
            x += step
        }
        y += step
    }
    return false
}

func selftest() -> Never {
    let cols = 80, rows = 50
    func mask(_ cells: [(Int, Int)]) -> [Bool] {
        var m = [Bool](repeating: false, count: cols * rows)
        for (x, y) in cells { m[y * cols + x] = true }
        return m
    }
    var glyph: [(Int, Int)] = []            // 글자 하나: 4×4칸(16칸), 창 경계(x 6~9, y 6~9)에 걸침
    for y in 6..<10 { for x in 6..<10 { glyph.append((x, y)) } }
    let caret = (20..<24).map { (40, $0) }  // 1픽셀 캐럿: 세로 4칸
    var scattered: [(Int, Int)] = []        // 흩어진 잡음 12칸: 창 하나에 몰리지 않음
    for i in 0..<12 { scattered.append((i * 6 % cols, i * 4 % rows)) }
    let checks: [(String, Bool, Bool)] = [
        ("글자 하나", localChange(mask(glyph), cols: cols, rows: rows), true),
        ("캐럿 깜박임", localChange(mask(caret), cols: cols, rows: rows), false),
        ("흩어진 잡음", localChange(mask(scattered), cols: cols, rows: rows), false),
        ("변화 없음", localChange(mask([]), cols: cols, rows: rows), false),
        ("오른쪽 아래 가장자리", localChange(mask((76..<80).flatMap { x in (46..<50).map { (x, $0) } }), cols: cols, rows: rows), true),
    ]
    var bad = 0
    for (name, got, want) in checks where got != want { print("FAIL \(name): \(got)"); bad += 1 }
    print(bad == 0 ? "selftest ok \(checks.count)" : "selftest failed \(bad)")
    exit(bad == 0 ? 0 : 1)
}

final class Sink: NSObject, SCStreamOutput, SCStreamDelegate {
    let ci = CIContext()
    var seq = 0
    var last: [UInt8] = []

    /// 녹색 채널을 4픽셀 간격으로 뽑아, 직전에 보낸 프레임과 다른 화소가 0.1% 이상이면 true.
    func changed(_ pixels: CVPixelBuffer) -> Bool {
        CVPixelBufferLockBaseAddress(pixels, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(pixels, .readOnly) }
        guard let base = CVPixelBufferGetBaseAddress(pixels)?.assumingMemoryBound(to: UInt8.self) else { return true }
        let width = CVPixelBufferGetWidth(pixels), height = CVPixelBufferGetHeight(pixels)
        let row = CVPixelBufferGetBytesPerRow(pixels)
        var cur = [UInt8]()
        cur.reserveCapacity((width / 4 + 1) * (height / 4 + 1))
        let cols = (width + 3) / 4, rows = (height + 3) / 4
        for y in stride(from: 0, to: height, by: 4) {
            for x in stride(from: 0, to: width, by: 4) { cur.append(base[y * row + x * 4 + 1]) }
        }
        if cur.count == last.count {
            var n = 0
            var mask = [Bool](repeating: false, count: cur.count)
            for i in 0..<cur.count where abs(Int(cur[i]) - Int(last[i])) > 18 { n += 1; mask[i] = true }
            if Double(n) < Double(cur.count) * 0.001
                && !(localRule && n >= tileCells && localChange(mask, cols: cols, rows: rows)) { return false }
        }
        last = cur
        return true
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sb: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen,
              let info = (CMSampleBufferGetSampleAttachmentsArray(sb, createIfNecessary: false)
                  as? [[SCStreamFrameInfo: Any]])?.first,
              let raw = info[.status] as? Int, SCFrameStatus(rawValue: raw) == .complete,
              let pixels = sb.imageBuffer, changed(pixels) else { return }
        let image = CIImage(cvImageBuffer: pixels)
        guard let jpeg = ci.jpegRepresentation(
            of: image, colorSpace: CGColorSpace(name: CGColorSpace.sRGB)!,
            options: [kCGImageDestinationLossyCompressionQuality as CIImageRepresentationOption: 0.6]) else { return }
        let dirty = (info[.dirtyRects] as? [Any] ?? []).compactMap { item -> [Double]? in
            guard let r = CGRect(dictionaryRepresentation: item as! CFDictionary) else { return nil }
            return [r.minX, r.minY, r.width, r.height]
        }
        seq += 1
        let head: [String: Any] = ["seq": seq, "t": Date().timeIntervalSince1970 * 1000, "len": jpeg.count,
                                   "w": Int(image.extent.width), "h": Int(image.extent.height), "dirty": dirty]
        var out = try! JSONSerialization.data(withJSONObject: head)
        out.append(0x0A)
        out.append(jpeg)
        do { try FileHandle.standardOutput.write(contentsOf: out) } catch { exit(0) }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) { die("stream stopped: \(error)") }
}

let args = CommandLine.arguments
if args.count >= 2 && args[1] == "--selftest" { selftest() }
guard args.count >= 2, let windowID = UInt32(args[1]) else { die("usage: fast_device_use_stream <windowID> [maxWidth]") }
let maxWidth = args.count > 2 ? Double(args[2]) ?? 1280 : 1280
signal(SIGPIPE, SIG_IGN)

let sink = Sink()
var running: SCStream?

Task {
    do {
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
        guard let window = content.windows.first(where: { $0.windowID == windowID }) else { die("window not found") }
        let filter = SCContentFilter(desktopIndependentWindow: window)
        let cfg = SCStreamConfiguration()
        let scale = min(Double(filter.pointPixelScale), maxWidth / Double(window.frame.width))
        cfg.width = max(2, Int(Double(window.frame.width) * scale))
        cfg.height = max(2, Int(Double(window.frame.height) * scale))
        cfg.minimumFrameInterval = CMTime(value: 1, timescale: 30)
        cfg.showsCursor = false
        cfg.queueDepth = 3
        cfg.pixelFormat = kCVPixelFormatType_32BGRA
        let stream = SCStream(filter: filter, configuration: cfg, delegate: sink)
        try stream.addStreamOutput(sink, type: .screen, sampleHandlerQueue: DispatchQueue(label: "fast-device-use.frames"))
        try await stream.startCapture()
        running = stream
    } catch { die("\(error)") }
}

DispatchQueue.global().async {
    while readLine() != nil {}
    exit(0)
}
dispatchMain()
