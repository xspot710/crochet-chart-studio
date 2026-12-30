"""Rebuild the README examples with the same engine and exporters as the app."""
from pathlib import Path

from crochet.demo import sample_png
from crochet.engine import Options, generate, load_image
from crochet.export import export_csv, export_png, validate_chart


def main() -> None:
    output = Path(__file__).resolve().parent
    sample = sample_png()
    (output / "fox.png").write_bytes(sample)
    source = load_image(sample)
    for colors in (4, 6):
        chart = validate_chart(generate(source, Options(width=40, height=40, colors=colors)))
        preview = export_png(chart, physical=True)
        (output / f"fox-{colors}.png").write_bytes(preview)
        stats = chart["stats"]
        print(f"{colors} colors | {stats['stitches']} stitches | "
              f"{stats['row_color_changes']} within-row changes | "
              f"{stats['tiny_regions']} small regions")
        if colors == 4:
            (output / "fox-chart.png").write_bytes(export_png(chart))
            (output / "fox-chart.csv").write_bytes(export_csv(chart))


if __name__ == "__main__":
    main()
