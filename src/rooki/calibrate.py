"""Collect labelled square examples for Rooki's current chess piece theme.

Auto-detects the 8x8 board when --left/--top/--size are omitted, shows live
coverage right in the window, supports undo (Z), and runs leave-one-out
evaluation on save.

Example:
  python -m rooki.calibrate --image data/rooki-window-capture.png
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import json
from pathlib import Path

import cv2

from .board_detection import detect_board_region
from .board_geometry import BoardRegion
from .piece_recognition import PieceRecognizer

LABEL_HELP = ". empty | p n b r q k = black | P N B R Q K = white | Z = undo | ESC = save"


def _coverage_counts(samples: list[dict[str, str]]) -> dict[str, int]:
    counts = {label: 0 for label in ".pnbrqkPNBRQK"}
    for item in samples:
        if item.get("label") in counts:
            counts[item["label"]] += 1
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Calibrate Rooki's chess piece recognizer")
    parser.add_argument("--image", type=Path, required=True, help="Saved screenshot of the chessboard")
    parser.add_argument("--left", type=int, help="Board left pixel (auto-detected if omitted)")
    parser.add_argument("--top", type=int, help="Board top pixel (auto-detected if omitted)")
    parser.add_argument("--size", type=int, help="Board width/height in pixels (auto-detected if omitted)")
    parser.add_argument("--theme", default="custom", help="Optional theme name stored in metadata")
    parser.add_argument("--output", type=Path, default=Path("data/piece_samples.json"))
    args = parser.parse_args()

    frame = cv2.imread(str(args.image))
    if frame is None:
        raise SystemExit(f"Could not read image: {args.image}")

    if args.left is not None and args.top is not None and args.size is not None:
        left, top, width, height = args.left, args.top, args.size, args.size
    else:
        det = detect_board_region(frame)
        if det is None:
            raise SystemExit(
                "Could not auto-detect an 8x8 board in the image. "
                "Supply --left, --top, and --size manually."
            )
        left, top, width, height = (
            det.region.left,
            det.region.top,
            det.region.width,
            det.region.height,
        )
        print(
            f"Auto-detected board: left={left}, top={top}, "
            f"size={width}x{height} (confidence={det.confidence:.2f}, grid={det.grid_score:.2f})"
        )

    if (
        min(width, height) < 320
        or left < 0
        or top < 0
        or left + width > frame.shape[1]
        or top + height > frame.shape[0]
    ):
        raise SystemExit("Board rectangle is outside the image or smaller than 320 pixels.")

    region = BoardRegion(left, top, width, height)
    samples: list[dict[str, str]] = []
    if args.output.exists():
        samples = list(json.loads(args.output.read_text(encoding="utf-8")).get("samples", []))
    selected: tuple[int, int] | None = None
    last_message = "Click any square, then press its label key"

    def mouse(event: int, x: int, y: int, _flags: int, _param: object) -> None:
        nonlocal selected
        if event == cv2.EVENT_LBUTTONDOWN and 0 <= x < 800 and 56 <= y < 856:
            selected = (x // 100, (y - 56) // 100)

    window = "Rooki piece calibration"
    cv2.namedWindow(window, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(window, mouse)
    print("Click a square, then press its label key (no Enter needed).")
    print(LABEL_HELP)
    print("Aim for at least 3 varied examples per symbol (light + dark squares). Press ESC to save.")

    def print_coverage() -> None:
        counts = _coverage_counts(samples)
        missing = [label for label, count in counts.items() if count == 0]
        thin = [label for label, count in counts.items() if 0 < count < 3]
        print("Calibration coverage: " + " ".join(f"{label}:{counts[label]}" for label in ".pnbrqkPNBRQK"))
        if missing:
            print("  Missing labels: " + " ".join(missing))
        if thin:
            print("  Add more examples if possible: " + " ".join(thin))

    try:
        while True:
            board = cv2.resize(
                frame[region.top:region.bottom, region.left:region.right],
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
                    (0, 190, 255),
                    3,
                )
            counts = _coverage_counts(samples)
            header = cv2.copyMakeBorder(board, 56, 0, 0, 0, cv2.BORDER_CONSTANT, value=(24, 28, 36))
            cov_line = " ".join(f"{lbl}:{counts[lbl]}" for lbl in ".pnbrqkPNBRQK")
            cv2.putText(header, last_message[:88], (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (240, 246, 250), 1, cv2.LINE_AA)
            cv2.putText(header, cov_line, (10, 44), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (125, 235, 175), 1, cv2.LINE_AA)
            cv2.imshow(window, header)
            key = cv2.waitKey(30) & 0xFF
            if key == 27:
                break
            if key in (ord("z"), ord("Z"), 8) and samples:
                removed = samples.pop()
                last_message = f"Undid {removed.get('label')!r} (total: {len(samples)})"
                print(last_message)
                print_coverage()
                continue
            if selected is not None and key in [ord(c) for c in ".pnbrqkPNBRQK"]:
                label = chr(key)
                col, row = selected
                x0, y0, x1, y1 = region.square_rect(col, row)
                crop = frame[y0:y1, x0:x1]
                ok, encoded = cv2.imencode(".png", crop)
                if ok:
                    samples.append({
                        "label": label,
                        "jpeg": base64.b64encode(encoded.tobytes()).decode("ascii"),
                    })
                    last_message = f"Added {label!r} (total: {len(samples)}) — press ESC to save"
                    print(f"Added {label!r}; total samples: {len(samples)}")
                    print_coverage()
                selected = None
    finally:
        cv2.destroyAllWindows()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    metadata = {
        "theme": args.theme,
        "source": "manual-calibration",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "board_size": [region.width, region.height],
    }
    args.output.write_text(
        json.dumps({"version": 2, "metadata": metadata, "samples": samples}, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"Saved {len(samples)} samples to {args.output}")
    print_coverage()
    if samples:
        try:
            rec = PieceRecognizer.load(args.output)
            ev = rec.evaluate_leave_one_out()
            if ev.total > 0:
                print(
                    f"Leave-one-out self-check: {ev.correct}/{ev.accepted} accepted correct "
                    f"({ev.accepted_accuracy:.1%}), abstention={ev.abstention_rate:.1%} "
                    f"({ev.abstained}/{ev.total})"
                )
        except Exception as exc:
            print(f"Self-check skipped: {exc}")


if __name__ == "__main__":
    main()
