"""Linux 실기 확인: GTK 입력 창(zenity)에 한글을 넣고 Enter 를 눌러, 창이 돌려준 글자를 비교한다."""
import subprocess
import time

from smoke import find_window

from fast_computer_use import engine

TEXT = "Hello, 안녕 123!"


def main() -> None:
    app = subprocess.Popen(["zenity", "--entry", "--title=fast-computer-use gtk", "--text=input", "--width=400", "--height=300"],
                           stdout=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        device = find_window("fast-computer-use gtk")
        time.sleep(1)
        engine.type_text(device, TEXT)
        engine.key(device, "return")
        got = app.communicate(timeout=10)[0].strip()
    finally:
        app.kill()
    print({"expected": TEXT, "got": got})
    raise SystemExit(0 if got == TEXT else 1)


if __name__ == "__main__":
    main()
