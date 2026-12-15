"""Zero-dead-air Stream Director: deterministic ambient activity planner.

Reduces awkward stream silence WITHOUT ever talking over the creator, interrupting
high-priority chess/safety events, making chess claims when board vision is uncertain,
or bypassing the speech scheduler and Emergency Stop.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import threading
import time
from typing import Any

from .commentary_scheduler import CommentaryPriority, CommentaryScheduler, EmotionState
from .core.event_bus import EventBus, EventKind, EventPriority, RookiEvent
from .personality_profiles import NORMAL_PROFILE, PersonalityProfile, enforce_shared_safety_policy


@dataclass(frozen=True)
class DirectorDecision:
    """Outcome of a single StreamDirector evaluation tick."""

    action: str  # "silence" or one of the ambient categories
    text: str = ""
    emotion: EmotionState = EmotionState.AMUSED
    reason: str = ""
    submitted: bool = False


_TRIVIA_LINES: tuple[str, ...] = (
    "Fun chess fact: a rook controls exactly 14 squares from any square on an empty board — maximum elegance!",
    "Chess trivia! The longest possible number of legal moves in a single chess position is 218!",
    "Did you know? The word 'checkmate' comes from the Persian phrase 'Shah Mat' — the king is helpless!",
    "Rook tip: rooks belong behind passed pawns, whether they're yours or your opponent's!",
)

_CREATOR_QUESTIONS: tuple[str, ...] = (
    "Hey boss, are we playing solid positional chess today or pure tactical chaos?",
    "Quick check-in: what opening do you want to try next game?",
    "Do you prefer wild sacrifices or clean endgame grinds?",
)

_POLL_SUGGESTIONS: tuple[str, ...] = (
    "Chat! Should we run a quick !vote on the next move or keep it classic?",
    "Idea for chat: vote on which opening Rooki should play next game!",
)


class StreamDirector:
    """Deterministic silence-aware stream director coordinated with CommentaryScheduler."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        minimum_idle_seconds: float = 25.0,
        ambient_cooldown_seconds: float = 60.0,
        quiet_mode: bool = False,
        max_ambient_lines_per_10_minutes: int = 4,
        scheduler: CommentaryScheduler | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self.enabled = bool(enabled)
        self.minimum_idle_seconds = max(5.0, float(minimum_idle_seconds))
        self.ambient_cooldown_seconds = max(10.0, float(ambient_cooldown_seconds))
        self.quiet_mode = bool(quiet_mode)
        self.max_ambient_lines_per_10_minutes = max(1, min(30, int(max_ambient_lines_per_10_minutes)))
        self._scheduler = scheduler
        self._event_bus = event_bus

        now = time.monotonic()
        self._last_rooki_spoke_at: float = now
        self._last_creator_spoke_at: float = now
        self._last_chat_at: float = now
        self._last_ambient_at: float = -1e9
        self._ambient_window: deque[float] = deque(maxlen=64)

        self._tts_busy: bool = False
        self._creator_speaking: bool = False
        self._move_pending: bool = False
        self._game_uncertain: bool = False
        self._active_poll: bool = False
        self._emergency_stopped: bool = False
        self._game_phase: str = "opening"
        self._verified_position_summary: str = ""
        self._recent_chat_topic: str = ""
        self._context_revision: int = 0
        self._profile: PersonalityProfile = NORMAL_PROFILE

        self._last_category: str = ""
        self._category_idx: dict[str, int] = {}
        self._last_decision_reason: str = "initialized"
        self._last_selected_action: str = "silence"

    def update_state(
        self,
        *,
        tts_busy: bool | None = None,
        creator_speaking: bool | None = None,
        move_pending: bool | None = None,
        game_uncertain: bool | None = None,
        active_poll: bool | None = None,
        quiet_mode: bool | None = None,
        emergency_stopped: bool | None = None,
        game_phase: str | None = None,
        verified_position_summary: str | None = None,
        recent_chat_topic: str | None = None,
        context_revision: int | None = None,
        profile: PersonalityProfile | None = None,
        now: float | None = None,
    ) -> None:
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            if tts_busy is not None:
                self._tts_busy = bool(tts_busy)
                if tts_busy:
                    self._last_rooki_spoke_at = ts
            if creator_speaking is not None:
                self._creator_speaking = bool(creator_speaking)
                if creator_speaking:
                    self._last_creator_spoke_at = ts
            if move_pending is not None:
                self._move_pending = bool(move_pending)
            if game_uncertain is not None:
                self._game_uncertain = bool(game_uncertain)
            if active_poll is not None:
                self._active_poll = bool(active_poll)
            if quiet_mode is not None:
                self.quiet_mode = bool(quiet_mode)
            if emergency_stopped is not None:
                self._emergency_stopped = bool(emergency_stopped)
            if game_phase is not None:
                self._game_phase = str(game_phase)[:24]
            if verified_position_summary is not None:
                self._verified_position_summary = str(verified_position_summary)[:160]
            if recent_chat_topic is not None:
                self._recent_chat_topic = str(recent_chat_topic)[:140]
                self._last_chat_at = ts
            if context_revision is not None:
                rev = int(context_revision)
                if rev != self._context_revision:
                    self._context_revision = rev
                    if self._scheduler is not None:
                        self._scheduler.invalidate_stale_context(rev)
            if profile is not None:
                self._profile = profile

    def mark_rooki_spoke(self, *, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            self._last_rooki_spoke_at = ts

    def mark_creator_spoke(self, *, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            self._last_creator_spoke_at = ts

    def mark_chat_activity(self, topic: str = "", *, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            self._last_chat_at = ts
            if topic:
                self._recent_chat_topic = str(topic)[:140]

    def _emit_bus(self, kind: EventKind, payload: dict[str, Any]) -> None:
        if self._event_bus is None:
            return
        try:
            self._event_bus.publish(
                RookiEvent(kind=kind, source="stream.director", priority=EventPriority.LOW, payload=payload)
            )
        except Exception:
            pass

    def _next_from_pool(self, category: str, pool: tuple[str, ...]) -> str:
        idx = self._category_idx.get(category, 0)
        line = pool[idx % len(pool)]
        self._category_idx[category] = idx + 1
        return line

    def evaluate(self, *, now: float | None = None) -> DirectorDecision:
        """Deterministically choose an ambient candidate (or silence) and optionally schedule it."""
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            # 1. Hard safety & politeness suppression rules (evaluated BEFORE any LLM/phrasing)
            if self._emergency_stopped:
                return self._record_silence("emergency_stop")
            if not self.enabled:
                return self._record_silence("disabled")
            if self.quiet_mode:
                return self._record_silence("quiet_mode")
            if self._creator_speaking:
                return self._record_silence("creator_speaking")
            if self._tts_busy:
                return self._record_silence("tts_busy")
            if self._move_pending:
                return self._record_silence("move_pending")

            # 2. Idle threshold & cooldown checks
            idle_rooki = ts - self._last_rooki_spoke_at
            idle_creator = ts - self._last_creator_spoke_at
            effective_idle = min(idle_rooki, idle_creator)
            if effective_idle < self.minimum_idle_seconds:
                return self._record_silence("below_idle_threshold")

            if (ts - self._last_ambient_at) < self.ambient_cooldown_seconds:
                return self._record_silence("ambient_cooldown")

            # 3. Rolling 10-minute ambient rate cap
            while self._ambient_window and (ts - self._ambient_window[0]) > 600.0:
                self._ambient_window.popleft()
            if len(self._ambient_window) >= self.max_ambient_lines_per_10_minutes:
                return self._record_silence("rate_cap_10m")

            # 4. Deterministic candidate scoring (avoid repeating the last category!)
            candidates: list[tuple[int, str]] = []
            if not self._game_uncertain and self._verified_position_summary:
                candidates.append((80, "chess_observation"))
                candidates.append((68, "position_recap"))
            if self._recent_chat_topic:
                candidates.append((74, "chat_prompt"))
            if not self._active_poll:
                candidates.append((58, "poll_suggestion"))
            candidates.append((62, "creator_question"))
            candidates.append((55, "chess_trivia"))

            # Penalize repeating the immediately previous ambient category
            scored = [
                (score - (45 if cat == self._last_category else 0), cat)
                for score, cat in candidates
            ]
            scored.sort(key=lambda pair: pair[0], reverse=True)
            chosen_cat = scored[0][1] if scored else "silence"
            if chosen_cat == "silence":
                return self._record_silence("silence_chosen")

            line, emotion = self._compose_candidate_locked(chosen_cat)
            if not line:
                return self._record_silence("empty_candidate")

            self._last_category = chosen_cat
            self._last_ambient_at = ts
            self._last_rooki_spoke_at = ts
            self._ambient_window.append(ts)
            self._last_selected_action = chosen_cat
            self._last_decision_reason = f"selected:{chosen_cat}"
            rev = self._context_revision

        self._emit_bus(
            EventKind.STREAM_SILENCE_THRESHOLD_REACHED,
            {"idle_seconds": round(effective_idle, 1)},
        )
        self._emit_bus(
            EventKind.STREAM_AMBIENT_PROMPT_REQUESTED,
            {"category": chosen_cat, "profile": self._profile.name},
        )

        submitted = False
        if self._scheduler is not None:
            submitted = self._scheduler.submit(
                line,
                emotion=emotion,
                priority=CommentaryPriority.AMBIENT,
                source=f"director:{chosen_cat}",
                ttl_seconds=12.0,
                interrupt=False,
                context_revision=rev,
                now=ts,
            )

        return DirectorDecision(
            action=chosen_cat,
            text=line,
            emotion=emotion,
            reason=f"selected:{chosen_cat}",
            submitted=submitted,
        )

    def _compose_candidate_locked(self, category: str) -> tuple[str, EmotionState]:
        is_evil = self._profile.name == "evil"
        if category == "chess_observation":
            prefix = "Evil Rooki observes:" if is_evil else "Quick board check:"
            text = f"{prefix} {self._verified_position_summary}"
            return enforce_shared_safety_policy(text), (EmotionState.CONFIDENT if is_evil else EmotionState.CURIOUS)
        if category == "position_recap":
            text = f"We're in the {self._game_phase} — {self._verified_position_summary}"
            return enforce_shared_safety_policy(text), EmotionState.AMUSED
        if category == "chat_prompt":
            topic = self._recent_chat_topic
            self._recent_chat_topic = ""
            text = f"Chat brought up something fun earlier: {topic[:90]} — what do you think?"
            return enforce_shared_safety_policy(text), EmotionState.CURIOUS
        if category == "poll_suggestion":
            return enforce_shared_safety_policy(self._next_from_pool("poll", _POLL_SUGGESTIONS)), EmotionState.EXCITED
        if category == "creator_question":
            return enforce_shared_safety_policy(self._next_from_pool("creator", _CREATOR_QUESTIONS)), EmotionState.AMUSED
        return enforce_shared_safety_policy(self._next_from_pool("trivia", _TRIVIA_LINES)), EmotionState.AMUSED

    def _record_silence(self, reason: str) -> DirectorDecision:
        self._last_selected_action = "silence"
        self._last_decision_reason = reason
        return DirectorDecision(action="silence", text="", reason=reason, submitted=False)

    def diagnostics(self, *, now: float | None = None) -> dict[str, Any]:
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            while self._ambient_window and (ts - self._ambient_window[0]) > 600.0:
                self._ambient_window.popleft()
            return {
                "enabled": self.enabled,
                "quiet_mode": self.quiet_mode,
                "emergency_stopped": self._emergency_stopped,
                "creator_speaking": self._creator_speaking,
                "game_uncertain": self._game_uncertain,
                "ambient_lines_last_10m": len(self._ambient_window),
                "max_ambient_lines_per_10_minutes": self.max_ambient_lines_per_10_minutes,
                "last_selected_action": self._last_selected_action,
                "last_decision_reason": self._last_decision_reason,
            }
