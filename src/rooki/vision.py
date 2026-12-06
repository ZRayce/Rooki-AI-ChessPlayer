"""Screen capture and manual chessboard calibration.

This is the v0.3 vision foundation: it captures the desktop and lets the
operator select the board region. It deliberately does not read pieces or
control the mouse yet.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import cv2
import mss
import numpy as np


@dataclass(frozen=True)
class BoardRegion:
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    def square_center(self, file_index: int, rank_index: int) -> tuple[int, int]:
        """Return a pixel center; indices are measured from the image's top-left."""
        if not 0 <= file_index < 8 or not 0 <= rank_index < 8:
            raise ValueError("Board indices must be between 0 and 7.")
        return (
            self.left + round((file_index + 0.5) * self.width / 8),
            self.top + round((rank_index + 0.5) * self.height / 8),
        )


def capture_screen(monitor: int = 1) -> np.ndarray:
    """Capture a monitor as a BGR image. Monitor 0 means the virtual desktop."""
    with mss.mss() as session:
        if monitor < 0 or monitor >= len(session.monitors):
            raise ValueError(
                f"Monitor {monitor} not found. Available monitor indices: "
                f"0 to {len(session.monitors) - 1}."
            )
        shot = np.asarray(session.grab(session.monitors[monitor]))
    return cv2.cvtColor(shot, cv2.COLOR_BGRA2BGR)


def select_board(image: np.ndarray) -> BoardRegion:
    """Ask the user to draw a rectangle around the full 8x8 board."""
    x, y, width, height = cv2.selectROI(
        "Rooki - select the full chessboard, then press ENTER",
        image,
        showCrosshair=True,
        fromCenter=False,
    )
    cv2.destroyWindow("Rooki - select the full chessboard, then press ENTER")
    if width == 0 or height == 0:
        raise RuntimeError("Board selection cancelled.")
    ratio = width / height
    if not 0.85 <= ratio <= 1.15:
        raise ValueError(
            "The selected region should be roughly square. Please include "
            "the full 8x8 board, but not the surrounding page."
        )
    return BoardRegion(int(x), int(y), int(width), int(height))


def preview_board(image: np.ndarray, region: BoardRegion) -> None:
    """Draw the calibrated board boundary and 8x8 grid for visual inspection."""
    preview = image.copy()
    cv2.rectangle(
        preview,
        (region.left, region.top),
        (region.right, region.bottom),
        (0, 220, 80),
        3,
    )
    for index in range(1, 8):
        x = region.left + round(index * region.width / 8)
        y = region.top + round(index * region.height / 8)
        cv2.line(preview, (x, region.top), (x, region.bottom), (0, 220, 80), 1)
        cv2.line(preview, (region.left, y), (region.right, y), (0, 220, 80), 1)
    cv2.imshow("Rooki - board detection preview (Q or ESC to close)", preview)
    while True:
        key = cv2.waitKey(30) & 0xFF
        if key in (ord("q"), 27):
            break
    cv2.destroyAllWindows()


def main() -> None:
    parser = argparse.ArgumentParser(description="Rooki v0.3 screen vision foundation")
    parser.add_argument("--monitor", type=int, default=1, help="mss monitor index (default: 1)")
    parser.add_argument(
        "--screenshot",
        type=Path,
        help="Optionally save the captured screen image to this path.",
    )
    args = parser.parse_args()

    image = capture_screen(args.monitor)
    if args.screenshot:
        args.screenshot.parent.mkdir(parents=True, exist_ok=True)
        if not cv2.imwrite(str(args.screenshot), image):
            raise OSError(f"Could not save screenshot to {args.screenshot}")
        print(f"Screenshot saved: {args.screenshot}")

    print("Select the complete chessboard area in the window.")
    region = select_board(image)
    print(
        f"Board region: left={region.left}, top={region.top}, "
        f"width={region.width}, height={region.height}"
    )
    print("Previewing the 8x8 grid. Press Q or ESC to close.")
    preview_board(image, region)


if __name__ == "__main__":
    main()
