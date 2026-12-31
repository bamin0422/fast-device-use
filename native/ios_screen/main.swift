// 케이블로 연결한 iPhone 의 화면을 받는 도우미(QuickTime 과 같은 CoreMediaIO·AVFoundation 경로).
// LaunchServices(open)로 띄워야 권한 창에 이 앱 이름이 나오고 권한도 이 앱에 붙는다.
//   open -W -n FastDeviceUseiPhoneScreen.app --args --status --out <json>
//   open -W -n FastDeviceUseiPhoneScreen.app --args --request --out <json>
//   open -n FastDeviceUseiPhoneScreen.app --args --capture --udid <UDID> --socket <경로> [--max-dim 1280]
// --capture: UDID 가 같은 iPhone 화면 장치(.muxed)만 연다. Mac 내장·연속성·외장 카메라는 열지 않으며, 없으면 바로 끝낸다.
//   소리는 받지 않는다(영상 출력만 붙인다). 화면이 바뀐 프레임만 JPEG 으로 보내고, 1초마다 len 0 인 줄로 살아 있음을 알린다.
//   소켓 형식: 프레임마다 JSON 한 줄 {"seq","t","w","h","len"} 다음에 JPEG len 바이트(fast_device_use_stream 과 같다).
//   소켓이 닫히면 끝난다.
import AVFoundation
import CoreImage
import CoreMediaIO
import Foundation

func statusName(_ s: AVAuthorizationStatus) -> String {
    switch s {
    case .authorized: return "authorized"
    case .denied: return "denied"
    case .restricted: return "restricted"
    case .notDetermined: return "notDetermined"
    @unknown default: return "unknown"
    }
}

func write(_ obj: [String: Any], to path: String?) {
    let data = (try? JSONSerialization.data(withJSONObject: obj, options: [])) ?? Data("{}".utf8)
    if let path = path {
        try? data.write(to: URL(fileURLWithPath: path), options: .atomic)
    } else {
        FileHandle.standardOutput.write(data)
        FileHandle.standardOutput.write(Data("\n".utf8))
    }
}

let args = CommandLine.arguments
var out: String? = nil
if let i = args.firstIndex(of: "--out"), i + 1 < args.count { out = args[i + 1] }

if args.contains("--request") {
    let before = AVCaptureDevice.authorizationStatus(for: .video)
    if before != .notDetermined {  // 이미 정해졌으면 다시 묻지 않는다
        write(["mode": "request", "asked": false, "status": statusName(before)], to: out)
        exit(0)
    }
    let done = DispatchSemaphore(value: 0)
    AVCaptureDevice.requestAccess(for: .video) { _ in done.signal() }
    // 사람이 답할 때까지 기다린다(10분 상한). 메인 런루프를 돌려야 창이 뜬다.
    let deadline = Date().addingTimeInterval(600)
    while done.wait(timeout: .now()) == .timedOut && Date() < deadline {
        RunLoop.main.run(until: Date().addingTimeInterval(0.1))
    }
    write(["mode": "request", "asked": true,
           "status": statusName(AVCaptureDevice.authorizationStatus(for: .video))], to: out)
    exit(0)
}

func arg(_ name: String) -> String? {
    if let i = args.firstIndex(of: name), i + 1 < args.count { return args[i + 1] }
    return nil
}

func fail(_ msg: String) -> Never {
    if let path = out { write(["mode": "capture", "error": msg], to: path) }
    FileHandle.standardError.write(Data((msg + "\n").utf8))
    exit(2)
}

final class Sink: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate {
    let ci: CIContext
    let fd: Int32
    let maxDim: Double
    // --exact: 부른 쪽이 정한 크기(--width/--height)로 Lanczos 축소하고 색 관리를 끈다. 단발 캡처(WDA PNG → PIL)는
    // 색 프로필을 보지 않고 값을 그대로 쓰므로, 같은 화면이면 같은 값이 나오게 여기서도 변환하지 않는다.
    let exact: (w: Double, h: Double)?
    var seq = 0
    var last: [UInt8] = []
    var told = false
    let lock = NSLock()

    init(fd: Int32, maxDim: Double, exact: (w: Double, h: Double)?) {
        self.fd = fd; self.maxDim = maxDim; self.exact = exact
        ci = exact == nil ? CIContext() : CIContext(options: [.workingColorSpace: NSNull(), .outputColorSpace: NSNull()])
    }

    /// 첫 프레임의 원본 크기와 색 표시. 화면 내용은 담지 않는다.
    func info(_ pixels: CVPixelBuffer) -> [String: Any] {
        var out: [String: Any] = ["src_w": CVPixelBufferGetWidth(pixels), "src_h": CVPixelBufferGetHeight(pixels),
                                  "exact": exact != nil]
        for key in [kCVImageBufferColorPrimariesKey, kCVImageBufferTransferFunctionKey, kCVImageBufferYCbCrMatrixKey] {
            if let v = CVBufferCopyAttachment(pixels, key, nil) { out[key as String] = "\(v)" }
        }
        return out
    }

    func send(_ head: [String: Any], _ body: Data) {
        var data = try! JSONSerialization.data(withJSONObject: head)
        data.append(0x0A)
        data.append(body)
        lock.lock(); defer { lock.unlock() }
        data.withUnsafeBytes { (p: UnsafeRawBufferPointer) in
            var off = 0
            while off < p.count {
                let n = Darwin.write(fd, p.baseAddress! + off, p.count - off)
                if n <= 0 { exit(0) }  // 받는 쪽이 닫았다
                off += n
            }
        }
    }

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

    func captureOutput(_ output: AVCaptureOutput, didOutput sb: CMSampleBuffer, from connection: AVCaptureConnection) {
        guard let pixels = sb.imageBuffer else { return }
        if !told {
            told = true
            send(["info": info(pixels), "t": Date().timeIntervalSince1970 * 1000, "len": 0], Data())
        }
        guard changed(pixels) else { return }
        var image = CIImage(cvImageBuffer: pixels)
        if let e = exact {
            let w = e.w, h = e.h
            let f = CIFilter(name: "CILanczosScaleTransform")!
            f.setValue(image, forKey: kCIInputImageKey)
            f.setValue(h / image.extent.height, forKey: kCIInputScaleKey)
            f.setValue((w / image.extent.width) / (h / image.extent.height), forKey: kCIInputAspectRatioKey)
            image = f.outputImage!.cropped(to: CGRect(x: 0, y: 0, width: w, height: h))
        } else {
            let big = max(image.extent.width, image.extent.height)
            if big > maxDim {
                let r = maxDim / big
                image = image.transformed(by: CGAffineTransform(scaleX: r, y: r))
            }
        }
        guard let jpeg = ci.jpegRepresentation(
            of: image, colorSpace: exact == nil ? CGColorSpace(name: CGColorSpace.sRGB)! : CGColorSpaceCreateDeviceRGB(),
            options: [kCGImageDestinationLossyCompressionQuality as CIImageRepresentationOption: 0.8]) else { return }
        seq += 1
        send(["seq": seq, "t": Date().timeIntervalSince1970 * 1000, "len": jpeg.count,
              "w": Int(image.extent.width.rounded()), "h": Int(image.extent.height.rounded())], jpeg)
    }
}

func capture() -> Never {
    guard AVCaptureDevice.authorizationStatus(for: .video) == .authorized else { fail("camera permission: not authorized") }
    guard let udid = arg("--udid"), let path = arg("--socket") else { fail("usage: --capture --udid <UDID> --socket <path>") }
    let maxDim = Double(arg("--max-dim") ?? "1280") ?? 1280
    let want = udid.replacingOccurrences(of: "-", with: "").lowercased()

    // iPhone 화면 장치는 이 속성을 켜야 목록에 나온다(QuickTime 과 같은 방식).
    var prop = CMIOObjectPropertyAddress(mSelector: CMIOObjectPropertySelector(kCMIOHardwarePropertyAllowScreenCaptureDevices),
                                         mScope: CMIOObjectPropertyScope(kCMIOObjectPropertyScopeGlobal),
                                         mElement: CMIOObjectPropertyElement(kCMIOObjectPropertyElementMain))
    var allow: UInt32 = 1
    CMIOObjectSetPropertyData(CMIOObjectID(kCMIOObjectSystemObject), &prop, 0, nil, UInt32(MemoryLayout<UInt32>.size), &allow)

    var device: AVCaptureDevice? = nil
    let deadline = Date().addingTimeInterval(8)
    while device == nil && Date() < deadline {
        let found = AVCaptureDevice.DiscoverySession(deviceTypes: [.external], mediaType: .muxed, position: .unspecified).devices
        // UDID 가 같은 장치만 쓴다. 이름·종류로 고르지 않는다(다른 카메라를 열지 않게).
        device = found.first { $0.uniqueID.replacingOccurrences(of: "-", with: "").lowercased() == want }
        // 실기(iPhone XS Max, iOS 18.7)에서 uniqueID 는 UDID 와 관계없는 UUID 였고 프로세스를 띄울 때마다 바뀌었다.
        // 부른 쪽이 케이블 iPhone 이 한 대뿐임을 확인하고 --single 을 주면, iPhone 화면 장치(modelID "iOS Device")가
        // 정확히 하나일 때만 그것을 쓴다. Mac 내장·연속성·외장 카메라는 modelID 가 달라 고르지 않는다.
        if device == nil && CommandLine.arguments.contains("--single") {
            let ios = found.filter { $0.modelID == "iOS Device" }
            if ios.count == 1 { device = ios[0] }
        }
        if device == nil { RunLoop.main.run(until: Date().addingTimeInterval(0.2)) }
    }
    guard let dev = device else { fail("iPhone screen device not found") }

    let fd = socket(AF_UNIX, SOCK_STREAM, 0)
    var addr = sockaddr_un()
    addr.sun_family = sa_family_t(AF_UNIX)
    let bytes = Array(path.utf8)
    guard bytes.count < MemoryLayout.size(ofValue: addr.sun_path) else { fail("socket path too long") }
    withUnsafeMutableBytes(of: &addr.sun_path) { p in
        for (i, b) in bytes.enumerated() { p[i] = b }
    }
    let ok = withUnsafePointer(to: &addr) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { connect(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size)) }
    }
    guard ok == 0 else { fail("socket connect failed") }
    signal(SIGPIPE, SIG_IGN)

    let session = AVCaptureSession()
    guard let input = try? AVCaptureDeviceInput(device: dev), session.canAddInput(input) else { fail("cannot open iPhone screen device") }
    session.addInput(input)
    let output = AVCaptureVideoDataOutput()
    output.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
    output.alwaysDiscardsLateVideoFrames = true
    var exact: (w: Double, h: Double)? = nil
    if args.contains("--exact"), let w = Double(arg("--width") ?? ""), let h = Double(arg("--height") ?? ""), w > 0, h > 0 {
        exact = (w, h)
    }
    let sink = Sink(fd: fd, maxDim: maxDim, exact: exact)
    output.setSampleBufferDelegate(sink, queue: DispatchQueue(label: "fast-device-use.iphone-screen"))
    guard session.canAddOutput(output) else { fail("cannot add video output") }
    session.addOutput(output)
    session.startRunning()
    sink.send(["hello": 1, "t": Date().timeIntervalSince1970 * 1000, "len": 0], Data())

    // 받는 쪽이 닫으면 끝낸다. 1초마다 살아 있음을 알린다(화면이 그대로면 프레임이 없으므로).
    DispatchQueue.global().async {
        var b = [UInt8](repeating: 0, count: 64)
        while read(fd, &b, 64) > 0 {}
        session.stopRunning()
        exit(0)
    }
    Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { _ in
        sink.send(["hb": 1, "t": Date().timeIntervalSince1970 * 1000, "len": 0], Data())
    }
    RunLoop.main.run()
    exit(0)
}

if args.contains("--capture") { capture() }

write(["mode": "status", "status": statusName(AVCaptureDevice.authorizationStatus(for: .video))], to: out)
