import base64
import io
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app import app
from crochet.background import remove_background, _segment
from crochet.engine import Options, generate, load_image


def subject():
    image = Image.new("RGB", (240, 180), "#e5e8ed")
    draw = ImageDraw.Draw(image)
    draw.rectangle((45, 25, 170, 155), fill="#a52b37")
    # Same color as the background, but enclosed inside the object.
    draw.ellipse((80, 50, 95, 65), fill="#e5e8ed")
    draw.rectangle((195, 65, 225, 115), fill="#314d91")
    return image


def decode(url):
    return Image.open(io.BytesIO(base64.b64decode(url.split(",")[1])))


def stroke(kind, points, radius=.025):
    return {"kind": kind, "radius": radius, "points": points}


@pytest.mark.parametrize("method", ["border", "grabcut"])
def test_plain_background_multiple_subjects_and_deterministic_results(method):
    first, info = remove_background(subject(), method)
    _segment.cache_clear()
    second, _ = remove_background(subject(), method)
    assert first.mode == "RGBA" and first.size == (240, 180)
    assert first.tobytes() == second.tobytes()
    assert first.getpixel((0, 0))[3] == 0
    assert first.getpixel((60, 90))[3] == 255
    assert first.getpixel((210, 90))[3] == 255  # Don't keep only the largest object.
    assert 40 < info["removed_percent"] < 70


def test_border_connectivity_preserves_enclosed_background_colored_detail():
    cutout, _ = remove_background(subject(), "border")
    assert cutout.getpixel((87, 57))[3] == 255


@pytest.mark.parametrize("method", ["border", "grabcut"])
def test_marks_override_auto_estimate_and_latest_mark_wins(method):
    marks = [stroke("remove", [[.3, .5], [.4, .5]]),
             stroke("keep", [[.3, .5]]), stroke("keep", [[.08, .08]])]
    cutout, _ = remove_background(subject(), method, marks=marks)
    alpha = np.asarray(cutout)[..., 3]
    assert alpha[90, 72] == 255
    assert alpha[90, 96] == 0
    assert alpha[14, 19] == 255


def test_existing_alpha_is_preserved_at_original_resolution():
    image = Image.new("RGBA", (1300, 730), (160, 70, 30, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((100, 100, 800, 600), fill=(160, 70, 30, 255))
    draw.line((50, 70, 1200, 700), fill=(255, 0, 0, 97), width=1)
    cutout, info = remove_background(image)
    assert cutout.tobytes() == image.tobytes()
    assert info["status"] == "existing_alpha" and info["working_width"] == 640
    removed, _ = remove_background(image, marks=[stroke("remove", [[.4, .4]])])
    assert removed.getpixel((520, 292))[3] == 0
    assert removed.getpixel((200, 200))[3] == 255


@pytest.mark.parametrize("size", [(1, 1), (1, 80), (80, 1), (80, 80)])
def test_unidentifiable_uniform_images_fail_conservatively(size):
    image = Image.new("RGB", size, "gray")
    cutout, info = remove_background(image)
    assert cutout.getextrema()[-1] == (255, 255)
    assert info["status"] == "needs_marks"
    assert info["warning"]


def test_grabcut_can_recover_foreground_touching_image_edge():
    image = Image.new("RGB", (240, 180), "#e5e8ed")
    ImageDraw.Draw(image).rectangle((70, 30, 170, 179), fill="#a52b37")
    cutout, _ = remove_background(image)
    assert cutout.getpixel((120, 179))[3] == 255
    assert cutout.getpixel((5, 5))[3] == 0


@pytest.mark.parametrize("data", [
    {"remove_background": 1}, {"background_method": "ai"}, {"background_tolerance": 101},
    {"background_tolerance": float("nan")}, {"background_marks": None},
    {"background_marks": [{"kind": "keep"}]},
    {"background_marks": [stroke("unknown", [[.5, .5]])]},
    {"background_marks": [stroke("keep", [[True, .5]])]},
    {"background_marks": [stroke("keep", [[.5, float("nan")]])]},
    {"background_marks": [stroke("keep", [[-.1, 1]])]},
    {"background_marks": [stroke("keep", [], .03)]},
    {"background_marks": [stroke("keep", [[.5, .5]], float("inf"))]},
    {"background_marks": [stroke("keep", [[.5, .5]], .5)]},
    {"background_marks": [stroke("keep", [[.5, .5]])] * 121},
    {"background_marks": [stroke("keep", [[.5, .5]] * 301)]},
    {"background_marks": [stroke("keep", [[.5, .5]] * 300)] * 17},
])
def test_invalid_background_options(data):
    with pytest.raises(ValueError):
        Options.parse(data)


@pytest.mark.parametrize("mode", ["faithful", "simplified", "outline"])
def test_cutout_pipeline_preserves_source_crop_gauge_and_stitch_counts(mode):
    opts = Options(mode=mode, remove_background=True, background="#ffcc00", colors=3,
                   crop=(.1, .1, .95, .95), gauge_enabled=True, horizontal_cm=15)
    result = generate(subject(), opts)
    assert decode(result["source_image"]).tobytes() == subject().tobytes()
    assert decode(result["cutout_image"]).getpixel((0, 0))[3] == 0
    assert result["cell_ratio"] == 1.5
    assert sum(c["count"] for c in result["palette"]) == 1600
    # Cropping and gauge affect chart placement, not the original-image mask.
    other = generate(subject(), replace(opts, crop=None, gauge_enabled=False))
    assert result["cutout_image"] == other["cutout_image"]
    custom = ("#010203", "#445566") if mode == "outline" else ("#010203", "#445566", "#abcdef")
    replaced = generate(subject(), replace(opts, palette=custom))
    assert replaced["grid"] == result["grid"]


def test_disabled_removal_ignores_marks_and_controls():
    opts = Options()
    base = generate(subject(), opts)
    changed = generate(subject(), replace(opts, background_method="border", background_tolerance=100,
                                         background_marks=(stroke("remove", [[.5, .5]], .15),)))
    for key in ["grid", "palette", "source_image", "simplified_image", "processed_image", "stats"]:
        assert base[key] == changed[key]
    assert changed["cutout_image"] is None and changed["background_removal"] is None


def test_concurrent_requests_are_reproducible():
    def run(method):
        return remove_background(subject(), method)[0].tobytes()
    _segment.cache_clear()
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(run, ["grabcut", "border", "grabcut"]))
    assert results[0] == results[2]


def test_http_cutout_original_size_alpha_validation_and_exports():
    app.config.update(TESTING=True)
    client = app.test_client()
    image = subject().resize((1200, 900))
    raw = io.BytesIO(); image.save(raw, "PNG")
    def post(path, options):
        return client.post(path, data={"image": (io.BytesIO(raw.getvalue()), "subject.png"), "options": json.dumps(options)})
    opts = {"remove_background": True, "background_method": "border"}
    result = post("/api/generate", opts)
    assert result.status_code == 200
    assert max(decode(result.json["cutout_image"]).size) == 900
    response = post("/api/cutout", opts)
    assert response.status_code == 200 and "attachment" in response.headers["Content-Disposition"]
    exported = Image.open(io.BytesIO(response.data))
    assert exported.mode == "RGBA" and exported.size == image.size
    assert exported.getpixel((0, 0))[3] == 0
    assert exported.getpixel((300, 400))[3] == 255
    assert post("/api/cutout", {}).status_code == 400
    assert post("/api/generate", {"background_marks": [stroke("keep", [[2, 0]])]}).status_code == 400
    for kind in ("png", "json", "svg", "csv", "physical"):
        saved = client.post("/api/export/"+kind, json=result.json)
        assert saved.status_code == 200
        if kind == "json":
            assert "cutout_image" not in saved.json
            assert saved.json["options"]["remove_background"] is True
    loaded = load_image(raw.getvalue(), preserve_alpha=True)
    assert loaded.mode == "RGBA"
