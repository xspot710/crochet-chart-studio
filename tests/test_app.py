import io
import json
import xml.etree.ElementTree as ET

import pytest
from PIL import Image

from app import app
from manage import SERVICE_ID


@pytest.fixture
def client():
    app.config.update(TESTING=True)
    return app.test_client()


def make_chart(client, options=None):
    data = client.get("/api/demo").data
    return client.post("/api/generate",data={"image":(io.BytesIO(data),"fox.png"),"options":json.dumps(options or {})})


def test_home_and_health(client):
    assert client.get("/").status_code == 200
    response = client.get("/api/health")
    assert response.json == {"status":"ok", "service": SERVICE_ID}
    assert response.headers["Cache-Control"] == "no-store"


def test_upload_and_all_exports(client):
    result = make_chart(client)
    assert result.status_code == 200
    chart = result.json
    assert chart["width"] == chart["height"] == 40
    for kind in ["png","physical","svg","csv","json"]:
        response = client.post("/api/export/"+kind,json=chart)
        assert response.status_code == 200
        assert "attachment" in response.headers["Content-Disposition"]
        if kind in ("png","physical"):
            im = Image.open(io.BytesIO(response.data))
            assert im.width > 0 and im.height > 0
        elif kind == "svg":
            assert ET.fromstring(response.data).tag.endswith("svg")
        elif kind == "json":
            saved = json.loads(response.data)
            assert saved["grid"] == chart["grid"]
            assert "pixel_image" not in saved
        elif kind == "csv":
            text = response.data.decode("utf-8-sig")
            assert "symbol,hex,stitches" in text
            assert text.splitlines()[0].endswith(",40")


@pytest.mark.parametrize("options", [{"colors":1},{"width":99999},{"palette":["oops"]},{"mode":"unknown"}])
def test_bad_settings(client,options):
    response = make_chart(client,options)
    assert response.status_code == 400
    assert "error" in response.json


def test_missing_bad_image_and_json(client):
    assert client.post("/api/generate",data={}).status_code == 400
    assert client.post("/api/generate",data={"image":(io.BytesIO(b"bad"),"bad.png")}).status_code == 400
    assert client.post("/api/generate",data={"options":"{"}).status_code == 400


def test_export_rejects_untrusted_grid_and_svg_color(client):
    chart = make_chart(client,{"width":4,"height":4,"colors":2}).json
    chart["palette"][0]["hex"] = '"><script>alert(1)</script>'
    assert client.post("/api/export/svg",json=chart).status_code == 400
    chart["palette"][0]["hex"] = "#ffffff"
    chart["grid"][0][0] = -1
    assert client.post("/api/export/png",json=chart).status_code == 400


def test_non_square_gauge_export(client):
    result = make_chart(client,{"width":30,"height":40,"gauge_enabled":True,
                                "horizontal_cm":10,"horizontal_stitches":20,
                                "vertical_cm":15,"vertical_stitches":20})
    assert result.status_code == 200
    chart = result.json
    assert chart["physical"]["width_cm"] == 15
    assert chart["physical"]["height_cm"] == 30
    response = client.post("/api/export/physical",json=chart)
    image = Image.open(io.BytesIO(response.data))
    assert image.width/image.height == pytest.approx(.5,abs=.001)


@pytest.mark.parametrize("width,height,cell_ratio", [
    (4, 200, 0.1),
    (200, 4, 10.0),
    (5, 200, 0.11),
])
def test_physical_export_keeps_every_stitch(client, width, height, cell_ratio):
    colors = ["#ff0000", "#00ff00", "#0000ff", "#ffffff"]
    grid = [[(x + y) % len(colors) for x in range(width)] for y in range(height)]
    response = client.post("/api/export/physical", json={
        "width": width, "height": height, "cell_ratio": cell_ratio,
        "grid": grid, "palette": [{"hex": color} for color in colors],
    })
    assert response.status_code == 200
    with Image.open(io.BytesIO(response.data)) as image:
        assert width <= image.width <= 2000
        assert height <= image.height <= 2000
        ratio = width * cell_ratio / height
        assert abs(image.width - ratio * image.height) <= max(1, ratio) / 2
        # The center of each source stitch must still have its original color.
        for y, row in enumerate(grid):
            for x, index in enumerate(row):
                px = int((x + 0.5) * image.width / width)
                py = int((y + 0.5) * image.height / height)
                assert image.getpixel((px, py)) == tuple(bytes.fromhex(colors[index][1:]))


@pytest.mark.parametrize("method", ["legacy", "rolling", "texture", "l0"])
def test_outline_method_upload_and_export(client, method):
    response = make_chart(client, {"mode": "outline", "outline_method": method})
    assert response.status_code == 200
    chart = response.json
    assert chart["options"]["outline_method"] == method
    assert chart["simplified_image"].startswith("data:image/png;base64,")
    assert client.post("/api/export/png", json=chart).status_code == 200
    saved = client.post("/api/export/json", json=chart).json
    assert saved["options"]["outline_method"] == method
    assert "simplified_image" not in saved
