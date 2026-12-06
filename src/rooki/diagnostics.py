"""Local preflight checks for Rooki's optional streamer integrations.

This module never prints credential values and never makes network requests.
Run with: python -m rooki.diagnostics
"""
from __future__ import annotations

import argparse
import importlib.util
import os
from dataclasses import dataclass
from pathlib import Path
import sys


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str
    required: bool = False


def _module_check(name: str, *, required: bool) -> Check:
    try:
        available = importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        available = False
    return Check(
        name,
        "OK" if available else ("FAIL" if required else "OPTIONAL"),
        "installed" if available else "not installed",
        required,
    )


def run_checks(*, voice_model: str | Path | None = None,
               piece_samples: str | Path = "data/piece_samples.json",
               stockfish_path: str | Path | None = None) -> list[Check]:
    """Inspect local readiness without exposing secrets or touching the network."""
    checks = [
        _module_check("chess", required=True),
        _module_check("cv2", required=True),
        _module_check("numpy", required=True),
    ]

    if sys.platform == "win32":
        checks.extend([
            _module_check("windows_capture", required=False),
            _module_check("pyautogui", required=False),
        ])

    engine = stockfish_path or os.environ.get("STOCKFISH_PATH")
    if engine:
        engine_path = Path(engine).expanduser()
        if not engine_path.is_file():
            checks.append(Check("Stockfish", "WARN", "configured path does not exist"))
        else:
            engine_process = None
            try:
                import chess.engine

                engine_process = chess.engine.SimpleEngine.popen_uci(
                    str(engine_path), timeout=5.0
                )
                engine_process.ping()
                engine_name = engine_process.id.get("name", "UCI engine")
                checks.append(Check(
                    "Stockfish", "OK", f"UCI handshake passed ({engine_name})"
                ))
            except Exception as exc:
                checks.append(Check(
                    "Stockfish", "WARN",
                    f"executable found but UCI startup failed ({type(exc).__name__})",
                ))
            finally:
                if engine_process is not None:
                    try:
                        engine_process.quit()
                    except Exception:
                        pass
    else:
        checks.append(Check("Stockfish", "OPTIONAL", "not configured; post-game engine review unavailable"))

    token_present = bool(os.environ.get("LICHESS_BOT_TOKEN", "").strip())
    checks.append(Check(
        "Lichess bot token",
        "OK" if token_present else "OPTIONAL",
        "configured (value hidden)" if token_present else "not configured",
    ))

    twitch_values = [
        os.environ.get("TWITCH_CLIENT_ID", "").strip(),
        os.environ.get("TWITCH_ACCESS_TOKEN", "").strip(),
        os.environ.get("TWITCH_CHANNEL", "").strip(),
    ]
    if all(twitch_values):
        twitch_status, twitch_detail = "OK", "all required settings present (values hidden)"
    elif any(twitch_values):
        twitch_status, twitch_detail = "WARN", "partial configuration; set client ID, access token, and channel"
    else:
        twitch_status, twitch_detail = "OPTIONAL", "not configured"
    checks.append(Check("Twitch chat", twitch_status, twitch_detail))

    model = voice_model or os.environ.get("ROOKI_VOSK_MODEL")
    if model:
        model_path = Path(model).expanduser()
        valid = model_path.is_dir()
        checks.append(Check(
            "Vosk voice model",
            "OK" if valid else "WARN",
            "model folder found" if valid else "configured model folder does not exist",
        ))
    else:
        checks.append(Check("Vosk voice model", "OPTIONAL", "not configured; voice control unavailable"))

    samples = Path(piece_samples).expanduser()
    checks.append(Check(
        "Piece calibration",
        "OK" if samples.is_file() else "OPTIONAL",
        "calibration file found" if samples.is_file() else "not found; desktop recognition needs calibration",
    ))

    data_dir = Path("data")
    writable = data_dir.is_dir() and os.access(data_dir, os.W_OK)
    checks.append(Check(
        "Data directory",
        "OK" if writable else "WARN",
        "data/ exists and is writable" if writable else "create data/ and ensure it is writable for archives",
    ))
    return checks


def main() -> None:
    from .config import load_env_file

    load_env_file()
    parser = argparse.ArgumentParser(description="Check local Rooki dependencies and integration setup.")
    parser.add_argument("--voice-model", help="Optional path to an extracted Vosk model folder.")
    parser.add_argument("--piece-samples", default="data/piece_samples.json")
    parser.add_argument("--stockfish", help="Optional Stockfish executable path.")
    args = parser.parse_args()

    checks = run_checks(
        voice_model=args.voice_model,
        piece_samples=args.piece_samples,
        stockfish_path=args.stockfish,
    )
    print("Rooki preflight")
    print("=" * 56)
    for check in checks:
        print(f"[{check.status:8}] {check.name}: {check.detail}")
    failures = [check for check in checks if check.required and check.status == "FAIL"]
    warnings = [check for check in checks if check.status == "WARN"]
    print("-" * 56)
    print(f"{len(checks)} checks | {len(failures)} required failures | {len(warnings)} warnings")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
