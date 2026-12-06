"""Continuous desktop capture and interactive chessboard calibration.

The preview stays live while the operator selects a board with click-and-drag.
This module does not recognize pieces or control the mouse.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import cv2
import mss
import numpy as np

WINDOW_NAME = "Rooki - live screen vision"


@dataclass(frozen=True)
class BoardRegion:
    """Board rectangle in pixels relative to the captured monitor image."""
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
        """Return a square center; indices start at the image's top-left."""
        if not 0 <= file_index < 8 or not 0 <= rank_index < 8:
            raise ValueError("Board indices must be between 0 and 7.")
        return (
            self.left + round((file_index + 0.5) * self.width / 8),
            self.top + round((rank_index + 0.5) * self.height / 8),
        )


def _validate_region(x: int, y: int, width: int, height: int) -> BoardRegion:
    if width < 80 or height < 80:
        raise ValueError("Selection is too small; select the full chessboard.")
    if not 0.85 <= width / height <= 1.15:
        raise ValueError("The selected board region should be roughly square.")
    return BoardRegion(x, y, width, height)


class BoardSelector:
    """Non-blocking click-and-drag selector used by the live preview."""
    def __init__(self) -> None:
        self.drag_start: tuple[int, int] | None = None
        self.drag_end: tuple[int, int] | None = None
        self.region: BoardRegion | None = None
        self.message = "Click and drag around the full 8x8 board"

    def on_mouse(self, event: int, x: int, y: int, _flags: int, _param: object) -> None:
        if event == cv2.EVENT_LBUTTONDOWN:
            self.drag_start = (x, y)
            self.drag_end = (x, y)
        elif event == cv2.EVENT_MOUSEMOVE and self.drag_start is not None:
            self.drag_end = (x, y)
        elif event == cv2.EVENT_LBUTTONUP and self.drag_start is not None:
            self.drag_end = (x, y)
            x1, y1 = self.drag_start
            x2, y2 = self.drag_end
            left, top = min(x1, x2), min(y1, y2)
            try:
                self.region = _validate_region(left, top, abs(x2 - x1), abs(y2 - y1))
                self.message = "Board selected - drag again to adjust, R to reset"
            except ValueError as exc:
                self.region = None
                self.message = str(exc)
            self.drag_start = None


def _draw_overlay(frame: np.ndarray, selector: BoardSelector) -> np.ndarray:
    preview = frame.copy()
    region = selector.region
    if region is not None:
        cv2.rectangle(preview, (region.left, region.top),
                      (region.right, region.bottom), (0, 220, 80), 2)
        for i in range(1, 8):
            x = region.left + round(i * region.width / 8)
            y = region.top + round(i * region.height / 8)
            cv2.line(preview, (x, region.top), (x, region.bottom), (0, 220, 80), 1)
            cv2.line(preview, (region.left, y), (region.right, y), (0, 220, 80), 1)
    if selector.drag_start is not None and selector.drag_end is not None:
        cv2.rectangle(preview, selector.drag_start, selector.drag_end, (0, 190, 255), 2)

    cv2.rectangle(preview, (0, 0), (preview.shape[1], 54), (25, 25, 25), -1)
    cv2.putText(preview, selector.message[:110], (12, 22),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (245, 245, 245), 1, cv2.LINE_AA)
    cv2.putText(preview, "Q: quit   R: reset selection   S: save screenshot", (12, 44),
                cv2.FONT_HERSHEY_SIMPLEX, 0.48, (190, 220, 190), 1, cv2.LINE_AA)
    return preview


def run_live_preview(monitor: int = 1, fps: int = 12,
                     screenshot: Path | None = None) -> None:
    """Continuously capture one monitor and display the selectable board overlay."""
    if not 1 <= fps <= 60:
        raise ValueError("FPS must be between 1 and 60.")
    selector = BoardSelector()
    delay_ms = max(1, round(1000 / fps))
    screenshot_path = screenshot or Path("data") / "rooki-screen-capture.png"

    with mss.mss() as session:
        if monitor < 0 or monitor >= len(session.monitors):
            raise ValueError(
                f"Monitor {monitor} not found. Available monitor indices: "
                f"0 to {len(session.monitors) - 1}."
            )
        monitor_area = session.monitors[monitor]
        cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
        cv2.setMouseCallback(WINDOW_NAME, selector.on_mouse)
        print(f"Live capture running at up to {fps} FPS on monitor {monitor}.")
        print("Drag to select the board. Q quits, R resets, S saves a screenshot.")
        try:
            while True:
                raw = np.asarray(session.grab(monitor_area))
                frame = cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)
                cv2.imshow(WINDOW_NAME, _draw_overlay(frame, selector))
                key = cv2.waitKey(delay_ms) & 0xFF
                if key in (ord("q"), 27):
                    break
                if key == ord("r"):
                    selector.region = None
                    selector.drag_start = selector.drag_end = None
                    selector.message = "Selection cleared - drag around the full 8x8 board"
                elif key == ord("s"):
                    screenshot_path.parent.mkdir(parents=True, exist_ok=True)
                    if cv2.imwrite(str(screenshot_path), frame):
                        print(f"Screenshot saved to {screenshot_path}")
                        selector.message = f"Screenshot saved: {screenshot_path}"
                    else:
                        selector.message = "Could not save screenshot; check folder permissions"
        finally:
            cv2.destroyAllWindows()

    if selector.region:
        r = selector.region
        print(f"Selected board (monitor-relative): left={r.left}, top={r.top}, "
              f"width={r.width}, height={r.height}")
        print("Live board region selected. Piece recognition comes next.")
    else:
        print("No board region selected.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Rooki v0.3.1 continuous screen vision")
    parser.add_argument("--monitor", type=int, default=1, help="mss monitor index (default: 1)")
    parser.add_argument("--fps", type=int, default=12, help="Preview rate, 1-60 (default: 12)")
    parser.add_argument("--screenshot", type=Path,
                        help="Path used when you press S to save the current screen.")
    args = parser.parse_args()
    run_live_preview(args.monitor, args.fps, args.screenshot)


if __name__ == "__main__":
    main()
