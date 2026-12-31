"""Replay input in OttoFont, and check the saved glyphs and the pictures.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 --with pillow==12.0.0 \\
    python scripts/test_ottofont.py --ottofont build/release/ottofont
"""
import argparse
import subprocess
import tempfile
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageChops
from ufoLib2 import Font

ROOT = Path(__file__).resolve().parents[1]
NASTALIQ = ROOT / "tests/fonts/nastaliq/NotoNastaliqUrdu-Regular.ttf"

DRAWING = """
new a.ufo
size 900 700
add A 600
add n 560
add Adieresis 600
open A
view 0.6 260 470
unicode 0041
menu Pen
click 40 0
click 240 700
click 340 700
click 540 0
click 440 0
click 390 180
click 190 180
click 140 0
click 40 0
menu Select
snapshot A.png
dark-snapshot dark.png
open n
view 0.6 260 470
unicode 006E
menu Pen
click 60 0
click 60 500
click 160 500
drag 160 400 160 440
drag 300 510 380 510
drag 460 350 460 270
click 460 0
click 360 0
click 360 330
click 160 330
click 160 0
click 60 0
menu Select
# Move the two feet on the right down together.
drag 340 -20 480 20
drag 460 0 460 -40 shift
menu Reverse Direction
menu Undo
sample AnnA
snapshot n.png
menu Add Guide to All Glyphs
y 480
menu Add Guide
x 0
y 30
open Adieresis
view 0.6 260 470
part A
menu Select Nothing
menu Ellipse
drag 180 760 280 860
drag 330 760 430 860 shift
menu Select
menu Select Nothing
click 60 40
x 10
snapshot part.png
menu Glyphs
snapshot grid.png
save
menu Glyphs
menu Select All
menu Delete
"""


def pixels(path):
    return Image.open(path).convert("RGB")


def dark_share(image, box):
    part = image.crop([2 * v for v in box]).convert("L")
    return sum(part.histogram()[:100]) / (part.width * part.height)


def run(binary, folder, script, *font):
    path = folder / "script.txt"
    path.write_text(script)
    result = subprocess.run([binary, "script", path.name, *font], cwd=folder, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    binary = parser.parse_args().ottofont.resolve()
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        run(binary, folder, DRAWING)
        font = Font.open(folder / "a.ufo")
        a = [(p.x, p.y, p.type) for p in font["A"].contours[0]]
        assert a == [(x, y, "line") for x, y in [(40, 0), (240, 700), (340, 700), (540, 0), (440, 0), (390, 180), (190, 180), (140, 0)]], a
        n = [(p.x, p.y, p.type, p.smooth) for p in font["n"].contours[0]]
        assert n[:4] == [(60, 0, "line", False), (60, 500, "line", False), (160, 500, "line", False), (160, 500, None, False)], n
        assert (300, 510, "curve", True) in n and (220, 510, None, False) in n and (380, 510, None, False) in n
        assert (460, -40, "curve", False) in n and (360, -40, "line", False) in n and (160, 0, "line", False) in n, n
        assert [(g.x, g.y) for g in font.info.guidelines] == [(None, 480)]
        assert [(g.x, g.y) for g in font["n"].guidelines] == [(None, 30)]
        accented = font["Adieresis"]
        assert [(c.baseGlyph, tuple(c.transformation)) for c in accented.components] == [("A", (1, 0, 0, 1, 10, 0))]
        assert len(accented.contours) == 2 and font["A"].unicodes == [0x41]
        for contour in accented.contours:
            assert [p.type for p in contour].count("curve") == 4 and len(contour) == 12

        light, dark = pixels(folder / "A.png"), pixels(folder / "dark.png")
        assert light.size == dark.size == (1800, 1400)
        assert min(light.getpixel((1700, 200))) > 240 and max(dark.getpixel((1700, 200))) < 70
        # The crossbar is filled, and the space below it is not. Places in font units: x * 0.6 + 260, 470 - y * 0.6.
        inside, below = light.getpixel((2 * 434, 2 * 332)), light.getpixel((2 * 434, 2 * 440))
        assert max(inside) < 235 < min(below), (inside, below)
        strip = pixels(folder / "n.png").crop((0, 1170, 500, 1400))
        assert dark_share(pixels(folder / "n.png"), (16, 590, 220, 690)) > 0.05
        blue = [c for n, c in strip.getcolors(1 << 20) if c[2] > 200 and c[0] < 80]
        assert blue
        grid = pixels(folder / "grid.png")
        assert all(dark_share(grid, (8 + 104 * i, 8, 112 + 104 * i, 100)) > 0.03 for i in range(3))

        loaded = TTFont(NASTALIQ)
        lines = "size 1000 760\nsample پاکستان\nsnapshot before.png\nshift-all 0 90\nsnapshot after.png\nmenu Undo\nsnapshot undone.png\n"
        run(binary, folder, lines, NASTALIQ)
        before, after, undone = (pixels(folder / f"{n}.png").crop((0, 1290, 2000, 1500)) for n in ("before", "after", "undone"))
        assert ImageChops.difference(before, undone).getbbox() is None
        assert ImageChops.difference(before, after).getbbox() is not None
        assert before.convert("L").histogram()[:60] and len(loaded.getGlyphOrder()) == 1434
    print("editing, pictures and live text passed")


if __name__ == "__main__":
    main()
