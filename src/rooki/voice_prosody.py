"""Human-like emotional voice prosody planner, SSML builder, and warm DSP voice polish.

Replaces flat monotone or artificially chipmunk-pitched ("little girl") TTS with:
1. Natural young-adult human neural voice presets (Ava, Aria, Emma, Jenny, Sonia, Natasha).
2. Clause-level emotional prosody (splits utterances at `!`, `?`, `...`, `—` so each phrase gets
   authentic pacing, inflection, volume dynamics, and natural human breathing pauses).
3. Optional studio-grade Azure Neural SSML (`<mstts:express-as>`) & OpenAI/Kokoro HTTP TTS hooks.
4. Warm offline DSP voice polish (gentle chest warmth, de-harshing, natural pitch contour) so even
   100% offline Windows SAPI sounds warmer and more human instead of squeaky or robotic.
"""
from __future__ import annotations

from dataclasses import dataclass
import html
import re
from typing import Iterable

import numpy as np


# Expressive, natural young-adult human neural voices (no child voices in defaults!)
HUMAN_NEURAL_VOICES: tuple[tuple[str, str], ...] = (
    ("en-US-AvaMultilingualNeural", "Ava Neural — Warm Expressive Young Woman (Recommended)"),
    ("en-US-AriaNeural", "Aria Neural — Lively Expressive Streamer Woman"),
    ("en-US-EmmaMultilingualNeural", "Emma Neural — Natural Conversational Woman"),
    ("en-US-JennyNeural", "Jenny Neural — Warm Friendly Woman"),
    ("en-GB-SoniaNeural", "Sonia Neural — Natural British Woman"),
    ("en-AU-NatashaNeural", "Natasha Neural — Warm Natural Australian Woman"),
)

# Voices that natively support Azure <mstts:express-as style="...">
AZURE_STYLE_VOICES = frozenset({
    "en-US-AriaNeural",
    "en-US-JennyNeural",
    "en-US-SaraNeural",
    "en-GB-SoniaNeural",
})

# Natural human emotional profiles: (rate_pct, pitch_hz, pitch_st, volume_pct, ssml_style, ssml_degree)
_MOOD_PROSODY: dict[str, tuple[int, int, float, int, str, float]] = {
    "happy":        (2,   2,   0.15,  2,  "cheerful",    1.2),
    "amused":       (2,   2,   0.15,  2,  "cheerful",    1.15),
    "excited":      (7,   6,   0.45,  6,  "excited",     1.45),
    "celebrating":  (8,   7,   0.55,  8,  "excited",     1.6),
    "victory":      (8,   7,   0.55,  8,  "excited",     1.6),
    "surprised":    (5,   8,   0.55,  5,  "excited",     1.35),
    "dramatic":     (-2,  3,   0.20,  4,  "shouting",    0.9),
    "smug":         (-4, -4,  -0.30,  0,  "friendly",    1.1),
    "confident":    (-2, -3,  -0.20,  2,  "friendly",    1.15),
    "curious":      (0,   3,   0.25,  0,  "friendly",    1.1),
    "thinking":     (-5, -2,  -0.15, -2,  "empathetic",  1.0),
    "shy":          (-6,  2,   0.15, -6,  "whispering",  0.85),
    "blush":        (-5,  3,   0.20, -5,  "gentle",      1.1),
    "heartbreak":   (-9, -6,  -0.45, -5,  "sad",         1.35),
    "disappointed": (-8, -5,  -0.40, -4,  "sad",         1.25),
    "cry":          (-10,-6,  -0.50, -6,  "sad",         1.45),
    "angry":        (4,  -3,  -0.25,  7,  "angry",       1.35),
    "frustrated":   (2,  -3,  -0.20,  5,  "angry",       1.15),
    "neutral":      (0,   0,   0.0,   0,  "chat",        1.0),
}

_CLAUSE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+|(?<=—)\s*")


@dataclass(frozen=True)
class ClauseProsody:
    """Human prosody parameters for a single spoken clause."""

    text: str
    emotion_style: str
    rate_pct: int
    pitch_hz: int
    pitch_st: float
    volume_pct: int
    pause_after_ms: int
    ssml_style: str
    ssml_degree: float

    @property
    def rate_str(self) -> str:
        return f"{max(-30, min(35, self.rate_pct)):+d}%"

    @property
    def pitch_str(self) -> str:
        return f"{max(-18, min(18, self.pitch_hz)):+d}Hz"

    @property
    def volume_str(self) -> str:
        return f"{max(-20, min(20, self.volume_pct)):+d}%"


def _refine_clause_emotion(clause: str, base_mood: str) -> tuple[str, int, int, float, int, int]:
    """Detect clause-level emotional shifts from natural punctuation and human cues.

    Returns `(style_override, extra_rate, extra_hz, extra_st, extra_vol, pause_ms)`.
    """
    raw = clause.strip()
    low = raw.casefold()
    extra_rate = 0
    extra_hz = 0
    extra_st = 0.0
    extra_vol = 0
    pause_ms = 110
    style_override = ""

    if "?!" in raw or "!?" in raw:
        style_override = "surprised"
        extra_rate += 4
        extra_hz += 4
        extra_st += 0.25
        extra_vol += 4
        pause_ms = 180
    elif raw.endswith("?") or raw.endswith("?\""):
        extra_hz += 3
        extra_st += 0.20
        pause_ms = 160
    elif raw.endswith("...") or raw.endswith("…"):
        extra_rate -= 5
        extra_hz -= 3
        extra_st -= 0.20
        extra_vol -= 3
        pause_ms = 230
    elif raw.endswith("—"):
        pause_ms = 150
    elif raw.endswith("!"):
        extra_rate += 2
        extra_hz += 2
        extra_st += 0.15
        extra_vol += 3
        pause_ms = 145

    # Natural lexical emotion cues
    if re.search(r"\b(wait|whoa|hold on|what|excuse me)\b", low):
        extra_hz += 3
        extra_st += 0.15
        pause_ms = max(pause_ms, 155)
    if re.search(r"\b(checkmate|boom|let's go|victory|brilliant|solved)\b", low):
        style_override = style_override or "excited"
        extra_rate += 3
        extra_hz += 3
        extra_vol += 4
    if re.search(r"\b(sigh|nooo|ouch|rip|blunder|sorry|heartbreak)\b", low):
        style_override = style_override or "heartbreak"
        extra_rate -= 4
        extra_hz -= 3
        extra_st -= 0.20
    if re.search(r"\b(whisper|psst|secret|between us)\b", low):
        style_override = "shy"
        extra_rate -= 5
        extra_vol -= 6
    if re.search(r"\b(mwahaha|evil|villain|bow before)\b", low):
        style_override = "smug"
        extra_rate -= 4
        extra_hz -= 4
        extra_st -= 0.30

    return style_override, extra_rate, extra_hz, extra_st, extra_vol, pause_ms


def split_expressive_clauses(text: str, *, max_clauses: int = 4) -> list[str]:
    """Split a spoken line into 1..`max_clauses` natural breathing clauses."""
    clean = " ".join((text or "").split()).strip()
    if not clean:
        return []
    raw_parts = [p.strip() for p in _CLAUSE_SPLIT_RE.split(clean) if p.strip()]
    if not raw_parts:
        return [clean]
    # Merge tiny fragments (< 4 chars like "Oh!") with neighbor unless it's a dramatic beat
    merged: list[str] = []
    for part in raw_parts:
        if merged and len(merged[-1]) < 4:
            merged[-1] = f"{merged[-1]} {part}"
        else:
            merged.append(part)
    if len(merged) <= max_clauses:
        return merged
    head = merged[: max_clauses - 1]
    tail = " ".join(merged[max_clauses - 1 :])
    return [*head, tail]


def plan_expressive_clauses(
    text: str,
    mood: str = "happy",
    *,
    base_rate_wpm: int = 185,
    base_pitch_st: float = 0.0,
    profile_rate_delta_pct: int = 0,
    profile_pitch_delta_hz: int = 0,
    profile_pitch_delta_st: float = 0.0,
) -> list[ClauseProsody]:
    """Plan human-sounding emotional rate/pitch/volume contours and breath pauses per clause."""
    clauses = split_expressive_clauses(text)
    if not clauses:
        return []
    base_key = (mood or "happy").strip().casefold()
    base_rate_delta = round((int(base_rate_wpm) - 185) / 3.0)
    # Natural pitch reference is 0.0 semitones (NOT +2.8 child pitch!)
    user_hz_offset = round(float(base_pitch_st) * 3.5)

    planned: list[ClauseProsody] = []
    for idx, clause in enumerate(clauses):
        override, ex_r, ex_hz, ex_st, ex_vol, pause_ms = _refine_clause_emotion(clause, base_key)
        eff_mood = override or base_key
        m_rate, m_hz, m_st, m_vol, ssml_style, ssml_deg = _MOOD_PROSODY.get(
            eff_mood, _MOOD_PROSODY["happy"]
        )
        # Subtle natural declination across clauses (humans drop pitch slightly on final clause)
        declination_hz = -1 if (len(clauses) > 1 and idx == len(clauses) - 1 and not clause.endswith("?")) else 0
        total_rate = max(-25, min(30, m_rate + base_rate_delta + ex_r + int(profile_rate_delta_pct)))
        total_hz = max(-16, min(16, m_hz + user_hz_offset + ex_hz + int(profile_pitch_delta_hz) + declination_hz))
        total_st = max(-2.5, min(2.5, m_st + float(base_pitch_st) + ex_st + float(profile_pitch_delta_st)))
        total_vol = max(-18, min(18, m_vol + ex_vol))
        planned.append(
            ClauseProsody(
                text=clause,
                emotion_style=eff_mood,
                rate_pct=total_rate,
                pitch_hz=total_hz,
                pitch_st=round(total_st, 3),
                volume_pct=total_vol,
                pause_after_ms=(0 if idx == len(clauses) - 1 else pause_ms),
                ssml_style=ssml_style,
                ssml_degree=ssml_deg,
            )
        )
    return planned


def build_azure_ssml(clauses: Iterable[ClauseProsody], voice_name: str) -> str:
    """Build valid Azure Neural Speech SSML with `<mstts:express-as>` emotion styles."""
    voice = (voice_name or "en-US-AriaNeural").strip()
    supports_style = voice in AZURE_STYLE_VOICES
    parts: list[str] = []
    for cl in clauses:
        escaped = html.escape(cl.text)
        prosody = (
            f'<prosody rate="{cl.rate_str}" pitch="{cl.pitch_str}" volume="{cl.volume_str}">'
            f"{escaped}</prosody>"
        )
        if supports_style and cl.ssml_style:
            block = (
                f'<mstts:express-as style="{cl.ssml_style}" styledegree="{cl.ssml_degree:.2f}">'
                f"{prosody}</mstts:express-as>"
            )
        else:
            block = prosody
        if cl.pause_after_ms > 0:
            block += f'<break time="{cl.pause_after_ms}ms"/>'
        parts.append(block)
    body = "".join(parts)
    return (
        '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
        'xmlns:mstts="https://www.w3.org/2001/mstts" xml:lang="en-US">'
        f'<voice name="{html.escape(voice)}">{body}</voice></speak>'
    )


def polish_human_voice_pcm(
    samples: np.ndarray,
    sample_rate: int,
    *,
    semitones: float = 0.0,
    warmth: float = 0.22,
) -> tuple[np.ndarray, int]:
    """Natural human voice DSP polish for offline PCM (warmth + de-harshing + gentle contour).

    Unlike extreme upward pitch-shifting (+2.8st) which makes voices sound like a small child,
    this keeps a natural young-adult human vocal timbre while applying subtle emotional pitch
    inflection (`semitones`), warm low-mid resonance, soft dynamic leveling, and clickless fades.
    """
    arr = np.asarray(samples, dtype=np.float64)
    if arr.size < 16:
        return np.asarray(samples, dtype=np.float32), sample_rate

    # Trim excess leading/trailing dead air (>30ms) while keeping natural breath tail
    mono_env = np.abs(arr) if arr.ndim == 1 else np.max(np.abs(arr), axis=1)
    active = np.where(mono_env > 0.006)[0]
    if active.size >= 16:
        pad = int(sample_rate * 0.03)
        start = max(0, int(active[0]) - pad)
        end = min(arr.shape[0], int(active[-1]) + pad + 1)
        arr = arr[start:end]

    # Subtle emotional pitch contour only (clamped tightly to human range [-4, +4])
    clamped_st = max(-4.0, min(4.0, float(semitones)))
    if abs(clamped_st) >= 0.04:
        factor = float(2.0 ** (clamped_st / 12.0))
        new_len = max(16, int(round(arr.shape[0] / factor)))
        old_idx = np.linspace(0.0, arr.shape[0] - 1, new_len, dtype=np.float64)
    else:
        old_idx = None

    w = max(0.0, min(0.5, float(warmth)))

    def _polish_channel(ch: np.ndarray) -> np.ndarray:
        out = np.interp(old_idx, np.arange(ch.shape[0]), ch) if old_idx is not None else ch.copy()
        if out.size > 8 and w > 0.01:
            # Gentle 3-tap warm low-mid body + sibilance de-harshing (no metallic comb artifacts)
            smooth = np.empty_like(out)
            smooth[0] = out[0]
            smooth[-1] = out[-1]
            smooth[1:-1] = 0.25 * out[:-2] + 0.50 * out[1:-1] + 0.25 * out[2:]
            out = (1.0 - w) * out + w * smooth
        # Gentle soft-knee vocal warmth compression so quiet emotional dips stay audible
        out = np.tanh(out * 1.15) / np.tanh(1.15)
        # 6ms clickless cosine fade-in / fade-out
        fade = min(int(sample_rate * 0.006), out.size // 4)
        if fade >= 2:
            ramp = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, fade)))
            out[:fade] *= ramp
            out[-fade:] *= ramp[::-1]
        return out

    if arr.ndim == 1:
        polished = _polish_channel(arr)
        return np.clip(polished, -1.0, 1.0).astype(np.float32), sample_rate
    channels = [_polish_channel(arr[:, c]) for c in range(arr.shape[1])]
    return np.clip(np.stack(channels, axis=1), -1.0, 1.0).astype(np.float32), sample_rate
