"""Check structural fidelity as well as texture suppression (blank is not success)."""
from dataclasses import replace

import cv2
import numpy as np
import pytest
from PIL import Image

from crochet.engine import Options, generate
from crochet.outlines import photo_outline, simplify_photo

METHODS = ["rolling", "texture", "l0"]


@pytest.mark.parametrize("method", METHODS)
def test_repeated_texture_removed_without_moving_main_boundary(method):
    base = np.full((320, 320, 3), 210, np.uint8)
    cv2.rectangle(base, (70, 70), (250, 250), (55, 55, 55), -1)
    y, x = np.indices(base.shape[:2])
    texture = ((x // 2 + y // 2) % 2 * 2 - 1) * 25
    noisy = (base.astype(float) + texture[..., None]).clip(0, 255).astype(np.uint8)
    smooth = simplify_photo(noisy, method, 70)
    # Interior starts with a standard deviation of 25; preserve the outer step.
    assert smooth[100:220, 100:220].std() < 8
    truth = cv2.Canny(base, 50, 100) > 0
    edges = cv2.Canny(smooth, 50, 100) > 0
    tolerance = np.ones((7, 7), np.uint8)
    near_truth = cv2.dilate(truth.astype(np.uint8), tolerance) > 0
    near_edges = cv2.dilate(edges.astype(np.uint8), tolerance) > 0
    assert edges.any()
    assert near_truth[edges].mean() > .95  # few spurious boundaries
    assert near_edges[truth].mean() > .95  # outline stays within 3 working pixels


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("size", [(120, 70), (1, 100)])
def test_no_false_frame_from_letterboxing_or_flat_photo(method, size):
    chart = generate(Image.new("RGB", size, "#884422"), Options(mode="outline", outline_method=method))
    assert chart["palette"][1]["count"] == 0
    assert chart["simplified_image"].startswith("data:image/png;base64,")


@pytest.mark.parametrize("method", METHODS)
def test_equal_luminance_color_boundary_and_stitch_output(method):
    photo = np.full((160, 160, 3), (0, 130, 0), dtype=np.uint8)
    photo[40:120, 40:120] = (255, 0, 0)
    assert np.unique(cv2.cvtColor(photo, cv2.COLOR_RGB2GRAY)).size == 1
    opts = Options(mode="outline", outline_method=method)
    first = generate(Image.fromarray(photo), opts)
    again = generate(Image.fromarray(photo), opts)
    grid = np.asarray(first["grid"])
    assert grid.shape == (40, 40)
    assert set(np.unique(grid)) == {0, 1}
    assert first["grid"] == again["grid"]
    assert 60 <= grid.sum() <= 100  # ~80-stitch rectangle, not a filled mass
    assert grid[15:25, 15:25].sum() == 0
    wide = generate(Image.fromarray(photo), replace(opts, line_width=3, palette=("#eeeeee", "#112233")))
    assert wide["palette"][1]["count"] > first["palette"][1]["count"]
    assert wide["palette"][1]["hex"] == "#112233"


@pytest.mark.parametrize("method", METHODS)
def test_zero_strength_bypasses_simplification(method):
    photo = np.random.default_rng(5).integers(0, 256, (32, 48, 3), dtype=np.uint8)
    assert np.array_equal(simplify_photo(photo, method, 0), photo)


def test_short_line_removal_retains_long_structure():
    photo = np.full((160, 160, 3), 255, np.uint8)
    cv2.rectangle(photo, (50, 50), (140, 140), (0, 0, 0), -1)
    cv2.circle(photo, (20, 20), 2, (0, 0, 0), -1)
    opts = Options(mode="outline", outline_method="rolling", min_region=0)
    _, before = photo_outline(photo, opts)
    _, after = photo_outline(photo, replace(opts, min_region=8))
    assert (before[:40, :40] == 0).any()
    assert (after[:40, :40] == 255).all()
    assert (after[45:, 45:] == 0).sum() > 300


@pytest.mark.parametrize("method", METHODS)
def test_crop_and_gauge_applied_before_outline(method):
    photo = Image.new("RGB", (200, 100), "#ffffff")
    photo.paste("#000000", (130, 20, 180, 80))
    opts = Options(mode="outline", outline_method=method, width=60, height=40,
                   gauge_enabled=True, horizontal_cm=5, vertical_cm=10, fit="cover")
    chart = generate(photo, opts)
    cropped = generate(photo, replace(opts, crop=(0, 0, .5, 1)))
    assert np.asarray(chart["grid"]).shape == (40, 60)
    assert chart["cell_ratio"] == .5
    assert chart["physical"]["width_cm"] == 15
    assert cropped["palette"][1]["count"] == 0


def test_unknown_method_rejected():
    with pytest.raises(ValueError):
        Options.parse({"outline_method": "missing"})
