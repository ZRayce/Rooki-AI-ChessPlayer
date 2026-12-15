"""Top-level CLI dispatcher for `python -m rooki`."""
from __future__ import annotations

import argparse
import sys


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    parser = argparse.ArgumentParser(
        prog="rooki",
        description="Rooki.exe — AI Chess Streamer",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--play", action="store_true", help="Launch built-in local Practice Chessboard vs Rooki")
    group.add_argument("--vision-target", action="store_true", help="Launch built-in Practice Board in Vision Target mode")
    group.add_argument("--cli", action="store_true", help="Play in console/terminal mode")
    group.add_argument("--setup", action="store_true", help="Run the guided setup wizard")
    group.add_argument("--check", action="store_true", help="Run local preflight diagnostics")
    group.add_argument("--smoke", action="store_true", help="Run offline end-to-end smoke test")
    args = parser.parse_args()

    if args.play:
        from .practice_board import PracticeBoardApp
        PracticeBoardApp().run()
    elif args.vision_target:
        from .practice_board import PracticeBoardApp
        PracticeBoardApp(vision_target_only=True).run()
    elif args.cli:
        from .game import main as cli_main
        cli_main()
    elif args.setup:
        from .setup_wizard import run_setup
        run_setup(interactive=True)
    elif args.check:
        from .diagnostics import main as diag_main
        sys.argv = [sys.argv[0]]
        diag_main()
    elif args.smoke:
        from .stream_smoke import main as smoke_main
        smoke_main()
    else:
        from .app import main as app_main
        app_main()


if __name__ == "__main__":
    main()
