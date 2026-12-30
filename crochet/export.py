"""Portable chart exports. All rows use image coordinates, starting at the top."""
from __future__ import annotations

import csv
import io
import json
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .engine import HEX, SYMBOLS, rgb


def validate_chart(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("織圖資料無效。")
    width, height = data.get("width"), data.get("height")
    if type(width) is not int or type(height) is not int or not 4 <= width <= 200 or not 4 <= height <= 200:
        raise ValueError("織圖尺寸無效。")
    colors = data.get("palette")
    if not isinstance(colors, list) or not 2 <= len(colors) <= 24:
        raise ValueError("色盤無效。")
    palette = []
    for index, color in enumerate(colors):
        if not isinstance(color, dict) or not isinstance(color.get("hex"), str) or not HEX.fullmatch(color["hex"]):
            raise ValueError("色碼無效。")
        palette.append({"symbol": SYMBOLS[index], "hex": color["hex"]})
    grid = data.get("grid")
    if not isinstance(grid, list) or len(grid) != height:
        raise ValueError("織圖列數不正確。")
    for row in grid:
        if not isinstance(row, list) or len(row) != width or any(type(v) is not int or not 0 <= v < len(palette) for v in row):
            raise ValueError("織圖內含無效色號。")
    counts = np.bincount(np.asarray(grid).ravel(), minlength=len(palette))
    for index, color in enumerate(palette):
        color["count"] = int(counts[index])
    ratio = data.get("cell_ratio", 1)
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not math.isfinite(ratio) or not 0.1 <= ratio <= 10:
        raise ValueError("針目比例無效。")
    return {**data, "palette": palette, "cell_ratio": ratio}


def export_csv(data: dict) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["row / column", *range(1, data["width"] + 1)])
    for index, row in enumerate(data["grid"], 1):
        writer.writerow([index, *[SYMBOLS[v] for v in row]])
    writer.writerow([])
    writer.writerow(["symbol", "hex", "stitches"])
    for color in data["palette"]:
        writer.writerow([color["symbol"], color["hex"], color["count"]])
    writer.writerow([])
    writer.writerow(["coordinates", "top-left; rows top-to-bottom"])
    writer.writerow(["cell width / height", data["cell_ratio"]])
    return output.getvalue().encode("utf-8-sig")


def export_json(data: dict) -> bytes:
    compact = {k: v for k, v in data.items() if not k.endswith("_image")}
    return json.dumps(compact, ensure_ascii=False, indent=2).encode("utf-8")


def chart_geometry(data: dict):
    cell = max(10, min(24, 2800 // max(data["width"], data["height"])))
    margin = 40
    width = max(430, data["width"] * cell + 2 * margin)
    height = data["height"] * cell + 2 * margin + 60 + math.ceil(len(data["palette"]) / 3) * 25
    return cell, margin, width, height


def export_svg(data: dict) -> bytes:
    cell, margin, width, height = chart_geometry(data)
    cols, rows = data["width"], data["height"]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
             '<rect width="100%" height="100%" fill="white"/>',
             '<g font-family="monospace" font-size="10" text-anchor="middle">']
    for y, row in enumerate(data["grid"]):
        for x, index in enumerate(row):
            color = data["palette"][index]
            px, py = margin + x * cell, margin + y * cell
            parts.append(f'<rect x="{px}" y="{py}" width="{cell}" height="{cell}" fill="{color["hex"]}"/>')
            r, g, b = rgb(color["hex"])
            ink = "#ffffff" if 0.2126*r + 0.7152*g + 0.0722*b < 125 else "#222222"
            parts.append(f'<text x="{px + cell/2}" y="{py + cell/2}" dy=".35em" fill="{ink}" font-size="{min(11, cell-2)}">{color["symbol"]}</text>')
    for x in range(cols + 1):
        px = margin + x * cell
        parts.append(f'<path d="M{px} {margin}v{rows*cell}" stroke="#333" stroke-opacity="{0.55 if x%5 == 0 else 0.18}" stroke-width="{1 if x%5 == 0 else 0.5}"/>')
        if x < cols and (x == 0 or (x + 1) % 5 == 0):
            parts.append(f'<text x="{px+cell/2}" y="{margin-10}" fill="#333">{x+1}</text>')
    for y in range(rows + 1):
        py = margin + y * cell
        parts.append(f'<path d="M{margin} {py}h{cols*cell}" stroke="#333" stroke-opacity="{0.55 if y%5 == 0 else 0.18}" stroke-width="{1 if y%5 == 0 else 0.5}"/>')
        if y < rows and (y == 0 or (y + 1) % 5 == 0):
            parts.append(f'<text x="{margin-17}" y="{py+cell/2}" dy=".35em" fill="#333">{y+1}</text>')
    parts.append('</g><g font-family="monospace" font-size="11" fill="#222">')
    footer = margin + rows * cell + 30
    parts.append(f'<text x="{margin}" y="{footer}">{cols} x {rows} stitches | cell W/H = {data["cell_ratio"]:.3f}</text>')
    parts.append(f'<text x="{margin}" y="{footer+18}">Image coordinates: row 1 at top, column 1 at left.</text>')
    for i, color in enumerate(data["palette"]):
        x, y = margin + (i % 3) * ((width - margin*2) / 3), footer + 35 + (i // 3) * 25
        parts.append(f'<rect x="{x}" y="{y-9}" width="13" height="13" fill="{color["hex"]}" stroke="#888"/>')
        parts.append(f'<text x="{x+19}" y="{y+2}">{color["symbol"]} {color["hex"]} ({color["count"]})</text>')
    parts.append("</g></svg>")
    return "".join(parts).encode("utf-8")


def export_png(data: dict, physical: bool = False) -> bytes:
    palette = np.asarray([rgb(c["hex"]) for c in data["palette"]], dtype=np.uint8)
    grid = np.asarray(data["grid"], dtype=np.uint8)
    if physical:
        ratio = data["width"] * data["cell_ratio"] / data["height"]
        # At least one pixel per stitch prevents nearest-neighbor sampling
        # from skipping columns or rows. Valid gauges fit within 2000 px.
        width = min(2000, max(data["width"], round(1200 * ratio)))
        height = min(2000, max(data["height"], round(width / ratio)))
        image = Image.fromarray(palette[grid]).resize((width, height), Image.Resampling.NEAREST)
    else:
        cell, margin, width, height = chart_geometry(data)
        image = Image.new("RGB", (width, height), "white")
        image.paste(Image.fromarray(palette[grid]).resize((data["width"]*cell, data["height"]*cell), Image.Resampling.NEAREST), (margin, margin))
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=min(12, cell - 2))
        for y, row in enumerate(grid):
            for x, index in enumerate(row):
                color = palette[index]
                ink = "white" if np.dot(color, [0.2126, 0.7152, 0.0722]) < 125 else "#222222"
                draw.text((margin + (x + .5)*cell, margin + (y + .5)*cell), SYMBOLS[index], fill=ink, anchor="mm", font=font)
        for x in range(data["width"] + 1):
            px = margin + x*cell
            draw.line((px, margin, px, margin + data["height"]*cell), fill="#555555" if x%5 == 0 else "#999999")
            if x < data["width"] and (x == 0 or (x+1)%5 == 0):
                draw.text((px+cell/2, margin-13), str(x+1), anchor="mm", fill="#333333", font=font)
        for y in range(data["height"] + 1):
            py = margin + y*cell
            draw.line((margin, py, margin + data["width"]*cell, py), fill="#555555" if y%5 == 0 else "#999999")
            if y < data["height"] and (y == 0 or (y+1)%5 == 0):
                draw.text((margin-17, py+cell/2), str(y+1), anchor="mm", fill="#333333", font=font)
        footer = margin + data["height"]*cell + 20
        legend_font = ImageFont.load_default(size=12)
        draw.text((margin, footer), f'{data["width"]} x {data["height"]} stitches | cell W/H = {data["cell_ratio"]:.3f}', fill="#222222", font=legend_font)
        draw.text((margin, footer+18), "Row 1 at top, column 1 at left.", fill="#555555", font=legend_font)
        for i, color in enumerate(data["palette"]):
            x, y = margin + (i%3)*((width-margin*2)/3), footer + 43 + (i//3)*25
            draw.rectangle((x, y, x+13, y+13), fill=color["hex"], outline="#888888")
            draw.text((x+19, y), f'{color["symbol"]} {color["hex"]} ({color["count"]})', fill="#222222", font=legend_font)
    output = io.BytesIO()
    image.save(output, "PNG")
    return output.getvalue()
