"""Synthesized wooden chess sound effects (100% offline, zero external audio assets).

Plays crisp, low-latency wooden board clacks, capture thuds, castling double-clicks,
check chimes, and victory/defeat chords asynchronously via `sounddevice`.
Fails silently if no audio output device is available (e.g., headless CI).
"""
from __future__ import annotations

import threading
import numpy as np


SAMPLE_RATE = 22050


def _wooden_tap(
    duration: float = 0.065,
    base_freq: float = 340.0,
    click_freq: float = 1150.0,
    noise_level: float = 0.25,
    gain: float = 0.55,
) -> np.ndarray:
    """Synthesize a crisp wooden chess piece tap using damped resonant partials + noise transient."""
    n = max(16, int(SAMPLE_RATE * duration))
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(int(base_freq * 13 + click_freq))
    env_body = np.exp(-t * 58.0)
    env_click = np.exp(-t * 170.0)
    attack = np.minimum(1.0, t / 0.0025)
    body = (
        0.55 * np.sin(2.0 * np.pi * base_freq * t)
        + 0.30 * np.sin(2.0 * np.pi * (base_freq * 1.92) * t)
        + 0.15 * np.sin(2.0 * np.pi * click_freq * t)
    ) * env_body
    noise = rng.standard_normal(n).astype(np.float32) * noise_level * env_click
    wave = (body + noise) * attack * gain
    return np.clip(wave, -0.95, 0.95).astype(np.float32)


def _chime(freqs: tuple[float, ...], note_dur: float = 0.11, overlap: float = 0.04, gain: float = 0.30) -> np.ndarray:
    """Synthesize a warm bell-like arpeggio chord."""
    step = max(0.02, note_dur - overlap)
    total_dur = note_dur + step * max(0, len(freqs) - 1) + 0.06
    total_n = int(SAMPLE_RATE * total_dur)
    out = np.zeros(total_n, dtype=np.float32)
    note_n = int(SAMPLE_RATE * (note_dur + 0.05))
    t = np.linspace(0.0, note_dur + 0.05, note_n, endpoint=False, dtype=np.float32)
    env = np.minimum(1.0, t / 0.008) * np.exp(-t * 11.0)
    for idx, freq in enumerate(freqs):
        start = int(idx * step * SAMPLE_RATE)
        tone = (
            0.72 * np.sin(2.0 * np.pi * freq * t)
            + 0.20 * np.sin(2.0 * np.pi * (freq * 2.0) * t)
            + 0.08 * np.sin(2.0 * np.pi * (freq * 3.0) * t)
        ) * env * gain
        end = min(total_n, start + note_n)
        out[start:end] += tone[: end - start]
    return np.clip(out, -0.95, 0.95).astype(np.float32)


def build_chess_sound(kind: str) -> np.ndarray:
    """Return a normalized mono float32 waveform for a chess event kind."""
    name = (kind or "move").strip().casefold()
    if name == "capture":
        return _wooden_tap(duration=0.095, base_freq=225.0, click_freq=920.0, noise_level=0.42, gain=0.72)
    if name == "castle":
        tap1 = _wooden_tap(duration=0.06, base_freq=330.0, click_freq=1100.0, gain=0.52)
        gap = np.zeros(int(SAMPLE_RATE * 0.045), dtype=np.float32)
        tap2 = _wooden_tap(duration=0.065, base_freq=285.0, click_freq=1020.0, gain=0.58)
        return np.concatenate([tap1, gap, tap2])
    if name == "check":
        tap = _wooden_tap(duration=0.06, base_freq=360.0, click_freq=1250.0, gain=0.45)
        ping = _chime((880.0, 1174.66), note_dur=0.09, overlap=0.03, gain=0.28)
        n = max(len(tap), len(ping))
        out = np.zeros(n, dtype=np.float32)
        out[: len(tap)] += tap
        out[: len(ping)] += ping
        return np.clip(out, -0.95, 0.95).astype(np.float32)
    if name == "promote":
        return _chime((523.25, 659.25, 783.99, 1046.50), note_dur=0.09, overlap=0.03, gain=0.30)
    if name == "victory":
        return _chime((523.25, 659.25, 783.99, 1046.50), note_dur=0.14, overlap=0.04, gain=0.32)
    if name == "defeat":
        return _chime((440.0, 392.0, 349.23, 293.66), note_dur=0.14, overlap=0.04, gain=0.26)
    if name == "start":
        return _chime((392.0, 523.25, 659.25), note_dur=0.09, overlap=0.03, gain=0.26)
    if name == "level_up":
        return _chime((523.25, 659.25, 783.99, 1046.50, 1318.51), note_dur=0.10, overlap=0.03, gain=0.34)
    if name == "sparkle":
        return _chime((1046.50, 1318.51, 1567.98, 2093.00), note_dur=0.075, overlap=0.04, gain=0.22)
    if name == "hype":
        return _chime((440.0, 554.37, 659.25, 880.0, 1108.73), note_dur=0.11, overlap=0.04, gain=0.36)
    if name == "blunder_trombone":
        # Classic descending comedic 'wah-wah-wah-waaaah' slide
        parts: list[np.ndarray] = []
        for idx, (f0, f1, dur) in enumerate(((311.13, 304.0, 0.17), (293.66, 286.0, 0.17), (277.18, 270.0, 0.17), (261.63, 215.0, 0.42))):
            n = int(SAMPLE_RATE * dur)
            t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
            freq = np.linspace(f0, f1, n, dtype=np.float32)
            phase = 2.0 * np.pi * np.cumsum(freq) / SAMPLE_RATE
            vib = 1.0 + (0.04 * np.sin(2.0 * np.pi * 6.0 * t) if idx == 3 else 0.0)
            tone = (0.65 * np.sin(phase * vib) + 0.25 * np.sin(2.0 * phase) + 0.10 * np.sin(3.0 * phase))
            env = np.minimum(1.0, t / 0.015) * np.exp(-t * (2.6 if idx == 3 else 4.2))
            parts.append((tone * env * 0.34).astype(np.float32))
            if idx < 3:
                parts.append(np.zeros(int(SAMPLE_RATE * 0.03), dtype=np.float32))
        return np.clip(np.concatenate(parts), -0.95, 0.95).astype(np.float32)
    if name == "drumroll":
        hits = [_wooden_tap(duration=0.045, base_freq=210.0 + i * 12.0, click_freq=950.0, noise_level=0.35, gain=0.22 + i * 0.035) for i in range(10)]
        return np.clip(np.concatenate(hits), -0.95, 0.95).astype(np.float32)
    if name == "illegal":
        return _wooden_tap(duration=0.08, base_freq=150.0, click_freq=320.0, noise_level=0.12, gain=0.45)
    return _wooden_tap(duration=0.062, base_freq=355.0, click_freq=1180.0, noise_level=0.22, gain=0.55)


class ChessSoundEffects:
    """Non-blocking wooden chess SFX player."""

    def __init__(self, *, enabled: bool = True, volume: float = 0.75) -> None:
        self.enabled = bool(enabled)
        self.volume = max(0.0, min(1.0, float(volume)))
        self._cache: dict[str, np.ndarray] = {}

    def play(self, kind: str) -> None:
        if not self.enabled or self.volume <= 0.01:
            return
        wave = self._cache.get(kind)
        if wave is None:
            wave = build_chess_sound(kind)
            self._cache[kind] = wave
        scaled = np.clip(wave * self.volume, -0.98, 0.98).astype(np.float32)

        def _worker() -> None:
            try:
                import sounddevice as sd

                sd.play(scaled, SAMPLE_RATE, blocking=False)
            except Exception:
                pass

        threading.Thread(target=_worker, name=f"rooki-sfx-{kind}", daemon=True).start()
