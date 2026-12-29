// 조작 확인용 창: 버튼 클릭과 입력란 값을 stdout 에 적는다(실제 클릭·입력이 들어왔는지 확인).
import AppKit

setvbuf(stdout, nil, _IOLBF, 0)
final class D: NSObject, NSTextFieldDelegate {
    @objc func tap() { print("clicked") }
    func controlTextDidChange(_ n: Notification) { print("text \((n.object as! NSTextField).stringValue)") }
}
let app = NSApplication.shared
app.setActivationPolicy(.regular)
let d = D()
let win = NSWindow(contentRect: NSRect(x: 100, y: 100, width: 600, height: 400), styleMask: [.titled],
                   backing: .buffered, defer: false)
win.title = "fast-computer-use-input"
let button = NSButton(title: "OK", target: d, action: #selector(D.tap))
button.frame = NSRect(x: 200, y: 250, width: 200, height: 80)
let field = NSTextField(frame: NSRect(x: 150, y: 100, width: 300, height: 40))
field.delegate = d
win.contentView!.addSubview(button)
win.contentView!.addSubview(field)
win.makeKeyAndOrderFront(nil)
app.activate(ignoringOtherApps: true)
print("ready \(win.windowNumber)")
DispatchQueue.main.asyncAfter(deadline: .now() + 60) { exit(0) }
app.run()
