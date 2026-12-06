"""Continuous desktop capture and interactive chessboard calibration.

The preview stays live while the operator selects a board with click-and-drag.
This module does not recognize pieces or control the mouse.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from pathlib import Path

from .board_geometry import BoardRegion, screen_square_to_chess

import cv2
import mss
import numpy as np

WINDOW_NAME = "Rooki - live screen vision"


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


def _draw_overlay(frame: np.ndarray, selector: BoardSelector, orientation: str) -> np.ndarray:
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
        for row in range(8):
            for col in range(8):
                label = screen_square_to_chess(col, row, orientation)
                x0, y0, x1, y1 = region.square_rect(col, row)
                cv2.putText(preview, label, (x0 + 3, y0 + 15),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.32, (0, 220, 80), 1, cv2.LINE_AA)
    if selector.drag_start is not None and selector.drag_end is not None:
        cv2.rectangle(preview, selector.drag_start, selector.drag_end, (0, 190, 255), 2)

    cv2.rectangle(preview, (0, 0), (preview.shape[1], 54), (25, 25, 25), -1)
    cv2.putText(preview, selector.message[:110], (12, 22),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (245, 245, 245), 1, cv2.LINE_AA)
    cv2.putText(preview, f"O: flip orientation ({orientation})   Q: quit   R: reset   S: save", (12, 44),
                cv2.FONT_HERSHEY_SIMPLEX, 0.48, (190, 220, 190), 1, cv2.LINE_AA)
    return preview


def _exclude_preview_from_capture(window_name: str) -> bool:
    """Ask Windows 10/11 to omit the preview window from desktop captures.

    This prevents the recursive mirror/tunnel effect without hiding the window
    on every frame. Other platforms simply use the normal capture path.
    """
    if __import__("sys").platform != "win32":
        return False

    user32 = ctypes.windll.user32
    hwnd_found = wintypes.HWND()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def enum_callback(hwnd: wintypes.HWND, _lparam: wintypes.LPARAM) -> bool:
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        if title.value == window_name:
            hwnd_found.value = hwnd
            return False
        return True

    user32.EnumWindows(enum_callback, 0)
    if not hwnd_found.value:
        return False
    # WDA_EXCLUDEFROMCAPTURE (0x11) is supported on modern Windows 10/11.
    return bool(user32.SetWindowDisplayAffinity(hwnd_found, 0x11))


def run_live_preview(monitor: int = 1, fps: int = 12,
                     screenshot: Path | None = None) -> None:
    """Continuously capture one monitor and display the selectable board overlay."""
    if not 1 <= fps <= 60:
        raise ValueError("FPS must be between 1 and 60.")
    selector = BoardSelector()
    orientation = "white-bottom"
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
                cv2.imshow(WINDOW_NAME, _draw_overlay(frame, selector, orientation))
                key = cv2.waitKey(delay_ms) & 0xFF
                if key in (ord("q"), 27):
                    break
                if key == ord("o"):
                    orientation = "black-bottom" if orientation == "white-bottom" else "white-bottom"
                    selector.message = f"Orientation set to {orientation}"
                elif key == ord("r"):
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
    parser = argparse.ArgumentParser(description="Rooki v0.3.2.1 clean desktop capture and board orientation")
    parser.add_argument("--monitor", type=int, default=1, help="mss monitor index (default: 1)")
    parser.add_argument("--fps", type=int, default=12, help="Preview rate, 1-60 (default: 12)")
    parser.add_argument("--screenshot", type=Path,
                        help="Path used when you press S to save the current screen.")
    args = parser.parse_args()
    run_live_preview(args.monitor, args.fps, args.screenshot)


if __name__ == "__main__":
    main()
