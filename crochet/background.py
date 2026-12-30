"""Local foreground extraction: border connectivity and optional GrabCut.

No trained model, downloads, or remote services. Marks use normalized, EXIF-
oriented original-image coordinates so crop/gauge changes never move them.
"""
from __future__ import annotations

import math
from functools import lru_cache
from threading import Lock

import cv2
import numpy as np
from PIL import Image

_CV_LOCK = Lock()
MAX_SIDE = 640


def parse_marks(value):
    if not isinstance(value, (list, tuple)) or len(value) > 120:
        raise ValueError("去背修正最多支援 120 筆，請清除部分筆畫後重試。")
    result, total = [], 0
    for mark in value:
        if not isinstance(mark, dict) or set(mark) != {"kind", "radius", "points"}:
            raise ValueError("去背筆畫格式不正確。")
        if mark["kind"] not in ("keep", "remove"):
            raise ValueError("去背筆畫需指定保留或移除。")
        radius, points = mark["radius"], mark["points"]
        if isinstance(radius, bool) or not isinstance(radius, (int, float)) or not math.isfinite(radius) or not .002 <= radius <= .15:
            raise ValueError("去背筆刷大小無效。")
        if not isinstance(points, (list, tuple)) or not 1 <= len(points) <= 300:
            raise ValueError("每筆去背修正需包含 1–300 個座標。")
        total += len(points)
        if total > 5000:
            raise ValueError("去背修正座標過多，請清除部分筆畫後重試。")
        clean = []
        for point in points:
            if not isinstance(point, (list, tuple)) or len(point) != 2 or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v <= 1 for v in point
            ):
                raise ValueError("去背修正座標必須在圖片內。")
            clean.append(tuple(point))
        result.append({"kind": mark["kind"], "radius": radius, "points": tuple(clean)})
    return tuple(result)


def _marks_mask(shape, marks):
    h, w = shape
    result = np.full((h, w), 255, np.uint8)
    for kind, radius, points in marks:
        pts = np.rint(np.asarray(points) * [w - 1, h - 1]).astype(np.int32)
        r = max(1, round(radius * min(w, h)))
        value = 1 if kind == "keep" else 0
        cv2.polylines(result, [pts], False, value, 2 * r + 1, cv2.LINE_8)
        for point in (pts[0], pts[-1]):
            cv2.circle(result, tuple(point), r, value, -1)
    return result


def _border_background(image, tolerance):
    """Match dominant border colors, then require a path to the image edge."""
    h, w = image.shape[:2]
    lab = cv2.cvtColor(image.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
    edge = np.zeros((h, w), bool)
    strip = max(1, round(min(h, w) * .012))
    edge[:strip] = edge[-strip:] = True
    edge[:, :strip] = edge[:, -strip:] = True
    samples = np.ascontiguousarray(lab[edge][::max(1, int(edge.sum()) // 5000)])
    # Fixed RNG + serialization keep repeated/concurrent requests reproducible.
    with _CV_LOCK:
        cv2.setRNGSeed(1729)
        _, labels, centers = cv2.kmeans(samples, min(5, len(samples)), None,
                                      (cv2.TERM_CRITERIA_MAX_ITER | cv2.TERM_CRITERIA_EPS, 30, .1),
                                      1, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.ravel(), minlength=len(centers))
    order = np.argsort(-counts, kind="stable")
    # Only the dominant border family is assumed to be background. Including
    # every common edge color would classify clothing/skin touching an edge as
    # background and erase the subject. Other families need brush guidance.
    distance = np.linalg.norm(lab - centers[order[0]], axis=2)
    candidate = distance <= 4 + tolerance * .48
    _, components = cv2.connectedComponents(candidate.astype(np.uint8), connectivity=4)
    touching = np.unique(np.concatenate((components[0], components[-1], components[:, 0], components[:, -1])))
    return np.isin(components, touching[touching != 0]), edge, float(candidate[edge].mean())


@lru_cache(maxsize=4)
def _segment(size, pixels, alpha_bytes, has_transparency, method, tolerance, marks):
    w, h = size
    image = np.frombuffer(pixels, np.uint8).reshape(h, w, 3).copy()
    original_alpha = np.frombuffer(alpha_bytes, np.uint8).reshape(h, w)
    hints = _marks_mask((h, w), marks)
    warning = ""
    if has_transparency:
        # An existing cutout is a stronger signal than any color heuristic.
        alpha = original_alpha.copy()
        alpha[hints == 0] = 0
        return alpha.tobytes(), "existing_alpha", "原圖已有透明區域，沿用原透明度；移除筆刷可繼續修整。"
    background, edge, border_coverage = _border_background(image, tolerance)
    if border_coverage < .7:
        warning = "圖片邊緣顏色較複雜，主體也可能碰到邊界；請檢查預覽，並用筆刷修正。"
    foreground = ~background
    foreground[hints == 1] = True
    foreground[hints == 0] = False
    if not marks and (foreground.mean() < .001 or foreground.mean() > .999):
        return original_alpha.tobytes(), "needs_marks", "無法可靠區分主體與背景，已保留原圖。請用保留／移除筆刷提供線索。"
    if method == "grabcut" and min(w, h) >= 5:
        labels = np.where(foreground, cv2.GC_PR_FGD, cv2.GC_PR_BGD).astype(np.uint8)
        # Only confident, edge-connected background is locked. The remainder
        # can be revised by the graph cut, including enclosed background holes.
        interior_bg = cv2.erode(background.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        labels[interior_bg & edge] = cv2.GC_BGD
        labels[hints == 0] = cv2.GC_BGD
        labels[hints == 1] = cv2.GC_FGD
        fg_count = np.count_nonzero((labels == 1) | (labels == 3))
        if min(fg_count, labels.size - fg_count) >= 5:
            try:
                with _CV_LOCK:
                    cv2.setRNGSeed(1729)
                    cv2.grabCut(image, labels, None, np.zeros((1, 65)), np.zeros((1, 65)), 4, cv2.GC_INIT_WITH_MASK)
                refined = (labels == cv2.GC_FGD) | (labels == cv2.GC_PR_FGD)
                if refined.any() and not refined.all():
                    foreground = refined
                else:
                    warning = "輪廓修整無法穩定分離，暫用邊界連通結果；可用筆刷補充線索。"
            except cv2.error:
                warning = "輪廓修整未成功，暫用邊界連通結果；可用筆刷補充線索。"
        else:
            warning = "主體或背景的樣本不足，請分別標記保留與移除區域。"
    foreground[hints == 1] = True
    foreground[hints == 0] = False
    alpha = np.minimum(foreground.astype(np.uint8) * 255, original_alpha)
    return alpha.tobytes(), "estimated", warning


def remove_background(image: Image.Image, method="grabcut", tolerance=35, marks=()):
    """Return a full-size RGBA cutout and honest, non-semantic result metadata."""
    original = image.convert("RGBA")
    working = original.copy()
    working.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    key_marks = tuple((m["kind"], m["radius"], tuple(tuple(p) for p in m["points"])) for m in marks)
    alpha_bytes, status, warning = _segment(working.size, working.convert("RGB").tobytes(),
                                          working.getchannel("A").tobytes(), original.getchannel("A").getextrema()[0] < 255,
                                          method, tolerance, key_marks)
    alpha = Image.frombytes("L", working.size, alpha_bytes)
    if status == "existing_alpha":
        # Do not resample the input's existing fine transparency.
        if key_marks:
            hints = _marks_mask((original.height, original.width), key_marks)
            full_alpha = np.asarray(original.getchannel("A")).copy()
            full_alpha[hints == 0] = 0
            original.putalpha(Image.fromarray(full_alpha))
    else:
        enlarged = np.asarray(alpha.resize(original.size, Image.Resampling.BILINEAR))
        original.putalpha(Image.fromarray(np.minimum(enlarged, np.asarray(original.getchannel("A")))))
    return original, {
        "method": method, "status": status, "warning": warning,
        "removed_percent": round(float((255 - np.asarray(alpha, dtype=np.float32)).mean() / 255 * 100), 1),
        "working_width": working.width, "working_height": working.height,
        "width": original.width, "height": original.height,
    }
