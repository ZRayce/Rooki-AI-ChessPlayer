"""Conservative automatic localization of a visible 8x8 chessboard."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .board_geometry import BoardRegion


@dataclass(frozen=True)
class BoardDetection:
    region: BoardRegion
    confidence: float


def detect_board_region(frame: np.ndarray, *, min_area_ratio: float = 0.12) -> BoardDetection | None:
    """Find a large, near-square board-like contour; return None when uncertain.

    This is intentionally conservative. It finds a rectangular board boundary,
    not a perspective transform; unsupported/skewed layouts should use manual
    selection rather than receive guessed coordinates.
    """
    if frame is None or frame.size == 0 or frame.ndim not in (2, 3):
        raise ValueError("A non-empty image frame is required.")
    if not 0 < min_area_ratio <= 1:
        raise ValueError("min_area_ratio must be greater than 0 and at most 1.")
    if frame.ndim == 3 and frame.shape[2] not in (3, 4):
        raise ValueError("Color frames must have three BGR or four BGRA channels.")
    height, width = frame.shape[:2]
    if min(height, width) < 160:
        return None
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 45, 135)
    edges = cv2.morphologyEx(
        edges, cv2.MORPH_CLOSE, np.ones((5, 5), dtype=np.uint8), iterations=2
    )
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    frame_area = float(width * height)
    candidates: list[tuple[float, BoardRegion]] = []
    for contour in contours:
        perimeter = cv2.arcLength(contour, True)
        if perimeter <= 0:
            continue
        polygon = cv2.approxPolyDP(contour, 0.025 * perimeter, True)
        if len(polygon) != 4 or not cv2.isContourConvex(polygon):
            continue
        x, y, w, h = cv2.boundingRect(polygon)
        area_ratio = (w * h) / frame_area
        if area_ratio < min_area_ratio or area_ratio > 0.92:
            continue
        aspect = w / float(h)
        if not 0.88 <= aspect <= 1.12 or min(w, h) < 160:
            continue
        contour_area = abs(cv2.contourArea(polygon))
        fill = contour_area / max(1.0, float(w * h))
        if fill < 0.82:
            continue
        square_score = max(0.0, 1.0 - abs(1.0 - aspect) / 0.12)
        size_score = min(1.0, area_ratio / 0.30)
        confidence = 0.55 * square_score + 0.30 * min(1.0, fill) + 0.15 * size_score
        if confidence >= 0.70:
            candidates.append((confidence, BoardRegion(x, y, w, h)))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1].width * item[1].height), reverse=True)
    confidence, region = candidates[0]
    return BoardDetection(region=region, confidence=round(float(confidence), 3))
