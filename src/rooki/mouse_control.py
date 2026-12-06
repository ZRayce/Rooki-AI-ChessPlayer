"""Guarded Windows mouse control for moving pieces on a captured chessboard."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import time

import chess



def promotion_key_for_move(move: chess.Move) -> str | None:
    """Return the conventional keyboard choice for a legal promotion move."""
    if move.promotion is None:
        return None
    return chess.piece_symbol(move.promotion)


class WindowMouseController:
    """Translate captured-window coordinates to desktop coordinates and drag pieces.

    The captured frame is scaled against the target window's client area, so the
    board region measured in the preview can be reused without assuming a
    fixed screen resolution or browser-window position.
    """

    def __init__(self, hwnd: int, frame_width: int, frame_height: int, pyautogui_module=None):
        if frame_width <= 0 or frame_height <= 0:
            raise ValueError("Captured frame dimensions must be positive.")
        if __import__("sys").platform != "win32":
            raise RuntimeError("Mouse control currently requires Windows.")
        if pyautogui_module is None:
            try:
                import pyautogui as pyautogui_module
            except ImportError as exc:
                raise RuntimeError("Mouse control dependency missing. Run: pip install -e .") from exc
        self.hwnd = int(hwnd)
        self.frame_width = int(frame_width)
        self.frame_height = int(frame_height)
        self.gui = pyautogui_module

    def _client_metrics(self) -> tuple[int, int, int, int]:
        user32 = ctypes.windll.user32
        rect = wintypes.RECT()
        if not user32.GetClientRect(self.hwnd, ctypes.byref(rect)):
            raise RuntimeError("Could not read the target window's client area.")
        origin = wintypes.POINT(0, 0)
        if not user32.ClientToScreen(self.hwnd, ctypes.byref(origin)):
            raise RuntimeError("Could not map the target window to screen coordinates.")
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if width <= 0 or height <= 0:
            raise RuntimeError("Target window has an invalid client area.")
        return origin.x, origin.y, width, height

    def frame_to_screen(self, x: float, y: float) -> tuple[int, int]:
        # Reject stale/out-of-window coordinates rather than clicking elsewhere
        # on the desktop if the capture size or selected board rectangle changed.
        if not (0 <= x < self.frame_width and 0 <= y < self.frame_height):
            raise ValueError("Captured-frame coordinate is outside the target window.")
        origin_x, origin_y, client_w, client_h = self._client_metrics()
        sx = origin_x + round(x * client_w / self.frame_width)
        sy = origin_y + round(y * client_h / self.frame_height)
        return sx, sy

    def square_center(self, region, square: str, orientation: str = "white-bottom") -> tuple[int, int]:
        from .board_geometry import chess_square_to_screen
        col, row = chess_square_to_screen(square, orientation)
        x, y = region.square_center(col, row)
        return self.frame_to_screen(x, y)

    def drag(self, start: tuple[int, int], end: tuple[int, int], duration: float = 0.18) -> None:
        if duration < 0:
            raise ValueError("Drag duration cannot be negative.")
        self.gui.moveTo(*start)
        time.sleep(0.05)
        self.gui.mouseDown()
        try:
            self.gui.moveTo(*end, duration=duration)
            time.sleep(0.05)
        finally:
            self.gui.mouseUp()

    def execute_uci(self, board: chess.Board, uci: str, region, orientation: str = "white-bottom") -> chess.Move:
        """Execute only a legal move on the supplied current position."""
        try:
            move = chess.Move.from_uci(uci)
        except ValueError as exc:
            raise ValueError(f"Invalid UCI move: {uci!r}") from exc
        if move not in board.legal_moves:
            raise ValueError(f"Refusing illegal move: {uci}")
        start = self.square_center(region, chess.square_name(move.from_square), orientation)
        end = self.square_center(region, chess.square_name(move.to_square), orientation)
        self.drag(start, end)
        promotion_key = promotion_key_for_move(move)
        if promotion_key is not None:
            # Many browser chessboards accept q/r/b/n while the promotion
            # chooser is open. The live board verifier remains authoritative:
            # if the site ignores this key, Rooki pauses instead of guessing.
            time.sleep(0.2)
            press = getattr(self.gui, "press", None)
            if not callable(press):
                raise RuntimeError(
                    "This mouse backend cannot select a promotion piece by keyboard."
                )
            press(promotion_key)
        return move
