"""단독 실행 파일과 `python -m fast_device_use` 의 진입점.

  fast-device-use [serve|devices] [--port N]   HTTP 서버 · 기기 목록
  fast-device-use mcp                          MCP 서버(stdio)
  fast-device-use run <scenario.yaml>          시나리오 실행 · status · stop · resume
  fast-device-use voice <listen|status|say>    음성(macOS)
  fast-device-use update [--check]             새 버전 받기 · 확인만
  fast-device-use ios <devices|setup|teams|build|start|stop|check>   케이블 iPhone·시뮬레이터(WDA) 준비
"""
from __future__ import annotations

import importlib
import sys

from fast_device_use import __version__

SUBCOMMANDS = {"mcp": "server", "run": "cli", "voice": "voice", "overlay": "overlay", "update": "update",
               "ios": "ios_setup", "ios_setup": "ios_setup"}


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return
    if args[:1] == ["--version"]:
        print(__version__)
        return
    from fast_device_use import update
    update.startup(args)  # 설치한 실행 파일이면 이 버전 폴더를 쓰고 있다고 표시한다
    name = SUBCOMMANDS.get(args[0]) if args else None
    sys.argv = [f"fast-device-use {args[0]}" if name else "fast-device-use", *(args[1:] if name else args)]
    importlib.import_module(f"fast_device_use.{name or 'web'}").main()


if __name__ == "__main__":
    main()
