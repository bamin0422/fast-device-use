// fast-computer-use-stt: WAV 파일을 macOS 기기 내 음성 인식으로 글자로 바꾼다.
// 사용: fast-computer-use-stt <file.wav> [locale]   |  fast-computer-use-stt --status
import Foundation
import Speech

// --out <path> 가 있으면 결과 JSON 을 그 파일에 쓴다(open 으로 띄울 때 stdout 이 없으므로).
var argv = CommandLine.arguments
var outPath: String? = nil
if let i = argv.firstIndex(of: "--out"), i + 1 < argv.count { outPath = argv[i + 1]; argv.removeSubrange(i...(i + 1)) }
func out(_ d: [String: Any]) {
  let j = try! JSONSerialization.data(withJSONObject: d)
  if let p = outPath { try? j.write(to: URL(fileURLWithPath: p)) }
  else { FileHandle.standardOutput.write(j); FileHandle.standardOutput.write("\n".data(using: .utf8)!) }
}
let args = argv
func statusName(_ s: SFSpeechRecognizerAuthorizationStatus) -> String {
  switch s { case .authorized: return "authorized"; case .denied: return "denied"
  case .restricted: return "restricted"; default: return "not_determined" }
}
if args.count >= 2 && args[1] == "--status" {
  out(["auth": statusName(SFSpeechRecognizer.authorizationStatus())]); exit(0)
}
if args.count >= 2 && args[1] == "--request" {
  let sem = DispatchSemaphore(value: 0)
  SFSpeechRecognizer.requestAuthorization { _ in sem.signal() }
  _ = sem.wait(timeout: .now() + 3000)
  out(["auth": statusName(SFSpeechRecognizer.authorizationStatus())]); exit(0)
}
guard args.count >= 2 else { out(["error": "usage"]); exit(2) }
let locale = args.count >= 3 ? args[2] : "ko-KR"
guard SFSpeechRecognizer.authorizationStatus() == .authorized else {
  out(["error": "not_authorized", "auth": statusName(SFSpeechRecognizer.authorizationStatus())]); exit(3)
}
guard let rec = SFSpeechRecognizer(locale: Locale(identifier: locale)), rec.isAvailable else {
  out(["error": "recognizer_unavailable"]); exit(4)
}
let req = SFSpeechURLRecognitionRequest(url: URL(fileURLWithPath: args[1]))
let onDevice = rec.supportsOnDeviceRecognition
req.requiresOnDeviceRecognition = onDevice   // 기기 안에서만 처리 (지원 시 강제)
req.shouldReportPartialResults = false
let t0 = Date()
var done = false
rec.recognitionTask(with: req) { result, error in
  if let r = result, r.isFinal {
    out(["text": r.bestTranscription.formattedString, "on_device": onDevice, "ms": Int(Date().timeIntervalSince(t0) * 1000)])
    done = true; exit(0)
  }
  if let e = error { out(["error": e.localizedDescription, "on_device": onDevice]); done = true; exit(5) }
}
let deadline = Date().addingTimeInterval(30)
while !done && Date() < deadline { RunLoop.main.run(until: Date().addingTimeInterval(0.05)) }
out(["error": "timeout"]); exit(6)
