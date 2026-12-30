// fast_device_use_h264: 표준 입력의 H.264 Annex-B 흐름(adb exec-out screenrecord --output-format=h264 -)을
// VideoToolbox 로 풀어, 프레임마다 JSON 한 줄 {"seq","w","h","len"} 다음에 BGRA len 바이트를 표준 출력에 쓴다.
//   fast_device_use_h264 <width> <height>     # 출력 크기(인코딩 크기와 달라도 VideoToolbox 가 맞춘다)
// screenrecord 는 화면이 바뀔 때만 프레임을 보내고 프레임 하나를 한 번에 쓴다. 프레임 끝을 알리는 표지가 없으므로,
// 입력이 STALL_MS 동안 멈추면 받아 둔 마지막 NAL 을 끝난 것으로 보고 풀되, 그 화면은 붙잡아 둔다. 다음 입력이
// 새 프레임의 시작(시작 부호 + 첫 슬라이스 또는 매개변수 집합)이거나 STALL_MS 가 한 번 더 지나면 내보낸다.
// 다음 입력이 같은 NAL 이나 같은 프레임의 다음 슬라이스로 이어지면(반쯤 푼 것) 붙잡은 화면을 버리고 종료한다.
// 부른 쪽이 폴링으로 돌아간다.
// 프레임은 메모리에서만 다루고 파일에 쓰지 않는다. 입력이 닫히면 끝난다.
import CoreMedia
import Foundation
import VideoToolbox

let STALL_MS: Int32 = 8
let debug = ProcessInfo.processInfo.environment["FAST_DEVICE_USE_H264_DEBUG"] != nil

func note(_ msg: String) { FileHandle.standardError.write((msg + "\n").data(using: .utf8)!) }

func die(_ msg: String) -> Never {
    FileHandle.standardError.write((msg + "\n").data(using: .utf8)!)
    exit(2)
}

let args = CommandLine.arguments
guard args.count >= 3, let outW = Int(args[1]), let outH = Int(args[2]), outW > 1, outH > 1 else {
    die("usage: fast_device_use_h264 <width> <height>")
}
signal(SIGPIPE, SIG_IGN)

var sps: [UInt8] = [], pps: [UInt8] = []
var active: (sps: [UInt8], pps: [UInt8]) = ([], [])  // 지금 세션을 만든 매개변수 집합
var format: CMVideoFormatDescription?
var session: VTDecompressionSession?
var frame: [[UInt8]] = []  // 지금 프레임의 슬라이스 NAL(시작 부호 없이)
var seq = 0
var holding = false      // 멈춤 때 푼 화면을 바로 내보내지 않고 붙잡는 중
var held: Data?          // 붙잡아 둔 화면(머리 줄 + BGRA)

func write(_ out: Data) {
    do { try FileHandle.standardOutput.write(contentsOf: out) } catch { exit(0) }
}

func release() {
    if let h = held { write(h) }
    held = nil
}

func emit(_ pb: CVImageBuffer) {
    CVPixelBufferLockBaseAddress(pb, .readOnly)
    defer { CVPixelBufferUnlockBaseAddress(pb, .readOnly) }
    guard let base = CVPixelBufferGetBaseAddress(pb) else { return }
    let w = CVPixelBufferGetWidth(pb), h = CVPixelBufferGetHeight(pb), row = CVPixelBufferGetBytesPerRow(pb)
    seq += 1
    var out = Data("{\"seq\":\(seq),\"w\":\(w),\"h\":\(h),\"len\":\(w * h * 4)}\n".utf8)
    out.reserveCapacity(out.count + w * h * 4)
    for y in 0..<h { out.append(base.advanced(by: y * row).assumingMemoryBound(to: UInt8.self), count: w * 4) }
    if holding { held = out } else { write(out) }
}

func makeSession() {
    if let s = session { VTDecompressionSessionInvalidate(s) }
    session = nil
    format = nil
    var fmt: CMVideoFormatDescription?
    let status = sps.withUnsafeBufferPointer { sp in
        pps.withUnsafeBufferPointer { pp in
            CMVideoFormatDescriptionCreateFromH264ParameterSets(
                allocator: kCFAllocatorDefault, parameterSetCount: 2,
                parameterSetPointers: [sp.baseAddress!, pp.baseAddress!], parameterSetSizes: [sps.count, pps.count],
                nalUnitHeaderLength: 4, formatDescriptionOut: &fmt)
        }
    }
    guard status == noErr, let f = fmt else { die("bad parameter sets: \(status)") }
    let attrs: [CFString: Any] = [kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_32BGRA,
                                  kCVPixelBufferWidthKey: outW, kCVPixelBufferHeightKey: outH]
    var s: VTDecompressionSession?
    let st = VTDecompressionSessionCreate(allocator: kCFAllocatorDefault, formatDescription: f,
                                          decoderSpecification: nil, imageBufferAttributes: attrs as CFDictionary,
                                          outputCallback: nil, decompressionSessionOut: &s)
    guard st == noErr, s != nil else { die("decoder: \(st)") }
    format = f
    session = s
    active = (sps, pps)
}

func decodeFrame() {
    defer { frame.removeAll() }
    guard !frame.isEmpty, let s = session, let f = format else { return }
    var avcc = [UInt8]()
    for nal in frame {
        let n = UInt32(nal.count)
        avcc += [UInt8(n >> 24), UInt8((n >> 16) & 0xff), UInt8((n >> 8) & 0xff), UInt8(n & 0xff)]
        avcc += nal
    }
    var block: CMBlockBuffer?
    guard CMBlockBufferCreateWithMemoryBlock(allocator: kCFAllocatorDefault, memoryBlock: nil, blockLength: avcc.count,
                                             blockAllocator: kCFAllocatorDefault, customBlockSource: nil,
                                             offsetToData: 0, dataLength: avcc.count, flags: 0,
                                             blockBufferOut: &block) == noErr, let bb = block else { return }
    _ = avcc.withUnsafeBytes { CMBlockBufferReplaceDataBytes(with: $0.baseAddress!, blockBuffer: bb,
                                                             offsetIntoDestination: 0, dataLength: avcc.count) }
    var sample: CMSampleBuffer?
    var size = avcc.count
    guard CMSampleBufferCreateReady(allocator: kCFAllocatorDefault, dataBuffer: bb, formatDescription: f,
                                    sampleCount: 1, sampleTimingEntryCount: 0, sampleTimingArray: nil,
                                    sampleSizeEntryCount: 1, sampleSizeArray: &size,
                                    sampleBufferOut: &sample) == noErr, let sb = sample else { return }
    VTDecompressionSessionDecodeFrame(s, sampleBuffer: sb, flags: [], infoFlagsOut: nil) { status, _, image, _, _ in
        if status == noErr, let img = image { emit(img) } else if debug { note("decode status \(status)") }
    }
}

func handle(_ nal: [UInt8]) {
    guard let first = nal.first else { return }
    if debug { note("nal \(first & 0x1f) len \(nal.count)") }
    switch first & 0x1f {
    case 7, 8:
        decodeFrame()
        if first & 0x1f == 7 { sps = nal } else { pps = nal }
        if !sps.isEmpty && !pps.isEmpty && (active.sps != sps || active.pps != pps) { makeSession() }
    case 1, 5:
        // first_mb_in_slice 가 0 이면(ue(v) 의 첫 비트가 1) 새 프레임이 시작된다
        if nal.count > 1 && nal[1] & 0x80 != 0 { decodeFrame() }
        frame.append(nal)
    default:
        decodeFrame()  // SEI, AUD 등: 앞 프레임이 끝났다
    }
}

/// buf 에서 시작 부호(00 00 01, 앞에 00 이 하나 더 있을 수 있음)의 (위치, 길이)를 찾는다.
func startCodes(_ buf: [UInt8]) -> [(Int, Int)] {
    var out: [(Int, Int)] = []
    var i = 0
    let n = buf.count
    while i + 2 < n {
        if buf[i] == 0 && buf[i + 1] == 0 && buf[i + 2] == 1 {
            let at = (i > 0 && buf[i - 1] == 0) ? i - 1 : i
            out.append((at, i + 3 - at))
            i += 3
        } else {
            i += 1
        }
    }
    return out
}

var buf: [UInt8] = []
var chunk = [UInt8](repeating: 0, count: 1 << 20)
var flushed = false      // 멈춤 때 받아 둔 것을 끝난 것으로 보고 풀었다(다음 입력은 새 프레임이어야 한다)

/// 붙잡은 화면이 있을 때, 새로 온 바이트가 새 프레임으로 시작하는지 본다.
func startsNewFrame(_ b: ArraySlice<UInt8>) -> Bool {
    let a = Array(b.prefix(6))
    let off = a.starts(with: [0, 0, 0, 1]) ? 4 : (a.starts(with: [0, 0, 1]) ? 3 : -1)
    guard off > 0, a.count > off else { return false }
    let type = a[off] & 0x1f
    if type == 1 || type == 5 {
        guard a.count > off + 1 else { return false }
        return a[off + 1] & 0x80 != 0  // first_mb_in_slice == 0
    }
    return true  // SPS, PPS, SEI, AUD: 앞 프레임은 끝났다
}

while true {
    var pfd = pollfd(fd: 0, events: Int16(POLLIN), revents: 0)
    let r = poll(&pfd, 1, (!buf.isEmpty || !frame.isEmpty || held != nil) ? STALL_MS : -1)
    if r == 0 {
        if buf.isEmpty && frame.isEmpty {
            release()  // 한 번 더 멈춤: 붙잡은 화면은 온전한 프레임이다
            continue
        }
        flushed = true
        if debug { note("stall flush buf=\(buf.count) frame=\(frame.count)") }
        // 입력이 멈춤: 받아 둔 마지막 NAL 을 끝난 것으로 보고 풀되 화면은 붙잡는다
        if !buf.isEmpty {
            guard let sc = startCodes(buf).first, sc.0 == 0 else { die("stalled inside a start code; restart the stream") }
            holding = true
            handle(Array(buf[sc.1...]))
        }
        buf.removeAll(keepingCapacity: true)
        holding = true
        decodeFrame()
        holding = false
        continue
    }
    if r < 0 {
        if errno == EINTR { continue }
        die("poll: \(errno)")
    }
    let n = read(0, &chunk, chunk.count)
    if n <= 0 { break }
    if debug { note("read \(n) flushed=\(flushed) head=\(Array(chunk[0..<min(n, 6)]))") }
    if flushed {
        flushed = false
        if n >= 6 && !startsNewFrame(chunk[0..<n]) { die("frame split across reads; restart the stream") }
    }
    release()
    buf.append(contentsOf: chunk[0..<n])
    let codes = startCodes(buf)
    guard codes.count >= 2 else { continue }
    for k in 0..<(codes.count - 1) {
        let s = codes[k].0 + codes[k].1, e = codes[k + 1].0
        if e > s { handle(Array(buf[s..<e])) }
    }
    buf.removeSubrange(0..<codes[codes.count - 1].0)
}
if let sc = startCodes(buf).first, sc.0 == 0 { handle(Array(buf[sc.1...])) }
decodeFrame()
release()
