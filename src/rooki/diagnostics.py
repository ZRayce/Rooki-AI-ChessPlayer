"""Local preflight checks for Rooki's core and optional streamer integrations.

This module never prints credential values and never makes network requests.
Run with: python -m rooki.diagnostics  (or: rooki-check)
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import importlib.util
import os
from pathlib import Path
import sys

from .settings import discover_sample_profiles, discover_stockfish, discover_vosk_model


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str
    required: bool = False


def _safe_is_file(path: Path | None) -> bool:
    if path is None:
        return False
    try:
        return path.is_file()
    except OSError:
        return False


def _safe_is_dir(path: Path | None) -> bool:
    if path is None:
        return False
    try:
        return path.is_dir()
    except OSError:
        return False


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


def run_checks(
    *,
    voice_model: str | Path | None = None,
    piece_samples: str | Path = "data/piece_samples.json",
    stockfish_path: str | Path | None = None,
) -> list[Check]:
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

    checks.extend([
        _module_check("pyttsx3", required=False),
        _module_check("edge_tts", required=False),
        _module_check("vosk", required=False),
        _module_check("sounddevice", required=False),
    ])

    avatar_dir = Path(__file__).resolve().parent / "assets" / "avatar"
    avatar_files = [
        avatar_dir / name
        for name in (
            "rooki_idle.png",
            "rooki_happy.png",
            "rooki_mouth_half.png",
            "rooki_smug.png",
            "rooki_smug_half.png",
            "rooki_smug_talk.png",
            "rooki_surprised.png",
            "rooki_blink.png",
            "rooki_wink.png",
            "rooki_excited.png",
            "rooki_blush.png",
            "rooki_cry.png",
            "rooki_angry.png",
            "rooki_evil.png",
            "rooki_evil_half.png",
            "rooki_evil_talk.png",
        )
    ]
    if all(_safe_is_file(p) for p in avatar_files):
        checks.append(Check("2D VTuber avatar", "OK", "16 transparent anime Rook sprites ready (normal, smug, wink & evil lip-sync)"))
        try:
            from .integrity import verify_avatar_manifest

            res = verify_avatar_manifest(avatar_dir)
            bad = [r for r in res if not r.ok]
            if not bad and res:
                checks.append(Check("Asset provenance", "OK", f"{len(res)} avatar PNGs verified (SHA-256 + forensic mark + copyright)"))
            else:
                checks.append(Check("Asset provenance", "WARN", f"{len(bad)} asset(s) failed provenance check"))
        except Exception as exc:
            checks.append(Check("Asset provenance", "WARN", f"integrity check skipped ({type(exc).__name__})"))
    else:
        checks.append(Check("2D VTuber avatar", "WARN", "some avatar sprite PNGs are missing in assets/avatar"))

    # Living Avatar & v2.4 Subsystem Readiness + Hardware/Performance Preset
    from .performance import detect_hardware, get_performance_preset
    from .settings import RookiSettings

    v24_settings = RookiSettings.load()
    cfg_issues = v24_settings.validate()
    hw = detect_hardware()
    preset = get_performance_preset(v24_settings.performance_preset)
    checks.append(
        Check(
            "Hardware & Preset",
            "OK",
            f"{hw.summary} | preset={preset.name} (engine {v24_settings.stockfish_threads}T/{v24_settings.stockfish_hash_mb}MB, vision {v24_settings.vision_fps}fps, OBS {v24_settings.overlay_target_fps}fps)",
        )
    )
    checks.append(
        Check(
            "Living Avatar & Director",
            "WARN" if cfg_issues else "OK",
            (
                "; ".join(cfg_issues)
                if cfg_issues
                else (
                    f"lipsync={'on' if v24_settings.audio_lipsync_enabled else 'off'}@{v24_settings.rms_publish_hz}Hz, "
                    f"profile={v24_settings.personality_profile}, "
                    f"llm={'on' if v24_settings.llm_enabled else 'offline-fallback'}, "
                    f"viewer_memory={'on' if v24_settings.viewer_memory_enabled else 'off'}, "
                    f"director={'quiet' if v24_settings.stream_director_quiet_mode else ('on' if v24_settings.stream_director_enabled else 'off')}"
                )
            ),
        )
    )

    raw_engine = stockfish_path or os.environ.get("STOCKFISH_PATH")
    engine_path = Path(raw_engine).expanduser() if raw_engine else discover_stockfish()
    if raw_engine and not _safe_is_file(engine_path):
        checks.append(Check("Stockfish", "WARN", "configured path does not exist or is inaccessible"))
    elif _safe_is_file(engine_path):
        engine_process = None
        try:
            import chess.engine

            engine_process = chess.engine.SimpleEngine.popen_uci(str(engine_path), timeout=5.0)
            engine_process.ping()
            engine_name = engine_process.id.get("name", "UCI engine")
            checks.append(Check("Stockfish", "OK", f"UCI handshake passed ({engine_name})"))
        except Exception as exc:
            checks.append(
                Check("Stockfish", "WARN", f"executable found but UCI startup failed ({type(exc).__name__})")
            )
        finally:
            if engine_process is not None:
                try:
                    engine_process.quit()
                except Exception:
                    pass
    else:
        checks.append(Check("Stockfish", "OPTIONAL", "not configured; local strategy fallback active"))

    token_present = bool(os.environ.get("LICHESS_BOT_TOKEN", "").strip())
    checks.append(
        Check(
            "Lichess bot token",
            "OK" if token_present else "OPTIONAL",
            "configured (value hidden)" if token_present else "not configured",
        )
    )

    twitch_values = [
        os.environ.get("TWITCH_CLIENT_ID", "").strip(),
        os.environ.get("TWITCH_ACCESS_TOKEN", "").strip(),
        os.environ.get("TWITCH_CHANNEL", "").strip(),
    ]
    if all(twitch_values):
        twitch_status, twitch_detail = "OK", "all required settings present (values hidden)"
    elif any(twitch_values):
        twitch_status, twitch_detail = "WARN", "partial configuration; set client ID, access token, and channel (or use zero-token read mode)"
    else:
        twitch_status, twitch_detail = "OPTIONAL", "not configured (zero-token Twitch/Kick read mode available in Control Center)"
    checks.append(Check("Twitch chat", twitch_status, twitch_detail))

    yt_key = bool(os.environ.get("YOUTUBE_API_KEY", "").strip())
    yt_tok = bool(os.environ.get("YOUTUBE_ACCESS_TOKEN", "").strip())
    if yt_key or yt_tok:
        yt_detail = "API key + reply OAuth configured (values hidden)" if (yt_key and yt_tok) else "read-only API configured (value hidden)"
        checks.append(Check("YouTube Live chat", "OK", yt_detail))
    else:
        checks.append(Check("YouTube Live chat", "OPTIONAL", "not configured"))

    kick_tok = bool(os.environ.get("KICK_ACCESS_TOKEN", "").strip())
    checks.append(
        Check(
            "Kick chat",
            "OK" if kick_tok else "OPTIONAL",
            "reply token configured (value hidden)" if kick_tok else "zero-token read mode ready; reply token optional",
        )
    )

    raw_model = voice_model or os.environ.get("ROOKI_VOSK_MODEL")
    model_path = Path(raw_model).expanduser() if raw_model else discover_vosk_model()
    if raw_model:
        valid = _safe_is_dir(model_path)
        checks.append(
            Check(
                "Vosk voice model",
                "OK" if valid else "WARN",
                "model folder found" if valid else "configured model folder does not exist",
            )
        )
    elif _safe_is_dir(model_path):
        checks.append(Check("Vosk voice model", "OK", f"auto-detected ({model_path.name})"))
    else:
        checks.append(Check("Vosk voice model", "OPTIONAL", "not configured; voice commands unavailable"))

    samples = Path(piece_samples).expanduser()
    found_profiles = discover_sample_profiles()
    if _safe_is_file(samples):
        checks.append(Check("Piece calibration", "OK", f"calibration file found ({samples.name})"))
    elif found_profiles:
        checks.append(Check("Piece calibration", "OK", f"profile available ({found_profiles[0].name})"))
    else:
        checks.append(Check("Piece calibration", "OPTIONAL", "not found; desktop screen vision needs calibration"))

    data_dir = Path("data")
    writable = data_dir.is_dir() and os.access(data_dir, os.W_OK)
    checks.append(
        Check(
            "Data directory",
            "OK" if writable else "WARN",
            "data/ exists and is writable" if writable else "create data/ and ensure it is writable for archives",
        )
    )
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
