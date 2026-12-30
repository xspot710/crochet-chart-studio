"""Color-budget-aware photo abstraction, before stitch rasterization."""
from __future__ import annotations

from typing import TYPE_CHECKING

import cv2
import numpy as np

if TYPE_CHECKING:
    from crochet.engine import Options


def simplify_color_photo(image: np.ndarray, colors: int, strength: int) -> np.ndarray:
    if strength == 0:
        return image.copy()
    budget = max(0, (8 - colors) / 6)
    amount = strength / 100 * (0.65 + 0.55 * budget)
    scale = max(image.shape[:2]) / 480
    return cv2.ximgproc.rollingGuidanceFilter(
        image, sigmaColor=20 + 95 * amount,
        sigmaSpace=max(0.8, (0.8 + 5 * amount) * scale), numOfIter=4,
    )


def content_weights(shape: tuple[int, int], bounds: tuple[int, int, int, int], size: tuple[int, int]) -> np.ndarray:
    mask = np.zeros(shape, dtype=np.float32)
    left, top, right, bottom = bounds
    mask[top:bottom, left:right] = 1
    return cv2.resize(mask, size, interpolation=cv2.INTER_AREA)


def palette_importance(image: np.ndarray, coverage: np.ndarray, protect: bool) -> np.ndarray:
    from crochet.engine import to_lab

    if not protect:
        return coverage
    lab = to_lab(image).reshape(image.shape)
    # Normalize the local average by photo coverage: artificial padding is not
    # a salient feature and must not receive a privileged palette slot.
    denominator = cv2.GaussianBlur(coverage, (5, 5), 0) + 1e-6
    average = cv2.GaussianBlur(lab * coverage[..., None], (5, 5), 0) / denominator[..., None]
    contrast = np.linalg.norm(lab - average, axis=2)
    return coverage * (1 + 3 * contrast / (contrast + 12))


def pool_colors(labels: np.ndarray, palette: np.ndarray, width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    scale = labels.shape[1] // width
    cells = labels.reshape(height, scale, width, scale)
    votes = np.stack([(cells == color).mean(axis=(1, 3)) for color in range(len(palette))], axis=2)
    return votes.argmax(axis=2).astype(np.uint8), votes


def structure_guide(image: np.ndarray, coverage: np.ndarray, opts: Options) -> np.ndarray:
    """Bounded local contrast helps shapes survive a scarce color budget.

    Used for label decisions only; palette colors still come from the photo.
    Normalize by coverage so padding cannot create an artificial halo.
    """
    if not opts.protect_details or opts.strength == 0 or opts.colors >= 8:
        return image
    from crochet.engine import to_lab

    lab = to_lab(image).reshape(image.shape)
    denominator = cv2.GaussianBlur(coverage, (0, 0), 4) + 1e-6
    local = cv2.GaussianBlur(lab * coverage[..., None], (0, 0), 4) / denominator[..., None]
    budget = (8 - opts.colors) / 6
    delta = (lab - local) * (opts.strength / 100 * budget * 1.6)
    delta[..., 0] = np.clip(delta[..., 0], -12, 12)
    delta[..., 1:] = np.clip(delta[..., 1:] * .35, -5, 5)
    adjusted = lab + delta
    adjusted[..., 0] = np.clip(adjusted[..., 0], 0, 100)
    rgb = cv2.cvtColor(adjusted.astype(np.float32), cv2.COLOR_LAB2RGB)
    result = np.rint(rgb * 255).clip(0, 255).astype(np.uint8)
    result[coverage == 0] = image[coverage == 0]
    return result


def coherent_labels(grid: np.ndarray, votes: np.ndarray, guide: np.ndarray, opts: Options) -> np.ndarray:
    """A bounded checkerboard ICM step smooths only weak image boundaries.

    Data costs come from area votes, rather than a fabricated average color.
    The four-neighbor Potts term avoids crossing strong original boundaries.
    """
    if opts.strength == 0:
        return grid.copy()
    from crochet.engine import to_lab

    lab = to_lab(guide).reshape(guide.shape)
    horizontal = np.exp(-np.sum(np.diff(lab, axis=1)**2, axis=2) / (2 * 12**2))
    vertical = np.exp(-np.sum(np.diff(lab, axis=0)**2, axis=2) / (2 * 12**2))
    budget = max(0, (8 - opts.colors) / 6)
    regularity = (0.20 + 0.55 * budget) * opts.strength / 100
    unary = -np.log(votes + 0.03)
    result = grid.copy()
    y, x = np.indices(grid.shape)
    choices = np.arange(votes.shape[2])
    for _ in range(5):
        before = result.copy()
        for parity in (0, 1):
            costs = unary.copy()
            costs[:, 1:] += regularity * horizontal[..., None] * (result[:, :-1, None] != choices)
            costs[:, :-1] += regularity * horizontal[..., None] * (result[:, 1:, None] != choices)
            costs[1:] += regularity * vertical[..., None] * (result[:-1, :, None] != choices)
            costs[:-1] += regularity * vertical[..., None] * (result[1:, :, None] != choices)
            mask = (x + y) % 2 == parity
            result[mask] = costs.argmin(axis=2)[mask]
        if np.array_equal(before, result):
            break
    return result


def abstract_colors(processed: np.ndarray, bounds: tuple[int, int, int, int], opts: Options):
    from crochet.engine import automatic_palette, assign_colors, cleanup_regions, rgb
    from crochet.yarn import available_palette

    # Four samples per stitch preserve region coverage before reducing to one.
    size = (opts.width * 4, opts.height * 4)
    stage = cv2.resize(processed, size, interpolation=cv2.INTER_AREA)
    coverage = content_weights(processed.shape[:2], bounds, size)
    lightness_weight = 1 + .75 * max(0, (8 - opts.colors) / 6)
    if opts.palette is not None and opts.palette_mode == "remap":
        palette = np.array([rgb(c) for c in opts.palette], dtype=np.uint8)
    else:
        # Cap palette training independently of chart size; quantization still
        # sees the full four-samples-per-stitch image.
        left, top, right, bottom = bounds
        content = processed[top:bottom, left:right]
        shrink = min(1, 240 / max(content.shape[:2]))
        train_size = (max(1, round(content.shape[1] * shrink)), max(1, round(content.shape[0] * shrink)))
        train = cv2.resize(content, train_size, interpolation=cv2.INTER_AREA)
        importance = palette_importance(train, np.ones(train.shape[:2], np.float32), opts.protect_details)
        if opts.available_colors:
            palette = available_palette(train, opts.available_colors, opts.colors,
                                        sample_weights=importance, lightness_weight=lightness_weight)
        else:
            palette = automatic_palette(train, opts.colors, sample_weights=importance,
                                        lightness_weight=lightness_weight, extra_color=rgb(opts.background))
    guidance = structure_guide(stage, coverage, opts)
    labels = assign_colors(guidance, palette, lightness_weight=lightness_weight)
    grid, votes = pool_colors(labels, palette, opts.width, opts.height)
    original = grid.copy()
    guide = cv2.resize(guidance, (opts.width, opts.height), interpolation=cv2.INTER_AREA)
    grid = coherent_labels(grid, votes, guide, opts)
    grid, _ = cleanup_regions(grid, palette, opts.min_region, opts.protect_details, guide=guide)
    return grid, palette, int(np.count_nonzero(grid != original)), labels
