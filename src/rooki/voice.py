"""Offline wake-word, push-to-talk, echo-guarded listening, and cute anime-girl VTuber TTS.

Two-tier girl voice engine:
1. Neural VTuber Girl Voices (`edge-tts`, optional free Microsoft Neural voices such as
   `en-US-AnaNeural` [cute anime girl] and `en-GB-MaisieNeural` [playful British girl])
   played natively on Windows via WinMM MCI with instant interruption.
2. 100% Offline Cute Pitch-Tuned Local Voice (`pyttsx3` -> WAV -> NumPy pitch/formant
   lift +2.8 semitones -> `sounddevice` / `winsound`), so Rooki sounds noticeably
   brighter, younger, and more feminine even completely offline!
"""
from __future__ import annotations

import asyncio
import ctypes
from dataclasses import dataclass
import importlib.util
import json
import os
from pathlib import Path
import queue
import re
import sys
import tempfile
import threading
import time
from typing import Callable, Iterable, Protocol
import wave

import numpy as np

from .lipsync import (
    LipSyncAnalyzer,
    LipSyncState,
    compute_pcm_envelope,
    extract_mp3_activity_envelope,
)


NEURAL_GIRL_VOICES: tuple[tuple[str, str], ...] = (
    ("en-US-AnaNeural", "Ana Neural — Cute Anime VTuber Girl (Recommended)"),
    ("en-GB-MaisieNeural", "Maisie Neural — Playful British Girl (Neuro-style)"),
    ("en-US-AriaNeural", "Aria Neural — Bubbly Streamer Girl (+pitch)"),
    ("en-US-JennyNeural", "Jenny Neural — Warm Energetic Girl (+pitch)"),
    ("en-US-MichelleNeural", "Michelle Neural — Sweet Expressive Girl (+pitch)"),
)


@dataclass(frozen=True)
class VoiceCommand:
    name: str
    value: str | None = None
    transcript: str = ""


def parse_command(transcript: str) -> VoiceCommand | None:
    """Turn a recognized sentence into a small, explicit local control command.

    Negated or contradictory control phrases are ignored rather than guessed.
    """
    text = re.sub(r"[^a-z0-9' ]+", " ", transcript.casefold())
    text = " ".join(text.split())
    if not text:
        return None

    if re.search(r"\b(emergency stop|stop everything|abort everything|kill switch)\b", text):
        return VoiceCommand("emergency_stop", transcript=transcript)

    if re.search(r"\b(?:don't|do not|never|no need to)\s+(?:pause|stop|resume|continue|mute|approve)\b", text):
        return None

    pause = re.search(r"\b(pause|stop moving|hold on|wait a second)\b", text)
    resume = re.search(r"\b(resume|continue|unpause|go ahead)\b", text)
    if pause and resume:
        return None
    if pause:
        return VoiceCommand("pause", transcript=transcript)
    if resume:
        return VoiceCommand("resume", transcript=transcript)

    if re.search(r"\b(rescan|re sync|resync|check the board|scan again)\b", text):
        return VoiceCommand("rescan", transcript=transcript)
    if re.search(r"\b(approve move|confirm move|play it|accept move)\b", text):
        return VoiceCommand("approve_move", transcript=transcript)
    if re.search(r"\b(reject move|cancel move|skip move)\b", text):
        return VoiceCommand("reject_move", transcript=transcript)
    if re.search(r"\b(explain|why did you|what is the idea|explain move)\b", text):
        return VoiceCommand("explain_move", transcript=transcript)
    if re.search(r"\b(evaluation|eval|who is winning|what is the score)\b", text):
        return VoiceCommand("evaluation", transcript=transcript)
    if re.search(r"\b(last move|what did they play|previous move)\b", text):
        return VoiceCommand("last_move", transcript=transcript)
    if re.search(r"\b(unmute|speak again|voice on)\b", text):
        return VoiceCommand("unmute", transcript=transcript)
    if re.search(r"\b(mute|be quiet|silence|voice off)\b", text):
        return VoiceCommand("mute", transcript=transcript)

    if re.search(r"\b(status|how are you|whose turn|what is happening)\b", text):
        return VoiceCommand("status", transcript=transcript)
    if re.search(r"\b(help|what can you do)\b", text):
        return VoiceCommand("help", transcript=transcript)

    match = re.search(r"\b(?:you're|you are|play as|be)\s+(white|black)\b", text)
    if match:
        return VoiceCommand("set_color", match.group(1), transcript)
    match = re.search(r"\b(?:i'm|i am)\s+(white|black)\b", text)
    if match:
        human_color = match.group(1)
        rooki_color = "black" if human_color == "white" else "white"
        return VoiceCommand("set_color", rooki_color, transcript)
    return None


_FEMALE_VOICE_HINTS = (
    "ana", "maisie", "aria", "jenny", "zira", "hazel", "samantha", "victoria",
    "female", "woman", "eva", "susan", "karen",
)


def choose_streamer_voice(voices: Iterable[object], preferred: str | None = None):
    """Choose an installed feminine-sounding system voice.

    An explicit preference substring takes priority. Otherwise prefer common
    feminine Windows/SAPI voices, then fall back to the system default.
    """
    available = list(voices)
    if preferred:
        wanted = preferred.casefold()
        for voice in available:
            identity = f"{getattr(voice, 'id', '')} {getattr(voice, 'name', '')}".casefold()
            if wanted in identity:
                return voice

    for hint in _FEMALE_VOICE_HINTS:
        for voice in available:
            identity = f"{getattr(voice, 'id', '')} {getattr(voice, 'name', '')}".casefold()
            if hint in identity:
                return voice
    return available[0] if available else None


_PIECE_SPOKEN = {
    "K": "King",
    "Q": "Queen",
    "R": "Rook",
    "B": "Bishop",
    "N": "Knight",
}

_CASTLE_RE = re.compile(r"(?<![A-Za-z0-9])(O-O-O|O-O)([+#])?(?![A-Za-z0-9])")
_PIECE_SAN_RE = re.compile(
    r"(?<![A-Za-z0-9])([KQRBN])([a-h]?[1-8]?)(x)?([a-h][1-8])(?:=([QRBN]))?([+#])?(?![A-Za-z0-9])"
)
_PAWN_SAN_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:([a-h])x)?([a-h][1-8])(?:=([QRBN]))?([+#])?(?![A-Za-z0-9])"
)


def format_speech_text(text: str) -> str:
    """Convert chess SAN notation (e.g. `Nxf3+`, `O-O`, `e8=Q#`) into natural spoken words."""
    if not text:
        return ""
    out = re.sub(r"\bROOKI\.exe\b", "Rooki", text, flags=re.IGNORECASE)

    def _suffix(check_flag: str | None) -> str:
        if check_flag == "#":
            return ", checkmate"
        if check_flag == "+":
            return ", check"
        return ""

    def _castle_sub(match: re.Match[str]) -> str:
        side = "queenside" if match.group(1) == "O-O-O" else "kingside"
        return f"castles {side}{_suffix(match.group(2))}"

    def _piece_sub(match: re.Match[str]) -> str:
        piece = _PIECE_SPOKEN[match.group(1)]
        disambig = match.group(2) or ""
        takes = " takes " if match.group(3) else " "
        dest = match.group(4)
        promo = f" promotes to {_PIECE_SPOKEN[match.group(5)]}" if match.group(5) else ""
        head = f"{piece} {disambig}" if disambig else piece
        return f"{head}{takes}{dest}{promo}{_suffix(match.group(6))}"

    def _pawn_sub(match: re.Match[str]) -> str:
        cap_file, dest, promo_p, check_flag = match.groups()
        # Only rewrite pawn moves when they have capture, promotion, or check/mate
        # (plain squares like "e4" already pronounce cleanly as "e4")
        if not (cap_file or promo_p or check_flag):
            return match.group(0)
        parts: list[str] = []
        if cap_file:
            parts.append(f"{cap_file} takes {dest}")
        else:
            parts.append(dest)
        if promo_p:
            parts.append(f"promotes to {_PIECE_SPOKEN[promo_p]}")
        return " ".join(parts) + _suffix(check_flag)

    out = _CASTLE_RE.sub(_castle_sub, out)
    out = _PIECE_SAN_RE.sub(_piece_sub, out)
    out = _PAWN_SAN_RE.sub(_pawn_sub, out)
    return " ".join(out.split())


def pitch_shift_pcm(
    samples: np.ndarray, sample_rate: int, semitones: float
) -> tuple[np.ndarray, int]:
    """Lift vocal pitch and formants cleanly with brightness polish and clickless fades.

    Positive `semitones` (e.g. +2.8) raises pitch and brightens vocal formants
    for a cuter, higher anime-girl voice without metallic phase-vocoder artifacts.
    Caller compensates base speech rate so pacing stays lively.
    """
    if abs(semitones) < 0.05 or samples.size < 16:
        return samples, sample_rate
    arr = samples.astype(np.float64)
    # Trim excess leading/trailing silence (>25ms) for snappy streamer timing
    mono_env = np.abs(arr) if arr.ndim == 1 else np.max(np.abs(arr), axis=1)
    active = np.where(mono_env > 0.008)[0]
    if active.size >= 16:
        pad = int(sample_rate * 0.025)
        start = max(0, int(active[0]) - pad)
        end = min(arr.shape[0], int(active[-1]) + pad + 1)
        arr = arr[start:end]

    factor = float(2.0 ** (max(-6.0, min(8.0, semitones)) / 12.0))
    new_len = max(16, int(round(arr.shape[0] / factor)))
    old_idx = np.linspace(0.0, arr.shape[0] - 1, new_len, dtype=np.float64)

    def _process_channel(ch: np.ndarray) -> np.ndarray:
        shifted = np.interp(old_idx, np.arange(ch.shape[0]), ch)
        # Gentle anime-voice brightness lift (soft first-order high-frequency presence)
        if semitones > 0.3 and shifted.size > 4:
            high = np.empty_like(shifted)
            high[0] = 0.0
            high[1:] = shifted[1:] - 0.88 * shifted[:-1]
            shifted = shifted + 0.14 * high
        # 5ms cosine fade-in / fade-out to prevent audio clicks
        fade = min(int(sample_rate * 0.005), shifted.size // 4)
        if fade >= 2:
            ramp = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, fade)))
            shifted[:fade] *= ramp
            shifted[-fade:] *= ramp[::-1]
        return shifted

    if arr.ndim == 1:
        out = _process_channel(arr)
        return np.clip(out, -1.0, 1.0).astype(np.float32), sample_rate
    channels = [_process_channel(arr[:, ch]) for ch in range(arr.shape[1])]
    stacked = np.stack(channels, axis=1)
    return np.clip(stacked, -1.0, 1.0).astype(np.float32), sample_rate


def edge_tts_available() -> bool:
    try:
        return importlib.util.find_spec("edge_tts") is not None
    except (ImportError, ValueError):
        return False


def list_microphones() -> list[tuple[int, str]]:
    """Return available audio input devices as `(device_index, device_name)`."""
    try:
        import sounddevice as sd

        devices = sd.query_devices()
    except Exception:
        return []
    result: list[tuple[int, str]] = []
    for idx, dev in enumerate(devices):
        if int(dev.get("max_input_channels", 0)) > 0:
            result.append((idx, str(dev.get("name", f"Microphone {idx}"))))
    return result


def list_tts_voices() -> list[str]:
    """Return Neural Anime Girl voice presets plus installed local SAPI voices."""
    names = [vid for vid, _desc in NEURAL_GIRL_VOICES]
    try:
        import pyttsx3

        engine = pyttsx3.init()
        voices = engine.getProperty("voices") or []
        for v in voices:
            n = str(getattr(v, "name", getattr(v, "id", "")))
            if n and n not in names:
                names.append(n)
        engine.stop()
    except Exception:
        pass
    return names


class TTSProvider(Protocol):
    """Provider-independent speech synthesis interface."""

    @property
    def is_speaking(self) -> bool: ...

    def speak(self, text: str, mood: str = "happy", *, interrupt: bool = False) -> None: ...
    def interrupt(self) -> None: ...
    def close(self) -> None: ...


class NullTTSProvider:
    """No-op provider for headless mode, mute mode, and automated tests."""

    def __init__(self) -> None:
        self.spoken: list[tuple[str, str]] = []
        self.interrupted_count = 0
        self._closed = False
        self._lipsync_state = LipSyncState()

    @property
    def is_speaking(self) -> bool:
        return False

    @property
    def lipsync_state(self) -> LipSyncState:
        return self._lipsync_state

    def speak(self, text: str, mood: str = "happy", *, interrupt: bool = False) -> None:
        if self._closed or not text:
            return
        if interrupt:
            self.interrupted_count += 1
        self.spoken.append((text, mood))

    def interrupt(self) -> None:
        self.interrupted_count += 1
        self._lipsync_state = LipSyncState()

    def close(self) -> None:
        self._closed = True
        self._lipsync_state = LipSyncState()


def _play_mp3_windows(
    path: Path,
    volume: float,
    interrupt_event: threading.Event,
    *,
    on_tick: Callable[[float], None] | None = None,
    poll_interval: float = 0.04,
) -> None:
    """Play an MP3 file natively on Windows via winmm MCI with instant interrupt support."""
    if sys.platform != "win32":
        raise RuntimeError("Native MCI audio playback requires Windows.")
    winmm = ctypes.windll.winmm
    alias = f"rooki_tts_{threading.get_ident()}"

    def mci(cmd: str) -> int:
        buf = ctypes.create_unicode_buffer(256)
        return int(winmm.mciSendStringW(cmd, buf, 255, 0))

    mci(f"close {alias}")
    err = mci(f'open "{path}" type mpegvideo alias {alias}')
    if err != 0:
        raise RuntimeError(f"WinMM could not open audio (code {err})")
    try:
        vol_1000 = max(0, min(1000, int(round(volume * 1000))))
        mci(f"setaudio {alias} volume to {vol_1000}")
        mci(f"play {alias}")
        started_at = time.monotonic()
        buf = ctypes.create_unicode_buffer(64)
        step = max(0.02, min(0.1, float(poll_interval)))
        while not interrupt_event.is_set():
            winmm.mciSendStringW(f"status {alias} mode", buf, 63, 0)
            if buf.value.strip().lower() not in {"playing", "seeking"}:
                break
            if on_tick is not None:
                try:
                    on_tick(time.monotonic() - started_at)
                except Exception:
                    pass
            time.sleep(step)
    finally:
        mci(f"stop {alias}")
        mci(f"close {alias}")


class SpeechOutput:
    """Thread-safe, interruptible anime-girl TTS (Edge Neural first, pitch-tuned local fallback)."""

    def __init__(
        self,
        rate: int | None = None,
        volume: float | None = None,
        voice: str | None = None,
        pitch_semitones: float | None = None,
        *,
        on_speaking_changed: Callable[[bool], None] | None = None,
        on_lipsync_changed: Callable[[LipSyncState], None] | None = None,
        lipsync_enabled: bool = True,
        lipsync_hz: int = 25,
        event_bus: object | None = None,
    ) -> None:
        has_edge = edge_tts_available()
        pyttsx3_mod = None
        try:
            import pyttsx3 as pyttsx3_mod
        except ImportError:
            pyttsx3_mod = None

        if not has_edge and pyttsx3_mod is None:
            raise RuntimeError('Install voice support with: pip install -e ".[voice]"')

        self.rate = int(rate if rate is not None else os.getenv("ROOKI_TTS_RATE", "188"))
        self.volume = max(
            0.0,
            min(1.0, float(volume if volume is not None else os.getenv("ROOKI_TTS_VOLUME", "0.95"))),
        )
        raw_pitch = (
            pitch_semitones
            if pitch_semitones is not None
            else float(os.getenv("ROOKI_TTS_PITCH", "2.8"))
        )
        self.pitch_semitones = max(-4.0, min(6.0, float(raw_pitch)))
        preferred = (voice if voice is not None else os.getenv("ROOKI_TTS_VOICE", "")).strip()
        self._preferred = preferred
        self._has_edge = has_edge
        self._queue: queue.Queue[tuple[str, str] | None] = queue.Queue(maxsize=6)
        self._ready = threading.Event()
        self._interrupt_flag = threading.Event()
        self._error: Exception | None = None
        self._closed = False
        self._muted = False
        self._speaking = False
        self._last_spoke_at = 0.0
        self._engine_ref = None
        self._engine_lock = threading.Lock()
        self._on_speaking_changed = on_speaking_changed
        self._on_lipsync_changed = on_lipsync_changed
        self._lipsync_enabled = bool(lipsync_enabled)
        self._lipsync_hz = max(15, min(35, int(lipsync_hz)))
        self._lipsync = LipSyncAnalyzer()
        self._event_bus = event_bus
        self._profile_rate_delta_pct = 0
        self._profile_pitch_delta_hz = 0
        self._profile_pitch_delta_st = 0.0
        self.voice_name = preferred or ("en-US-AnaNeural" if has_edge else "Pitch-Tuned Girl Voice")
        self._thread = threading.Thread(
            target=self._worker, args=(pyttsx3_mod, preferred), name="rooki-tts", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(timeout=10):
            raise RuntimeError("The local speech engine did not initialize in time.")
        if self._error is not None:
            raise RuntimeError(f"Could not initialize local speech: {self._error}") from self._error

    @property
    def lipsync_state(self) -> LipSyncState:
        return self._lipsync.state

    def set_voice_profile(
        self,
        *,
        rate_delta_pct: int = 0,
        pitch_delta_hz: int = 0,
        pitch_delta_st: float = 0.0,
    ) -> None:
        """Apply personality profile vocal shifts (e.g. Normal vs Evil Rooki)."""
        self._profile_rate_delta_pct = max(-20, min(20, int(rate_delta_pct)))
        self._profile_pitch_delta_hz = max(-20, min(20, int(pitch_delta_hz)))
        self._profile_pitch_delta_st = max(-3.0, min(3.0, float(pitch_delta_st)))

    def _publish_bus(self, kind_name: str, payload: dict[str, object], *, coalesce_key: str | None = None) -> None:
        if self._event_bus is None:
            return
        try:
            from .core.event_bus import EventKind, EventPriority, RookiEvent

            kind = getattr(EventKind, kind_name, None)
            if kind is None:
                return
            prio = EventPriority.LOW if coalesce_key else EventPriority.NORMAL
            self._event_bus.publish(
                RookiEvent(
                    kind=kind,
                    source="voice.speech_output",
                    priority=prio,
                    payload=payload,
                    coalesce_key=coalesce_key,
                )
            )
        except Exception:
            pass

    def _emit_lipsync(self, state: LipSyncState) -> None:
        if self._on_lipsync_changed is not None:
            try:
                self._on_lipsync_changed(state)
            except Exception:
                pass
        self._publish_bus("TTS_AUDIO_FRAME", state.to_dict(), coalesce_key="tts.audio_frame")

    def _reset_lipsync(self) -> None:
        state = self._lipsync.reset()
        self._emit_lipsync(state)

    def _drive_lipsync_envelope(self, envelope: list[float], elapsed_s: float) -> None:
        if not self._lipsync_enabled or not envelope:
            return
        idx = int(elapsed_s * self._lipsync_hz)
        if idx < 0:
            idx = 0
        elif idx >= len(envelope):
            idx = len(envelope) - 1
        state = self._lipsync.process_amplitude(envelope[idx], speaking=True)
        self._emit_lipsync(state)

    @property
    def is_speaking(self) -> bool:
        """True during speech playback plus a brief echo-guard cooldown."""
        if self._speaking:
            return True
        return (time.monotonic() - self._last_spoke_at) < 0.35

    @property
    def muted(self) -> bool:
        return self._muted

    def mute(self) -> None:
        self._muted = True
        self.interrupt()

    def unmute(self) -> None:
        self._muted = False

    def _set_speaking(self, active: bool) -> None:
        self._speaking = active
        if not active:
            self._last_spoke_at = time.monotonic()
            self._reset_lipsync()
            self._publish_bus("SPEECH_OUTPUT_FINISHED", {"speaking": False})
        else:
            self._publish_bus("SPEECH_OUTPUT_STARTED", {"speaking": True})
        if self._on_speaking_changed is not None:
            try:
                self._on_speaking_changed(active)
            except Exception:
                pass

    def _resolve_neural_voice(self, preferred: str) -> str | None:
        if not self._has_edge:
            return None
        clean = preferred.strip()
        if not clean or clean.lower() in {"auto", "(auto feminine)", "(auto cute girl)", "anime", "girl"}:
            return "en-US-AnaNeural"
        if "neural" in clean.lower():
            return clean.split(" ", 1)[0]
        for vid, _desc in NEURAL_GIRL_VOICES:
            if clean.casefold() in vid.casefold():
                return vid
        return None

    def _speak_neural(self, text: str, mood: str, neural_voice: str) -> bool:
        """Try free Microsoft Neural girl voice via edge-tts; returns True if played."""
        spoken_text = format_speech_text(text)
        if not spoken_text:
            return False
        try:
            import edge_tts

            mood_rate_pct = {
                "excited": 12, "celebrating": 14, "victory": 14,
                "surprised": 10, "dramatic": 6, "smug": 4, "confident": 5,
                "heartbreak": -4, "disappointed": -5, "frustrated": 2, "shy": -3,
            }.get(mood, 6)
            base_rate_delta = round((self.rate - 188) / 3.0)
            total_rate = max(-25, min(35, mood_rate_pct + base_rate_delta + self._profile_rate_delta_pct))
            rate_str = f"{total_rate:+d}%"

            # AnaNeural and MaisieNeural are naturally bright young voices; lift adult voices slightly
            base_hz = 4 if neural_voice in {"en-US-AnaNeural", "en-GB-MaisieNeural"} else 14
            mood_hz = {
                "excited": 6, "celebrating": 8, "victory": 8,
                "surprised": 10, "heartbreak": -4, "disappointed": -4,
            }.get(mood, 0)
            extra_hz = round((self.pitch_semitones - 2.8) * 4.0)
            pitch_str = f"{max(-20, min(30, base_hz + mood_hz + extra_hz + self._profile_pitch_delta_hz)):+d}Hz"

            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                mp3_path = Path(tmp.name)
            try:
                async def _synth() -> None:
                    comm = edge_tts.Communicate(spoken_text, neural_voice, rate=rate_str, pitch=pitch_str)
                    await comm.save(str(mp3_path))

                asyncio.run(_synth())
                if self._interrupt_flag.is_set() or not mp3_path.is_file() or mp3_path.stat().st_size < 100:
                    return False
                envelope: list[float] = []
                if self._lipsync_enabled:
                    envelope, _est_dur = extract_mp3_activity_envelope(mp3_path, hz=self._lipsync_hz)
                self._set_speaking(True)
                try:
                    _play_mp3_windows(
                        mp3_path,
                        self.volume,
                        self._interrupt_flag,
                        on_tick=(lambda t: self._drive_lipsync_envelope(envelope, t)) if envelope else None,
                        poll_interval=1.0 / float(self._lipsync_hz),
                    )
                finally:
                    self._set_speaking(False)
                return True
            finally:
                try:
                    mp3_path.unlink(missing_ok=True)
                except OSError:
                    pass
        except Exception:
            return False

    def _speak_local_pitched(self, engine, text: str, mood: str) -> None:
        """Render local SAPI voice to WAV, pitch-lift into a cute anime-girl tone, and play."""
        spoken_text = format_speech_text(text)
        if not spoken_text:
            return
        mood_speed = {
            "excited": 1.07, "celebrating": 1.09, "victory": 1.09,
            "dramatic": 0.96, "surprised": 1.04, "heartbreak": 0.90,
            "disappointed": 0.91, "frustrated": 0.95, "shy": 0.94,
            "smug": 1.02, "confident": 1.03,
        }.get(mood, 1.0)
        mood_pitch = {
            "excited": 0.5, "celebrating": 0.6, "victory": 0.6,
            "surprised": 0.7, "heartbreak": -0.4, "disappointed": -0.4,
        }.get(mood, 0.0)
        semitones = self.pitch_semitones + mood_pitch + self._profile_pitch_delta_st
        profile_speed_mult = max(0.75, min(1.25, 1.0 + (self._profile_rate_delta_pct / 100.0)))

        # Synthesize WAV -> optional pitch-lift -> real PCM RMS lip-sync playback!
        if abs(semitones) >= 0.15 or self._lipsync_enabled:
            try:
                factor = float(2.0 ** (semitones / 12.0))
                # Compensate base SAPI rate so final speaking speed stays lively & natural
                sapi_rate = max(115, min(220, round((self.rate * mood_speed * profile_speed_mult) / factor)))
                engine.setProperty("rate", sapi_rate)
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                    wav_path = Path(tmp.name)
                try:
                    engine.save_to_file(spoken_text, str(wav_path))
                    engine.runAndWait()
                    if self._interrupt_flag.is_set() or not wav_path.is_file() or wav_path.stat().st_size < 64:
                        return
                    with wave.open(str(wav_path), "rb") as wf:
                        n_channels = wf.getnchannels()
                        sampwidth = wf.getsampwidth()
                        framerate = wf.getframerate()
                        raw = wf.readframes(wf.getnframes())
                    if sampwidth != 2 or not raw:
                        raise ValueError("Unsupported WAV sample width")
                    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                    if n_channels > 1:
                        pcm = pcm.reshape(-1, n_channels)
                    shifted, out_sr = pitch_shift_pcm(pcm, framerate, semitones)
                    shifted = np.clip(shifted * self.volume, -1.0, 1.0)
                    envelope = (
                        compute_pcm_envelope(shifted, out_sr, hz=self._lipsync_hz)
                        if self._lipsync_enabled
                        else []
                    )
                    dur = shifted.shape[0] / float(max(1, out_sr))
                    step_s = 1.0 / float(self._lipsync_hz)

                    self._set_speaking(True)
                    try:
                        try:
                            import sounddevice as sd

                            sd.play(shifted, out_sr)
                            started_at = time.monotonic()
                            end = started_at + dur + 0.04
                            while time.monotonic() < end and not self._interrupt_flag.is_set():
                                self._drive_lipsync_envelope(envelope, time.monotonic() - started_at)
                                time.sleep(step_s)
                            if self._interrupt_flag.is_set():
                                sd.stop()
                        except Exception:
                            if sys.platform != "win32":
                                raise
                            import io
                            import winsound

                            buf = io.BytesIO()
                            with wave.open(buf, "wb") as out_wf:
                                out_wf.setnchannels(1 if shifted.ndim == 1 else shifted.shape[1])
                                out_wf.setsampwidth(2)
                                out_wf.setframerate(out_sr)
                                out_wf.writeframes((shifted * 32767.0).astype(np.int16).tobytes())
                            wav_bytes = buf.getvalue()
                            winsound.PlaySound(wav_bytes, winsound.SND_MEMORY | winsound.SND_ASYNC)
                            started_at = time.monotonic()
                            end = started_at + dur + 0.04
                            while time.monotonic() < end and not self._interrupt_flag.is_set():
                                self._drive_lipsync_envelope(envelope, time.monotonic() - started_at)
                                time.sleep(step_s)
                            if self._interrupt_flag.is_set():
                                winsound.PlaySound(None, winsound.SND_PURGE)
                    finally:
                        self._set_speaking(False)
                    return
                finally:
                    try:
                        wav_path.unlink(missing_ok=True)
                    except OSError:
                        pass
            except Exception:
                pass

        # Direct SAPI fallback
        engine.setProperty("rate", max(130, min(240, round(self.rate * mood_speed))))
        self._set_speaking(True)
        try:
            engine.say(spoken_text)
            engine.runAndWait()
        finally:
            self._set_speaking(False)

    def _worker(self, pyttsx3_mod, preferred: str) -> None:
        engine = None
        try:
            neural_voice = self._resolve_neural_voice(preferred)
            if pyttsx3_mod is not None:
                try:
                    engine = pyttsx3_mod.init()
                    engine.setProperty("rate", self.rate)
                    engine.setProperty("volume", self.volume)
                    sapi_pref = "" if (neural_voice is not None) else preferred
                    selected = choose_streamer_voice(engine.getProperty("voices") or [], sapi_pref)
                    if selected is not None:
                        engine.setProperty("voice", selected.id)
                    if neural_voice is not None:
                        self.voice_name = f"{neural_voice} (Neural Girl)"
                    else:
                        base_name = getattr(selected, "name", "system default")
                        self.voice_name = (
                            f"{base_name} (+{self.pitch_semitones:.1f}st Cute Girl)"
                            if self.pitch_semitones >= 0.2
                            else base_name
                        )
                    with self._engine_lock:
                        self._engine_ref = engine
                except Exception as exc:
                    if neural_voice is None:
                        raise exc
                    self.voice_name = f"{neural_voice} (Neural Girl)"
            elif neural_voice is not None:
                self.voice_name = f"{neural_voice} (Neural Girl)"

            self._ready.set()
            while True:
                item = self._queue.get()
                if item is None:
                    break
                if self._muted:
                    continue
                self._interrupt_flag.clear()
                text, mood = item
                played = False
                if neural_voice is not None:
                    played = self._speak_neural(text, mood, neural_voice)
                if not played and engine is not None and not self._interrupt_flag.is_set():
                    self._speak_local_pitched(engine, text, mood)
            if engine is not None:
                engine.stop()
        except Exception as exc:
            self._error = exc
            self._ready.set()

    def interrupt(self) -> None:
        """Clear pending queued speech and stop current utterance immediately."""
        was_speaking = self._speaking
        self._interrupt_flag.set()
        while True:
            try:
                item = self._queue.get_nowait()
                if item is None:
                    self._queue.put(None)
                    break
            except queue.Empty:
                break
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass
        if sys.platform == "win32":
            try:
                import winsound

                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
        with self._engine_lock:
            if self._engine_ref is not None:
                try:
                    self._engine_ref.stop()
                except Exception:
                    pass
        self._reset_lipsync()
        if was_speaking:
            self._publish_bus("TTS_INTERRUPTED", {"interrupted": True})

    def speak(self, text: str, mood: str = "happy", *, interrupt: bool = False) -> None:
        """Queue speech with anime-girl pitch/mood inflection; drops stale backlog."""
        if not text or self._muted:
            return
        if self._closed:
            raise RuntimeError("The local speech engine is closed.")
        if self._error is not None or not self._thread.is_alive():
            raise RuntimeError(f"Local speech engine failed: {self._error or 'worker stopped'}")
        if interrupt:
            self.interrupt()
        while self._queue.full():
            try:
                old = self._queue.get_nowait()
                if old is None:
                    self._queue.put(None)
                    return
            except queue.Empty:
                break
        try:
            self._queue.put_nowait((text, mood))
        except queue.Full:
            pass

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.interrupt()
        if self._thread.is_alive():
            try:
                self._queue.put(None, timeout=1.0)
            except queue.Full:
                pass
            self._thread.join(timeout=3)


class VoskVoiceListener:
    """Listen locally for 'Hey Rooki' or F2 push-to-talk with TTS echo guarding."""

    def __init__(
        self,
        model_path: Path,
        on_command: Callable[[VoiceCommand], None],
        sample_rate: int = 16000,
        on_status: Callable[[str], None] | None = None,
        *,
        device: int | str | None = None,
        wake_phrase: str = "hey rooki",
        on_transcript: Callable[[str], None] | None = None,
        is_tts_speaking: Callable[[], bool] | None = None,
        on_conversation: Callable[[str], None] | None = None,
    ) -> None:
        self.model_path = Path(model_path)
        self.on_command = on_command
        self.sample_rate = sample_rate
        self.on_status = on_status or (lambda _status: None)
        self.device = device
        self.wake_phrase = wake_phrase.casefold().strip() or "hey rooki"
        self.on_transcript = on_transcript
        self.is_tts_speaking = is_tts_speaking
        self.on_conversation = on_conversation

    def run(self, stop_event: threading.Event) -> None:
        if not self.model_path.is_dir():
            raise FileNotFoundError(
                f"Vosk model folder not found: {self.model_path}. "
                "Download and extract the small English model; see README.md."
            )
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer, Model, SetLogLevel
        except ImportError as exc:
            raise RuntimeError('Install voice support with: pip install -e ".[voice]"') from exc

        self.on_status("Loading offline speech model…")
        SetLogLevel(-1)
        model = Model(str(self.model_path))
        recognizer = KaldiRecognizer(model, self.sample_rate)
        audio_queue: queue.Queue[bytes] = queue.Queue(maxsize=32)
        ptt_requested = threading.Event()
        wake_armed = False
        hotkey_handle = None
        keyboard_mod = None

        try:
            import keyboard as keyboard_mod

            hotkey_handle = keyboard_mod.add_hotkey("F2", ptt_requested.set, suppress=False)
        except Exception:
            hotkey_handle = None

        def audio_callback(indata, _frames, _time_info, _status) -> None:
            try:
                audio_queue.put_nowait(bytes(indata))
            except queue.Full:
                pass

        stream_kwargs = {
            "samplerate": self.sample_rate,
            "blocksize": 8000,
            "dtype": "int16",
            "channels": 1,
            "callback": audio_callback,
        }
        if self.device is not None and self.device != "":
            stream_kwargs["device"] = self.device

        try:
            with sd.RawInputStream(**stream_kwargs):
                hotkey_hint = "or press F2" if hotkey_handle is not None else "(wake phrase)"
                message = f'Rooki voice ready. Say "{self.wake_phrase}" {hotkey_hint}, then speak.'
                print(message, flush=True)
                self.on_status(f"Listening • say Hey Rooki {hotkey_hint}")
                while not stop_event.is_set():
                    try:
                        audio = audio_queue.get(timeout=0.25)
                    except queue.Empty:
                        continue
                    if (
                        self.is_tts_speaking is not None
                        and self.is_tts_speaking()
                        and not ptt_requested.is_set()
                    ):
                        continue
                    if not recognizer.AcceptWaveform(audio):
                        continue
                    result = json.loads(recognizer.Result())
                    transcript = str(result.get("text", "")).strip().casefold()
                    if not transcript:
                        continue
                    if self.on_transcript is not None:
                        try:
                            self.on_transcript(transcript)
                        except Exception:
                            pass

                    emergency = parse_command(transcript)
                    if emergency is not None and emergency.name == "emergency_stop":
                        self.on_command(emergency)
                        continue

                    if ptt_requested.is_set():
                        ptt_requested.clear()
                        wake_armed = False
                        command_text = transcript
                    elif self.wake_phrase in transcript:
                        wake_armed = False
                        command_text = transcript.split(self.wake_phrase, 1)[1].strip()
                        if not command_text:
                            wake_armed = True
                            self.on_status("Listening for command…")
                            continue
                    elif wake_armed:
                        wake_armed = False
                        command_text = transcript
                        self.on_status(f"Listening • say Hey Rooki {hotkey_hint}")
                    else:
                        continue

                    command = parse_command(command_text)
                    if command is not None:
                        self.on_command(command)
                    elif self.on_conversation is not None and command_text:
                        self.on_conversation(command_text)
        finally:
            if hotkey_handle is not None and keyboard_mod is not None:
                try:
                    keyboard_mod.remove_hotkey(hotkey_handle)
                except Exception:
                    pass
            self.on_status("Microphone stopped")
