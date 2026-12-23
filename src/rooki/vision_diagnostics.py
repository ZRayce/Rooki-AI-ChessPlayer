"""Vision diagnostics export: annotated board snapshot and structured JSON report."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .board_geometry import BoardRegion, chess_square_to_screen, screen_square_to_chess
from .piece_recognition import Prediction


def render_diagnostic_board(
    frame: np.ndarray,
    region: BoardRegion,
    orientation: str,
    predictions: dict[str, Prediction],
    *,
    validation_message: str = "",
) -> np.ndarray:
    """Render a sanitized board-only diagnostic image (no surrounding desktop pixels)."""
    board_crop = frame[region.top:region.bottom, region.left:region.right].copy()
    canvas = cv2.resize(board_crop, (640, 640), interpolation=cv2.INTER_AREA)
    # Add compact header bar at top
    annotated = np.full((700, 640, 3), (20, 24, 30), dtype=np.uint8)
    annotated[60:, :] = canvas

    for i in range(1, 8):
        pos = i * 80
        cv2.line(annotated, (pos, 60), (pos, 700), (0, 210, 100), 1)
        cv2.line(annotated, (0, 60 + pos), (640, 60 + pos), (0, 210, 100), 1)

    for row in range(8):
        for col in range(8):
            sq = screen_square_to_chess(col, row, orientation)
            x0, y0 = col * 80, 60 + row * 80
            cv2.putText(
                annotated, sq, (x0 + 4, y0 + 14),
                cv2.FONT_HERSHEY_SIMPLEX, 0.42, (220, 235, 225), 1, cv2.LINE_AA,
            )
            pred = predictions.get(sq)
            if pred is None:
                continue
            nearest = pred.alternatives[0][0] if pred.alternatives else ""
            sym = ("." if pred.label == "." else pred.label) if pred.accepted else f"?{nearest}"
            color = (80, 245, 130) if pred.accepted else (60, 80, 255)
            cv2.putText(
                annotated, sym, (x0 + 16, y0 + 50),
                cv2.FONT_HERSHEY_SIMPLEX, 0.85, color, 2, cv2.LINE_AA,
            )
            cv2.putText(
                annotated, f"d{pred.distance:.2f} m{pred.margin:.2f}",
                (x0 + 3, y0 + 74),
                cv2.FONT_HERSHEY_SIMPLEX, 0.31, color, 1, cv2.LINE_AA,
            )

    accepted_count = sum(1 for p in predictions.values() if p.accepted)
    header = f"ROOKI DIAGNOSTICS | {orientation} | {accepted_count}/64 confident"
    cv2.putText(
        annotated, header, (12, 24),
        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (240, 245, 248), 1, cv2.LINE_AA,
    )
    if validation_message:
        cv2.putText(
            annotated, validation_message[:84], (12, 48),
            cv2.FONT_HERSHEY_SIMPLEX, 0.44, (140, 235, 175), 1, cv2.LINE_AA,
        )
    return annotated


def export_vision_diagnostics(
    output_dir: str | Path,
    *,
    orientation: str,
    region: BoardRegion | None,
    predictions: dict[str, Prediction] | None,
    validation_message: str = "",
    frame: np.ndarray | None = None,
    events: list[dict[str, Any]] | None = None,
    extra: dict[str, Any] | None = None,
) -> Path:
    """Write a privacy-safe diagnostic report (board-only crop + JSON metrics, no secrets)."""
    target_dir = Path(output_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    report_path = target_dir / f"rooki_diag_{stamp}.json"

    square_rows: dict[str, dict[str, Any]] = {}
    if predictions:
        for sq, pred in sorted(predictions.items()):
            square_rows[sq] = {
                "label": pred.label,
                "accepted": pred.accepted,
                "occupied": pred.occupied,
                "distance": round(pred.distance, 4),
                "margin": round(pred.margin, 4),
                "runner_up_distance": (
                    round(pred.runner_up_distance, 4)
                    if np.isfinite(pred.runner_up_distance)
                    else None
                ),
                "alternatives": [
                    {"label": lbl, "distance": round(dist, 4)}
                    for lbl, dist in pred.alternatives
                ],
                "uncertainty_reason": pred.uncertainty_reason,
            }

    image_file: str | None = None
    if frame is not None and region is not None and predictions is not None:
        annotated = render_diagnostic_board(
            frame, region, orientation, predictions,
            validation_message=validation_message,
        )
        img_path = target_dir / f"rooki_diag_{stamp}.png"
        if cv2.imwrite(str(img_path), annotated):
            image_file = img_path.name

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "orientation": orientation,
        "region": (
            {
                "left": region.left,
                "top": region.top,
                "width": region.width,
                "height": region.height,
            }
            if region is not None
            else None
        ),
        "accepted_count": (
            sum(1 for p in predictions.values() if p.accepted) if predictions else 0
        ),
        "validation_message": validation_message,
        "annotated_board_image": image_file,
        "squares": square_rows,
        "recent_events": events or [],
        "extra": extra or {},
    }
    report_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return report_path
