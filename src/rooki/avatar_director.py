"""2.5D Avatar Director: maps verified Rooki events to expressions, spring motion, and bounded effects.

All chess reactions strictly require verified chess facts (never unverified vision guesses
or raw SAN string heuristics). Effects carry explicit lifetimes (TTL) and automatically
expire so they can never accumulate indefinitely.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import threading
import time
from typing import Any

from .core.event_bus import EventBus, EventKind, RookiEvent


VALID_EXPRESSIONS = frozenset({
    "idle", "happy", "smug", "surprised", "blink", "wink", "excited", "blush", "cry", "angry", "evil",
})
VALID_MOUTHS = frozenset({"closed", "half_open", "wide_open"})
VALID_LOOK_TARGETS = frozenset({"camera", "board", "chat", "creator"})
VALID_EFFECTS = frozenset({
    "golden_sparkles",
    "chess_pieces",
    "accent_pulse",
    "checkmate_burst",
    "rain_shake",
    "hearts",
    "evil_aura",
    "star_burst",
})

# Expression -> OverlayState emotion/mood pair
_EXPRESSION_TO_OVERLAY: dict[str, tuple[str, str]] = {
    "idle": ("amused", "happy"),
    "happy": ("amused", "happy"),
    "smug": ("confident", "smug"),
    "surprised": ("surprised", "dramatic"),
    "blink": ("amused", "happy"),
    "wink": ("wink", "wink"),
    "excited": ("excited", "excited"),
    "blush": ("shy", "shy"),
    "cry": ("disappointed", "heartbreak"),
    "angry": ("angry", "angry"),
    "evil": ("smug", "confident"),
}


@dataclass
class AvatarState:
    """Validated, serializable 2.5D avatar state shared with OBS & desktop renderers."""

    expression: str = "idle"
    mouth: str = "closed"
    speaking: bool = False
    amplitude: float = 0.0
    motion_energy: float = 0.0
    look_target: str = "camera"
    zoom: float = 1.0
    active_effects: list[str] = field(default_factory=list)
    profile: str = "normal"
    aura: str = "none"
    low_effects: bool = False
    reduced_motion: bool = False

    def clamped(self) -> "AvatarState":
        expr = self.expression if self.expression in VALID_EXPRESSIONS else "idle"
        mouth = self.mouth if self.mouth in VALID_MOUTHS else "closed"
        target = self.look_target if self.look_target in VALID_LOOK_TARGETS else "camera"
        effects = [e for e in self.active_effects if e in VALID_EFFECTS][:8]
        prof = self.profile if self.profile in {"normal", "evil"} else "normal"
        return AvatarState(
            expression=expr,
            mouth=mouth if self.speaking else "closed",
            speaking=bool(self.speaking),
            amplitude=round(max(0.0, min(1.0, float(self.amplitude))), 4) if self.speaking else 0.0,
            motion_energy=round(max(0.0, min(1.0, float(self.motion_energy))), 4),
            look_target=target,
            zoom=round(max(0.85, min(1.25, float(self.zoom))), 4),
            active_effects=effects,
            profile=prof,
            aura=str(self.aura or "none")[:32],
            low_effects=bool(self.low_effects),
            reduced_motion=bool(self.reduced_motion),
        )

    def to_dict(self) -> dict[str, Any]:
        c = self.clamped()
        return {
            "expression": c.expression,
            "mouth": c.mouth,
            "speaking": c.speaking,
            "amplitude": c.amplitude,
            "motion_energy": c.motion_energy,
            "look_target": c.look_target,
            "zoom": c.zoom,
            "active_effects": list(c.active_effects),
            "profile": c.profile,
            "aura": c.aura,
            "low_effects": c.low_effects,
            "reduced_motion": c.reduced_motion,
        }


@dataclass
class SpringMotion:
    """Frame-rate-independent damped harmonic spring with dt clamping."""

    position: float = 0.0
    velocity: float = 0.0
    stiffness: float = 140.0
    damping: float = 16.0
    max_dt: float = 0.05

    def step(self, target: float, dt: float) -> float:
        clamped_dt = max(0.0, min(self.max_dt, float(dt)))
        if clamped_dt <= 0.0:
            return self.position
        force = self.stiffness * (float(target) - self.position) - self.damping * self.velocity
        self.velocity += force * clamped_dt
        self.position += self.velocity * clamped_dt
        # Clamp runaway numerical drift
        self.position = max(-50.0, min(50.0, self.position))
        self.velocity = max(-500.0, min(500.0, self.velocity))
        return self.position

    def reset(self) -> None:
        self.position = 0.0
        self.velocity = 0.0


@dataclass
class _TimedEffect:
    name: str
    expires_at: float
    low_priority: bool = True


class AvatarDirector:
    """Consumes verified Rooki events and drives `AvatarState` + optional `OverlayState`."""

    def __init__(
        self,
        *,
        overlay_state: Any | None = None,
        low_effects: bool = False,
        reduced_motion: bool = False,
        max_particles: int = 80,
    ) -> None:
        self._lock = threading.Lock()
        self._overlay = overlay_state
        self._state = AvatarState(
            low_effects=bool(low_effects),
            reduced_motion=bool(reduced_motion),
        )
        self._max_particles = max(10, min(200, int(max_particles)))
        self._effects: list[_TimedEffect] = []
        self._zoom_reset_at: float = 0.0
        self._render_errors: int = 0
        self._updates: int = 0
        self._unsubscribers: list[Any] = []

    @property
    def max_particles(self) -> int:
        return self._max_particles

    def attach(self, bus: EventBus) -> None:
        """Subscribe to relevant verified chess, voice, chat, personality, and safety events."""
        kinds = (
            EventKind.MOVE_VERIFIED,
            EventKind.PIECE_CAPTURED,
            EventKind.CHECK_DETECTED,
            EventKind.CHECKMATE_DETECTED,
            EventKind.TACTIC_DETECTED,
            EventKind.BLUNDER_DETECTED,
            EventKind.PUZZLE_COMPLETED,
            EventKind.TTS_AUDIO_FRAME,
            EventKind.SPEECH_OUTPUT_STARTED,
            EventKind.SPEECH_OUTPUT_FINISHED,
            EventKind.TTS_INTERRUPTED,
            EventKind.CREATOR_SPEECH_STARTED,
            EventKind.PERSONALITY_MODE_CHANGED,
            EventKind.AVATAR_EXPRESSION_CHANGED,
            EventKind.AVATAR_EFFECT_REQUESTED,
            EventKind.CHAT_MESSAGE_SELECTED,
            EventKind.EMERGENCY_STOP_REQUESTED,
        )
        for kind in kinds:
            self._unsubscribers.append(bus.subscribe(kind, self.handle_event))

    def detach(self) -> None:
        for unsub in self._unsubscribers:
            try:
                unsub()
            except Exception:
                pass
        self._unsubscribers.clear()

    def _prune_expired_locked(self, now: float) -> None:
        self._effects = [ef for ef in self._effects if ef.expires_at > now]
        if self._zoom_reset_at > 0.0 and now >= self._zoom_reset_at:
            self._state.zoom = 1.0
            self._zoom_reset_at = 0.0
        # Keep persistent evil_aura active whenever profile is evil
        active_names = [ef.name for ef in self._effects]
        if self._state.profile == "evil" and "evil_aura" not in active_names:
            active_names.append("evil_aura")
        self._state.active_effects = active_names[:8]

    def _add_effect_locked(
        self,
        name: str,
        *,
        ttl: float = 2.6,
        now: float,
        low_priority: bool = True,
    ) -> None:
        if name not in VALID_EFFECTS:
            return
        if self._state.reduced_motion and name in {"rain_shake", "checkmate_burst"}:
            # Keep subtle visual cue without motion shake
            return
        expires_at = now + max(0.3, min(15.0, float(ttl)))
        self._effects = [ef for ef in self._effects if ef.name != name]
        self._effects.append(_TimedEffect(name=name, expires_at=expires_at, low_priority=low_priority))
        # Cap total concurrent effects cleanly
        if len(self._effects) > 6:
            self._effects = self._effects[-6:]

    def _sync_overlay_locked(self) -> None:
        if self._overlay is None:
            return
        snap = self._state.clamped()
        emo, mood = _EXPRESSION_TO_OVERLAY.get(snap.expression, ("amused", "happy"))
        try:
            self._overlay.update(
                mood=mood,
                emotion=emo,
                avatar_state=("speaking" if snap.speaking else "idle"),
                lip_rms=snap.amplitude,
                lip_mouth=snap.mouth,
                motion_energy=snap.motion_energy,
                look_target=snap.look_target,
                avatar_zoom=snap.zoom,
                active_effects=snap.active_effects,
                profile=snap.profile,
                aura=snap.aura,
                low_effects=snap.low_effects,
                reduced_motion=snap.reduced_motion,
            )
        except Exception:
            self._render_errors += 1

    def state(self, *, now: float | None = None) -> AvatarState:
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            self._prune_expired_locked(ts)
            return self._state.clamped()

    def set_performance_mode(
        self,
        *,
        low_effects: bool | None = None,
        reduced_motion: bool | None = None,
    ) -> AvatarState:
        now = time.monotonic()
        with self._lock:
            if low_effects is not None:
                self._state.low_effects = bool(low_effects)
            if reduced_motion is not None:
                self._state.reduced_motion = bool(reduced_motion)
                if self._state.reduced_motion:
                    self._state.zoom = 1.0
                    self._zoom_reset_at = 0.0
            self._prune_expired_locked(now)
            self._sync_overlay_locked()
            return self._state.clamped()

    def trigger_headpat(self, *, now: float | None = None) -> AvatarState:
        """Trigger a friendly headpat reaction (blush + hearts)."""
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            self._state.expression = "blush"
            self._state.look_target = "camera"
            self._state.motion_energy = 0.55
            self._add_effect_locked("hearts", ttl=3.0, now=ts)
            self._prune_expired_locked(ts)
            self._updates += 1
            self._sync_overlay_locked()
            return self._state.clamped()

    def handle_event(self, event: RookiEvent, *, now: float | None = None) -> AvatarState:
        """Apply a single typed RookiEvent to the avatar layers."""
        ts = time.monotonic() if now is None else float(now)
        payload = event.payload or {}
        kind = event.kind

        with self._lock:
            self._prune_expired_locked(ts)

            if kind == EventKind.EMERGENCY_STOP_REQUESTED:
                self._effects.clear()
                self._state.speaking = False
                self._state.mouth = "closed"
                self._state.amplitude = 0.0
                self._state.motion_energy = 0.0
                self._state.zoom = 1.0
                self._zoom_reset_at = 0.0
                self._state.expression = "idle"
                self._state.look_target = "camera"

            elif kind == EventKind.CREATOR_SPEECH_STARTED:
                # Yield immediately to creator: clear low-priority effects & look at creator
                self._effects = [ef for ef in self._effects if not ef.low_priority]
                self._state.look_target = "creator"
                self._state.motion_energy = 0.2

            elif kind == EventKind.TTS_AUDIO_FRAME:
                speaking = bool(payload.get("speaking", False))
                self._state.speaking = speaking
                self._state.mouth = str(payload.get("mouth", "closed")) if speaking else "closed"
                self._state.amplitude = float(payload.get("rms", 0.0)) if speaking else 0.0
                self._state.motion_energy = min(1.0, self._state.amplitude * 1.4) if speaking else 0.0

            elif kind == EventKind.SPEECH_OUTPUT_STARTED:
                self._state.speaking = True

            elif kind in {EventKind.SPEECH_OUTPUT_FINISHED, EventKind.TTS_INTERRUPTED}:
                self._state.speaking = False
                self._state.mouth = "closed"
                self._state.amplitude = 0.0
                self._state.motion_energy = 0.0

            elif kind == EventKind.PERSONALITY_MODE_CHANGED:
                prof = str(payload.get("profile", "normal")).lower()
                if prof in {"normal", "evil"}:
                    self._state.profile = prof
                    self._state.aura = str(payload.get("aura", "crimson_violet" if prof == "evil" else "none"))
                    if prof == "evil":
                        self._state.expression = "smug"
                        self._add_effect_locked("evil_aura", ttl=8.0, now=ts, low_priority=False)
                    else:
                        self._effects = [ef for ef in self._effects if ef.name != "evil_aura"]
                        self._state.expression = "idle"

            elif kind == EventKind.TACTIC_DETECTED:
                # Only trigger brilliant-move celebration on trusted verified engine facts
                if bool(payload.get("verified", True)) and bool(payload.get("brilliant", False)):
                    self._state.expression = "excited" if self._state.profile == "normal" else "smug"
                    self._state.look_target = "board"
                    self._state.motion_energy = 0.85
                    self._add_effect_locked("golden_sparkles", ttl=3.2, now=ts)

            elif kind == EventKind.PIECE_CAPTURED:
                if bool(payload.get("verified", True)):
                    self._state.expression = "smug" if self._state.profile == "evil" else "happy"
                    self._state.look_target = "board"
                    self._state.motion_energy = 0.65
                    self._add_effect_locked("chess_pieces", ttl=2.4, now=ts)

            elif kind == EventKind.MOVE_VERIFIED:
                self._state.look_target = "board"
                if bool(payload.get("brilliant", False)):
                    self._state.expression = "excited"
                    self._add_effect_locked("golden_sparkles", ttl=3.0, now=ts)
                elif bool(payload.get("capture", False)):
                    self._state.expression = "smug" if self._state.profile == "evil" else "happy"
                    self._add_effect_locked("chess_pieces", ttl=2.2, now=ts)

            elif kind == EventKind.CHECK_DETECTED:
                if bool(payload.get("verified", True)):
                    self._state.expression = "surprised"
                    self._state.look_target = "board"
                    self._state.motion_energy = 0.75
                    self._add_effect_locked("accent_pulse", ttl=2.0, now=ts)

            elif kind == EventKind.CHECKMATE_DETECTED:
                if bool(payload.get("verified", True)):
                    rooki_won = bool(payload.get("rooki_won", False))
                    if rooki_won:
                        self._state.expression = "excited"
                        self._state.motion_energy = 1.0
                        if not self._state.reduced_motion:
                            self._state.zoom = 1.08
                            self._zoom_reset_at = ts + 4.0
                        self._add_effect_locked("checkmate_burst", ttl=4.0, now=ts, low_priority=False)
                    else:
                        self._state.expression = "angry" if self._state.profile == "evil" else "cry"
                        self._state.motion_energy = 0.8
                        self._add_effect_locked("rain_shake", ttl=3.5, now=ts, low_priority=False)

            elif kind == EventKind.BLUNDER_DETECTED:
                if bool(payload.get("verified", True)):
                    self._state.expression = "cry" if bool(payload.get("by_rooki", False)) else "smug"
                    self._state.look_target = "board"
                    self._state.motion_energy = 0.65

            elif kind == EventKind.PUZZLE_COMPLETED:
                self._state.expression = "excited"
                self._state.motion_energy = 0.85
                self._add_effect_locked("star_burst", ttl=3.0, now=ts)

            elif kind == EventKind.CHAT_MESSAGE_SELECTED:
                self._state.look_target = "chat"

            elif kind == EventKind.AVATAR_EXPRESSION_CHANGED:
                expr = str(payload.get("expression", "")).lower()
                if expr in VALID_EXPRESSIONS:
                    self._state.expression = expr

            elif kind == EventKind.AVATAR_EFFECT_REQUESTED:
                eff = str(payload.get("effect", "")).lower()
                ttl = float(payload.get("ttl", 2.8))
                if eff == "headpat":
                    self._state.expression = "blush"
                    self._add_effect_locked("hearts", ttl=ttl, now=ts)
                elif eff in VALID_EFFECTS:
                    self._add_effect_locked(eff, ttl=ttl, now=ts)

            self._prune_expired_locked(ts)
            self._updates += 1
            self._sync_overlay_locked()
            return self._state.clamped()

    def diagnostics(self) -> dict[str, Any]:
        st = self.state()
        return {
            "expression": st.expression,
            "mouth": st.mouth,
            "amplitude": st.amplitude,
            "profile": st.profile,
            "active_effects": st.active_effects,
            "low_effects": st.low_effects,
            "reduced_motion": st.reduced_motion,
            "max_particles": self._max_particles,
            "updates": self._updates,
            "render_errors": self._render_errors,
        }
