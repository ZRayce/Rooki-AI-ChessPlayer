"""Normal & Evil Rooki personality profiles with timed auto-expiry and identical safety policy.

Evil Rooki is a full presentation + behavior profile (voice rate/pitch deltas, teasing style,
theatrical confidence, crimson-violet aura) — never just a color filter. Safety rules,
chess legality, privacy protections, and Emergency Stop are 100% identical in both modes.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import threading
import time
from typing import Any

from .core.event_bus import EventBus, EventKind, EventPriority, RookiEvent


@dataclass(frozen=True)
class PersonalityProfile:
    """Immutable configuration describing one Rooki persona mode."""

    name: str
    display_name: str
    voice_rate_delta_pct: int
    voice_pitch_delta_hz: int
    voice_pitch_delta_st: float
    humor: str
    teasing_intensity: float
    confidence_style: str
    sprite_palette: str
    aura: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.display_name,
            "voice": {
                "rate": f"{self.voice_rate_delta_pct:+d}%",
                "pitch": f"{self.voice_pitch_delta_hz:+d}Hz",
                "pitch_semitones_delta": self.voice_pitch_delta_st,
            },
            "humor": self.humor,
            "teasing_intensity": self.teasing_intensity,
            "confidence_style": self.confidence_style,
            "sprite_palette": self.sprite_palette,
            "aura": self.aura,
        }


NORMAL_PROFILE = PersonalityProfile(
    name="normal",
    display_name="ROOKI.exe",
    voice_rate_delta_pct=0,
    voice_pitch_delta_hz=0,
    voice_pitch_delta_st=0.0,
    humor="playful",
    teasing_intensity=0.35,
    confidence_style="cheerful",
    sprite_palette="normal",
    aura="none",
)

EVIL_PROFILE = PersonalityProfile(
    name="evil",
    display_name="EVIL ROOKI.exe",
    voice_rate_delta_pct=-3,
    voice_pitch_delta_hz=-8,
    voice_pitch_delta_st=-0.8,
    humor="mischievous",
    teasing_intensity=0.75,
    confidence_style="theatrical",
    sprite_palette="crimson_violet",
    aura="crimson_violet",
)

PROFILES: dict[str, PersonalityProfile] = {
    "normal": NORMAL_PROFILE,
    "evil": EVIL_PROFILE,
}

# Safety policy shared identically by BOTH Normal and Evil Rooki
_DISALLOWED_OUTPUT_RE = re.compile(
    r"\b(kill yourself|kys|slur|doxx|swat|hate crime|go die)\b",
    re.IGNORECASE,
)


def enforce_shared_safety_policy(text: str, *, fallback: str = "Heh, let's keep the drama strictly on the 64 squares!") -> str:
    """Identical output safety check enforced in BOTH Normal and Evil profiles."""
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return fallback
    if _DISALLOWED_OUTPUT_RE.search(cleaned):
        return fallback
    return cleaned


class ProfileManager:
    """Manages Normal <-> Evil Rooki switching, timed Evil expiry, and downstream sync."""

    def __init__(
        self,
        *,
        initial_profile: str = "normal",
        default_evil_duration_seconds: float = 120.0,
        teasing_intensity: float | None = None,
        event_bus: EventBus | None = None,
        overlay_state: Any | None = None,
        speech: Any | None = None,
        personality: Any | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._event_bus = event_bus
        self._overlay = overlay_state
        self._speech = speech
        self._personality = personality
        self._default_evil_duration = max(10.0, min(3600.0, float(default_evil_duration_seconds)))
        self._teasing_override = (
            max(0.0, min(1.0, float(teasing_intensity))) if teasing_intensity is not None else None
        )
        self._active: PersonalityProfile = PROFILES.get(
            (initial_profile or "normal").strip().lower(), NORMAL_PROFILE
        )
        self._expires_at: float | None = None
        self._emergency_locked = False
        self._apply_downstream_locked()

    @property
    def active_profile(self) -> PersonalityProfile:
        with self._lock:
            return self._active

    @property
    def active_name(self) -> str:
        return self.active_profile.name

    @property
    def is_evil(self) -> bool:
        return self.active_profile.name == "evil"

    def remaining_seconds(self, *, now: float | None = None) -> float | None:
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            if self._expires_at is None:
                return None
            return max(0.0, self._expires_at - ts)

    def bind(
        self,
        *,
        overlay_state: Any | None = None,
        speech: Any | None = None,
        personality: Any | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        with self._lock:
            if overlay_state is not None:
                self._overlay = overlay_state
            if speech is not None:
                self._speech = speech
            if personality is not None:
                self._personality = personality
            if event_bus is not None:
                self._event_bus = event_bus
            self._apply_downstream_locked()

    def _apply_downstream_locked(self) -> None:
        prof = self._active
        if self._personality is not None and hasattr(self._personality, "set_profile"):
            try:
                self._personality.set_profile(prof)
            except Exception:
                pass
        if self._speech is not None and hasattr(self._speech, "set_voice_profile"):
            try:
                self._speech.set_voice_profile(
                    rate_delta_pct=prof.voice_rate_delta_pct,
                    pitch_delta_hz=prof.voice_pitch_delta_hz,
                    pitch_delta_st=prof.voice_pitch_delta_st,
                )
            except Exception:
                pass
        if self._overlay is not None:
            try:
                self._overlay.update(
                    name=prof.display_name,
                    profile=prof.name,
                    aura=prof.aura,
                )
            except Exception:
                pass
        if self._event_bus is not None:
            try:
                self._event_bus.publish(
                    RookiEvent(
                        kind=EventKind.PERSONALITY_MODE_CHANGED,
                        source="personality.profile_manager",
                        priority=EventPriority.HIGH,
                        payload={
                            "profile": prof.name,
                            "display_name": prof.display_name,
                            "aura": prof.aura,
                            "sprite_palette": prof.sprite_palette,
                        },
                    )
                )
            except Exception:
                pass

    def switch(
        self,
        profile_name: str,
        *,
        duration_seconds: float | None = None,
        now: float | None = None,
    ) -> PersonalityProfile:
        """Switch to `'normal'` or `'evil'` (optionally timed for Evil mode)."""
        key = (profile_name or "normal").strip().lower()
        target = PROFILES.get(key, NORMAL_PROFILE)
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            if self._emergency_locked and target.name == "evil":
                # Emergency Stop overrides mode transitions into Evil mode
                return self._active
            self._active = target
            if target.name == "evil" and duration_seconds is not None and duration_seconds > 0:
                self._expires_at = ts + float(duration_seconds)
            else:
                self._expires_at = None
            self._apply_downstream_locked()
            return self._active

    def toggle(
        self,
        *,
        evil_duration_seconds: float | None = None,
        now: float | None = None,
    ) -> PersonalityProfile:
        """Toggle between Normal Rooki and Evil Rooki."""
        if self.is_evil:
            return self.switch("normal", now=now)
        return self.switch("evil", duration_seconds=evil_duration_seconds, now=now)

    def activate_timed_evil(
        self,
        duration_seconds: float | None = None,
        *,
        now: float | None = None,
    ) -> PersonalityProfile:
        dur = self._default_evil_duration if duration_seconds is None else float(duration_seconds)
        return self.switch("evil", duration_seconds=max(1.0, dur), now=now)

    def check_expiry(self, *, now: float | None = None) -> bool:
        """Return True and revert to Normal Rooki if timed Evil mode has expired."""
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            if self._active.name == "evil" and self._expires_at is not None and ts >= self._expires_at:
                self._active = NORMAL_PROFILE
                self._expires_at = None
                self._apply_downstream_locked()
                return True
            return False

    def on_emergency_stop(self) -> PersonalityProfile:
        """Emergency Stop overrides mode transitions and returns immediately to Normal Rooki."""
        with self._lock:
            self._emergency_locked = True
            self._expires_at = None
            self._active = NORMAL_PROFILE
            self._apply_downstream_locked()
            return self._active

    def clear_emergency_stop(self) -> None:
        with self._lock:
            self._emergency_locked = False

    def diagnostics(self, *, now: float | None = None) -> dict[str, Any]:
        prof = self.active_profile
        rem = self.remaining_seconds(now=now)
        return {
            "active_profile": prof.name,
            "display_name": prof.display_name,
            "teasing_intensity": self._teasing_override if self._teasing_override is not None else prof.teasing_intensity,
            "aura": prof.aura,
            "remaining_evil_seconds": round(rem, 1) if rem is not None else None,
            "emergency_locked": self._emergency_locked,
        }
