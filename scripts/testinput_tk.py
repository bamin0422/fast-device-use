"""Windows·Linux 용 시험 창(Tk). 버튼을 누르면 'clicked', 입력하면 'text <내용>' 을 출력한다."""
import sys
import tkinter as tk

sys.stdout.reconfigure(encoding="utf-8")
root = tk.Tk()
root.title("tapfar testinput")
root.geometry("600x400+80+80")
tk.Button(root, text="Click", command=lambda: print("clicked", flush=True)).place(x=200, y=80, width=200, height=60)
value = tk.StringVar()
value.trace_add("write", lambda *_: print(f"text {value.get()}", flush=True))
tk.Entry(root, textvariable=value).place(x=150, y=260, width=300, height=40)
root.bind_all("<KeyPress>", lambda e: print(f"key {e.keycode} {e.keysym_num:#x} {e.keysym!r} {e.char!r}", flush=True))
print("ready", flush=True)
root.after(120_000, root.destroy)  # 시험이 중간에 죽어도 창이 남지 않게
root.mainloop()
