"""Persistent local user settings and automatic asset discovery (no secrets)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any

from .config import load_env_file

DEFAULT_SETTINGS_PATH = Path("data/settings.json")


@dataclass
class RookiSettings:
    """Non-secret local preferences stored in data/settings.json."""

    version: int = 1
    operating_mode: str = "assisted_play"
    stream_chess_mode: str = "assisted_play"
    playing_style: str = "casual"
    difficulty: str = "casual"
    time_control: str = "unlimited"
    sfx_enabled: bool = True
    streamer_mode: bool = False
    obs_theme: str = "neon"
    orientation: str = "white-bottom"
    play_as: str = "top"
    window_title: str = ""
    stockfish_path: str = ""
    stockfish_threads: int = 2
    stockfish_hash_mb: int = 64
    stockfish_movetime_ms: int = 450
    vosk_model_path: str = ""
    samples_paths: list[str] = field(default_factory=list)
    voice_enabled: bool = True
    voice_listen: bool = False
    tts_voice: str = "en-US-AvaMultilingualNeural"
    tts_rate: int = 185
    tts_volume: float = 0.95
    tts_pitch_semitones: float = 0.0
    mic_device: str = ""
    obs_overlay_enabled: bool = False
    obs_overlay_port: int = 8765
    obs_ws_enabled: bool = False
    obs_ws_host: str = "127.0.0.1"
    obs_ws_port: int = 4455
    practice_board_theme: str = "classic"
    permitted_practice_acknowledged: bool = True
    hide_preview: bool = True
    auto_detect_board: bool = True
    # Multi-platform stream chat settings (non-secret; tokens live strictly in .env)
    chat_enabled: bool = False
    chat_platform: str = "twitch"
    chat_channel: str = ""
    chat_kick_room_id: str = ""
    chat_reply_mode: str = "mentions_and_questions"
    chat_post_replies: bool = True
    chat_speak_replies: bool = True
    # Optional local Ollama / OpenAI-compatible conversational LLM (API key stays in .env)
    llm_enabled: bool = False
    llm_provider: str = "ollama"
    llm_base_url: str = "http://127.0.0.1:11434/v1"
    llm_model: str = "llama3.2"
    llm_timeout_seconds: float = 4.0
    llm_max_output_chars: int = 350
    llm_max_concurrent_requests: int = 1
    llm_offline_fallback: bool = True
    # v2.4 Living Avatar & Audio-Reactive Lip-Sync + Potato PC Performance Profile
    performance_preset: str = "balanced"
    potato_mode: bool = False
    vision_fps: int = 10
    overlay_target_fps: int = 60
    board_supersample: int = 2
    audio_lipsync_enabled: bool = True
    rms_publish_hz: int = 25
    low_effects_mode: bool = False
    max_particles: int = 80
    reduced_motion: bool = False
    # v2.4 Normal & Evil Rooki Personality Profiles + Board Commentary Style
    personality_profile: str = "normal"
    commentary_style: str = "entertainer"
    evil_mode_duration_seconds: int = 120
    teasing_intensity: float = 0.35
    # v2.4 Platform-Scoped Per-Viewer Memory (privacy by default)
    viewer_memory_enabled: bool = True
    viewer_memory_retention_days: int = 180
    viewer_memory_store_raw_messages: bool = False
    viewer_memory_max_summary_chars: int = 500
    # v2.4 Zero-Dead-Air Stream Director
    stream_director_enabled: bool = True
    stream_director_min_idle_seconds: int = 25
    stream_director_ambient_cooldown_seconds: int = 60
    stream_director_quiet_mode: bool = False
    stream_director_max_ambient_per_10m: int = 4

    def validate(self) -> list[str]:
        """Validate ranges at startup, clamping out-of-range values to safe bounds."""
        issues: list[str] = []
        if self.performance_preset not in {"potato", "balanced", "studio"}:
            issues.append(f"performance_preset={self.performance_preset!r} reset to 'balanced'")
            self.performance_preset = "balanced"
        if not (3 <= self.vision_fps <= 30):
            issues.append(f"vision_fps={self.vision_fps} clamped to [3, 30]")
            self.vision_fps = max(3, min(30, int(self.vision_fps)))
        if not (12 <= self.overlay_target_fps <= 60):
            issues.append(f"overlay_target_fps={self.overlay_target_fps} clamped to [12, 60]")
            self.overlay_target_fps = max(12, min(60, int(self.overlay_target_fps)))
        if not (1 <= self.board_supersample <= 3):
            issues.append(f"board_supersample={self.board_supersample} clamped to [1, 3]")
            self.board_supersample = max(1, min(3, int(self.board_supersample)))
        if not (10 <= self.rms_publish_hz <= 60):
            issues.append(f"rms_publish_hz={self.rms_publish_hz} clamped to [10, 60]")
            self.rms_publish_hz = max(10, min(60, int(self.rms_publish_hz)))
        if not (10 <= self.max_particles <= 200):
            issues.append(f"max_particles={self.max_particles} clamped to [10, 200]")
            self.max_particles = max(10, min(200, int(self.max_particles)))
        if self.personality_profile not in {"normal", "evil"}:
            issues.append(f"personality_profile={self.personality_profile!r} reset to 'normal'")
            self.personality_profile = "normal"
        if self.commentary_style not in {"entertainer", "balanced", "coach"}:
            issues.append(f"commentary_style={self.commentary_style!r} reset to 'entertainer'")
            self.commentary_style = "entertainer"
        if not (10 <= self.evil_mode_duration_seconds <= 3600):
            issues.append("evil_mode_duration_seconds clamped to [10, 3600]")
            self.evil_mode_duration_seconds = max(10, min(3600, int(self.evil_mode_duration_seconds)))
        if not (0.0 <= self.teasing_intensity <= 1.0):
            issues.append("teasing_intensity clamped to [0.0, 1.0]")
            self.teasing_intensity = max(0.0, min(1.0, float(self.teasing_intensity)))
        if not (0.5 <= self.llm_timeout_seconds <= 20.0):
            issues.append("llm_timeout_seconds clamped to [0.5, 20.0]")
            self.llm_timeout_seconds = max(0.5, min(20.0, float(self.llm_timeout_seconds)))
        if not (60 <= self.llm_max_output_chars <= 600):
            issues.append("llm_max_output_chars clamped to [60, 600]")
            self.llm_max_output_chars = max(60, min(600, int(self.llm_max_output_chars)))
        if not (1 <= self.llm_max_concurrent_requests <= 4):
            issues.append("llm_max_concurrent_requests clamped to [1, 4]")
            self.llm_max_concurrent_requests = max(1, min(4, int(self.llm_max_concurrent_requests)))
        if not (1 <= self.viewer_memory_retention_days <= 3650):
            issues.append("viewer_memory_retention_days clamped to [1, 3650]")
            self.viewer_memory_retention_days = max(1, min(3650, int(self.viewer_memory_retention_days)))
        if not (40 <= self.viewer_memory_max_summary_chars <= 1000):
            issues.append("viewer_memory_max_summary_chars clamped to [40, 1000]")
            self.viewer_memory_max_summary_chars = max(40, min(1000, int(self.viewer_memory_max_summary_chars)))
        if not (5 <= self.stream_director_min_idle_seconds <= 600):
            issues.append("stream_director_min_idle_seconds clamped to [5, 600]")
            self.stream_director_min_idle_seconds = max(5, min(600, int(self.stream_director_min_idle_seconds)))
        if not (10 <= self.stream_director_ambient_cooldown_seconds <= 1800):
            issues.append("stream_director_ambient_cooldown_seconds clamped to [10, 1800]")
            self.stream_director_ambient_cooldown_seconds = max(10, min(1800, int(self.stream_director_ambient_cooldown_seconds)))
        if not (1 <= self.stream_director_max_ambient_per_10m <= 30):
            issues.append("stream_director_max_ambient_per_10m clamped to [1, 30]")
            self.stream_director_max_ambient_per_10m = max(1, min(30, int(self.stream_director_max_ambient_per_10m)))
        return issues

    def save(self, path: str | Path = DEFAULT_SETTINGS_PATH) -> None:
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(self)
        tmp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=destination.parent,
                prefix=destination.name + ".",
                suffix=".tmp",
                delete=False,
            ) as handle:
                tmp_name = handle.name
                json.dump(payload, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, destination)
        finally:
            if tmp_name and os.path.exists(tmp_name):
                os.unlink(tmp_name)

    @classmethod
    def load(cls, path: str | Path = DEFAULT_SETTINGS_PATH) -> "RookiSettings":
        load_env_file()
        source = Path(path)
        data: dict[str, Any] = {}
        if source.is_file():
            try:
                loaded = json.loads(source.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
            except (OSError, json.JSONDecodeError):
                data = {}
        defaults = asdict(cls())
        merged = {
            key: data[key] if key in data and type(data[key]) is type(default_val) else default_val
            for key, default_val in defaults.items()
        }
        settings = cls(**merged)
        settings.validate()
        # Fill blank paths from environment or local discovery without persisting surprises.
        if not settings.stockfish_path:
            found = discover_stockfish()
            if found is not None:
                settings.stockfish_path = str(found)
        if not settings.vosk_model_path:
            found_vosk = discover_vosk_model()
            if found_vosk is not None:
                settings.vosk_model_path = str(found_vosk)
        if not settings.tts_voice:
            settings.tts_voice = os.getenv("ROOKI_TTS_VOICE", "").strip()
        if not settings.samples_paths:
            profiles = discover_sample_profiles()
            if profiles:
                settings.samples_paths = [str(profiles[0])]
        return settings


def discover_stockfish(explicit: str | Path | None = None) -> Path | None:
    """Locate a Stockfish binary from explicit path, env var, local folders, or PATH.

    Never hardcodes a machine-specific username into the repository.
    """
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env_path = os.getenv("STOCKFISH_PATH", "").strip()
    if env_path:
        candidates.append(Path(env_path).expanduser())
    which = shutil.which("stockfish")
    if which:
        candidates.append(Path(which))

    # Search workspace-local stockfish/ or data/stockfish/ directories.
    for root in (Path("stockfish"), Path("data/stockfish"), Path("bin")):
        if root.is_dir():
            for exe in sorted(root.rglob("stockfish*")):
                if exe.is_file() and exe.suffix.lower() in {".exe", ""}:
                    candidates.append(exe)

    # Also check standard user Downloads folder for common Stockfish archives if accessible.
    try:
        downloads = Path.home() / "Downloads"
        if downloads.is_dir():
            for folder in sorted(downloads.glob("stockfish*")):
                if folder.is_file() and folder.suffix.lower() in {".exe", ""}:
                    candidates.append(folder)
                elif folder.is_dir():
                    for exe in sorted(folder.rglob("stockfish*.exe")):
                        if exe.is_file():
                            candidates.append(exe)
    except (OSError, RuntimeError):
        pass

    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def discover_vosk_model(explicit: str | Path | None = None) -> Path | None:
    """Locate an extracted Vosk speech model directory locally."""
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env_path = os.getenv("ROOKI_VOSK_MODEL", "").strip()
    if env_path:
        candidates.append(Path(env_path).expanduser())
    for base in (Path("data"), Path("models")):
        if base.is_dir():
            for child in sorted(base.glob("vosk-model*")):
                if child.is_dir():
                    candidates.append(child)
    for candidate in candidates:
        try:
            if candidate.is_dir() and (
                (candidate / "conf").is_dir() or (candidate / "am").is_dir()
                or any(candidate.iterdir())
            ):
                return candidate
        except OSError:
            continue
    return None


def discover_sample_profiles(base_dir: str | Path = "data") -> list[Path]:
    """Return existing piece calibration JSON profiles in priority order."""
    directory = Path(base_dir)
    if not directory.is_dir():
        return []
    preferred = [
        directory / "piece_samples.json",
        directory / "piece_samples_autostart.json",
    ]
    found: list[Path] = [p for p in preferred if p.is_file()]
    for extra in sorted(directory.glob("piece_samples*.json")):
        if extra.is_file() and extra not in found:
            found.append(extra)
    return found


def write_env_updates(
    updates: dict[str, str], path: str | Path = ".env"
) -> Path:
    """Safely update KEY=VALUE entries in a local .env file without clobbering others."""
    target = Path(path)
    existing_lines = (
        target.read_text(encoding="utf-8").splitlines()
        if target.is_file()
        else [
            "# Local Rooki configuration (ignored by Git; never commit secrets).",
        ]
    )
    remaining = {str(k).strip(): str(v).strip() for k, v in updates.items() if str(k).strip()}
    output_lines: list[str] = []
    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                output_lines.append(f"{key}={remaining.pop(key)}")
                continue
        output_lines.append(line)
    for key, value in remaining.items():
        output_lines.append(f"{key}={value}")
    target.write_text("\n".join(output_lines) + "\n", encoding="utf-8")
    return target
