"""A procedural sample, generated locally for trying the controls."""
import io

import numpy as np
from PIL import Image, ImageDraw


def sample_png() -> bytes:
    image = Image.new("RGB", (720, 720), "#ede3ca")
    d = ImageDraw.Draw(image)
    d.ellipse((82, 62, 638, 618), fill="#d9dec7")
    # Leaves and stem
    d.line((140, 605, 210, 465, 176, 335), fill="#466354", width=12)
    for box in [(103, 466, 165, 547), (163, 400, 235, 479), (119, 330, 186, 411),
                (535, 450, 601, 528), (562, 349, 626, 432)]:
        d.ellipse(box, fill="#63806b")
    d.line((565, 601, 554, 452, 594, 372), fill="#466354", width=11)
    # Fox silhouette, tail, body and ears
    d.ellipse((265, 387, 568, 650), fill="#b85936")
    d.ellipse((248, 375, 458, 659), fill="#cf7443")
    d.polygon([(244, 306), (223, 119), (325, 184), (392, 182), (503, 116), (476, 313)], fill="#be5d39")
    d.polygon([(246, 259), (244, 157), (300, 202)], fill="#493d34")
    d.polygon([(425, 202), (481, 152), (464, 261)], fill="#493d34")
    d.ellipse((225, 174, 497, 426), fill="#d77b45")
    d.polygon([(230, 290), (358, 347), (485, 290), (451, 390), (359, 446), (267, 390)], fill="#f4e8ca")
    d.ellipse((284, 279, 303, 300), fill="#353c34")
    d.ellipse((414, 279, 433, 300), fill="#353c34")
    d.polygon([(338, 348), (378, 348), (358, 371)], fill="#353c34")
    d.line((358, 367, 358, 391), fill="#353c34", width=5)
    d.ellipse((303, 431, 414, 609), fill="#efdfbd")
    d.ellipse((277, 617, 337, 658), fill="#493d34")
    d.ellipse((388, 617, 448, 658), fill="#493d34")
    d.polygon([(476, 549), (552, 473), (568, 537), (543, 591), (495, 621)], fill="#f4e8ca")
    # Subtle paper-like texture demonstrates the simplification controls.
    rng = np.random.default_rng(41)
    pixels = np.asarray(image).astype(np.int16)
    pixels += rng.normal(0, 5, (*pixels.shape[:2], 1)).astype(np.int16)
    image = Image.fromarray(pixels.clip(0, 255).astype(np.uint8))
    output = io.BytesIO()
    image.save(output, "PNG")
    return output.getvalue()
