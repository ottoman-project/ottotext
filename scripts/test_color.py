"""Check COLR version 0 layers, CPAL palettes and emoji font selection with predictable squares."""

import argparse
import json
import struct
import subprocess
import tempfile
from pathlib import Path

from compare_gpu import image
from font_fixtures import cov, layout, lookup, sfnt, u16, u32

ROOT = Path(__file__).resolve().parents[1]
SANS = ROOT / "tests/fonts/source-sans/SourceSans3-Regular.ttf"
NASKH = ROOT / "tests/fonts/NotoNaskhArabic-Regular.ttf"
DEVA = ROOT / "tests/fonts/devanagari/NotoSansDevanagari-Regular.ttf"
SMILE, HEART, LAPTOP = "\U0001f600", "\u2764", "\U0001f469\u200d\U0001f4bb"
RED, BLUE, GREEN = (255, 0, 0, 255), (0, 0, 255, 255), (0, 255, 0, 255)


def box(a, b):
    points = struct.pack(">hhhhhHH", 1, a, a, b, b, 3, 0) + bytes([1] * 4)
    points += struct.pack(">8h", a, b - a, 0, a - b, a, 0, b - a, 0)
    return points + bytes(len(points) % 2)


def glyphs():
    """Glyph 4 is a small square, 6 a large one. The other glyphs are empty."""
    small, large = box(200, 400), box(0, 600)
    a, b = len(small) // 2, (len(small) + len(large)) // 2
    # A glyph is drawn where its metrics say, so the small square needs its own left bearing.
    metrics = b"".join(u16(width, 200 if i == 4 else 0) for i, width in enumerate([600, 600, 500, 0, 0, 900, 700, 250]))
    return {"glyf": small + large, "loca": u16(0, 0, 0, 0, 0, a, a, b, b), "hmtx": metrics}


def colr(layers, version=0, count=None):
    bases, records = b"", b""
    for glyph, stack in sorted(layers.items()):
        bases += u16(glyph, len(records) // 4, len(stack))
        records += b"".join(u16(*layer) for layer in stack)
    header = 14 if version == 0 else 34
    table = u16(version, len(layers)) + u32(header, header + len(bases)) + u16(
        len(records) // 4 if count is None else count)
    return table + bytes(header - 14) + bases + records


def cpal(*palettes):
    colors = b"".join(bytes([b, g, r, a]) for p in palettes for r, g, b, a in p)
    n = len(palettes[0])
    return (u16(0, n, len(palettes), n * len(palettes)) + u32(12 + 2 * len(palettes))
            + u16(*(i * n for i in range(len(palettes)))) + colors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--inspect", type=Path)
    args = parser.parse_args()
    stack = [(6, 0), (4, 1)]
    parts = u16(1, 4) + u16(5, 3, 7, 2)
    ligature = u16(1, 8 + len(parts), 1, 8) + parts + cov(1)
    gsub = layout({"liga": [0]}, [lookup(4, ligature)]).replace(b"arab", b"DFLT", 1)
    mapping = [(32, 7), (0x200D, 7), (0x2764, 1), (0x1F469, 1), (0x1F4BB, 2), (0x1F600, 1)]
    palettes = cpal([RED, BLUE], [GREEN, (0, 0, 255, 128)])

    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)

        def font(name, **tables):
            path = temp / name
            path.write_bytes(sfnt(gsub, mapping=mapping, extra_tables={**glyphs(), **tables}))
            return path

        color = font("color.ttf", COLR=colr({1: stack, 2: [(4, 0xFFFF)], 5: [(6, 1)]}), CPAL=palettes)
        mono = temp / "mono.ttf"
        mono.write_bytes(sfnt(layout({}, []), mapping=[(c, 6) for c, _ in mapping if c > 0x200D],
                              extra_tables=glyphs()))

        def runs(text, *options, fonts=(mono, color)):
            data = json.loads(subprocess.check_output([args.otto, "layout", text, *options, *fonts]))
            return [r for line in data["lines"] for r in line["runs"]]

        def render(text, *options, fonts=(color,)):
            out = temp / "out.png"
            subprocess.run([args.otto, "render", text, *fonts, "--size", "100", "--width", "200",
                            *options, "--output", out], check=True)
            w, h, data = image(out)
            return lambda x, y: tuple(data[4 * (y * w + x):][:4])

        # Baseline 80 puts the large square at y 20..80 and the small one at y 40..60.
        at = render(SMILE)
        assert (at(10, 30), at(30, 50), at(59, 79), at(61, 50)) == (RED, BLUE, RED, (0, 0, 0, 0))
        at = render(SMILE, "--palette", "1")
        assert at(10, 30) == GREEN
        assert all(abs(a - b) <= 1 for a, b in zip(at(30, 50), (0, 127, 128, 255)))
        assert render(SMILE, "--palette", "9")(10, 30) == RED
        assert render("\U0001f4bb", "--color", "0a141eff")(30, 50) == (10, 20, 30, 255)
        # Synthetic bold leaves layers alone, and an outline surrounds the combined shape.
        assert render(SMILE, "--bold")(61, 50) == (0, 0, 0, 0)
        at = render(SMILE, "--outline", "3", "--outline-color", "00ff00")
        # The canvas grows by the three pixels of outline left of the origin.
        assert [at(x, 50) for x in (1, 10, 30, 42, 44, 64)] == [GREEN, RED, BLUE, BLUE, RED, GREEN]
        # Version 1 tables may carry version 0 records.
        later = font("later.ttf", COLR=colr({1: stack}, version=1), CPAL=palettes)
        assert render(SMILE, fonts=(later,))(30, 50) == BLUE
        out = temp / "shape.png"
        subprocess.run([args.shape, color, SMILE, "--script", "latn", "--png", out], check=True,
                       stdout=subprocess.DEVNULL)
        _, _, data = image(out)
        pixels = {tuple(data[i:i + 4]) for i in range(0, len(data), 4)}
        assert RED in pixels and BLUE in pixels

        # Emoji presentation prefers color. Text presentation and text-default characters do not.
        def faces(text, *options, fonts=(mono, color)):
            return [r["face"] for r in runs(text, *options, fonts=fonts)]

        assert faces(SMILE) == [1] and faces(HEART) == [0]
        assert faces(HEART + "\ufe0f") == [1] and faces(HEART + "\ufe0e") == [0]
        assert faces(HEART + "\ufe0e", fonts=(color, mono)) == [1]
        assert faces(SMILE, fonts=(mono,)) == [0] and faces(HEART + "\ufe0e", fonts=(color,)) == [0]
        assert not any(g["missing"] for g in runs(HEART + "\ufe0f")[0]["glyphs"])
        for options in ((), ("--letter-spacing", "4")):
            run, = runs(LAPTOP, *options)
            assert [g["g"] for g in run["glyphs"]] == [5]
        for text, base, options in ((f"हिन्दी {SMILE} में", DEVA, ("--lang", "hi")), (f"سلام {SMILE} سلام", NASKH, ())):
            found = runs(text, *options, fonts=(SANS, base, color))
            assert [r["face"] for r in found].count(2) == 1
            assert not any(g["missing"] for r in found for g in r["glyphs"])

        broken = {
            "layer range": dict(COLR=colr({1: stack}, count=1), CPAL=palettes),
            "layer glyph": dict(COLR=colr({1: [(8, 0)]}), CPAL=palettes),
            "palette entry": dict(COLR=colr({1: [(6, 2)]}), CPAL=palettes),
            "color record": dict(COLR=colr({1: stack}), CPAL=palettes[:12] + u16(3, 2) + palettes[16:]),
            "short COLR": dict(COLR=colr({1: stack})[:17], CPAL=palettes),
            "short CPAL": dict(COLR=colr({1: stack}), CPAL=palettes[:18]),
        }
        for name, tables in broken.items():
            result = subprocess.run([args.otto, "layout", SMILE, font("bad.ttf", **tables)], capture_output=True)
            assert result.returncode == 1 and b"invalid_font" in result.stderr, (name, result)

        if args.inspect:
            shots = []
            for backend in ("cpu", "metal"):
                shot = temp / (backend + ".png")
                subprocess.run([args.inspect, color, SANS, "--text", SMILE + "\U0001f4bb A", "--backend", backend,
                                "--snapshot", shot], check=True, stdout=subprocess.DEVNULL)
                shots.append(image(shot))
            assert shots[0][:2] == shots[1][:2]
            assert max(abs(a - b) for a, b in zip(shots[0][2], shots[1][2])) <= 1
            data = shots[1][2]
            assert {RED, BLUE} <= {tuple(data[i:i + 4]) for i in range(0, len(data), 4)}
    print("Layers, palettes, presentation, effects and malformed color tables matched")


if __name__ == "__main__":
    main()
