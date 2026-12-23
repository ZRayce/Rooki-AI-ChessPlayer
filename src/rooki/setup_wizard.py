"""Guided one-command setup wizard for Rooki.exe."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil

from .diagnostics import run_checks
from .performance import apply_performance_preset, detect_hardware
from .settings import (
    RookiSettings,
    discover_sample_profiles,
    discover_stockfish,
    discover_vosk_model,
    write_env_updates,
)
from .stream_smoke import run_smoke


def run_setup(*, interactive: bool = True) -> RookiSettings:
    """Create local folders, .env, settings.json, auto-detect engines/models, and run checks."""
    print("============================================================")
    print("  ROOKI.exe  —  Guided First-Time Setup")
    print("============================================================")

    for folder in (Path("data"), Path("data/games"), Path("logs")):
        folder.mkdir(parents=True, exist_ok=True)

    env_path = Path(".env")
    example_path = Path(".env.example")
    if not env_path.exists() and example_path.exists():
        shutil.copyfile(example_path, env_path)
        print("[OK] Created .env from .env.example (local only; ignored by Git).")

    settings = RookiSettings.load()
    hw = detect_hardware()
    preset = apply_performance_preset(settings, "auto", hw=hw)
    sf = discover_stockfish(settings.stockfish_path or None)
    vosk = discover_vosk_model(settings.vosk_model_path or None)
    profiles = discover_sample_profiles()

    print(f"[INFO] Hardware detected  : {hw.summary} -> {preset.label}")
    print(f"[INFO] Stockfish detected : {sf if sf else 'Not found yet (optional; local strategy works without it)'}")
    print(f"[INFO] Vosk model detected: {vosk if vosk else 'Not found yet (optional; needed only for voice commands)'}")
    print(f"[INFO] Piece profiles     : {len(profiles)} found")

    if interactive:
        if not sf:
            raw_sf = input(
                "Enter path to Stockfish .exe (or press Enter to skip for now): "
            ).strip().strip('"')
            if raw_sf and Path(raw_sf).is_file():
                sf = Path(raw_sf)
        if not vosk:
            raw_vosk = input(
                "Enter path to extracted Vosk model folder (or press Enter to skip): "
            ).strip().strip('"')
            if raw_vosk and Path(raw_vosk).is_dir():
                vosk = Path(raw_vosk)

    if sf:
        settings.stockfish_path = str(sf)
    if vosk:
        settings.vosk_model_path = str(vosk)
    if profiles and not settings.samples_paths:
        settings.samples_paths = [str(profiles[0])]

    settings.save()
    env_updates: dict[str, str] = {}
    if settings.stockfish_path:
        env_updates["STOCKFISH_PATH"] = settings.stockfish_path
    if settings.vosk_model_path:
        env_updates["ROOKI_VOSK_MODEL"] = settings.vosk_model_path
    if env_updates:
        write_env_updates(env_updates)

    print("\n--- Preflight Checks ---")
    checks = run_checks(
        voice_model=settings.vosk_model_path or None,
        stockfish_path=settings.stockfish_path or None,
    )
    for c in checks:
        print(f"  [{c.status:8}] {c.name}: {c.detail}")

    print("\n--- Offline Pipeline Smoke Test ---")
    smoke = run_smoke()
    for name, status in smoke.items():
        print(f"  {name:20} {status}")

    print("\nSetup complete! Launch Rooki anytime with:")
    print("  • Double-click Launch_Rooki.bat  (or run: rooki)")
    print("  • Instant Built-in Practice Board: rooki-play")
    print("  • Live Screen Vision Companion   : rooki-vision")
    return settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Guided setup wizard for Rooki.exe")
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Auto-detect available local tools without prompting.",
    )
    args = parser.parse_args()
    run_setup(interactive=not args.non_interactive)


if __name__ == "__main__":
    main()
