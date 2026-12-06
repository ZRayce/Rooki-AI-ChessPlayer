"""Calibrated, confidence-aware chess-piece recognition.

This intentionally uses user-labelled examples from the active chess theme rather
than pretending one generic image template works for every site/theme.
"""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import cv2
import numpy as np

PIECE_LABELS = set(".pnbrqkPNBRQK")
REQUIRED_LABELS = frozenset(PIECE_LABELS)


@dataclass(frozen=True)
class Prediction:
    label: str
    confidence: float
    distance: float
    accepted: bool


def _descriptor(image: np.ndarray) -> np.ndarray:
    if image is None or image.size == 0:
        raise ValueError("Cannot recognize an empty image crop.")
    h, w = image.shape[:2]
    # Ignore square borders, coordinates, and most surrounding UI decoration.
    crop = image[int(h * .10):int(h * .90), int(w * .10):int(w * .90)]
    if crop.size == 0:
        raise ValueError("Square crop is too small.")
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    gray = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(gray)
    hog = cv2.HOGDescriptor(
        (64, 64), (16, 16), (8, 8), (8, 8), 9
    )
    shape_vector = hog.compute(gray).reshape(-1).astype(np.float32)
    shape_norm = float(np.linalg.norm(shape_vector))
    if shape_norm > 1e-8:
        shape_vector /= shape_norm

    # Grayscale HOG alone can confuse visually similar light/dark pieces.
    # Add a compact HSV histogram so the active theme's piece contrast and
    # color survive recognition; this is recomputed from each calibration set.
    if crop.ndim == 3:
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        color_features = []
        for channel, bins, upper in ((0, 8, 180), (1, 8, 256), (2, 8, 256)):
            hist = cv2.calcHist([hsv], [channel], None, [bins], [0, upper]).reshape(-1)
            hist = hist.astype(np.float32)
            hist_sum = float(hist.sum())
            if hist_sum > 1e-8:
                hist /= hist_sum
            color_features.extend(hist.tolist())
        color_vector = np.asarray(color_features, dtype=np.float32)
        vector = np.concatenate((shape_vector, color_vector * 0.5))
    else:
        vector = shape_vector
    return vector


class PieceRecognizer:
    """Nearest-neighbour HOG recognizer backed by labelled theme samples."""

    def __init__(self, samples: Iterable[tuple[str, np.ndarray]],
                 max_distance: float = 0.72, min_margin: float = 0.025) -> None:
        self.samples: list[tuple[str, np.ndarray]] = []
        for label, image in samples:
            if label not in PIECE_LABELS:
                raise ValueError(f"Unknown piece label {label!r}; use .pnbrqkPNBRQK.")
            self.samples.append((label, _descriptor(image)))
        if not self.samples:
            raise ValueError("No calibration samples were loaded.")
        self.max_distance = max_distance
        self.min_margin = min_margin

    @property
    def labels(self) -> frozenset[str]:
        """Labels represented in the calibration data."""
        return frozenset(label for label, _vector in self.samples)

    @property
    def sample_counts(self) -> dict[str, int]:
        """Number of calibration examples available for each board symbol."""
        counts = {label: 0 for label in sorted(REQUIRED_LABELS)}
        for label, _vector in self.samples:
            counts[label] += 1
        return counts

    @property
    def missing_labels(self) -> frozenset[str]:
        """Required piece/empty labels absent from the calibration data."""
        return REQUIRED_LABELS - self.labels

    def validate_complete(self) -> None:
        """Reject auto-play calibration that cannot represent every board symbol."""
        if self.missing_labels:
            missing = ", ".join(sorted(self.missing_labels))
            raise ValueError(
                "Calibration is incomplete; missing labels: " + missing
                + ". Add examples for every piece and empty squares."
            )

    @classmethod
    def load(cls, path: str | Path, **kwargs: float) -> "PieceRecognizer":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        samples = []
        for item in data.get("samples", []):
            raw = base64.b64decode(item["jpeg"])
            image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if image is not None:
                samples.append((item["label"], image))
        return cls(samples, **kwargs)

    @classmethod
    def load_many(cls, paths: Iterable[str | Path], **kwargs: float) -> "PieceRecognizer":
        """Combine labelled examples from multiple board/piece-theme profiles."""
        combined: list[tuple[str, np.ndarray]] = []
        found = 0
        for path in paths:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            for item in data.get("samples", []):
                raw = base64.b64decode(item["jpeg"])
                image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
                if image is not None:
                    combined.append((item["label"], image))
            found += 1
        if not found:
            raise ValueError("At least one calibration profile is required.")
        return cls(combined, **kwargs)

    def predict(self, square_image: np.ndarray) -> Prediction:
        query = _descriptor(square_image)
        # Compare against each labelled example; aggregate the three closest
        # examples per class to reduce sensitivity to one odd screenshot.
        by_label: dict[str, list[float]] = {}
        for label, vector in self.samples:
            distance = float(np.linalg.norm(query - vector))
            by_label.setdefault(label, []).append(distance)
        ranked = sorted(
            ((float(np.mean(sorted(ds)[:3])), label) for label, ds in by_label.items()),
            key=lambda item: item[0],
        )
        best_distance, best_label = ranked[0]
        second_distance = ranked[1][0] if len(ranked) > 1 else float("inf")
        margin = second_distance - best_distance
        confidence = float(np.clip(1.0 - best_distance, 0.0, 1.0))
        accepted = best_distance <= self.max_distance and margin >= self.min_margin
        return Prediction(best_label if accepted else "?", confidence, best_distance, accepted)


def recognize_board(square_crops: Iterable[tuple[str, np.ndarray]],
                    recognizer: PieceRecognizer) -> dict[str, Prediction]:
    """Return predictions keyed by algebraic square; uncertain squares stay '?'."""
    result: dict[str, Prediction] = {}
    for square, crop in square_crops:
        result[square] = recognizer.predict(crop)
    return result


def create_start_position_profile(
    mapped_crops: Iterable[tuple[str, np.ndarray]],
    output_path: str | Path | None = None,
) -> "PieceRecognizer":
    """Bootstrap a theme profile from a board explicitly known to be at move 1.

    The caller must map each image crop to its correct algebraic square and the
    visible board must be the standard initial position. This is not a
    zero-shot recognizer for arbitrary mid-game positions.
    """
    import chess

    initial = chess.Board()
    samples: list[tuple[str, np.ndarray]] = []
    encoded_samples: list[dict[str, str]] = []
    seen: set[str] = set()
    for square, image in mapped_crops:
        if square not in chess.SQUARE_NAMES or square in seen:
            raise ValueError(f"Invalid or duplicate bootstrap square: {square!r}")
        seen.add(square)
        piece = initial.piece_at(chess.parse_square(square))
        label = piece.symbol() if piece else "."
        samples.append((label, image))
        if output_path is not None:
            ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 95])
            if not ok:
                raise ValueError(f"Could not encode bootstrap sample for {square}.")
            encoded_samples.append({
                "label": label,
                "jpeg": base64.b64encode(encoded.tobytes()).decode("ascii"),
            })

    if seen != set(chess.SQUARE_NAMES):
        missing = sorted(set(chess.SQUARE_NAMES) - seen)
        raise ValueError("Bootstrap needs all 64 board squares; missing: " + ", ".join(missing))

    recognizer = PieceRecognizer(samples)
    recognizer.validate_complete()
    if output_path is not None:
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps({"version": 1, "samples": encoded_samples}, separators=(",", ":")),
            encoding="utf-8",
        )
    return recognizer
