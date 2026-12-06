"""Run calibrated recognition on a saved board screenshot and list legal moves."""
from __future__ import annotations

import argparse
from pathlib import Path

from .board_geometry import BoardRegion, crop_squares, screen_square_to_chess
from .piece_recognition import PieceRecognizer, recognize_board
from .legal_moves import board_from_recognition, legal_destinations


def main() -> None:
    parser = argparse.ArgumentParser(description="Recognize a saved chessboard and inspect legal moves")
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--samples", type=Path, default=Path("data/piece_samples.json"))
    parser.add_argument("--left", type=int, required=True)
    parser.add_argument("--top", type=int, required=True)
    parser.add_argument("--size", type=int, required=True)
    parser.add_argument("--orientation", choices=("white-bottom", "black-bottom"), default="white-bottom")
    parser.add_argument("--turn", choices=("white", "black"), default="white")
    parser.add_argument("--from-square", help="Optional square such as e2 to list legal destinations")
    args = parser.parse_args()

    import cv2
    frame = cv2.imread(str(args.image))
    if frame is None:
        raise SystemExit(f"Could not read screenshot: {args.image}")
    region = BoardRegion(args.left, args.top, args.size, args.size)
    recognizer = PieceRecognizer.load(args.samples)
    screen_crops = list(crop_squares(frame, region))
    mapped = []
    for index, (_key, crop) in enumerate(screen_crops):
        row, col = divmod(index, 8)
        mapped.append((screen_square_to_chess(col, row, args.orientation), crop))
    predictions = recognize_board(mapped, recognizer)
    accepted = {sq: pred.label for sq, pred in predictions.items() if pred.accepted}
    print("Square predictions ( ? = uncertain; . = empty):")
    for rank in range(8, 0, -1):
        cells = []
        for file in "abcdefgh":
            sq = f"{file}{rank}"
            pred = predictions[sq]
            cells.append(pred.label if pred.accepted else "?")
        print(f"{rank}  " + " ".join(cells))
    confident = sum(p.accepted for p in predictions.values())
    print(f"\nConfident squares: {confident}/64")
    uncertain = [sq for sq, pred in predictions.items() if not pred.accepted]
    if uncertain:
        print("Position not validated: uncertain squares: " + ", ".join(uncertain))
        print("Collect more labelled samples for the active piece theme before using legal moves.")
        return
    try:
        board = board_from_recognition(accepted, turn=args.turn)
    except ValueError as exc:
        print(f"Position not validated: {exc}")
        print("Add more representative calibration samples or check the screenshot crop.")
        return
    print(f"Validated position: {board.fen()}")
    if args.from_square:
        print(f"Legal destinations from {args.from_square}: {', '.join(legal_destinations(board, args.from_square)) or '(none)'}")


if __name__ == "__main__":
    main()
