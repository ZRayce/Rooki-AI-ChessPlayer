"""Move execution state machine with action guards, emergency stop, and independent verification."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import time
from typing import Callable, Protocol

import chess

from .autonomous import position_key
from .board_geometry import BoardRegion
from .core.event_bus import EventBus, EventKind
from .safety.action_guard import ActionGuard, ActionPreconditions
from .safety.emergency_stop import EmergencyStopController


class ExecutionStage(str, Enum):
    IDLE = "idle"
    CHECK_PRECONDITIONS = "check_preconditions"
    MOVE_APPROVED = "move_approved"
    SELECT_SOURCE = "select_source"
    SELECT_DESTINATION = "select_destination"
    HANDLE_PROMOTION = "handle_promotion"
    WAIT_FOR_BOARD_UPDATE = "wait_for_board_update"
    VERIFY_RESULT = "verify_result"
    SUCCESS = "success"
    FAILURE = "failure"


class ChessBoardController(Protocol):
    """Interface shared by desktop mouse controllers and local test-board adapters."""

    def execute_uci(
        self,
        board: chess.Board,
        uci: str,
        region: BoardRegion | None,
        orientation: str = "white-bottom",
    ) -> chess.Move: ...


class LocalBoardController:
    """In-memory / local practice-board controller for zero-click permitted games and tests."""

    def __init__(self, board: chess.Board, *, on_move: Callable[[chess.Move], None] | None = None) -> None:
        self.board = board
        self.on_move = on_move

    def execute_uci(
        self,
        board: chess.Board,
        uci: str,
        region: BoardRegion | None = None,
        orientation: str = "white-bottom",
    ) -> chess.Move:
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves or move not in self.board.legal_moves:
            raise ValueError(f"Refusing illegal move: {uci}")
        self.board.push(move)
        if self.on_move is not None:
            self.on_move(move)
        return move


@dataclass(frozen=True)
class MoveExecutionResult:
    success: bool
    stage: ExecutionStage
    move_uci: str
    move_san: str
    verified: bool
    error: str
    stage_history: tuple[ExecutionStage, ...]


class MoveExecutionStateMachine:
    """Explicit state machine guaranteeing every reported successful move is verified."""

    def __init__(
        self,
        controller: ChessBoardController,
        *,
        emergency_stop: EmergencyStopController | None = None,
        event_bus: EventBus | None = None,
        verify_timeout_seconds: float = 4.0,
        poll_interval_seconds: float = 0.05,
    ) -> None:
        self.controller = controller
        self.emergency_stop = emergency_stop or EmergencyStopController()
        self.event_bus = event_bus
        self.verify_timeout_seconds = max(0.05, float(verify_timeout_seconds))
        self.poll_interval_seconds = max(0.005, float(poll_interval_seconds))
        self.stage: ExecutionStage = ExecutionStage.IDLE

    def execute(
        self,
        preconditions: ActionPreconditions,
        *,
        region: BoardRegion | None,
        orientation: str = "white-bottom",
        observe_board_fn: Callable[[], chess.Board | None],
    ) -> MoveExecutionResult:
        """Run the full move execution & verification flow, failing closed on any anomaly."""
        history: list[ExecutionStage] = []

        def enter(stage: ExecutionStage) -> None:
            self.stage = stage
            history.append(stage)

        enter(ExecutionStage.CHECK_PRECONDITIONS)
        if self.emergency_stop.is_triggered:
            return self._fail(
                preconditions.move_uci,
                "",
                f"Emergency stop active: {self.emergency_stop.reason}",
                history,
            )

        decision = ActionGuard.check_move_action(preconditions)
        if not decision.allowed or preconditions.board is None:
            return self._fail(preconditions.move_uci, "", decision.reason, history)

        board = preconditions.board.copy(stack=True)
        move = chess.Move.from_uci(preconditions.move_uci)
        san = board.san(move)
        expected = board.copy(stack=True)
        expected.push(move)
        expected_key = position_key(expected)

        enter(ExecutionStage.MOVE_APPROVED)
        if self.event_bus is not None:
            self.event_bus.emit(
                EventKind.MOVE_EXECUTION_STARTED,
                "hands",
                {"uci": move.uci(), "san": san, "orientation": orientation},
            )

        if self.emergency_stop.is_triggered:
            return self._fail(move.uci(), san, "Emergency stop triggered before input", history)

        enter(ExecutionStage.SELECT_SOURCE)
        enter(ExecutionStage.SELECT_DESTINATION)
        if move.promotion is not None:
            enter(ExecutionStage.HANDLE_PROMOTION)

        try:
            self.controller.execute_uci(board, move.uci(), region, orientation)
        except Exception as exc:
            return self._fail(move.uci(), san, f"Input execution failed: {exc}", history)

        enter(ExecutionStage.WAIT_FOR_BOARD_UPDATE)
        deadline = time.monotonic() + self.verify_timeout_seconds
        observed: chess.Board | None = None
        while time.monotonic() <= deadline:
            if self.emergency_stop.is_triggered:
                return self._fail(
                    move.uci(),
                    san,
                    "Emergency stop triggered while verifying move",
                    history,
                )
            observed = observe_board_fn()
            if observed is not None and position_key(observed) == expected_key:
                break
            time.sleep(self.poll_interval_seconds)

        enter(ExecutionStage.VERIFY_RESULT)
        if observed is None:
            return self._fail(
                move.uci(),
                san,
                "Move verification timed out without a stable observed board",
                history,
            )
        if position_key(observed) != expected_key:
            return self._fail(
                move.uci(),
                san,
                "Observed board after move does not match expected position",
                history,
            )

        enter(ExecutionStage.SUCCESS)
        if self.event_bus is not None:
            self.event_bus.emit(
                EventKind.MOVE_EXECUTION_COMPLETED,
                "hands",
                {"uci": move.uci(), "san": san, "verified": True},
            )
        self.stage = ExecutionStage.IDLE
        return MoveExecutionResult(
            success=True,
            stage=ExecutionStage.SUCCESS,
            move_uci=move.uci(),
            move_san=san,
            verified=True,
            error="",
            stage_history=tuple(history),
        )

    def _fail(
        self,
        uci: str,
        san: str,
        error: str,
        history: list[ExecutionStage],
    ) -> MoveExecutionResult:
        self.stage = ExecutionStage.FAILURE
        history.append(ExecutionStage.FAILURE)
        if self.event_bus is not None:
            self.event_bus.emit(
                EventKind.MOVE_VERIFICATION_FAILED,
                "hands",
                {"uci": uci, "san": san, "error": error},
            )
        self.stage = ExecutionStage.IDLE
        return MoveExecutionResult(
            success=False,
            stage=ExecutionStage.FAILURE,
            move_uci=uci,
            move_san=san,
            verified=False,
            error=error,
            stage_history=tuple(history),
        )
