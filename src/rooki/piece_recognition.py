"""Calibrated, background-invariant, confidence-aware chess-piece recognition.

Two-stage pipeline designed for real digital chessboards:
1. Empty-square detection using local square-border background estimation so
   JPEG noise, board colors, legal-move dots, and last-move highlights never
   become phantom pieces.
2. Background-subtracted foreground silhouette + shift-tolerant template
   correlation + foreground-only interior luminance so a piece calibrated on a
   light square matches the same piece on a dark or highlighted square.

Raw distances and margins are similarity diagnostics, never calibrated
probabilities. Uncertain squares always abstain as '?'.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Iterable

import cv2
import numpy as np

PIECE_LABELS = set(".pnbrqkPNBRQK")
REQUIRED_LABELS = frozenset(PIECE_LABELS)

_HOG = cv2.HOGDescriptor((48, 48), (16, 16), (8, 8), (8, 8), 9)


@dataclass(frozen=True)
class Prediction:
    label: str
    confidence: float
    distance: float
    accepted: bool
    margin: float = 0.0
    runner_up_distance: float = float("inf")
    alternatives: tuple[tuple[str, float], ...] = ()
    occupied: bool = False
    uncertainty_reason: str = ""


@dataclass(frozen=True)
class SquareFeatures:
    """Background-invariant visual descriptor extracted from a single square."""

    is_empty: bool
    fg_ratio: float
    span_x: float
    span_y: float
    fg_luma_hi: float
    fg_luma_med: float
    sil_full: np.ndarray   # (52, 52) float32 in [0, 1]
    sil_core: np.ndarray   # (44, 44) float32 in [0, 1] for +/-4px shift NCC
    hog: np.ndarray        # normalized HOG vector on silhouette


@dataclass(frozen=True)
class ProfileEvaluation:
    """Leave-one-out self-evaluation metrics for a calibration profile."""

    total: int
    accepted: int
    correct: int
    abstained: int
    abstention_rate: float
    accepted_accuracy: float
    per_class: dict[str, dict[str, float]]
    confusion_pairs: tuple[tuple[str, str, int], ...]


def _ensure_bgr(image: np.ndarray) -> np.ndarray:
    if image is None or image.size == 0:
        raise ValueError("Cannot recognize an empty image crop.")
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if image.ndim == 3 and image.shape[2] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
    if image.ndim == 3 and image.shape[2] == 3:
        return image
    raise ValueError("Square crop must be grayscale, BGR, or BGRA.")


def _estimate_square_background(img64: np.ndarray) -> np.ndarray:
    """Estimate the square's own background BGR color from mid-edge border strips.

    Sampling mid-edge strips (indices 18..46) avoids both outer grid lines and
    corner algebraic coordinate labels (like 'a', '1', '8', 'h').
    """
    strips = np.concatenate(
        [
            img64[2:6, 18:46].reshape(-1, 3),
            img64[58:62, 18:46].reshape(-1, 3),
            img64[18:46, 2:6].reshape(-1, 3),
            img64[18:46, 58:62].reshape(-1, 3),
        ],
        axis=0,
    )
    return np.median(strips, axis=0).astype(np.float32)


def extract_square_features(image: np.ndarray) -> SquareFeatures:
    """Extract background-invariant occupancy, silhouette, and piece-color cues."""
    bgr = _ensure_bgr(image)
    h, w = bgr.shape[:2]
    if h < 12 or w < 12:
        raise ValueError("Square crop is too small.")

    img64 = cv2.resize(bgr, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
    bg = _estimate_square_background(img64)
    diff_full = np.linalg.norm(img64 - bg[None, None, :], axis=2)

    # Central 81% excludes border lines and most corner coordinate labels.
    inner_diff = diff_full[6:58, 6:58]
    inner_bgr = img64[6:58, 6:58]
    fg_mask = inner_diff > 22.0
    fg_ratio = float(fg_mask.mean())

    # Use connected-component geometry so a corner coordinate digit ('3', 'a')
    # plus a small centered legal-move dot do not combine into a fake large bbox.
    fg_u8 = fg_mask.astype(np.uint8) * 255
    num_labels, _labels, stats, _centroids = cv2.connectedComponentsWithStats(fg_u8, connectivity=8)
    if num_labels > 1:
        # Ignore background label 0; inspect the largest foreground component
        areas = stats[1:, cv2.CC_STAT_AREA]
        best_idx = 1 + int(np.argmax(areas))
        largest_area_ratio = float(stats[best_idx, cv2.CC_STAT_AREA]) / float(52 * 52)
        span_x = float(stats[best_idx, cv2.CC_STAT_WIDTH]) / 52.0
        span_y = float(stats[best_idx, cv2.CC_STAT_HEIGHT]) / 52.0
    else:
        largest_area_ratio = 0.0
        span_x = 0.0
        span_y = 0.0

    # Empty squares include flat cells, JPEG-compressed empty cells, highlighted
    # cells, corner coordinates, and cells containing a small legal-move dot.
    is_empty = (
        fg_ratio < 0.085
        or largest_area_ratio < 0.065
        or (span_x < 0.30 and span_y < 0.30)
    )

    # Measure piece luminance strictly inside eroded foreground interior so
    # square background color and piece outlines do not bias White vs Black.
    gray_inner = cv2.cvtColor(inner_bgr.astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
    eroded = cv2.erode(fg_u8, np.ones((5, 5), np.uint8), iterations=1) > 0
    if eroded.sum() < 15:
        eroded = cv2.erode(fg_u8, np.ones((3, 3), np.uint8), iterations=1) > 0
    sample_mask = eroded if eroded.sum() >= 10 else fg_mask
    if sample_mask.sum() >= 10:
        pixels = gray_inner[sample_mask]
        fg_luma_med = float(np.median(pixels)) / 255.0
        fg_luma_hi = float(1.0 / (1.0 + np.exp(-9.0 * (fg_luma_med - 0.55))))
    else:
        fg_luma_med = float(np.median(gray_inner)) / 255.0
        fg_luma_hi = 0.5

    # Body-consistent foreground silhouette: down-weight contrasting outline halos
    # (e.g., bright outline around a black piece on a dark or red-check square,
    # or dark outline around a white piece on a light square) so piece shape is
    # invariant across light, dark, highlighted, and check squares.
    raw_sil = np.clip((inner_diff - 12.0) / 42.0, 0.0, 1.0).astype(np.float32)
    if not is_empty:
        body_diff = np.abs((gray_inner / 255.0) - fg_luma_med)
        body_weight = np.clip(1.0 - np.maximum(0.0, body_diff - 0.28) / 0.35, 0.25, 1.0).astype(np.float32)
        sil_full = (raw_sil * body_weight).astype(np.float32)
    else:
        sil_full = raw_sil
    sil_core = sil_full[4:48, 4:48].copy()

    if is_empty:
        hog_vec = np.zeros(900, dtype=np.float32)
    else:
        sil48 = cv2.resize((sil_full * 255.0).astype(np.uint8), (48, 48), interpolation=cv2.INTER_AREA)
        hog_vec = _HOG.compute(sil48).reshape(-1).astype(np.float32)
        norm = float(np.linalg.norm(hog_vec))
        if norm > 1e-6:
            hog_vec /= norm

    return SquareFeatures(
        is_empty=is_empty,
        fg_ratio=fg_ratio,
        span_x=span_x,
        span_y=span_y,
        fg_luma_hi=fg_luma_hi,
        fg_luma_med=fg_luma_med,
        sil_full=sil_full,
        sil_core=sil_core,
        hog=hog_vec,
    )


def _descriptor(image: np.ndarray) -> SquareFeatures:
    """Backwards-compatible alias used by internal tests/callers."""
    return extract_square_features(image)


def _feature_distance(query: SquareFeatures, sample: SquareFeatures) -> float:
    """Compute background-invariant, shift-tolerant distance between two squares."""
    if query.is_empty and sample.is_empty:
        return abs(query.fg_ratio - sample.fg_ratio) * 0.5
    if query.is_empty != sample.is_empty:
        return 1.35 + abs(query.fg_ratio - sample.fg_ratio)

    # Translation-tolerant (+/-4 px) normalized cross-correlation on silhouette.
    if float(query.sil_full.std()) < 1e-4 or float(sample.sil_core.std()) < 1e-4:
        d_ncc = 1.0
    else:
        ncc_map = cv2.matchTemplate(query.sil_full, sample.sil_core, cv2.TM_CCOEFF_NORMED)
        best_ncc = float(np.nan_to_num(ncc_map, nan=-1.0).max())
        d_ncc = float(np.clip(1.0 - best_ncc, 0.0, 1.5))

    d_hog = float(np.linalg.norm(query.hog - sample.hog)) * 0.42
    d_luma = (
        abs(query.fg_luma_hi - sample.fg_luma_hi) * 0.72
        + abs(query.fg_luma_med - sample.fg_luma_med) * 0.28
    )
    return 0.62 * d_ncc + 0.38 * d_hog + d_luma


class PieceRecognizer:
    """Background-invariant nearest-neighbour recognizer backed by labelled theme samples."""

    def __init__(
        self,
        samples: Iterable[tuple[str, np.ndarray]],
        max_distance: float = 0.52,
        min_margin: float = 0.055,
    ) -> None:
        self.samples: list[tuple[str, SquareFeatures]] = []
        self._raw_images: list[tuple[str, np.ndarray]] = []
        for label, image in samples:
            if label not in PIECE_LABELS:
                raise ValueError(f"Unknown piece label {label!r}; use .pnbrqkPNBRQK.")
            self.samples.append((label, extract_square_features(image)))
            self._raw_images.append((label, image.copy()))
        if not self.samples:
            raise ValueError("No calibration samples were loaded.")
        self.max_distance = float(max_distance)
        self.min_margin = float(min_margin)
        self.metadata: dict[str, object] = {}

    @property
    def labels(self) -> frozenset[str]:
        """Labels represented in the calibration data."""
        return frozenset(label for label, _feat in self.samples)

    @property
    def sample_counts(self) -> dict[str, int]:
        """Number of calibration examples available for each board symbol."""
        counts = {label: 0 for label in sorted(REQUIRED_LABELS)}
        for label, _feat in self.samples:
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
                "Calibration is incomplete; missing labels: "
                + missing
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
        recognizer = cls(samples, **kwargs)
        recognizer.metadata = dict(data.get("metadata", {}))
        return recognizer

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
        query = extract_square_features(square_image)
        by_label: dict[str, list[float]] = {}
        for label, feat in self.samples:
            distance = _feature_distance(query, feat)
            by_label.setdefault(label, []).append(distance)

        ranked: list[tuple[float, str]] = []
        for label, ds in by_label.items():
            ds.sort()
            # When a class only has 1-3 samples (such as starting-position R/N/B/Q/K),
            # use the closest matching sample so light- vs dark-square variants do not
            # dilute the match. When >=4 samples exist, average the top 2 for stability.
            top_k = 2 if len(ds) >= 4 else 1
            score = float(np.mean(ds[:top_k]))
            ranked.append((score, label))
        ranked.sort()

        best_distance, best_label = ranked[0]
        second_distance = ranked[1][0] if len(ranked) > 1 else float("inf")
        margin = second_distance - best_distance
        confidence = float(np.clip(1.0 - best_distance, 0.0, 1.0))

        reasons: list[str] = []
        if len(ranked) < 2:
            reasons.append("incomplete profile (only one class)")
        if best_distance > self.max_distance:
            reasons.append(f"distance {best_distance:.2f} > {self.max_distance:.2f}")
        if margin < self.min_margin:
            reasons.append(f"margin {margin:.2f} < {self.min_margin:.2f}")
        if query.is_empty and "." in by_label and best_label != ".":
            reasons.append("empty square cue disagrees with piece match")
        if not query.is_empty and best_label == ".":
            reasons.append("occupied square matched empty label")

        accepted = not reasons
        alternatives = tuple((label, distance) for distance, label in ranked[:3])
        return Prediction(
            label=best_label if accepted else "?",
            confidence=confidence,
            distance=best_distance,
            accepted=accepted,
            margin=margin,
            runner_up_distance=second_distance,
            alternatives=alternatives,
            occupied=not query.is_empty,
            uncertainty_reason="; ".join(reasons),
        )

    def evaluate_leave_one_out(self) -> ProfileEvaluation:
        """Evaluate recognition accuracy and abstention using leave-one-out testing.

        Only samples whose class has >=2 examples can be held out while keeping
        that class represented in the training set.
        """
        counts = self.sample_counts
        total = 0
        accepted = 0
        correct = 0
        per_class_stats: dict[str, dict[str, int]] = {}
        confusions: dict[tuple[str, str], int] = {}

        for idx, (true_label, true_feat) in enumerate(self.samples):
            if counts.get(true_label, 0) < 2:
                continue
            total += 1
            cls_stat = per_class_stats.setdefault(
                true_label, {"total": 0, "accepted": 0, "correct": 0}
            )
            cls_stat["total"] += 1

            by_label: dict[str, list[float]] = {}
            for j, (other_label, other_feat) in enumerate(self.samples):
                if j == idx:
                    continue
                d = _feature_distance(true_feat, other_feat)
                by_label.setdefault(other_label, []).append(d)
            ranked = []
            for label, ds in by_label.items():
                ds.sort()
                top_k = 2 if len(ds) >= 4 else 1
                ranked.append((float(np.mean(ds[:top_k])), label))
            ranked.sort()
            best_d, best_l = ranked[0]
            second_d = ranked[1][0] if len(ranked) > 1 else float("inf")
            margin = second_d - best_d
            is_acc = (
                len(ranked) >= 2
                and best_d <= self.max_distance
                and margin >= self.min_margin
            )
            if is_acc:
                accepted += 1
                cls_stat["accepted"] += 1
                if best_l == true_label:
                    correct += 1
                    cls_stat["correct"] += 1
                else:
                    pair = (true_label, best_l)
                    confusions[pair] = confusions.get(pair, 0) + 1

        abstained = total - accepted
        abstention_rate = (abstained / total) if total else 0.0
        accepted_accuracy = (correct / accepted) if accepted else 0.0
        per_class: dict[str, dict[str, float]] = {}
        for label, stat in sorted(per_class_stats.items()):
            acc_n = stat["accepted"]
            per_class[label] = {
                "total": float(stat["total"]),
                "accepted": float(acc_n),
                "correct": float(stat["correct"]),
                "accuracy": (stat["correct"] / acc_n) if acc_n else 0.0,
                "abstention_rate": (stat["total"] - acc_n) / stat["total"],
            }
        top_confusions = tuple(
            (t, p, c)
            for (t, p), c in sorted(confusions.items(), key=lambda x: x[1], reverse=True)[:10]
        )
        return ProfileEvaluation(
            total=total,
            accepted=accepted,
            correct=correct,
            abstained=abstained,
            abstention_rate=round(abstention_rate, 4),
            accepted_accuracy=round(accepted_accuracy, 4),
            per_class=per_class,
            confusion_pairs=top_confusions,
        )


def recognize_board(
    square_crops: Iterable[tuple[str, np.ndarray]],
    recognizer: PieceRecognizer,
) -> dict[str, Prediction]:
    """Return predictions keyed by algebraic square; uncertain squares stay '?'."""
    result: dict[str, Prediction] = {}
    for square, crop in square_crops:
        result[square] = recognizer.predict(crop)
    return result


def create_start_position_profile(
    mapped_crops: Iterable[tuple[str, np.ndarray]],
    output_path: str | Path | None = None,
    *,
    theme: str = "autostart",
) -> "PieceRecognizer":
    """Bootstrap a theme profile from a board explicitly known to be at move 1.

    Strictly validates occupancy (ranks 3-6 empty, ranks 1-2 & 7-8 occupied) and
    piece-color polarity (White ranks 1-2 brighter than Black ranks 7-8) so a
    misaligned board, mid-game board, or inverted orientation cannot poison the
    saved profile.
    """
    import chess

    initial = chess.Board()
    crop_list = list(mapped_crops)
    seen: set[str] = set()
    features_by_sq: dict[str, SquareFeatures] = {}

    for square, image in crop_list:
        if square not in chess.SQUARE_NAMES or square in seen:
            raise ValueError(f"Invalid or duplicate bootstrap square: {square!r}")
        seen.add(square)
        features_by_sq[square] = extract_square_features(image)

    if seen != set(chess.SQUARE_NAMES):
        missing = sorted(set(chess.SQUARE_NAMES) - seen)
        raise ValueError(
            "Bootstrap needs all 64 board squares; missing: " + ", ".join(missing)
        )

    occ_empty_flags = []
    empty_empty_flags = []
    white_lumas = []
    black_lumas = []
    for square, feat in features_by_sq.items():
        piece = initial.piece_at(chess.parse_square(square))
        if piece is None:
            empty_empty_flags.append(feat.is_empty)
        else:
            occ_empty_flags.append(feat.is_empty)
            if piece.color == chess.WHITE:
                white_lumas.append(feat.fg_luma_hi)
            else:
                black_lumas.append(feat.fg_luma_hi)

    occupied_detected = sum(1 for empty in occ_empty_flags if not empty)
    empty_detected = sum(1 for empty in empty_empty_flags if empty)
    if occupied_detected < 28 or empty_detected < 28:
        raise ValueError(
            f"The board does not look like a clean starting position "
            f"(detected {occupied_detected}/32 occupied home squares and "
            f"{empty_detected}/32 empty center squares). Check board alignment "
            "or start a fresh game before bootstrapping."
        )

    white_med = float(np.median(white_lumas))
    black_med = float(np.median(black_lumas))
    if white_med < black_med + 0.08:
        raise ValueError(
            "Board orientation appears inverted or pieces lack light/dark contrast "
            f"(ranks 1-2 luminance={white_med:.2f} vs ranks 7-8={black_med:.2f}). "
            "Flip orientation (white-bottom vs black-bottom) before bootstrapping."
        )

    samples: list[tuple[str, np.ndarray]] = []
    encoded_samples: list[dict[str, str]] = []
    square_sizes: set[tuple[int, int]] = set()
    for square, image in crop_list:
        piece = initial.piece_at(chess.parse_square(square))
        label = piece.symbol() if piece else "."
        samples.append((label, image))
        square_sizes.add((int(image.shape[1]), int(image.shape[0])))
        if output_path is not None:
            ok, encoded = cv2.imencode(".png", image)
            if not ok:
                raise ValueError(f"Could not encode bootstrap sample for {square}.")
            encoded_samples.append({
                "label": label,
                "square": square,
                "jpeg": base64.b64encode(encoded.tobytes()).decode("ascii"),
            })

    recognizer = PieceRecognizer(samples)
    recognizer.validate_complete()
    metadata = {
        "theme": theme,
        "source": "bootstrap-start",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "square_sizes": [list(s) for s in sorted(square_sizes)],
    }
    recognizer.metadata = metadata

    if output_path is not None:
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(
                {"version": 2, "metadata": metadata, "samples": encoded_samples},
                separators=(",", ":"),
            ),
            encoding="utf-8",
        )
    return recognizer
