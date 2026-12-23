"""Thread-safe typed event bus with priorities, bounded queues, expiry, deduplication, and metrics.

Events report verified facts and lifecycle signals across Rooki subsystems.
Events never directly execute unsafe actions and never retain secrets or raw audio buffers.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum, IntEnum
import heapq
import re
import threading
import time
from typing import Any, Callable
import uuid


class EventPriority(IntEnum):
    """Delivery and overflow priority levels (higher value = higher priority)."""

    LOW = 10
    NORMAL = 20
    HIGH = 30
    CRITICAL = 100


class EventKind(str, Enum):
    """Canonical Rooki lifecycle, perception, chess, voice, chat, avatar, and safety events."""

    # Perception & window lifecycle
    WINDOW_SELECTED = "WindowSelected"
    CAPTURE_STARTED = "CaptureStarted"
    CAPTURE_LOST = "CaptureLost"
    BOARD_LOCATED = "BoardLocated"
    BOARD_GEOMETRY_CHANGED = "BoardGeometryChanged"
    SQUARE_PREDICTIONS_UPDATED = "SquarePredictionsUpdated"
    POSITION_CANDIDATE_CREATED = "PositionCandidateCreated"
    POSITION_VERIFIED = "PositionVerified"
    POSITION_REJECTED = "PositionRejected"
    OPPONENT_MOVE_DETECTED = "OpponentMoveDetected"
    ENGINE_ANALYSIS_STARTED = "EngineAnalysisStarted"
    ENGINE_ANALYSIS_UPDATED = "EngineAnalysisUpdated"
    MOVE_SELECTED = "MoveSelected"
    MOVE_APPROVED = "MoveApproved"
    MOVE_EXECUTION_STARTED = "MoveExecutionStarted"
    MOVE_EXECUTION_COMPLETED = "MoveExecutionCompleted"
    MOVE_VERIFICATION_FAILED = "MoveVerificationFailed"

    # Verified chess domain events (v2.4)
    GAME_STARTED = "game.started"
    GAME_FINISHED = "GameFinished"
    MOVE_OBSERVED = "move.observed"
    MOVE_VERIFIED = "move.verified"
    MOVE_REJECTED = "move.rejected"
    PIECE_CAPTURED = "piece.captured"
    CHECK_DETECTED = "check.detected"
    CHECKMATE_DETECTED = "checkmate.detected"
    STALEMATE_DETECTED = "stalemate.detected"
    EVALUATION_CHANGED = "evaluation.changed"
    TACTIC_DETECTED = "tactic.detected"
    BLUNDER_DETECTED = "blunder.detected"
    PUZZLE_COMPLETED = "puzzle.completed"

    # Voice & TTS events
    VOICE_LISTENING_STARTED = "VoiceListeningStarted"
    VOICE_COMMAND_RECOGNIZED = "VoiceCommandRecognized"
    SPEECH_OUTPUT_STARTED = "SpeechOutputStarted"
    SPEECH_OUTPUT_FINISHED = "SpeechOutputFinished"
    TTS_AUDIO_FRAME = "tts.audio_frame"
    TTS_INTERRUPTED = "tts.interrupted"
    CREATOR_SPEECH_STARTED = "creator.speech_started"
    CREATOR_SPEECH_FINISHED = "creator.speech_finished"
    COMMENTARY_REQUESTED = "CommentaryRequested"

    # Chat & poll events
    STREAM_CHAT_MESSAGE_RECEIVED = "StreamChatMessageReceived"
    CHAT_MESSAGE_SELECTED = "chat.message_selected"
    CHAT_MESSAGE_RESPONDED = "chat.message_responded"
    CHAT_VIEWER_SEEN = "chat.viewer_seen"
    CHAT_VIEWER_OPTED_OUT = "chat.viewer_opted_out"
    CHAT_POLL_STARTED = "chat.poll_started"
    CHAT_POLL_ENDED = "chat.poll_ended"

    # Personality, avatar, stream director & safety events
    PERSONALITY_MODE_CHANGED = "personality.mode_changed"
    AVATAR_EXPRESSION_CHANGED = "avatar.expression_changed"
    AVATAR_EFFECT_REQUESTED = "avatar.effect_requested"
    STREAM_SILENCE_THRESHOLD_REACHED = "stream.silence_threshold_reached"
    STREAM_AMBIENT_PROMPT_REQUESTED = "stream.ambient_prompt_requested"
    EMERGENCY_STOP_REQUESTED = "EmergencyStopRequested"
    SYSTEM_PROVIDER_UNAVAILABLE = "system.provider_unavailable"
    MODE_CHANGED = "ModeChanged"
    STATE_CHANGED = "StateChanged"


_SECRET_KEYS = frozenset({
    "token", "access_token", "api_key", "password", "secret",
    "authorization", "client_secret", "obs_password", "raw_audio", "pcm",
})
_TOKEN_RE = re.compile(r"(?i)(bearer\s+|oauth:|sk-)[A-Za-z0-9._~+/=-]+")


def _sanitize_value(key: str, value: Any) -> Any:
    """Strip credentials, raw audio buffers, and raw pixel arrays from event payloads."""
    if key.casefold() in _SECRET_KEYS:
        return "[REDACTED]"
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<bytes:{len(value)}>"
    if isinstance(value, str):
        return _TOKEN_RE.sub(r"\1[REDACTED]", value)[:500]
    if isinstance(value, dict):
        return {str(k): _sanitize_value(str(k), v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(key, item) for item in value[:32]]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return f"<{type(value).__name__}>"


@dataclass(frozen=True)
class RookiEvent:
    """Immutable typed event envelope passed across Rooki subsystems."""

    kind: EventKind
    source: str
    payload: dict[str, Any] = field(default_factory=dict)
    confidence: float | None = None
    correlation_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    event_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    occurred_at: float = field(default_factory=time.monotonic)
    session_id: str | None = None
    priority: EventPriority = EventPriority.NORMAL
    expires_at: float | None = None
    schema_version: int = 1
    dedupe_key: str | None = None
    coalesce_key: str | None = None

    @property
    def event_type(self) -> str:
        return self.kind.value

    def is_expired(self, now: float | None = None) -> bool:
        if self.expires_at is None:
            return False
        current = time.monotonic() if now is None else float(now)
        return current > self.expires_at

    def to_safe_dict(self) -> dict[str, Any]:
        """Serialize for diagnostics/logging with secrets, raw audio, and pixels stripped."""
        return {
            "schema_version": self.schema_version,
            "event_id": self.event_id,
            "kind": self.kind.value,
            "source": self.source,
            "session_id": self.session_id,
            "priority": int(self.priority),
            "timestamp": self.timestamp,
            "occurred_at": round(self.occurred_at, 4),
            "expires_at": round(self.expires_at, 4) if self.expires_at is not None else None,
            "correlation_id": self.correlation_id,
            "confidence": self.confidence,
            "payload": _sanitize_value("payload", self.payload),
        }


EventHandler = Callable[[RookiEvent], None]


class EventBus:
    """Thread-safe pub/sub event bus supporting sync or bounded priority async dispatch.

    - In default `async_dispatch=False` mode, preserves immediate synchronous delivery
      for callers/tests while adding expiry, deduplication, exception isolation, and metrics.
    - In `async_dispatch=True` mode, publishers enqueue into a bounded priority heap
      and return immediately so slow subscribers never block UI, vision, or audio loops.
      High-frequency events sharing a `coalesce_key` replace older queued entries.
    """

    def __init__(
        self,
        *,
        history_limit: int = 250,
        async_dispatch: bool = False,
        max_queue_size: int = 256,
        dedupe_window_seconds: float = 0.75,
        session_id: str | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._subscribers: dict[EventKind | None, list[EventHandler]] = {}
        self._history: deque[RookiEvent] = deque(maxlen=max(10, int(history_limit)))
        self._errors: deque[str] = deque(maxlen=50)
        self._async_dispatch = bool(async_dispatch)
        self._max_queue_size = max(8, int(max_queue_size))
        self._dedupe_window = max(0.0, float(dedupe_window_seconds))
        self._session_id = session_id
        self._recent_dedupe: dict[str, float] = {}

        # Bounded priority queue state (used when async_dispatch=True)
        self._cond = threading.Condition(self._lock)
        self._heap: list[tuple[int, int, RookiEvent]] = []
        self._seq = 0
        self._stopped = False
        self._worker: threading.Thread | None = None

        # Observability metrics
        self._published_count = 0
        self._delivered_count = 0
        self._dropped_full_count = 0
        self._dropped_expired_count = 0
        self._deduplicated_count = 0
        self._coalesced_count = 0
        self._handler_error_count = 0
        self._max_handler_ms = 0.0

        if self._async_dispatch:
            self._worker = threading.Thread(
                target=self._dispatch_loop, name="rooki-event-bus", daemon=True
            )
            self._worker.start()

    def subscribe(
        self, kind: EventKind | None, handler: EventHandler
    ) -> Callable[[], None]:
        """Subscribe to a specific EventKind or None for all events; returns unsubscribe fn."""
        if not callable(handler):
            raise TypeError("Event handler must be callable.")
        with self._lock:
            handlers = self._subscribers.setdefault(kind, [])
            handlers.append(handler)

        def unsubscribe() -> None:
            with self._lock:
                group = self._subscribers.get(kind)
                if group and handler in group:
                    group.remove(handler)

        return unsubscribe

    def _is_duplicate_locked(self, event: RookiEvent, now: float) -> bool:
        if not event.dedupe_key or self._dedupe_window <= 0.0:
            return False
        # Prune stale keys periodically
        if len(self._recent_dedupe) > 256:
            cutoff = now - self._dedupe_window
            self._recent_dedupe = {k: t for k, t in self._recent_dedupe.items() if t >= cutoff}
        last_t = self._recent_dedupe.get(event.dedupe_key)
        if last_t is not None and (now - last_t) < self._dedupe_window:
            return True
        self._recent_dedupe[event.dedupe_key] = now
        return False

    def _deliver_event(self, event: RookiEvent) -> None:
        if event.is_expired():
            with self._lock:
                self._dropped_expired_count += 1
            return
        with self._lock:
            targets = list(self._subscribers.get(event.kind, ())) + list(
                self._subscribers.get(None, ())
            )
        for handler in targets:
            t0 = time.monotonic()
            try:
                handler(event)
            except Exception as exc:
                with self._lock:
                    self._handler_error_count += 1
                    self._errors.append(
                        f"{event.kind.value} handler {getattr(handler, '__name__', repr(handler))}: {exc}"
                    )
            else:
                elapsed_ms = (time.monotonic() - t0) * 1000.0
                with self._lock:
                    self._delivered_count += 1
                    if elapsed_ms > self._max_handler_ms:
                        self._max_handler_ms = elapsed_ms

    def _dispatch_loop(self) -> None:
        while True:
            with self._cond:
                while not self._heap and not self._stopped:
                    self._cond.wait(timeout=0.5)
                if not self._heap and self._stopped:
                    return
                _neg_prio, _seq, event = heapq.heappop(self._heap)
            self._deliver_event(event)

    def publish(self, event: RookiEvent) -> RookiEvent:
        """Record an event and deliver it (sync or bounded priority async) with isolation."""
        if not isinstance(event, RookiEvent):
            raise TypeError("publish requires a RookiEvent instance.")
        now = time.monotonic()
        with self._cond:
            if self._stopped:
                return event
            if event.is_expired(now):
                self._dropped_expired_count += 1
                return event
            if self._is_duplicate_locked(event, now):
                self._deduplicated_count += 1
                return event
            self._published_count += 1
            self._history.append(event)

            if self._async_dispatch:
                # Coalesce high-frequency updates sharing the same coalesce_key
                if event.coalesce_key:
                    before_len = len(self._heap)
                    self._heap = [
                        entry for entry in self._heap if entry[2].coalesce_key != event.coalesce_key
                    ]
                    if len(self._heap) != before_len:
                        heapq.heapify(self._heap)
                        self._coalesced_count += (before_len - len(self._heap))

                # Enforce bounded queue: evict lowest-priority entry if full
                if len(self._heap) >= self._max_queue_size:
                    # Find worst (lowest priority, oldest) entry
                    worst_idx = max(
                        range(len(self._heap)),
                        key=lambda i: (self._heap[i][0], -self._heap[i][1]),
                    )
                    worst_prio = -self._heap[worst_idx][0]
                    if int(event.priority) > worst_prio:
                        self._heap.pop(worst_idx)
                        heapq.heapify(self._heap)
                        self._dropped_full_count += 1
                    else:
                        self._dropped_full_count += 1
                        return event

                self._seq += 1
                heapq.heappush(self._heap, (-int(event.priority), self._seq, event))
                self._cond.notify()
                return event

        # Synchronous delivery outside lock
        self._deliver_event(event)
        return event

    def emit(
        self,
        kind: EventKind,
        source: str,
        payload: dict[str, Any] | None = None,
        *,
        confidence: float | None = None,
        correlation_id: str | None = None,
        priority: EventPriority | None = None,
        ttl_seconds: float | None = None,
        dedupe_key: str | None = None,
        coalesce_key: str | None = None,
        session_id: str | None = None,
    ) -> RookiEvent:
        """Convenience wrapper to construct and publish a typed RookiEvent."""
        now = time.monotonic()
        effective_priority = priority
        if effective_priority is None:
            if kind == EventKind.EMERGENCY_STOP_REQUESTED:
                effective_priority = EventPriority.CRITICAL
            elif kind in {EventKind.CHECKMATE_DETECTED, EventKind.GAME_FINISHED, EventKind.TTS_INTERRUPTED}:
                effective_priority = EventPriority.HIGH
            elif kind in {EventKind.STREAM_AMBIENT_PROMPT_REQUESTED, EventKind.TTS_AUDIO_FRAME}:
                effective_priority = EventPriority.LOW
            else:
                effective_priority = EventPriority.NORMAL

        kwargs: dict[str, Any] = {
            "kind": kind,
            "source": source,
            "payload": dict(payload or {}),
            "confidence": confidence,
            "occurred_at": now,
            "priority": effective_priority,
            "session_id": session_id if session_id is not None else self._session_id,
            "expires_at": (now + max(0.01, float(ttl_seconds))) if ttl_seconds is not None else None,
            "dedupe_key": dedupe_key,
            "coalesce_key": coalesce_key,
        }
        if correlation_id is not None:
            kwargs["correlation_id"] = correlation_id
        return self.publish(RookiEvent(**kwargs))

    def shutdown(self, *, drain: bool = True, timeout: float = 2.0) -> None:
        """Cleanly stop the async dispatch thread, draining or discarding queued events."""
        with self._cond:
            self._stopped = True
            if not drain:
                self._heap.clear()
            self._cond.notify_all()
        worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=max(0.1, float(timeout)))

    def recent_events(
        self, limit: int = 50, *, kind: EventKind | None = None
    ) -> list[RookiEvent]:
        with self._lock:
            events = list(self._history)
        if kind is not None:
            events = [ev for ev in events if ev.kind == kind]
        return events[-max(1, int(limit)):]

    def export_safe_history(self, limit: int = 100) -> list[dict[str, Any]]:
        return [ev.to_safe_dict() for ev in self.recent_events(limit)]

    def metrics(self) -> dict[str, Any]:
        """Return bounded observability metrics for diagnostics UI and logs."""
        with self._lock:
            return {
                "async_dispatch": self._async_dispatch,
                "queue_depth": len(self._heap),
                "max_queue_size": self._max_queue_size,
                "published": self._published_count,
                "delivered": self._delivered_count,
                "dropped_full": self._dropped_full_count,
                "dropped_expired": self._dropped_expired_count,
                "deduplicated": self._deduplicated_count,
                "coalesced": self._coalesced_count,
                "handler_errors": self._handler_error_count,
                "max_handler_ms": round(self._max_handler_ms, 2),
            }

    @property
    def handler_errors(self) -> list[str]:
        with self._lock:
            return list(self._errors)
