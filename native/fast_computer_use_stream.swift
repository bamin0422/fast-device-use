// fast_computer_use_stream: 창 하나를 ScreenCaptureKit 스트림으로 받아, 화면이 바뀐 프레임만 내보낸다.
//   fast_computer_use_stream <windowID> [maxWidth]
// stdout: 프레임마다 JSON 한 줄 {"seq","t","w","h","len","dirty":[[x,y,w,h]...]} 다음에 JPEG len 바이트.
// 바뀐 것이 없으면 아무것도 쓰지 않는다. 창 캡처는 내용이 같아도 .complete 프레임과 창 전체 dirtyRects 를
// 보내는 것을 macOS 26 에서 확인해, 4픽셀 간격으로 뽑은 화소를 직전에 보낸 프레임과 직접 비교한다. stdin 이 닫히면 끝난다.
import CoreImage
import Foundation
import ScreenCaptureKit

func die(_ msg: String) -> Never {
    FileHandle.standardError.write((msg + "\n").data(using: .utf8)!)
    exit(1)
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
        for y in stride(from: 0, to: height, by: 4) {
            for x in stride(from: 0, to: width, by: 4) { cur.append(base[y * row + x * 4 + 1]) }
        }
        if cur.count == last.count {
            var n = 0
            for i in 0..<cur.count where abs(Int(cur[i]) - Int(last[i])) > 18 { n += 1 }
            if Double(n) < Double(cur.count) * 0.001 { return false }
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
guard args.count >= 2, let windowID = UInt32(args[1]) else { die("usage: fast_computer_use_stream <windowID> [maxWidth]") }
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
        try stream.addStreamOutput(sink, type: .screen, sampleHandlerQueue: DispatchQueue(label: "fast-computer-use.frames"))
        try await stream.startCapture()
        running = stream
    } catch { die("\(error)") }
}

DispatchQueue.global().async {
    while readLine() != nil {}
    exit(0)
}
dispatchMain()
