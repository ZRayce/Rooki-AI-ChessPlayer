"""Guarded Windows mouse control for moving pieces on a captured chessboard."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import time

import chess


_DPI_INITIALIZED = False


def enable_dpi_awareness() -> bool:
    """Enable per-monitor DPI awareness on Windows so coordinates stay pixel-accurate."""
    global _DPI_INITIALIZED
    if _DPI_INITIALIZED:
        return True
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        if hasattr(user32, "SetProcessDpiAwarenessContext"):
            if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                _DPI_INITIALIZED = True
                return True
        if hasattr(user32, "SetProcessDPIAware"):
            user32.SetProcessDPIAware()
            _DPI_INITIALIZED = True
            return True
    except Exception:
        return False
    return False


def promotion_key_for_move(move: chess.Move) -> str | None:
    """Return the conventional keyboard choice for a legal promotion move."""
    if move.promotion is None:
        return None
    return chess.piece_symbol(move.promotion)


class WindowMouseController:
    """Translate captured-window coordinates to desktop coordinates and move pieces.

    The captured frame is scaled against the target window's client area, so the
    board region measured in the preview can be reused without assuming a
    fixed screen resolution or browser-window position. Minimized or closed
    windows are rejected before moving the pointer.
    """

    def __init__(
        self,
        hwnd: int,
        frame_width: int,
        frame_height: int,
        pyautogui_module=None,
        *,
        input_mode: str = "drag",
    ):
        if frame_width <= 0 or frame_height <= 0:
            raise ValueError("Captured frame dimensions must be positive.")
        if input_mode not in {"drag", "click"}:
            raise ValueError("input_mode must be 'drag' or 'click'.")
        if sys.platform != "win32":
            raise RuntimeError("Mouse control currently requires Windows.")
        enable_dpi_awareness()
        if pyautogui_module is None:
            try:
                import pyautogui as pyautogui_module
            except ImportError as exc:
                raise RuntimeError("Mouse control dependency missing. Run: pip install -e .") from exc
        self.hwnd = int(hwnd)
        self.frame_width = int(frame_width)
        self.frame_height = int(frame_height)
        self.gui = pyautogui_module
        self.input_mode = input_mode

    def update_frame_size(self, frame_width: int, frame_height: int) -> None:
        if frame_width <= 0 or frame_height <= 0:
            raise ValueError("Captured frame dimensions must be positive.")
        self.frame_width = int(frame_width)
        self.frame_height = int(frame_height)

    def window_is_usable(self) -> bool:
        """Return True if the target window still exists, is visible, and is not minimized."""
        if sys.platform != "win32":
            return False
        user32 = ctypes.windll.user32
        if not user32.IsWindow(self.hwnd) or not user32.IsWindowVisible(self.hwnd):
            return False
        if user32.IsIconic(self.hwnd):
            return False
        return True

    def _client_metrics(self) -> tuple[int, int, int, int]:
        user32 = ctypes.windll.user32
        if not user32.IsWindow(self.hwnd) or user32.IsIconic(self.hwnd):
            raise RuntimeError("Target window is closed or minimized.")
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

    def click_move(self, start: tuple[int, int], end: tuple[int, int]) -> None:
        self.gui.click(*start)
        time.sleep(0.08)
        self.gui.click(*end)

    def execute_uci(
        self, board: chess.Board, uci: str, region, orientation: str = "white-bottom"
    ) -> chess.Move:
        """Execute only a legal move on the supplied current position."""
        try:
            move = chess.Move.from_uci(uci)
        except ValueError as exc:
            raise ValueError(f"Invalid UCI move: {uci!r}") from exc
        if move not in board.legal_moves:
            raise ValueError(f"Refusing illegal move: {uci}")
        start = self.square_center(region, chess.square_name(move.from_square), orientation)
        end = self.square_center(region, chess.square_name(move.to_square), orientation)
        if getattr(self, "input_mode", "drag") == "click":
            self.click_move(start, end)
        else:
            self.drag(start, end)
        promotion_key = promotion_key_for_move(move)
        if promotion_key is not None:
            # Many browser/practice chessboards accept q/r/b/n while the promotion
            # chooser is open. The live board verifier remains authoritative:
            # if the board ignores this key, Rooki pauses instead of guessing.
            time.sleep(0.2)
            press = getattr(self.gui, "press", None)
            if not callable(press):
                raise RuntimeError(
                    "This mouse backend cannot select a promotion piece by keyboard."
                )
            press(promotion_key)
        return move
