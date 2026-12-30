"""Run with: python app.py --port 8765"""
from __future__ import annotations

import argparse
import io
import json
from functools import lru_cache

from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge

from crochet.demo import sample_png
from crochet.engine import Options, generate, load_image
from crochet.background import remove_background
from crochet.export import export_csv, export_json, export_png, export_svg, validate_chart
from manage import SERVICE_ID

app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=16 * 1024 * 1024, MAX_FORM_MEMORY_SIZE=512 * 1024)


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/health")
def health():
    response = jsonify(status="ok", service=SERVICE_ID)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/demo")
def demo():
    return send_file(io.BytesIO(cached_demo()), mimetype="image/png", download_name="fox-sample.png")


@lru_cache(maxsize=1)
def cached_demo():
    return sample_png()


def uploaded_image_options():
    try:
        options = Options.parse(json.loads(request.form.get("options", "{}")))
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError("設定資料格式不正確。") from exc
    upload = request.files.get("image")
    if upload is None:
        raise ValueError("請先選擇圖片。")
    image = load_image(upload.read(), options.background, preserve_alpha=options.remove_background)
    return image, options


@app.post("/api/generate")
def generate_chart():
    image, options = uploaded_image_options()
    return jsonify(generate(image, options))


@app.post("/api/cutout")
def export_cutout():
    image, options = uploaded_image_options()
    if not options.remove_background:
        raise ValueError("請先啟用自動去背。")
    cutout, _ = remove_background(image, options.background_method, options.background_tolerance, options.background_marks)
    output = io.BytesIO()
    cutout.save(output, format="PNG")
    output.seek(0)
    return send_file(output, mimetype="image/png", download_name="crochet-cutout.png", as_attachment=True)


@app.post("/api/export/<kind>")
def export_chart(kind: str):
    exporters = {
        "png": (export_png, "image/png", "png"),
        "svg": (export_svg, "image/svg+xml", "svg"),
        "csv": (export_csv, "text/csv; charset=utf-8", "csv"),
        "json": (export_json, "application/json", "json"),
        "physical": (lambda chart: export_png(chart, physical=True), "image/png", "png"),
    }
    if kind not in exporters:
        raise ValueError("不支援此下載格式。")
    chart = validate_chart(request.get_json())
    exporter, mimetype, extension = exporters[kind]
    return send_file(io.BytesIO(exporter(chart)), mimetype=mimetype,
                     download_name=f"crochet-{chart['width']}x{chart['height']}-{kind}.{extension}", as_attachment=True)


@app.errorhandler(ValueError)
def invalid_request(error):
    return jsonify(error=str(error)), 400


@app.errorhandler(BadRequest)
def malformed_request(error):
    return jsonify(error="請求格式不正確。"), 400


@app.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return jsonify(error="檔案太大，請使用小於 15 MB 的圖片。"), 413


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="本機圖片轉鉤針織圖")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    print(f"一格一針 → http://127.0.0.1:{args.port}")
    app.run(host="127.0.0.1", port=args.port, debug=False)
