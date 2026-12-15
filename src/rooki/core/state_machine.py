"""Application operating modes and thread-safe lifecycle state machine."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import threading

from .event_bus import EventBus, EventKind


class OperatingMode(str, Enum):
    """Explicit operating modes defining automation boundaries."""

    SETUP = "setup"
    OBSERVE = "observe"
    ANALYSIS = "analysis"
    ASSISTED_PLAY = "assisted_play"
    PRACTICE_AUTOMATION = "practice_automation"
    STREAM = "stream"
    REPLAY_REVIEW = "replay_review"
    DEVELOPMENT = "development"

    @property
    def label(self) -> str:
        return {
            OperatingMode.SETUP: "Setup",
            OperatingMode.OBSERVE: "Observe",
            OperatingMode.ANALYSIS: "Analysis",
            OperatingMode.ASSISTED_PLAY: "Assisted Play",
            OperatingMode.PRACTICE_AUTOMATION: "Practice Automation",
            OperatingMode.STREAM: "Stream",
            OperatingMode.REPLAY_REVIEW: "Replay Review",
            OperatingMode.DEVELOPMENT: "Development",
        }[self]


class AppState(str, Enum):
    """Runtime execution states for Rooki Core."""

    INITIALIZING = "initializing"
    IDLE = "idle"
    CALIBRATING = "calibrating"
    WATCHING = "watching"
    VERIFIED = "verified"
    THINKING = "thinking"
    AWAITING_APPROVAL = "awaiting_approval"
    EXECUTING_MOVE = "executing_move"
    VERIFYING_MOVE = "verifying_move"
    PAUSED = "paused"
    DESYNCED = "desynced"
    EMERGENCY_STOPPED = "emergency_stopped"
    ERROR = "error"
    SHUTTING_DOWN = "shutting_down"


def allows_automatic_moves(
    mode: OperatingMode,
    stream_chess_mode: OperatingMode = OperatingMode.OBSERVE,
) -> bool:
    """Return True only when automatic move execution is explicitly permitted by mode."""
    effective = stream_chess_mode if mode == OperatingMode.STREAM else mode
    return effective == OperatingMode.PRACTICE_AUTOMATION


def allows_assisted_moves(
    mode: OperatingMode,
    stream_chess_mode: OperatingMode = OperatingMode.OBSERVE,
) -> bool:
    """Return True when suggested moves may execute after user confirmation."""
    effective = stream_chess_mode if mode == OperatingMode.STREAM else mode
    return effective in {
        OperatingMode.ASSISTED_PLAY,
        OperatingMode.PRACTICE_AUTOMATION,
    }


def allows_analysis(
    mode: OperatingMode,
    stream_chess_mode: OperatingMode = OperatingMode.OBSERVE,
) -> bool:
    effective = stream_chess_mode if mode == OperatingMode.STREAM else mode
    return effective in {
        OperatingMode.ANALYSIS,
        OperatingMode.ASSISTED_PLAY,
        OperatingMode.PRACTICE_AUTOMATION,
        OperatingMode.REPLAY_REVIEW,
        OperatingMode.DEVELOPMENT,
    }


@dataclass(frozen=True)
class StateSnapshot:
    mode: OperatingMode
    stream_chess_mode: OperatingMode
    state: AppState
    reason: str
    automation_allowed: bool
    assisted_allowed: bool


class RookiStateMachine:
    """Authoritative thread-safe state and mode controller for Rooki."""

    def __init__(
        self,
        *,
        mode: OperatingMode = OperatingMode.OBSERVE,
        stream_chess_mode: OperatingMode = OperatingMode.ASSISTED_PLAY,
        event_bus: EventBus | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._mode = mode
        self._stream_chess_mode = (
            stream_chess_mode
            if stream_chess_mode != OperatingMode.STREAM
            else OperatingMode.OBSERVE
        )
        self._state = AppState.IDLE
        self._reason = "Ready"
        self._bus = event_bus

    @property
    def mode(self) -> OperatingMode:
        with self._lock:
            return self._mode

    @property
    def stream_chess_mode(self) -> OperatingMode:
        with self._lock:
            return self._stream_chess_mode

    @property
    def state(self) -> AppState:
        with self._lock:
            return self._state

    @property
    def reason(self) -> str:
        with self._lock:
            return self._reason

    def snapshot(self) -> StateSnapshot:
        with self._lock:
            return StateSnapshot(
                mode=self._mode,
                stream_chess_mode=self._stream_chess_mode,
                state=self._state,
                reason=self._reason,
                automation_allowed=allows_automatic_moves(
                    self._mode, self._stream_chess_mode
                ),
                assisted_allowed=allows_assisted_moves(
                    self._mode, self._stream_chess_mode
                ),
            )

    def set_mode(
        self,
        mode: OperatingMode,
        *,
        stream_chess_mode: OperatingMode | None = None,
        source: str = "core",
    ) -> StateSnapshot:
        with self._lock:
            previous = self._mode
            self._mode = mode
            if stream_chess_mode is not None:
                if stream_chess_mode == OperatingMode.STREAM:
                    raise ValueError("stream_chess_mode cannot be STREAM itself.")
                self._stream_chess_mode = stream_chess_mode
            snap = self.snapshot()
        if self._bus is not None:
            self._bus.emit(
                EventKind.MODE_CHANGED,
                source,
                {
                    "previous": previous.value,
                    "mode": snap.mode.value,
                    "stream_chess_mode": snap.stream_chess_mode.value,
                    "automation_allowed": snap.automation_allowed,
                },
            )
        return snap

    def transition(
        self, new_state: AppState, reason: str = "", *, source: str = "core"
    ) -> StateSnapshot:
        with self._lock:
            if (
                self._state == AppState.EMERGENCY_STOPPED
                and new_state not in {AppState.PAUSED, AppState.IDLE, AppState.SHUTTING_DOWN, AppState.EMERGENCY_STOPPED}
            ):
                raise RuntimeError(
                    "Cannot transition out of EMERGENCY_STOPPED directly; reset emergency stop first."
                )
            previous = self._state
            self._state = new_state
            self._reason = reason or new_state.value.replace("_", " ").capitalize()
            snap = self.snapshot()
        if self._bus is not None:
            self._bus.emit(
                EventKind.STATE_CHANGED,
                source,
                {
                    "previous": previous.value,
                    "state": new_state.value,
                    "reason": snap.reason,
                },
            )
        return snap

    def emergency_stop(self, reason: str = "Emergency stop requested", *, source: str = "safety") -> StateSnapshot:
        with self._lock:
            previous = self._state
            self._state = AppState.EMERGENCY_STOPPED
            self._reason = reason
            snap = self.snapshot()
        if self._bus is not None:
            self._bus.emit(
                EventKind.EMERGENCY_STOP_REQUESTED,
                source,
                {"previous": previous.value, "reason": reason},
            )
        return snap

    def reset_emergency_stop(self, *, source: str = "operator") -> StateSnapshot:
        with self._lock:
            if self._state == AppState.EMERGENCY_STOPPED:
                self._state = AppState.PAUSED
                self._reason = "Emergency stop cleared; still paused until resumed"
            return self.snapshot()

    def readiness_explanation(
        self,
        *,
        window_selected: bool,
        board_located: bool,
        calibration_loaded: bool,
        position_verified: bool,
        desynchronized: bool,
        game_started: bool,
    ) -> tuple[bool, str]:
        """Explain clearly whether Start Game is ready or why it is disabled."""
        snap = self.snapshot()
        if snap.state == AppState.EMERGENCY_STOPPED:
            return False, f"Emergency stop active ({snap.reason}) — reset stop before starting"
        if not snap.assisted_allowed:
            return False, f"Mode is {snap.mode.label} (no live moves)"
        if game_started:
            return False, "Game already started"
        if not window_selected:
            return False, "Select a browser or practice board window first"
        if not board_located:
            return False, "Waiting to locate the 8x8 chessboard (or drag manually)"
        if not calibration_loaded:
            return False, "No piece calibration loaded — calibrate or bootstrap starting position"
        if desynchronized:
            return False, "Board out of sync — click Rescan (T) to re-verify"
        if not position_verified:
            return False, "Waiting for 64/64 confident squares across consecutive frames"
        return True, "Board verified • ready to start"
