"""Conservative automatic localization of a visible 8x8 chessboard with grid verification."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .board_geometry import BoardRegion


@dataclass(frozen=True)
class BoardDetection:
    """Detected board rectangle with outer-shape and 8x8 grid verification scores."""

    region: BoardRegion
    confidence: float
    grid_score: float = 0.0


def _grid_periodicity_score(gray_crop: np.ndarray) -> float:
    """Score how strongly internal gradients align to an 8x8 checkerboard grid."""
    h, w = gray_crop.shape[:2]
    if min(h, w) < 128:
        return 0.0
    norm = cv2.resize(gray_crop, (256, 256), interpolation=cv2.INTER_AREA).astype(np.float32)
    gx = np.abs(np.diff(norm, axis=1)).mean(axis=0)  # length 255
    gy = np.abs(np.diff(norm, axis=0)).mean(axis=1)  # length 255

    def axis_peak_ratio(profile: np.ndarray) -> float:
        # Expected internal grid lines at multiples of 32 (32, 64, ..., 224)
        peaks = []
        off_peaks = []
        for idx in range(1, 8):
            pos = idx * 32
            peaks.append(float(profile[max(0, pos - 2):min(len(profile), pos + 3)].max()))
            mid = pos - 16
            off_peaks.append(float(profile[max(0, mid - 2):min(len(profile), mid + 3)].mean()))
        peak_med = float(np.median(peaks))
        off_med = float(np.median(off_peaks))
        if peak_med < 3.0:
            return 0.0
        ratio = peak_med / max(1.0, off_med)
        # Checkerboard grid lines stand clearly above square midpoints
        return float(np.clip((ratio - 1.1) / 2.4, 0.0, 1.0))

    # Alternating square-color parity using border pixels of each 32x32 cell
    even_vals: list[float] = []
    odd_vals: list[float] = []
    for r in range(8):
        for c in range(8):
            cell = norm[r * 32:(r + 1) * 32, c * 32:(c + 1) * 32]
            border = np.concatenate([
                cell[2:5, 8:24].ravel(),
                cell[27:30, 8:24].ravel(),
                cell[8:24, 2:5].ravel(),
                cell[8:24, 27:30].ravel(),
            ])
            med = float(np.median(border))
            if (r + c) % 2 == 0:
                even_vals.append(med)
            else:
                odd_vals.append(med)
    even_med = float(np.median(even_vals))
    odd_med = float(np.median(odd_vals))
    parity_diff = abs(even_med - odd_med)
    within_spread = float(
        (np.percentile(even_vals, 75) - np.percentile(even_vals, 25))
        + (np.percentile(odd_vals, 75) - np.percentile(odd_vals, 25))
    ) / 2.0
    parity_score = float(np.clip((parity_diff - 10.0) / 35.0, 0.0, 1.0))
    consistency_penalty = float(np.clip(1.0 - max(0.0, within_spread - 18.0) / 45.0, 0.25, 1.0))

    grad_score = 0.5 * (axis_peak_ratio(gx) + axis_peak_ratio(gy))
    return float(np.clip((0.50 * grad_score + 0.50 * parity_score) * consistency_penalty, 0.0, 1.0))


def _snap_to_internal_grid(
    gray: np.ndarray, x: int, y: int, w: int, h: int
) -> tuple[int, int, int, int] | None:
    """Recover pixel-exact 8x8 outer bounds from the 7 internal checkerboard grid lines.

    Rounded corners, drop shadows, and thick outer frames shift Canny outer
    contours by 4-14px, whereas the 7 interior rank/file boundaries sit cleanly
    inside the board and define exact `(x0, y0, 8*cell_w, 8*cell_h)`.
    """
    frame_h, frame_w = gray.shape[:2]
    pad_x = min(20, max(6, w // 24))
    pad_y = min(20, max(6, h // 24))
    rx0, rx1 = max(0, x - pad_x), min(frame_w, x + w + pad_x)
    ry0, ry1 = max(0, y - pad_y), min(frame_h, y + h + pad_y)
    # Use the interior 80% of the orthogonal axis to compute clean 1D projections
    iy0, iy1 = max(0, y + h // 10), min(frame_h, y + h - h // 10)
    ix0, ix1 = max(0, x + w // 10), min(frame_w, x + w - w // 10)
    if iy1 - iy0 < 64 or ix1 - ix0 < 64:
        return None

    gx = np.abs(np.diff(gray[iy0:iy1, rx0:rx1].astype(np.float32), axis=1)).mean(axis=0)
    gy = np.abs(np.diff(gray[ry0:ry1, ix0:ix1].astype(np.float32), axis=0)).mean(axis=1)

    def fit_axis(profile: np.ndarray, origin: int, approx_start: int, approx_len: int) -> tuple[int, int] | None:
        step = approx_len / 8.0
        radius = max(4, min(18, int(step * 0.28)))
        peaks: list[tuple[int, float]] = []
        for idx in range(1, 8):
            expected = int(round((approx_start - origin) + idx * step))
            lo = max(0, expected - radius)
            hi = min(len(profile), expected + radius + 1)
            if hi <= lo:
                return None
            local = profile[lo:hi]
            best_pos = lo + int(np.argmax(local))
            # Sub-pixel / center-of-edge offset (+1 because diff[p] lies between p and p+1)
            peaks.append((idx, float(origin + best_pos + 1)))

        xs = np.array([p[0] for p in peaks], dtype=np.float64)
        ys = np.array([p[1] for p in peaks], dtype=np.float64)
        # Robust spacing via pairwise differences (immune to 1 occluded line from a piece!)
        diffs = np.diff(ys)
        med_step = float(np.median(diffs))
        if not (step * 0.85 <= med_step <= step * 1.15):
            return None
        # Keep inlier lines within 2.5px of median-step grid
        est_starts = ys - xs * med_step
        med_start = float(np.median(est_starts))
        inliers = np.abs(est_starts - med_start) <= 2.5
        if int(inliers.sum()) < 5:
            return None
        # Least-squares fit on clean inlier lines
        slope, intercept = np.polyfit(xs[inliers], ys[inliers], 1)
        snapped_start = int(round(intercept))
        snapped_len = int(round(8.0 * slope))
        if snapped_len < 160:
            return None
        return snapped_start, snapped_len

    fit_x = fit_axis(gx, rx0, x, w)
    fit_y = fit_axis(gy, ry0, y, h)
    if fit_x is None or fit_y is None:
        return None
    nx, nw = fit_x
    ny, nh = fit_y
    if nx < 0 or ny < 0 or nx + nw > frame_w or ny + nh > frame_h:
        return None
    if not 0.88 <= (nw / float(nh)) <= 1.12:
        return None
    return nx, ny, nw, nh


def _refine_outer_border(
    gray: np.ndarray, x: int, y: int, w: int, h: int
) -> tuple[int, int, int, int, float]:
    """Snap a candidate board box to the exact 8x8 internal grid boundaries."""
    base_score = _grid_periodicity_score(gray[y:y + h, x:x + w])
    best = (x, y, w, h, base_score)

    snapped = _snap_to_internal_grid(gray, x, y, w, h)
    if snapped is not None:
        sx, sy, sw, sh = snapped
        snap_score = _grid_periodicity_score(gray[sy:sy + sh, sx:sx + sw])
        if snap_score >= max(0.55, base_score - 0.03):
            return (sx, sy, sw, sh, snap_score)

    max_inset = min(18, min(w, h) // 24)
    if max_inset < 2:
        return best
    for inset in range(2, max_inset + 1, 2):
        nx, ny, nw, nh = x + inset, y + inset, w - 2 * inset, h - 2 * inset
        if min(nw, nh) < 160:
            break
        score = _grid_periodicity_score(gray[ny:ny + nh, nx:nx + nw])
        if score > best[4] + 0.04:
            best = (nx, ny, nw, nh, score)
    return best


def detect_board_region(frame: np.ndarray, *, min_area_ratio: float = 0.12) -> BoardDetection | None:
    """Find a large, near-square 8x8 chessboard; return None when uncertain.

    Combines outer-contour geometry with internal 8x8 checkerboard periodicity
    and square-parity verification so non-board UI panels are rejected.
    Board localization confidence is NOT piece-recognition confidence.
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
    if frame.ndim == 3:
        code = cv2.COLOR_BGRA2GRAY if frame.shape[2] == 4 else cv2.COLOR_BGR2GRAY
        gray = cv2.cvtColor(frame, code)
    else:
        gray = frame

    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 45, 135)
    edges = cv2.morphologyEx(
        edges, cv2.MORPH_CLOSE, np.ones((5, 5), dtype=np.uint8), iterations=2
    )
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    frame_area = float(width * height)
    candidates: list[tuple[float, float, BoardRegion]] = []

    for contour in contours:
        perimeter = cv2.arcLength(contour, True)
        if perimeter <= 0:
            continue
        polygon = cv2.approxPolyDP(contour, 0.025 * perimeter, True)
        if len(polygon) != 4 or not cv2.isContourConvex(polygon):
            continue
        x, y, w, h = cv2.boundingRect(polygon)
        area_ratio = (w * h) / frame_area
        if area_ratio < min_area_ratio or area_ratio > 0.96:
            continue
        aspect = w / float(h)
        if not 0.88 <= aspect <= 1.12 or min(w, h) < 160:
            continue
        contour_area = abs(cv2.contourArea(polygon))
        fill = contour_area / max(1.0, float(w * h))
        if fill < 0.82:
            continue

        rx, ry, rw, rh, grid_score = _refine_outer_border(gray, x, y, w, h)
        if grid_score < 0.42:
            continue
        r_aspect = rw / float(rh)
        if not 0.88 <= r_aspect <= 1.12:
            continue
        square_score = max(0.0, 1.0 - abs(1.0 - r_aspect) / 0.12)
        size_score = min(1.0, ((rw * rh) / frame_area) / 0.30)
        confidence = (
            0.35 * square_score
            + 0.20 * min(1.0, fill)
            + 0.10 * size_score
            + 0.35 * grid_score
        )
        if confidence >= 0.70:
            candidates.append((confidence, grid_score, BoardRegion(rx, ry, rw, rh)))

    if not candidates:
        return None
    candidates.sort(
        key=lambda item: (round(item[1], 2), item[0], item[2].width * item[2].height),
        reverse=True,
    )
    confidence, grid_score, region = candidates[0]
    return BoardDetection(
        region=region,
        confidence=round(float(confidence), 3),
        grid_score=round(float(grid_score), 3),
    )
