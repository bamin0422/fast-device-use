// 측정용 창: 1.5~2.5초마다 1.2초짜리 알림을 띄우고, 띄운 시각(ms)을 stdout 에 적는다. 사용자 화면의 다른 창은 건드리지 않는다.
import AppKit

setvbuf(stdout, nil, _IOLBF, 0)
let n = CommandLine.arguments.count > 1 ? Int(CommandLine.arguments[1]) ?? 20 : 20
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let win = NSWindow(contentRect: NSRect(x: 80, y: 80, width: 800, height: 500), styleMask: [.titled],
                   backing: .buffered, defer: false)
win.title = "fast-computer-use-bench"
win.backgroundColor = .white
let toast = NSTextField(labelWithString: "")
toast.frame = NSRect(x: 480, y: 400, width: 280, height: 50)
toast.font = .boldSystemFont(ofSize: 28)
toast.textColor = .white
toast.backgroundColor = .black
toast.drawsBackground = true
toast.isHidden = true
win.contentView!.addSubview(toast)
win.orderFrontRegardless()
print("ready \(win.windowNumber)")

var shown = 0
func cycle() {
    DispatchQueue.main.asyncAfter(deadline: .now() + .milliseconds(Int.random(in: 1500...2500))) {
        shown += 1
        toast.stringValue = " 알림 \(shown)"
        toast.isHidden = false
        CATransaction.flush()
        print("show \(Date().timeIntervalSince1970 * 1000)")
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) {
            toast.isHidden = true
            if shown < n { cycle() } else { print("done"); exit(0) }
        }
    }
}
DispatchQueue.main.asyncAfter(deadline: .now() + 3) { cycle() }
app.run()
