"""Chessboard image geometry and screen-to-chess coordinate mapping."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

import numpy as np


@dataclass(frozen=True)
class BoardRegion:
    """Square board rectangle in captured-frame-relative pixels."""
    left: int
    top: int
    width: int
    height: int

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Board dimensions must be positive.")
        if not 0.85 <= self.width / self.height <= 1.15:
            raise ValueError("Chessboard region must be roughly square.")

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    def square_rect(self, col: int, row: int) -> tuple[int, int, int, int]:
        """Return (left, top, right, bottom) for image row/column 0..7."""
        if not (0 <= col < 8 and 0 <= row < 8):
            raise ValueError("Board row and column must be between 0 and 7.")
        x0 = self.left + round(col * self.width / 8)
        x1 = self.left + round((col + 1) * self.width / 8)
        y0 = self.top + round(row * self.height / 8)
        y1 = self.top + round((row + 1) * self.height / 8)
        return x0, y0, x1, y1

    def square_center(self, col: int, row: int) -> tuple[int, int]:
        x0, y0, x1, y1 = self.square_rect(col, row)
        return (x0 + x1) // 2, (y0 + y1) // 2


def screen_square_to_chess(col: int, row: int, orientation: str = "white-bottom") -> str:
    """Map a screen grid cell (top-left origin) to algebraic notation."""
    if not (0 <= col < 8 and 0 <= row < 8):
        raise ValueError("Board row and column must be between 0 and 7.")
    if orientation == "white-bottom":
        file_index, rank = col, 8 - row
    elif orientation == "black-bottom":
        file_index, rank = 7 - col, row + 1
    else:
        raise ValueError("orientation must be 'white-bottom' or 'black-bottom'")
    return f"{chr(ord('a') + file_index)}{rank}"


def chess_square_to_screen(square: str, orientation: str = "white-bottom") -> tuple[int, int]:
    """Map algebraic notation to (screen column, screen row)."""
    if len(square) != 2 or square[0] not in "abcdefgh" or square[1] not in "12345678":
        raise ValueError(f"Invalid chess square: {square!r}")
    file_index, rank = ord(square[0]) - ord("a"), int(square[1])
    if orientation == "white-bottom":
        return file_index, 8 - rank
    if orientation == "black-bottom":
        return 7 - file_index, rank - 1
    raise ValueError("orientation must be 'white-bottom' or 'black-bottom'")


def crop_squares(
    frame: np.ndarray, region: BoardRegion, orientation: str = "white-bottom"
) -> Iterator[tuple[str, np.ndarray]]:
    """Yield (algebraic square, crop) pairs in screen reading order."""
    height, width = frame.shape[:2]
    if region.left < 0 or region.top < 0 or region.left + region.width > width or region.top + region.height > height:
        raise ValueError("Board region extends outside the captured frame.")
    for row in range(8):
        for col in range(8):
            x0, y0, x1, y1 = region.square_rect(col, row)
            yield screen_square_to_chess(col, row, orientation), frame[y0:y1, x0:x1].copy()
