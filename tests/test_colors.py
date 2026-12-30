"""Low-color abstraction must preserve shapes, not just reduce transitions."""
import base64
import io
from dataclasses import replace

import numpy as np
import pytest
from PIL import Image, ImageDraw

from crochet.colors import coherent_labels, simplify_color_photo
from crochet.engine import Options, cleanup_regions, generate, rgb


def pixels(chart):
    return np.array([rgb(color["hex"]) for color in chart["palette"]], dtype=np.uint8)[chart["grid"]]


def test_two_colors_go_to_photo_features_not_artificial_padding():
    photo = Image.new("RGB", (240, 80), (170, 110, 70))
    ImageDraw.Draw(photo).ellipse((85, 20, 155, 60), fill=(35, 25, 20))
    chart = generate(photo, Options(colors=2))
    grid = np.array(chart["grid"])
    assert grid[20, 20] != grid[20, 5]  # central dark shape stays distinct
    assert chart["stats"]["used_colors"] == 2
    assert all(max(rgb(color["hex"])) < 210 for color in chart["palette"])
    assert np.all(grid[:12] == grid[0, 0])


@pytest.mark.parametrize("count", [2, 3, 4, 6])
def test_texture_suppression_keeps_known_object_boundary(count):
    rng = np.random.default_rng(41)
    photo = np.full((160, 160, 3), (205, 180, 135), dtype=np.int16)
    photo[40:120, 40:120] = (65, 60, 45)
    texture = rng.normal(0, 15, photo.shape[:2]).astype(np.int16)
    photo = Image.fromarray((photo + texture[..., None]).clip(0, 255).astype(np.uint8))
    opts = Options(colors=count, strength=80, min_region=4)
    chart = generate(photo, opts)
    output = pixels(chart)
    dark = output.mean(axis=2) < 110
    expected = np.zeros((40, 40), bool)
    expected[10:30, 10:30] = True
    assert (dark & expected).sum() / (dark | expected).sum() > .95
    assert len(chart["palette"]) == count
    assert chart["grid"] == generate(photo, opts)["grid"]
    assert sum(color["count"] for color in chart["palette"]) == 1600


def test_equal_lightness_different_hues_are_not_reduced_to_grayscale():
    photo = Image.new("RGB", (160, 160), (255, 0, 0))
    photo.paste((0, 148, 0), (80, 0, 160, 160))
    out = pixels(generate(photo, Options(colors=2)))
    assert out[20, 5, 0] > out[20, 5, 1] + 100
    assert out[20, 35, 1] > out[20, 35, 0] + 100


def test_quantization_speckle_is_not_mistaken_for_a_real_dark_feature():
    palette = np.array([[230, 230, 230], [20, 20, 20]], np.uint8)
    grid = np.zeros((12, 12), np.uint8)
    grid[3, 3] = grid[8, 8] = 1
    guide = np.full((12, 12, 3), 150, np.uint8)
    guide[3, 3] = 148  # tiny contrast became dramatic after quantization
    guide[8, 8] = 25  # genuinely dark original feature
    cleaned, changed = cleanup_regions(grid, palette, 3, True, guide=guide)
    assert cleaned[3, 3] == 0
    assert cleaned[8, 8] == 1
    assert changed == 1


def test_spatial_simplification_does_not_erase_strong_boundaries():
    grid = np.zeros((9, 9), np.uint8)
    grid[4, 4] = 1
    votes = np.zeros((9, 9, 2), np.float32)
    votes[..., 0] = .9
    votes[..., 1] = .1
    votes[4, 4] = [.45, .55]
    guide = np.full((9, 9, 3), 160, np.uint8)
    opts = Options(colors=2, strength=100)
    assert coherent_labels(grid, votes, guide, opts)[4, 4] == 0
    guide[4, 4] = 20
    assert coherent_labels(grid, votes, guide, opts)[4, 4] == 1


@pytest.mark.parametrize("ratio", [.5, 2])
def test_color_abstraction_keeps_physical_aspect_ratio(ratio):
    chart = generate(Image.new("RGB", (100, 100), "red"),
                     Options(colors=2, gauge_enabled=True, horizontal_cm=10 * ratio))
    out = pixels(chart)
    y, x = np.where((out[..., 0] > 200) & (out[..., 1] < 50))
    assert (x.max() - x.min() + 1) * ratio / (y.max() - y.min() + 1) == pytest.approx(1, abs=.06)
    assert chart["physical"]["width_cm"] == 20 * ratio


def test_small_real_feature_and_crop_are_preserved():
    photo = Image.new("RGB", (160, 160), "#bb9988")
    photo.paste("#151515", (80, 80, 88, 88))
    opts = Options(colors=2, strength=55, min_region=10, protect_details=True)
    chart = generate(photo, opts)
    assert chart["grid"][20][20] != chart["grid"][5][5]
    cropped = generate(photo, replace(opts, crop=(0, 0, .4, .4)))
    assert cropped["stats"]["used_colors"] == 1


@pytest.mark.parametrize("mode", ["replace", "remap"])
def test_custom_colors_match_both_region_preview_and_stitches(mode):
    photo = Image.new("RGB", (160, 160), "#bc9881")
    photo.paste("#242424", (40, 40, 120, 120))
    original = generate(photo, Options(colors=2))
    palette = ("#ddccaa", "#224488")
    chart = generate(photo, Options(colors=2, palette=palette, palette_mode=mode))
    if mode == "replace":
        assert chart["grid"] == original["grid"]
    preview = Image.open(io.BytesIO(base64.b64decode(chart["processed_image"].split(",", 1)[1])))
    assert set(map(tuple, np.asarray(preview).reshape(-1, 3))) <= {rgb(color) for color in palette}
    assert [color["hex"] for color in chart["palette"]] == list(palette)


def test_zero_strength_preserves_photo_input():
    photo = np.random.default_rng(9).integers(0, 256, (40, 40, 3), dtype=np.uint8)
    assert np.array_equal(simplify_color_photo(photo, 2, 0), photo)


@pytest.mark.parametrize("size", [(4, 200), (200, 4)])
def test_extreme_aspect_and_large_palette(size):
    photo = Image.new("RGB", (120, 80), "#553388")
    chart = generate(photo, Options(width=size[0], height=size[1], colors=24,
                                   gauge_enabled=True, horizontal_cm=1, vertical_cm=10))
    assert np.asarray(chart["grid"]).shape == (size[1], size[0])
    assert len(chart["palette"]) == 24
    assert sum(c["count"] for c in chart["palette"]) == size[0] * size[1]
