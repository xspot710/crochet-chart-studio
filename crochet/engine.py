"""Deterministic, gauge-aware image simplification. No remote services or AI models."""
from __future__ import annotations

import base64
import io
import math
import re
from dataclasses import asdict, dataclass, replace
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from crochet.outlines import photo_outline, simplify_photo
from crochet.colors import abstract_colors, simplify_color_photo
from crochet.background import parse_marks, remove_background
from crochet.yarn import available_palette, outline_palette

Image.MAX_IMAGE_PIXELS = 20_000_000
cv2.setNumThreads(2)
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
SYMBOLS = "ABCDEFGHIJKLMNOPQRSTUVWX"


@dataclass(frozen=True)
class Options:
    width: int = 40
    height: int = 40
    colors: int = 6
    mode: str = "simplified"
    strength: int = 55
    min_region: int = 3
    protect_details: bool = True
    sensitivity: int = 50
    line_width: int = 1
    outline_method: str = "legacy"
    fit: str = "contain"
    background: str = "#ffffff"
    remove_background: bool = False
    background_method: str = "grabcut"
    background_tolerance: int = 35
    background_marks: tuple = ()
    crop: tuple[float, float, float, float] | None = None
    gauge_enabled: bool = False
    horizontal_stitches: float = 20
    horizontal_cm: float = 10
    vertical_stitches: float = 20
    vertical_cm: float = 10
    palette: tuple[str, ...] | None = None
    palette_mode: str = "replace"
    available_colors: tuple[str, ...] | None = None

    @classmethod
    def parse(cls, data: dict[str, Any]) -> "Options":
        if not isinstance(data, dict):
            raise ValueError("設定必須是 JSON 物件。")
        unknown = set(data) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError("不支援的設定：" + ", ".join(sorted(unknown)))
        values = dict(data)
        for key, low, high in [
            ("width", 4, 200), ("height", 4, 200), ("colors", 2, 24),
            ("strength", 0, 100), ("min_region", 0, 20),
            ("sensitivity", 0, 100), ("line_width", 1, 3),
            ("background_tolerance", 0, 100),
        ]:
            val = values.get(key, getattr(cls, key))
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or int(val) != val or not low <= val <= high:
                raise ValueError(f"{key} 必須是 {low}–{high} 的整數。")
            values[key] = int(val)
        for key, choices in [("mode", ("faithful", "simplified", "outline")),
                             ("outline_method", ("legacy", "rolling", "texture", "l0")),
                             ("fit", ("contain", "cover")),
                             ("background_method", ("grabcut", "border")),
                             ("palette_mode", ("replace", "remap"))]:
            if values.get(key, getattr(cls, key)) not in choices:
                raise ValueError(f"{key} 的選項無效。")
        for key in ("gauge_enabled", "protect_details", "remove_background"):
            if type(values.get(key, getattr(cls, key))) is not bool:
                raise ValueError(f"{key} 必須是布林值。")
        values["background_marks"] = parse_marks(values.get("background_marks", ()))
        for key in ("horizontal_stitches", "horizontal_cm", "vertical_stitches", "vertical_cm"):
            val = values.get(key, getattr(cls, key))
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or not 0.1 <= val <= 1000:
                raise ValueError("密度測量必須是 0.1–1000 的有效數值。")
        if not isinstance(values.get("background", "#ffffff"), str) or not HEX.fullmatch(values.get("background", "#ffffff")):
            raise ValueError("背景色格式必須是 #RRGGBB。")
        crop = values.get("crop")
        if crop is not None:
            if not isinstance(crop, (list, tuple)) or len(crop) != 4:
                raise ValueError("裁切範圍需要四個座標。")
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in crop):
                raise ValueError("裁切座標無效。")
            x0, y0, x1, y1 = crop
            if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                raise ValueError("裁切範圍必須在圖片內。")
            values["crop"] = tuple(crop)
        palette = values.get("palette")
        available = values.get("available_colors")
        if available is not None:
            if not isinstance(available, (list, tuple)) or not 2 <= len(available) <= 64 or any(
                not isinstance(c, str) or not HEX.fullmatch(c) for c in available
            ):
                raise ValueError("請提供 2–64 個有效的線色，格式為 #RRGGBB。")
            available = tuple(c.lower() for c in available)
            if len(set(available)) != len(available):
                raise ValueError("可用線色不能重複，請保留不同的顏色。")
            values["available_colors"] = available
        if palette is not None:
            expected = 2 if values.get("mode", "simplified") == "outline" else values["colors"]
            if available is not None:
                expected = min(expected, len(available))
            if not isinstance(palette, (list, tuple)) or len(palette) != expected or any(not isinstance(c, str) or not HEX.fullmatch(c) for c in palette):
                raise ValueError(f"請指定 {expected} 個有效的 #RRGGBB 顏色。")
            values["palette"] = tuple(c.lower() for c in palette)
        result = cls(**values)
        result.validate_owned_replacement()
        if result.gauge_enabled and not 0.1 <= result.cell_ratio <= 10:
            raise ValueError("每針的寬高比需介於 0.1–10，請確認測量單位。")
        return result

    def validate_owned_replacement(self) -> None:
        if self.available_colors and self.palette is not None:
            expected = 2 if self.mode == "outline" else min(self.colors, len(self.available_colors))
            if self.palette_mode != "replace":
                raise ValueError("使用我的線色時，自訂色盤僅支援替換色塊。")
            if len(self.palette) != expected or any(c not in self.available_colors for c in self.palette):
                raise ValueError(f"請從本次勾選的線色指定 {expected} 個替換色。")

    @property
    def cell_ratio(self) -> float:
        if not self.gauge_enabled:
            return 1.0
        return (self.horizontal_cm / self.horizontal_stitches) / (self.vertical_cm / self.vertical_stitches)


def rgb(hex_color: str) -> tuple[int, int, int]:
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def hex_color(color: np.ndarray) -> str:
    return "#" + "".join(f"{int(c):02x}" for c in color)


def load_image(data: bytes, background: str = "#ffffff", preserve_alpha: bool = False) -> Image.Image:
    if not data or len(data) > 15 * 1024 * 1024:
        raise ValueError("請使用小於 15 MB 的圖片。")
    try:
        with Image.open(io.BytesIO(data)) as opened:
            if opened.width * opened.height > Image.MAX_IMAGE_PIXELS:
                raise ValueError("圖片最多支援 2,000 萬像素。")
            opened.seek(0)
            oriented = ImageOps.exif_transpose(opened).convert("RGBA")
            if preserve_alpha:
                return oriented
            canvas = Image.new("RGBA", oriented.size, rgb(background) + (255,))
            return Image.alpha_composite(canvas, oriented).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("無法讀取圖片，請使用 PNG、JPEG 或 WebP。") from exc


def png_data(image: Image.Image) -> str:
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode("ascii")


def compose(image: Image.Image, opts: Options, scale: int = 4) -> np.ndarray:
    return compose_with_bounds(image, opts, scale)[0]


def compose_with_bounds(image: Image.Image, opts: Options, scale: int = 4) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Map physical aspect ratio into chart coordinates before any quantization."""
    source = image.copy()
    if opts.crop:
        x0, y0, x1, y1 = opts.crop
        left, top = int(x0 * source.width), int(y0 * source.height)
        right = max(left + 1, min(source.width, round(x1 * source.width)))
        bottom = max(top + 1, min(source.height, round(y1 * source.height)))
        source = source.crop((left, top, right, bottom))
    width, height = opts.width * scale, opts.height * scale
    target_aspect = opts.width * opts.cell_ratio / opts.height
    source_aspect = source.width / source.height
    if opts.fit == "cover":
        if source_aspect > target_aspect:
            new_width = source.height * target_aspect
            offset = (source.width - new_width) / 2
            box = (offset, 0, source.width - offset, source.height)
        else:
            new_height = source.width / target_aspect
            offset = (source.height - new_height) / 2
            box = (0, offset, source.width, source.height - offset)
        return np.asarray(source.resize((width, height), Image.Resampling.LANCZOS, box=box)).copy(), (0, 0, width, height)
    if source_aspect > target_aspect:
        content_width = width
        content_height = max(1, round(width * opts.cell_ratio / source_aspect))
    else:
        content_height = height
        content_width = max(1, round(height * source_aspect / opts.cell_ratio))
    canvas = Image.new("RGB", (width, height), rgb(opts.background))
    source = source.resize((content_width, content_height), Image.Resampling.LANCZOS)
    left, top = (width - content_width) // 2, (height - content_height) // 2
    canvas.paste(source, (left, top))
    return np.asarray(canvas).copy(), (left, top, left + content_width, top + content_height)


def simplify(image: np.ndarray, strength: int) -> np.ndarray:
    if strength == 0:
        return image.copy()
    result = image
    # Bilateral smoothing suppresses texture without averaging across strong edges.
    for _ in range(1 + strength // 40):
        result = cv2.bilateralFilter(result, 7, 12 + strength * 1.1, 2 + strength / 15)
    # Spatial/color clustering turns nearby shades into coherent regions.
    if strength >= 25:
        result = cv2.pyrMeanShiftFiltering(result, 2 + strength / 18, 6 + strength * 0.45, maxLevel=1)
    return result


def to_lab(colors: np.ndarray) -> np.ndarray:
    values = np.asarray(colors, dtype=np.float32)
    return cv2.cvtColor(values.reshape(1, -1, 3) / 255, cv2.COLOR_RGB2LAB).reshape(-1, 3)


def assign_colors(image: np.ndarray, palette: np.ndarray, lightness_weight: float = 1.0) -> np.ndarray:
    pixels = to_lab(image)
    centers = to_lab(palette)
    pixels[:, 0] *= lightness_weight
    centers[:, 0] *= lightness_weight
    # Chunking bounds memory even at 200 × 200 and 24 colors.
    labels = np.empty(len(pixels), dtype=np.uint8)
    for start in range(0, len(pixels), 4096):
        dist = np.sum((pixels[start:start + 4096, None, :] - centers[None, :, :]) ** 2, axis=2)
        labels[start:start + 4096] = dist.argmin(axis=1)
    return labels.reshape(image.shape[:2])


def automatic_palette(image: np.ndarray, count: int, sample_weights: np.ndarray | None = None, lightness_weight: float = 1.0, extra_color: tuple[int, int, int] | None = None) -> np.ndarray:
    """Frequency-weighted, deterministic k-means in CIELAB (no dithering)."""
    values = image.reshape(-1, 3)
    if sample_weights is not None:
        selected = sample_weights.ravel() > 0
        values = values[selected]
        sample_weights = sample_weights.ravel()[selected]
    colors, inverse, weights = np.unique(values, axis=0, return_inverse=True, return_counts=True)
    # A deterministic histogram compression keeps larger charts responsive.
    if len(colors) > 6000:
        compressed = (values.astype(np.uint16) // 4 * 4 + 2).clip(0, 255).astype(np.uint8)
        colors, inverse, weights = np.unique(compressed, axis=0, return_inverse=True, return_counts=True)
    if sample_weights is not None:
        weights = np.bincount(inverse, weights=sample_weights, minlength=len(colors))
    points = to_lab(colors)
    points[:, 0] *= lightness_weight
    number = min(count, len(colors))
    centers = [points[int(weights.argmax())]]
    distance = np.full(len(points), np.inf)
    for _ in range(1, number):
        distance = np.minimum(distance, np.sum((points - centers[-1]) ** 2, axis=1))
        centers.append(points[int(np.argmax(distance * np.sqrt(weights)))])
    centers = np.asarray(centers, dtype=np.float32)
    for _ in range(16):
        labels = np.argmin(np.sum((points[:, None, :] - centers[None, :, :]) ** 2, axis=2), axis=1)
        updated = centers.copy()
        for index in range(number):
            selected = labels == index
            if selected.any():
                updated[index] = np.average(points[selected], axis=0, weights=weights[selected])
        if np.max(np.abs(updated - centers)) < 0.12:
            centers = updated
            break
        centers = updated
    centers[:, 0] /= lightness_weight
    converted = cv2.cvtColor(centers.reshape(1, -1, 3), cv2.COLOR_LAB2RGB).reshape(-1, 3)
    result = np.rint(converted * 255).clip(0, 255).astype(np.uint8)
    result = np.unique(result, axis=0)
    # Keep all requested editable slots; unused colors are clearly counted as zero.
    extras = ([extra_color] if extra_color is not None else []) + [(s, s, s) for s in [0, 255, *range(0, 256, 8)]]
    for color in extras:
        if len(result) >= count:
            break
        candidate = np.array(color, dtype=np.uint8)
        if not np.any(np.all(result == candidate, axis=1)):
            result = np.vstack([result, candidate])
    return result[np.argsort(-to_lab(result)[:, 0], kind="stable")][:count]


def cleanup_regions(grid: np.ndarray, palette: np.ndarray, minimum: int, protect: bool, guide: np.ndarray | None = None) -> tuple[np.ndarray, int]:
    """Merge small 4-connected islands into adjacent regions, preserving contrast."""
    result = grid.copy()
    if minimum <= 1:
        return result, 0
    lab = to_lab(palette)
    guide_lab = to_lab(guide).reshape(guide.shape) if guide is not None else None
    cross = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    original = result.copy()
    for _ in range(2):
        previous = result.copy()
        components = np.zeros(grid.shape, np.int32)
        regions = []
        areas = [0]
        next_id = 1
        for color in np.unique(previous):
            n, labels, stats, _ = cv2.connectedComponentsWithStats((previous == color).astype(np.uint8), connectivity=4)
            nonzero = labels > 0
            components[nonzero] = labels[nonzero] + next_id - 1
            for index in range(1, n):
                x, y, w, h, area = (int(v) for v in stats[index])
                regions.append((next_id + index - 1, int(color), x, y, w, h, area))
                areas.append(area)
            next_id += n - 1
        areas = np.asarray(areas)
        for component, color, x, y, width, height, area in regions:
            if area >= minimum:
                continue
            x0, y0 = max(0, x - 1), max(0, y - 1)
            x1, y1 = min(grid.shape[1], x + width + 1), min(grid.shape[0], y + height + 1)
            component_crop = components[y0:y1, x0:x1]
            mask = (component_crop == component).astype(np.uint8)
            border = cv2.dilate(mask, cross).astype(bool) & ~mask.astype(bool)
            neighbors = previous[y0:y1, x0:x1][border]
            neighbor_ids = component_crop[border]
            # Merge toward larger regions; ties use one deterministic direction.
            allowed = (areas[neighbor_ids] > area) | ((areas[neighbor_ids] == area) & (neighbors < color))
            neighbors = neighbors[allowed]
            if not len(neighbors):
                continue
            choices, counts = np.unique(neighbors, return_counts=True)
            contrasts = np.linalg.norm(lab[choices] - lab[color], axis=1)
            if protect:
                if guide_lab is None:
                    if np.min(contrasts) >= 22:
                        continue
                else:
                    # Contrast must exist in the photo, not only in a two-color
                    # palette which exaggerates every quantization speckle.
                    patch = guide_lab[y0:y1, x0:x1]
                    contrast = np.linalg.norm(patch[mask.astype(bool)].mean(axis=0) - patch[border].mean(axis=0))
                    if contrast >= 12:
                        continue
            score = contrasts - 8 * counts / counts.sum()
            target = choices[int(np.argmin(score))]
            view = result[y0:y1, x0:x1]
            view[mask.astype(bool)] = target
        if np.array_equal(previous, result):
            break
    return result, int(np.count_nonzero(result != original))


def outline_grid(image: np.ndarray, opts: Options) -> tuple[np.ndarray, np.ndarray]:
    # Detect at two samples per stitch, then conservatively pool to the final grid.
    # This avoids losing one-pixel source edges during average downsampling.
    stage = cv2.resize(image, (opts.width * 2, opts.height * 2), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(stage, cv2.COLOR_RGB2GRAY)
    low = 100 - opts.sensitivity * 0.85
    edges = cv2.Canny(gray, low, low * 2.3, L2gradient=True)
    n, labels, stats, _ = cv2.connectedComponentsWithStats((edges > 0).astype(np.uint8), connectivity=8)
    keep = np.zeros(n, dtype=np.uint8)
    for index in range(1, n):
        keep[index] = int(stats[index, cv2.CC_STAT_AREA] >= max(2, opts.min_region * 2))
    edges = keep[labels]
    pooled = edges.reshape(opts.height, 2, opts.width, 2).max(axis=(1, 3))
    if opts.line_width > 1:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (opts.line_width, opts.line_width))
        pooled = cv2.dilate(pooled, kernel)
    return pooled.astype(np.uint8), 255 - edges * 255


def statistics(grid: np.ndarray, palette: np.ndarray) -> dict:
    # Same RGB in two editable slots is counted as one actual color.
    actual = palette[grid]
    horizontal = np.any(actual[:, 1:] != actual[:, :-1], axis=2)
    vertical = np.any(actual[1:] != actual[:-1], axis=2)
    small = 0
    packed = (actual[..., 0].astype(np.int32) << 16) | (actual[..., 1].astype(np.int32) << 8) | actual[..., 2]
    for color in np.unique(packed):
        _, _, stats, _ = cv2.connectedComponentsWithStats((packed == color).astype(np.uint8), connectivity=4)
        small += int(np.count_nonzero(stats[1:, cv2.CC_STAT_AREA] <= 2))
    return {
        "stitches": int(grid.size),
        "used_colors": int(len(np.unique(actual.reshape(-1, 3), axis=0))),
        "row_color_changes": int(horizontal.sum()),
        "boundary_edges": int(horizontal.sum() + vertical.sum()),
        "tiny_regions": small,
    }


def generate(image: Image.Image, opts: Options) -> dict:
    opts.validate_owned_replacement()
    if opts.available_colors:
        opts = replace(opts, colors=min(opts.colors, len(opts.available_colors)))
    original = image
    background_result = None
    cutout_preview = None
    if opts.remove_background:
        cutout, background_result = remove_background(image, opts.background_method, opts.background_tolerance, opts.background_marks)
        image = Image.alpha_composite(Image.new("RGBA", cutout.size, rgb(opts.background) + (255,)), cutout).convert("RGB")
        cutout_preview = cutout.copy()
        cutout_preview.thumbnail((900, 900))
    experimental = opts.mode == "outline" and opts.outline_method != "legacy"
    # Integer samples per stitch allow exact edge pooling. Bound work to 800 px.
    scale = (max(4, 640 // max(opts.width, opts.height)) if experimental else
             max(4, 480 // max(opts.width, opts.height)) if opts.mode == "simplified" else 4)
    source, bounds = compose_with_bounds(image, opts, scale)
    if experimental or opts.mode == "simplified":
        # Do not turn artificial letterboxing into a photo boundary, or let it
        # bleed into the simplifier. Treat only actual photo pixels as input.
        left, top, right, bottom = bounds
        processed = source.copy()
        content = source[top:bottom, left:right]
        processed[top:bottom, left:right] = (simplify_photo(content, opts.outline_method, opts.strength) if experimental
                                           else simplify_color_photo(content, opts.colors, opts.strength))
    else:
        processed = source if opts.mode == "faithful" else simplify(source, opts.strength)
    if opts.mode == "outline":
        grid, edge_preview = photo_outline(processed, opts, bounds) if experimental else outline_grid(processed, opts)
        processed_preview = Image.fromarray(edge_preview).convert("RGB")
        palette = (outline_palette(opts.available_colors) if opts.available_colors else
                   np.array([[255, 255, 255], [0, 0, 0]], dtype=np.uint8))
        changed = 0
    elif opts.mode == "simplified":
        grid, palette, changed, region_labels = abstract_colors(processed, bounds, opts)
        processed_preview = Image.fromarray(palette[region_labels])
    else:
        sampled = cv2.resize(processed, (opts.width, opts.height), interpolation=cv2.INTER_AREA)
        if opts.available_colors:
            palette = available_palette(sampled, opts.available_colors, opts.colors)
        elif opts.palette is not None and opts.palette_mode == "remap":
            palette = np.array([rgb(c) for c in opts.palette], dtype=np.uint8)
        else:
            palette = automatic_palette(sampled, opts.colors)
        grid = assign_colors(sampled, palette)
        changed = 0
        processed_preview = Image.fromarray(processed)
    if opts.palette is not None and (opts.palette_mode == "replace" or opts.mode == "outline"):
        palette = np.array([rgb(c) for c in opts.palette], dtype=np.uint8)
        if opts.mode == "simplified":
            processed_preview = Image.fromarray(palette[region_labels])
    counts = np.bincount(grid.ravel(), minlength=len(palette))
    physical = None
    if opts.gauge_enabled:
        physical = {
            "width_cm": round(opts.width * opts.horizontal_cm / opts.horizontal_stitches, 3),
            "height_cm": round(opts.height * opts.vertical_cm / opts.vertical_stitches, 3),
            "cell_width_cm": opts.horizontal_cm / opts.horizontal_stitches,
            "cell_height_cm": opts.vertical_cm / opts.vertical_stitches,
        }
    preview = original.copy()
    if preview.mode != "RGB":
        preview = Image.alpha_composite(Image.new("RGBA", preview.size, rgb(opts.background) + (255,)), preview.convert("RGBA")).convert("RGB")
    preview.thumbnail((900, 900))
    return {
        "version": 1, "width": opts.width, "height": opts.height,
        "grid": grid.tolist(),
        "palette": [{"symbol": SYMBOLS[i], "hex": hex_color(c), "count": int(counts[i])} for i, c in enumerate(palette)],
        "pixel_image": png_data(Image.fromarray(palette[grid])),
        "processed_image": png_data(processed_preview),
        "simplified_image": png_data(Image.fromarray(processed)),
        "source_image": png_data(preview),
        "cutout_image": png_data(cutout_preview) if cutout_preview is not None else None,
        "background_removal": background_result,
        "cell_ratio": opts.cell_ratio, "physical": physical,
        "stats": {**statistics(grid, palette), "cleaned_stitches": changed},
        "options": asdict(opts),
        "coordinates": "top-left origin; rows top-to-bottom; columns left-to-right",
    }
