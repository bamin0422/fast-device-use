"""Windows·Linux 용 시험 창(Tk). 버튼을 누르면 'clicked', 입력하면 'text <내용>',
Return 키는 'key Return', 휠은 'scroll up|down' 을 출력한다."""
import sys
import tkinter as tk

sys.stdout.reconfigure(encoding="utf-8")
root = tk.Tk()
root.title("fast-device-use testinput")
root.geometry("600x400+80+80")
tk.Button(root, text="Click", command=lambda: print("clicked", flush=True)).place(x=200, y=80, width=200, height=60)
value = tk.StringVar()
value.trace_add("write", lambda *_: print(f"text {value.get()}", flush=True))
entry = tk.Entry(root, textvariable=value)
entry.place(x=150, y=260, width=300, height=40)
entry.bind("<Return>", lambda _: print("key Return", flush=True))
# X11 은 휠을 버튼 4·5 로, Windows 는 MouseWheel 로 보낸다
root.bind_all("<Button-4>", lambda _: print("scroll up", flush=True))
root.bind_all("<Button-5>", lambda _: print("scroll down", flush=True))
root.bind_all("<MouseWheel>", lambda e: print("scroll", "up" if e.delta > 0 else "down", flush=True))
print("ready", flush=True)
root.after(120_000, root.destroy)  # 시험이 중간에 죽어도 창이 남지 않게
root.mainloop()
