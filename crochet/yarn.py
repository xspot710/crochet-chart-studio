"""Choose a bounded palette strictly from the user's available yarn colors."""
import numpy as np


def available_palette(image, available, count, sample_weights=None, lightness_weight=1.0):
    from crochet.engine import rgb, to_lab

    candidates = np.array([rgb(c) for c in available], dtype=np.uint8)
    count = min(count, len(candidates))
    values = image.reshape(-1, 3)
    colors, inverse, weights = np.unique(values, axis=0, return_inverse=True, return_counts=True)
    if len(colors) > 6000:
        quantized = (values.astype(np.uint16) // 4 * 4 + 2).clip(0, 255).astype(np.uint8)
        colors, inverse, weights = np.unique(quantized, axis=0, return_inverse=True, return_counts=True)
    if sample_weights is not None:
        weights = np.bincount(inverse, weights=sample_weights.ravel(), minlength=len(colors))
    points, centers = to_lab(colors), to_lab(candidates)
    points[:, 0] *= lightness_weight
    centers[:, 0] *= lightness_weight
    distances = np.sum((points[:, None] - centers[None]) ** 2, axis=2)
    # Greedy coverage of image colors, followed by bounded single-color swaps.
    # This is a discrete palette search: never average or invent a yarn color.
    chosen = []
    nearest = np.full(len(points), np.inf)
    for _ in range(count):
        costs = np.sum(np.minimum(distances, nearest[:, None]) * weights[:, None], axis=0)
        costs[chosen] = np.inf
        index = int(costs.argmin())
        chosen.append(index)
        nearest = np.minimum(nearest, distances[:, index])
    for _ in range(2):
        changed = False
        for slot in range(count):
            others = chosen[:slot] + chosen[slot + 1:]
            baseline = distances[:, others].min(axis=1) if others else np.full(len(points), np.inf)
            costs = np.sum(np.minimum(distances, baseline[:, None]) * weights[:, None], axis=0)
            costs[others] = np.inf
            best = int(costs.argmin())
            if costs[best] < costs[chosen[slot]] - 1e-5:
                chosen[slot] = best
                changed = True
        if not changed:
            break
    order = np.argsort(-centers[chosen, 0], kind="stable")
    return candidates[np.asarray(chosen)[order]]


def outline_palette(available):
    from crochet.engine import rgb, to_lab

    colors = np.array([rgb(c) for c in available], dtype=np.uint8)
    lab = to_lab(colors)
    # Prefer light/dark separation, with chromatic contrast breaking close ties.
    delta = lab[:, None] - lab[None]
    contrast = delta[..., 0] ** 2 * 4 + np.sum(delta[..., 1:] ** 2, axis=2)
    i, j = np.unravel_index(np.argmax(contrast), contrast.shape)
    if lab[i, 0] < lab[j, 0]:
        i, j = j, i
    return colors[[i, j]]
