import io
import json
from dataclasses import replace

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app import app
from crochet.engine import Options, generate
from crochet.yarn import available_palette, outline_palette

STOCK = ("#fff1d5", "#a64c36", "#273f35", "#629176", "#191722", "#4477ac", "#bb9bd1")


def picture():
    im = Image.new("RGB", (180, 120), "#e6d9bc")
    d = ImageDraw.Draw(im)
    d.rectangle((20, 20, 90, 100), fill="#b34530")
    d.ellipse((105, 35, 160, 105), fill="#337657")
    return im


def test_palette_search_uses_image_instead_of_stock_order():
    image = np.zeros((30, 60, 3), np.uint8)
    image[:, :30] = [255, 0, 0]
    image[:, 30:] = [0, 0, 255]
    palette = available_palette(image, ("#ffffff", "#000000", "#ff0000", "#00ff00", "#0000ff"), 2)
    assert set(map(tuple, palette)) == {(255, 0, 0), (0, 0, 255)}


@pytest.mark.parametrize("mode", ["faithful", "simplified", "outline"])
@pytest.mark.parametrize("budget", [2, 4, 24])
def test_only_owned_colors_are_used_including_background_and_exports(mode, budget):
    opts = Options.parse({"mode": mode, "colors": budget, "available_colors": list(STOCK),
                          "background": "#ff00ff", "gauge_enabled": True, "horizontal_cm": 15})
    result = generate(picture(), opts)
    palette = result["palette"]
    assert {c["hex"] for c in palette} <= set(STOCK)
    assert len(palette) == (2 if mode == "outline" else min(budget, len(STOCK)))
    assert sum(c["count"] for c in palette) == 1600
    assert max(map(max, result["grid"])) < len(palette)
    again = generate(picture(), opts)
    assert result["grid"] == again["grid"] and result["palette"] == again["palette"]


def test_recalculating_from_stock_changes_shapes_instead_of_replacing_slots():
    im = Image.new("RGB", (120, 120), "red")
    ImageDraw.Draw(im).rectangle((60, 0, 119, 119), fill="blue")
    exact = generate(im, Options(mode="faithful", colors=2, available_colors=("#ff0000", "#0000ff")))
    pale = generate(im, Options(mode="faithful", colors=2, available_colors=("#ffffff", "#fffefe")))
    assert len(np.unique(exact["grid"])) == 2
    assert pale["grid"] != exact["grid"]
    assert set(c["hex"] for c in pale["palette"]) <= {"#ffffff", "#fffefe"}


def test_outline_chooses_light_and_dark_owned_yarn():
    result = outline_palette(("#999999", "#ffffff", "#444444", "#000000"))
    assert result.tolist() == [[255, 255, 255], [0, 0, 0]]


def test_removal_crop_and_palette_selection_remain_compatible():
    result = generate(picture(), Options(remove_background=True, crop=(.05, .05, .95, .95),
                                         colors=3, available_colors=STOCK))
    assert result["cutout_image"]
    assert {c["hex"] for c in result["palette"]} <= set(STOCK)


@pytest.mark.parametrize("data", [
    {"available_colors": []}, {"available_colors": ["#ffffff"]},
    {"available_colors": ["#ffffff", "red"]}, {"available_colors": "#ffffff"},
    {"available_colors": ["#abcdef", "#ABCDEF"]},
    {"available_colors": [f"#{i:06x}" for i in range(65)]},
    {"available_colors": ["#ffffff", "#000000"], "palette": ["#ff0000", "#00ff00"], "colors": 2},
    {"available_colors": [None, "#000000"]},
])
def test_invalid_stock_is_rejected(data):
    with pytest.raises(ValueError):
        Options.parse(data)


def test_two_owned_colors_clamp_large_requested_budget_without_extra_slots():
    result = generate(picture(), Options(colors=24, available_colors=("#f1e8d8", "#193b32")))
    assert len(result["palette"]) == 2
    assert result["options"]["colors"] == 2


def test_direct_python_options_cannot_replace_owned_palette_with_other_colors():
    with pytest.raises(ValueError):
        generate(picture(), Options(colors=2, available_colors=STOCK, palette=("#ff0000", "#0000ff")))


@pytest.mark.parametrize("mode", ["faithful", "simplified", "outline"])
@pytest.mark.parametrize("owned", [False, True])
def test_replacing_slots_from_stock_keeps_grid_and_other_slots(mode, owned):
    opts = Options(mode=mode, colors=3, available_colors=STOCK if owned else None)
    original = generate(picture(), opts)
    palette = [color["hex"] for color in original["palette"]]
    palette[0] = next(color for color in STOCK if color not in palette)
    result = generate(picture(), replace(opts, palette=tuple(palette)))
    assert result["grid"] == original["grid"]
    assert [c["hex"] for c in result["palette"]] == palette
    assert [c["count"] for c in result["palette"]] == [c["count"] for c in original["palette"]]
    assert result["pixel_image"] != original["pixel_image"]
    # A second replacement may deliberately merge two slots into one actual color.
    palette[1] = palette[0]
    again = generate(picture(), replace(opts, palette=tuple(palette)))
    assert again["grid"] == original["grid"]
    assert [c["hex"] for c in again["palette"]] == palette
    used = {palette[i] for row in again["grid"] for i in row}
    assert again["stats"]["used_colors"] == len(used)
    restored = generate(picture(), opts)
    assert restored["palette"] == original["palette"]


def test_owned_replacement_accepts_clamped_palette_and_normalizes_hex():
    opts = Options.parse({"colors": 24, "available_colors": ["#ABCDEF", "#123456"],
                          "palette": ["#123456", "#ABCDEF"]})
    result = generate(picture(), opts)
    assert [c["hex"] for c in result["palette"]] == ["#123456", "#abcdef"]
    assert result["options"]["colors"] == 2


@pytest.mark.parametrize("changes", [
    {"palette_mode": "remap"}, {"palette": STOCK[:3]},
    {"palette": (STOCK[0], "#ff0000")},
])
def test_owned_replacement_rejects_remap_wrong_count_and_unowned_colors(changes):
    data = {"colors": 2, "available_colors": STOCK, "palette": STOCK[:2], **changes}
    with pytest.raises(ValueError):
        Options.parse(data)
    with pytest.raises(ValueError):
        generate(picture(), Options(**data))


def test_http_generation_and_exports_preserve_stock():
    app.config.update(TESTING=True)
    client = app.test_client()
    stream = io.BytesIO(); picture().save(stream, "PNG")
    result = client.post("/api/generate", data={"image": (io.BytesIO(stream.getvalue()), "photo.png"),
                        "options": json.dumps({"available_colors": STOCK, "colors": 3})})
    assert result.status_code == 200
    assert {c["hex"] for c in result.json["palette"]} <= set(STOCK)
    original = result.json
    palette = [c["hex"] for c in original["palette"]]
    palette[0] = STOCK[-1]
    result = client.post("/api/generate", data={"image": (io.BytesIO(stream.getvalue()), "photo.png"),
                        "options": json.dumps({"available_colors": STOCK, "colors": 3,
                                               "palette": palette, "palette_mode": "replace"})})
    assert result.status_code == 200
    assert result.json["grid"] == original["grid"]
    assert [c["hex"] for c in result.json["palette"]] == palette
    for kind in ["json", "csv", "png", "svg", "physical"]:
        saved = client.post("/api/export/"+kind, json=result.json)
        assert saved.status_code == 200
        if kind == "json":
            assert saved.json["options"]["available_colors"] == list(STOCK)
            assert {c["hex"] for c in saved.json["palette"]} <= set(STOCK)
