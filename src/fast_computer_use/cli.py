"""명령행: fast-computer-use-run <scenario.yaml> | status | stop | resume"""
from __future__ import annotations

import argparse
import json

from fast_computer_use import safety, scenario


def main() -> None:
    ap = argparse.ArgumentParser(prog="fast-computer-use-run")
    ap.add_argument("what", help="시나리오 YAML 경로, 또는 status / stop / resume")
    ap.add_argument("--no-record", action="store_true")
    ap.add_argument("--keep-open", action="store_true", help="띄운 시연 창을 닫지 않는다")
    a = ap.parse_args()
    if a.what == "stop":
        safety.request_stop("명령행"); print("중지했습니다")
    elif a.what == "resume":
        safety.clear_stop(); print("재개했습니다")
    elif a.what == "status":
        from fast_computer_use.server import status
        print(status())
    else:
        r = scenario.run(a.what, record=not a.no_record, keep_open=a.keep_open)
        print(json.dumps({k: r.get(k) for k in ("status", "passed", "failed", "avg_step_ms", "total_ms", "run_dir", "video")},
                         ensure_ascii=False, indent=2))
        safety.overlay_stop()


if __name__ == "__main__":
    main()
