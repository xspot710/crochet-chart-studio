import io
from dataclasses import replace

import numpy as np
import pytest
from PIL import Image, ImageDraw

from crochet.engine import Options, cleanup_regions, compose, generate, load_image


def png(image):
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def picture():
    image = Image.new("RGB", (240, 160), "#eeeecc")
    draw = ImageDraw.Draw(image)
    draw.ellipse((40, 20, 200, 150), fill="#b65335")
    draw.ellipse((85, 60, 98, 73), fill="#171b20")
    draw.rectangle((125, 55, 170, 100), fill="#487749")
    return image


def test_default_dimensions_deterministic_colors_and_counts(picture):
    first = generate(picture, Options())
    second = generate(picture, Options())
    assert first["grid"] == second["grid"]
    assert first["palette"] == second["palette"]
    assert np.asarray(first["grid"]).shape == (40, 40)
    assert len(first["palette"]) == 6
    assert sum(c["count"] for c in first["palette"]) == 1600
    assert first["stats"]["stitches"] == 1600
    assert max(map(max, first["grid"])) < len(first["palette"])


@pytest.mark.parametrize("count", [2, 6, 24])
def test_solid_image_has_editable_unused_slots(count):
    result = generate(Image.new("RGB", (50, 50), "#ffffff"), Options(colors=count))
    assert len(result["palette"]) == count
    assert result["stats"]["used_colors"] == 1
    assert sum(c["count"] for c in result["palette"]) == 1600


@pytest.mark.parametrize("data", [
    {"width": 0}, {"height": 201}, {"width": 40.1}, {"width": True},
    {"colors": 1}, {"strength": float("nan")}, {"sensitivity": float("inf")},
    {"gauge_enabled": 1}, {"horizontal_cm": 0}, {"vertical_stitches": "20"},
    {"crop": [0,0,0,1]}, {"crop": [-1,0,1,1]}, {"crop": [0,0,float("nan"),1]},
    {"palette": ["#ffffff"]}, {"palette": ["red", "blue"], "colors": 2},
    {"background": "<script>"}, {"mode": "bad"}, {"surprise": 1},
])
def test_invalid_options_fail(data):
    with pytest.raises(ValueError):
        Options.parse(data)


def test_transparency_and_exif_orientation():
    image = Image.new("RGBA", (2, 1), (255,0,0,0))
    image.putpixel((1,0), (255,0,0,255))
    loaded = load_image(png(image), "#123456")
    assert loaded.getpixel((0,0)) == (18,52,86)
    assert loaded.getpixel((1,0)) == (255,0,0)
    image = Image.new("RGB", (90,40), "red")
    exif = image.getexif()
    exif[274] = 6
    out = io.BytesIO()
    image.save(out, "JPEG", exif=exif)
    assert load_image(out.getvalue()).size == (40,90)


def test_invalid_image_is_reported():
    with pytest.raises(ValueError):
        load_image(b"not an image")


def test_contain_cover_and_manual_crop():
    wide = Image.new("RGB", (200,100), "red")
    opts = Options(mode="faithful")
    contain = compose(wide, opts)
    cover = compose(wide, replace(opts, fit="cover"))
    assert tuple(contain[0,0]) == (255,255,255)
    assert tuple(contain[80,80]) == (255,0,0)
    assert np.all(cover == [255,0,0])
    draw = ImageDraw.Draw(wide)
    draw.rectangle((100,0,199,99), fill="blue")
    cropped = compose(wide, replace(opts,crop=(0,0,.5,1),fit="cover"))
    assert np.all(cropped == [255,0,0])


@pytest.mark.parametrize("ratio", [.5, 2/3, 1.5, 2])
def test_gauge_preserves_physical_square(ratio):
    image = Image.new("RGB", (120,120), "red")
    opts = Options(gauge_enabled=True,horizontal_stitches=20,horizontal_cm=10*ratio,
                   vertical_stitches=20,vertical_cm=10)
    composed = compose(image,opts)
    red = (composed[...,0] > 200) & (composed[...,1] < 50)
    ys,xs = np.nonzero(red)
    physical_ratio = (xs.max()-xs.min()+1)*ratio/(ys.max()-ys.min()+1)
    assert physical_ratio == pytest.approx(1,abs=.025)
    result = generate(image,opts)
    assert result["physical"]["width_cm"] == pytest.approx(20*ratio, abs=.0005)
    assert result["physical"]["height_cm"] == 20
    assert result["cell_ratio"] == ratio


def test_small_region_cleanup_preserves_contrast_when_requested():
    palette = np.array([[230,220,210],[220,211,201],[0,0,0]],dtype=np.uint8)
    grid = np.zeros((12,12),dtype=np.uint8)
    grid[3,3] = 1
    grid[8,8] = 2
    protected, changed = cleanup_regions(grid,palette,3,True)
    assert protected[3,3] == 0
    assert protected[8,8] == 2
    assert changed == 1
    clean, _ = cleanup_regions(grid,palette,3,False)
    assert np.all(clean == 0)


def test_simplification_reduces_noisy_color_changes():
    rng = np.random.default_rng(8)
    image = np.zeros((160,160,3),dtype=np.int16)
    image[:,:80] = [170,95,70]
    image[:,80:] = [80,140,95]
    image += rng.normal(0,24,image.shape).astype(np.int16)
    image = Image.fromarray(image.clip(0,255).astype(np.uint8))
    faithful = generate(image,Options(mode="faithful",colors=6))
    simplified = generate(image,Options(mode="simplified",colors=6,strength=85,min_region=8,protect_details=False))
    assert simplified["stats"]["row_color_changes"] < faithful["stats"]["row_color_changes"] * .8
    assert simplified["stats"]["tiny_regions"] < faithful["stats"]["tiny_regions"]


def test_outline_is_two_colors_and_line_width_matters(picture):
    thin = generate(picture,Options(mode="outline",line_width=1))
    thick = generate(picture,Options(mode="outline",line_width=3))
    assert [c["hex"] for c in thin["palette"]] == ["#ffffff","#000000"]
    assert 0 < np.sum(thin["grid"]) < 1600
    assert np.sum(thick["grid"]) > np.sum(thin["grid"])
    blank = generate(Image.new("RGB",(80,80),"white"),Options(mode="outline"))
    assert np.sum(blank["grid"]) == 0


def test_replace_keeps_grid_and_remap_uses_only_specified_colors(picture):
    original = generate(picture,Options(colors=3))
    custom = ("#ff0000","#00ff00","#0000ff")
    replaced = generate(picture,Options(colors=3,palette=custom,palette_mode="replace"))
    assert original["grid"] == replaced["grid"]
    assert [c["hex"] for c in replaced["palette"]] == list(custom)
    remapped = generate(picture,Options(colors=3,palette=custom,palette_mode="remap"))
    assert [c["hex"] for c in remapped["palette"]] == list(custom)
    assert set(np.asarray(remapped["grid"]).ravel()) <= {0,1,2}


def test_duplicate_custom_colors_have_correct_usage_count(picture):
    chart = generate(picture,Options(colors=2,palette=("#aabbcc","#aabbcc")))
    assert chart["stats"]["used_colors"] == 1
    assert chart["stats"]["row_color_changes"] == 0
    assert chart["stats"]["tiny_regions"] == 0


@pytest.mark.parametrize("size", [(4,200), (200,4)])
def test_cover_handles_subpixel_crop_at_extreme_aspect(size):
    image = Image.new("RGB", (4,4), "red")
    opts = Options(width=size[0],height=size[1],fit="cover",gauge_enabled=True,horizontal_cm=1,vertical_cm=10)
    result = compose(image,opts)
    assert result.shape == (size[1]*4,size[0]*4,3)
    assert np.all(result == [255,0,0])
