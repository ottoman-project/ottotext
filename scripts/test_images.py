"""Place images behind glyphs in OttoFont, move and trace them, and read the result with ufoLib2.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 --with pillow==12.0.0 python scripts/test_images.py --ottofont build/release/ottofont
"""
import argparse
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw
from ufoLib2 import Font
from ufoLib2.objects import Image as Placed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    args = parser.parse_args()
    binary = args.ottofont.resolve()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)

        def run(*lines, font="f.ufo", wrong=None):
            (folder / "s.txt").write_text("\n".join(lines) + "\n")
            done = subprocess.run([binary, "script", "s.txt"] + ([font] if font else []), cwd=folder, capture_output=True, text=True, timeout=60)
            if wrong is None: assert done.returncode == 0, done.stderr
            else: assert done.returncode != 0 and wrong in done.stderr, (wrong, done.stderr)

        def image(name="a", font="f.ufo"):
            i = Font.open(folder / font)[name].image
            return i.fileName, tuple(i.transformation)

        def near(a, b, slack=1e-6): return len(a) == len(b) and all(abs(p - q) <= slack for p, q in zip(a, b))

        f = Font()
        f.info.familyName, f.info.styleName, f.info.unitsPerEm, f.info.ascender, f.info.descender = "Placed", "Regular", 1000, 800, -200
        for n in ("a", "b", "c", "d"): f.newGlyph(n).width = 600
        pen = f["b"].getPen()
        pen.moveTo((0, 0)); pen.lineTo((100, 0)); pen.lineTo((100, 50)); pen.closePath()
        f.save(folder / "f.ufo")
        # A page of 200 by 250 pixels, so that one pixel is four units. The black box is near its upper left corner.
        page = Image.new("L", (200, 250), 255)
        ImageDraw.Draw(page).rectangle((20, 30, 79, 129), fill=0)
        page.save(folder / "Page One.png")
        page.convert("RGB").save(folder / "photo.jpg", quality=95)

        run("open a", "place Page.png", wrong="could not be read")
        assert not list((folder / "f.ufo").glob("images/*"))
        (folder / "Page One.png").rename(folder / "Page.png")
        before = Font.open(folder / "f.ufo")
        run("open a", "place Page.png", "save")
        name, place = image()
        assert name == "P_age.png" and near(place, (4, 0, 0, 4, 0, -200)), (name, place)
        with Image.open(folder / "f.ufo/images" / name) as copy: assert copy.format == "PNG" and copy.convert("L").tobytes() == page.tobytes()
        after = Font.open(folder / "f.ufo")
        assert after["a"].width == 600 and len(after["a"]) == 0 and all(before[n] == after[n] for n in "bcd")
        run("open b", "place Page.png", "open c", "place photo.jpg", "save")
        assert image("b")[0] == "P_age_1.png" and image("c")[0] == "photo.png"
        assert (folder / "f.ufo/images/photo.png").read_bytes()[:4] == b"\x89PNG"

        run("open a", "view 1 0 0", "drag 300 300 350 280", "save")
        assert near(image()[1], (4, 0, 0, 4, 0, -200))
        run("open a", "view 1 0 0", "menu Select Image", "drag 300 300 350 280", "save")
        assert near(image()[1], (4, 0, 0, 4, 50, -220)), image()
        run("open a", "view 1 0 0", "menu Select Image", "drag 900 900 950 950", "drag 300 300 350 280", "save")
        assert near(image()[1], (4, 0, 0, 4, 50, -220))
        run("open a", "menu Select Image", "x 10", "y -40", "save")
        assert near(image()[1], (4, 0, 0, 4, 10, -40)), image()
        run("open a", "menu Select Image", "menu Flip Horizontally", "save")
        assert near(image()[1], (-4, 0, 0, 4, 810, -40)), image()
        run("open a", "menu Select Image", "menu Rotate Left", "undo", "menu Flip Horizontally", "save")
        assert near(image()[1], (4, 0, 0, 4, 10, -40)), image()

        run("open b", "menu Select All", "menu Delete", "save")
        b = Font.open(folder / "f.ufo")["b"]
        assert len(b) == 0 and b.image.fileName == "P_age_1.png"
        run("open b", "menu Select Image", "menu Delete", "undo", "redo", "save")
        assert not Font.open(folder / "f.ufo")["b"].image.fileName
        run("open c", "menu Remove Image", "save")
        assert not Font.open(folder / "f.ufo")["c"].image.fileName

        def box(name):
            glyph = Font.open(folder / "f.ufo")[name]
            assert len(glyph) == 1 and len(glyph[0]) == 4, [[(p.x, p.y) for p in c] for c in glyph]
            points = [(p.x, p.y) for p in glyph[0]]
            area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))
            assert area > 0, "Outer contours run counterclockwise"
            return min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)
        run("open a", "trace", "save")
        # From the lower left, the box covers pixels 20 to 80 and 120 to 220.
        assert near(box("a"), (90, 440, 330, 840), 2), box("a")
        assert image()[0] == "P_age.png" and Font.open(folder / "f.ufo")["a"].width == 600
        run("open a", "menu Select All", "menu Delete", "menu Select Image", "menu Flip Horizontally", "trace", "save")
        assert near(box("a"), (490, 440, 730, 840), 2), box("a")
        run("open a", "menu Select All", "menu Delete", "menu Select Image", "menu Flip Horizontally", "menu Rotate Left", "trace", "save")
        assert near(box("a"), (30, 140, 430, 380), 2), box("a")

        run("open d", "size 800 800", "place Page.png", "view 0.5 100 500", "menu Remove Image", "snapshot off.png", "undo", "snapshot on.png")
        with Image.open(folder / "off.png") as off, Image.open(folder / "on.png") as on:
            off, on = off.convert("L"), on.convert("L")
            def tone(picture, x, y): return picture.getpixel((round((100 + x * .5) * 2), round((500 - y * .5) * 2)))
            for x, y, dark in ((200, 390, True), (100, 660, True), (300, 300, True), (400, 400, False), (200, 100, False), (60, 660, False), (200, 735, False)):
                assert (tone(off, x, y) - tone(on, x, y) > 60) == dark, (x, y, tone(off, x, y), tone(on, x, y))

        run("save-as g.ufo")
        assert (folder / "g.ufo/images/P_age.png").exists() and image(font="g.ufo") == image()

        f = Font.open(folder / "f.ufo")
        f["d"].image = Placed("gone.png", (2, 0, 0, 2, 5, 6), "1,0,0,1")
        f.save(folder / "h.ufo")
        run("open d", "advance 700", "menu Select Image", "snapshot gone.png", "save", font="h.ufo")
        d = Font.open(folder / "h.ufo")["d"]
        assert d.width == 700 and d.image == f["d"].image
        run("open d", "trace", wrong="missing", font="h.ufo")
        glif = next((folder / "h.ufo/glyphs").glob("d.glif"))
        for odd in ('<image fileName="../../s.txt"/>', '<image xOffset="5"/>', '<image fileName="a.png" xScale="wide"/>'):
            source = glif.read_text()
            a, b = source.index("<image"), source.index("/>", source.index("<image")) + 2
            glif.write_text(source[:a] + odd + source[b:])
            width = 701 if "701" not in source else 702
            run("open d", f"advance {width}", "save", font="h.ufo")
            assert odd in glif.read_text() and f'width="{width}"' in glif.read_text()

        run("open d", "place s.txt", wrong="could not be read")
        run("place Page.png", wrong="First open")
        run("export f.ttf")
        run("open d", "place Page.png", wrong="Only UFO", font="f.ttf")
    print("Images are placed, moved, traced and kept")


if __name__ == "__main__":
    main()
