"""Emotion presentation states and priority-aware commentary scheduler."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from enum import Enum, IntEnum
import heapq
import threading
import time


class EmotionState(str, Enum):
    """Canonical presentation states from the Rooki Character Model."""

    NEUTRAL = "neutral"
    THINKING = "thinking"
    CURIOUS = "curious"
    EXCITED = "excited"
    CONFIDENT = "confident"
    SURPRISED = "surprised"
    FRUSTRATED = "frustrated"
    AMUSED = "amused"
    CELEBRATING = "celebrating"
    DISAPPOINTED = "disappointed"
    SHY = "shy"
    ANGRY = "angry"


LEGACY_MOOD_TO_EMOTION: dict[str, EmotionState] = {
    "happy": EmotionState.AMUSED,
    "excited": EmotionState.EXCITED,
    "curious": EmotionState.CURIOUS,
    "dramatic": EmotionState.SURPRISED,
    "smug": EmotionState.CONFIDENT,
    "victory": EmotionState.CELEBRATING,
    "heartbreak": EmotionState.DISAPPOINTED,
    "cry": EmotionState.DISAPPOINTED,
    "shy": EmotionState.SHY,
    "blush": EmotionState.SHY,
    "thinking": EmotionState.THINKING,
    "frustrated": EmotionState.FRUSTRATED,
    "angry": EmotionState.ANGRY,
}

EMOTION_TO_OVERLAY_MOOD: dict[EmotionState, str] = {
    EmotionState.NEUTRAL: "happy",
    EmotionState.THINKING: "curious",
    EmotionState.CURIOUS: "curious",
    EmotionState.EXCITED: "excited",
    EmotionState.CONFIDENT: "smug",
    EmotionState.SURPRISED: "dramatic",
    EmotionState.FRUSTRATED: "angry",
    EmotionState.ANGRY: "angry",
    EmotionState.AMUSED: "happy",
    EmotionState.CELEBRATING: "victory",
    EmotionState.DISAPPOINTED: "heartbreak",
    EmotionState.SHY: "shy",
}


class CommentaryPriority(IntEnum):
    AMBIENT = 10
    CHAT = 20
    MOVE = 30
    TACTIC = 40
    GAME_END = 50
    COMMAND_REPLY = 60
    CREATOR_INTERRUPT = 80
    EMERGENCY = 100


@dataclass(frozen=True)
class CommentaryItem:
    text: str
    emotion: EmotionState
    priority: CommentaryPriority
    source: str = "personality"
    ttl_seconds: float = 8.0
    interrupt: bool = False
    created_at: float = field(default_factory=time.monotonic)
    context_revision: int | None = None

    def is_stale(self, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        return (current - self.created_at) > self.ttl_seconds


class CommentaryScheduler:
    """Rate-limited, deduplicating, priority-ordered commentary gate.

    Prevents Rooki from talking over herself, spamming on every frame/engine
    update, or reading stale lines after the position has moved on.
    """

    def __init__(
        self,
        *,
        min_ambient_interval: float = 4.0,
        dedupe_window: int = 8,
        max_queue_size: int = 32,
    ) -> None:
        self._lock = threading.Lock()
        self._min_ambient_interval = max(0.0, float(min_ambient_interval))
        self._max_queue_size = max(4, int(max_queue_size))
        self._recent_texts: deque[str] = deque(maxlen=max(1, int(dedupe_window)))
        self._heap: list[tuple[int, int, CommentaryItem]] = []
        self._seq = 0
        self._last_dispatched_at = 0.0
        self._last_priority = CommentaryPriority.AMBIENT
        self._interrupted_count = 0
        self._last_interruption_reason = ""

    def submit(
        self,
        text: str,
        *,
        emotion: EmotionState = EmotionState.NEUTRAL,
        priority: CommentaryPriority = CommentaryPriority.MOVE,
        source: str = "personality",
        ttl_seconds: float = 8.0,
        interrupt: bool | None = None,
        context_revision: int | None = None,
        now: float | None = None,
    ) -> bool:
        """Queue commentary if it is fresh, non-repetitive, and passes cooldowns."""
        clean = str(text).strip()
        if not clean:
            return False
        current = time.monotonic() if now is None else float(now)
        should_interrupt = (
            priority >= CommentaryPriority.COMMAND_REPLY
            if interrupt is None
            else bool(interrupt)
        )
        with self._lock:
            if priority < CommentaryPriority.COMMAND_REPLY and clean in self._recent_texts:
                return False
            if (
                priority <= CommentaryPriority.CHAT
                and self._last_dispatched_at > 0
                and (current - self._last_dispatched_at) < self._min_ambient_interval
            ):
                return False
            if len(self._heap) >= self._max_queue_size:
                # Evict lowest-priority entry to stay strictly bounded
                worst_idx = max(range(len(self._heap)), key=lambda i: (self._heap[i][0], -self._heap[i][1]))
                if -int(priority) > self._heap[worst_idx][0]:
                    return False
                self._heap.pop(worst_idx)
                heapq.heapify(self._heap)
            item = CommentaryItem(
                text=clean,
                emotion=emotion,
                priority=priority,
                source=source,
                ttl_seconds=ttl_seconds,
                interrupt=should_interrupt,
                created_at=current,
                context_revision=context_revision,
            )
            self._seq += 1
            heapq.heappush(self._heap, (-int(priority), self._seq, item))
            return True

    def next_ready(
        self, *, is_speaking: bool = False, now: float | None = None
    ) -> CommentaryItem | None:
        """Pop the highest-priority fresh commentary item ready to speak now."""
        current = time.monotonic() if now is None else float(now)
        with self._lock:
            while self._heap:
                _neg_prio, _seq, item = self._heap[0]
                if item.is_stale(current):
                    heapq.heappop(self._heap)
                    continue
                if is_speaking and not item.interrupt:
                    return None
                heapq.heappop(self._heap)
                self._recent_texts.append(item.text)
                self._last_dispatched_at = current
                self._last_priority = item.priority
                return item
            return None

    def clear_low_priority(self) -> None:
        """Discard stale ambient/move commentary (e.g., on emergency stop or reset)."""
        with self._lock:
            self._heap = [
                entry
                for entry in self._heap
                if entry[2].priority >= CommentaryPriority.COMMAND_REPLY
            ]
            heapq.heapify(self._heap)

    def invalidate_stale_context(self, current_revision: int) -> int:
        """Remove queued items tied to an outdated board/conversation revision."""
        with self._lock:
            before = len(self._heap)
            self._heap = [
                entry
                for entry in self._heap
                if entry[2].context_revision is None or entry[2].context_revision == current_revision
            ]
            heapq.heapify(self._heap)
            return before - len(self._heap)

    def preempt_for_creator(self, speech=None) -> bool:
        """Immediately yield low-priority speech when creator starts talking."""
        interrupted = False
        with self._lock:
            self._heap = [
                entry
                for entry in self._heap
                if entry[2].priority >= CommentaryPriority.COMMAND_REPLY
            ]
            heapq.heapify(self._heap)
            should_stop_tts = self._last_priority < CommentaryPriority.COMMAND_REPLY
            if should_stop_tts:
                self._interrupted_count += 1
                self._last_interruption_reason = "creator_speech"
                interrupted = True
        if interrupted and speech is not None and hasattr(speech, "interrupt"):
            try:
                speech.interrupt()
            except Exception:
                pass
        return interrupted

    def preempt_for_emergency_stop(self, speech=None) -> None:
        """Clear all non-emergency queued speech and halt TTS immediately."""
        with self._lock:
            self._heap = [
                entry for entry in self._heap if entry[2].priority >= CommentaryPriority.EMERGENCY
            ]
            heapq.heapify(self._heap)
            self._interrupted_count += 1
            self._last_interruption_reason = "emergency_stop"
        if speech is not None and hasattr(speech, "interrupt"):
            try:
                speech.interrupt()
            except Exception:
                pass

    @property
    def pending_count(self) -> int:
        with self._lock:
            return len(self._heap)

    def diagnostics(self) -> dict[str, object]:
        with self._lock:
            return {
                "queue_depth": len(self._heap),
                "last_priority": int(self._last_priority),
                "interrupted_count": self._interrupted_count,
                "last_interruption_reason": self._last_interruption_reason,
            }
