"""Experimental structure simplifiers and a shared outline-to-stitch pipeline.

These filters use local structure, not semantic object recognition. See
docs/outline-methods.md for sources, parameter mappings and comparison limits.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import cv2
import numpy as np

if TYPE_CHECKING:
    from crochet.engine import Options


def simplify_photo(image: np.ndarray, method: str, strength: int) -> np.ndarray:
    if strength == 0:
        return image.copy()
    amount = strength / 100
    size = max(image.shape[:2]) / 640
    if method == "rolling":
        return cv2.ximgproc.rollingGuidanceFilter(
            image, sigmaColor=20 + 100 * amount,
            sigmaSpace=max(1, (1 + 7 * amount) * size), numOfIter=4,
        )
    if method == "texture":
        return cv2.ximgproc.bilateralTextureFilter(
            image, fr=max(1, round((1 + 5 * amount) * size)),
            numIter=1 + strength // 40,
        )
    if method == "l0":
        # Reflect padding prevents the FFT solver's periodic boundary from
        # joining opposite sides of the photo and creating a false border.
        pad = 16
        padded = cv2.copyMakeBorder(image, pad, pad, pad, pad, cv2.BORDER_REFLECT_101)
        smooth = cv2.ximgproc.l0Smooth(padded, lambda_=0.002 + 0.06 * amount**2, kappa=2.0)
        return smooth[pad:-pad, pad:-pad].copy()
    raise ValueError("不支援的輪廓方法。")


def photo_outline(image: np.ndarray, opts: Options, bounds: tuple[int, int, int, int] | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Keep detection and short-line cleanup identical for all new filters."""
    scale = image.shape[1] // opts.width
    left, top, right, bottom = bounds or (0, 0, image.shape[1], image.shape[0])
    stage = cv2.GaussianBlur(image[top:bottom, left:right], (3, 3), 0.7)
    low = 100 - opts.sensitivity * 0.85
    # Multi-channel Canny retains color boundaries with similar luminance.
    edges = np.zeros(image.shape[:2], dtype=np.uint8)
    edges[top:bottom, left:right] = cv2.Canny(stage, low, low * 2.3, L2gradient=True)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(edges, connectivity=8)
    keep = np.zeros(count, dtype=np.uint8)
    # Component length in working pixels, approximately converted to stitches.
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= max(1, opts.min_region * scale)
    edges = keep[labels]
    grid = edges.reshape(opts.height, scale, opts.width, scale).max(axis=(1, 3))
    # Reduce stair-step double thickness after pooling without bridging gaps.
    grid = cv2.ximgproc.thinning(grid * 255) // 255
    if opts.line_width > 1:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (opts.line_width, opts.line_width))
        grid = cv2.dilate(grid, kernel)
    return grid, 255 - edges * 255
