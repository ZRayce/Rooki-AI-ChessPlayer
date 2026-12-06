"""Collect labelled square examples for Rooki's current chess piece theme.

Example:
  python -m rooki.calibrate --image data/rooki-window-capture.png --left 200 --top 100 --size 640
Click a square, then press its label key. Repeat across screenshots/positions
for better coverage. Labels: . empty, lowercase black, uppercase white; press ESC to save.
"""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

import cv2

LABEL_HELP = ". empty | p n b r q k = black | P N B R Q K = white"


def main() -> None:
    parser = argparse.ArgumentParser(description="Calibrate Rooki's chess piece recognizer")
    parser.add_argument("--image", type=Path, required=True, help="Saved screenshot of the chessboard")
    parser.add_argument("--left", type=int, required=True)
    parser.add_argument("--top", type=int, required=True)
    parser.add_argument("--size", type=int, required=True, help="Board width/height in pixels")
    parser.add_argument("--output", type=Path, default=Path("data/piece_samples.json"))
    args = parser.parse_args()

    frame = cv2.imread(str(args.image))
    if frame is None:
        raise SystemExit(f"Could not read image: {args.image}")
    if (
        args.size < 320
        or args.left < 0
        or args.top < 0
        or args.left + args.size > frame.shape[1]
        or args.top + args.size > frame.shape[0]
    ):
        raise SystemExit("Board rectangle is outside the image or smaller than 320 pixels. ")

    samples = []
    if args.output.exists():
        samples = json.loads(args.output.read_text(encoding="utf-8")).get("samples", [])
    selected: tuple[int, int] | None = None

    def mouse(event: int, x: int, y: int, _flags: int, _param: object) -> None:
        nonlocal selected
        if event == cv2.EVENT_LBUTTONDOWN and 0 <= x < 800 and 0 <= y < 800:
            selected = (x // 100, y // 100)

    # AUTOSIZE keeps the displayed 800x800 board in a 1:1 pixel mapping,
    # so mouse clicks select the square actually under the cursor.
    window = "Rooki piece calibration"
    cv2.namedWindow(window, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(window, mouse)
    print("Click a square, then press its label key (no Enter needed).")
    print(LABEL_HELP)
    print("Use several examples of every piece and empty squares. Press ESC to save; lowercase q labels a black queen.")
    def print_coverage() -> None:
        counts = {label: 0 for label in ".pnbrqkPNBRQK"}
        for item in samples:
            if item.get("label") in counts:
                counts[item["label"]] += 1
        missing = [label for label, count in counts.items() if count == 0]
        thin = [label for label, count in counts.items() if 0 < count < 3]
        print("Calibration coverage: " + " ".join(
            f"{label}:{counts[label]}" for label in ".pnbrqkPNBRQK"
        ))
        if missing:
            print("  Missing labels: " + " ".join(missing))
        if thin:
            print("  Add more examples if possible: " + " ".join(thin))

    try:
        while True:
            board = cv2.resize(
                frame[args.top:args.top + args.size, args.left:args.left + args.size],
                (800, 800),
            )
            for i in range(1, 8):
                cv2.line(board, (i * 100, 0), (i * 100, 800), (0, 220, 80), 1)
                cv2.line(board, (0, i * 100), (800, i * 100), (0, 220, 80), 1)
            if selected is not None:
                col, row = selected
                cv2.rectangle(
                    board,
                    (col * 100, row * 100),
                    ((col + 1) * 100, (row + 1) * 100),
                    (0, 180, 255),
                    3,
                )
            cv2.imshow(window, board)
            key = cv2.waitKey(30) & 0xFF
            if key == 27:
                break
            if selected is not None and key in [ord(c) for c in ".pnbrqkPNBRQK"]:
                label = chr(key)
                col, row = selected
                x0 = args.left + round(col * args.size / 8)
                x1 = args.left + round((col + 1) * args.size / 8)
                y0 = args.top + round(row * args.size / 8)
                y1 = args.top + round((row + 1) * args.size / 8)
                crop = frame[y0:y1, x0:x1]
                ok, encoded = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 95])
                if ok:
                    samples.append({
                        "label": label,
                        "jpeg": base64.b64encode(encoded.tobytes()).decode("ascii"),
                    })
                    print(f"Added {label!r}; total samples: {len(samples)}")
                    print_coverage()
                selected = None
    finally:
        cv2.destroyAllWindows()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps({"version": 1, "samples": samples}, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"Saved {len(samples)} samples to {args.output}")
    print_coverage()


if __name__ == "__main__":
    main()
