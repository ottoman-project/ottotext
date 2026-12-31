"""Import SVG drawings into OttoFont glyphs and export glyphs, and compare what is filled.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 python scripts/test_svg_shapes.py --ottofont build/release/ottofont
"""
import argparse
import math
import random
import shutil
import subprocess
import tempfile
from pathlib import Path

from fontTools.misc.transform import Transform
from fontTools.pens.recordingPen import RecordingPen
from fontTools.svgLib import SVGPath
from ufoLib2 import Font
from ufoLib2.objects import Component


def flat(glyph):
    lines = []
    for contour in glyph:
        pen = RecordingPen()
        contour.draw(pen)
        line, at = [], None
        for name, args in pen.value:
            if name in ("moveTo", "lineTo"): at = args[0]; line.append(at)
            elif name == "curveTo":
                a, (b, c, d) = at, args
                for i in range(1, 33):
                    t = i / 32; u = 1 - t
                    line.append(tuple(u**3 * a[k] + 3*u*u*t * b[k] + 3*u*t*t * c[k] + t**3 * d[k] for k in (0, 1)))
                at = d
        lines.append(line)
    return lines


def winding(lines, x, y):
    n = 0
    for line in lines:
        for (ax, ay), (bx, by) in zip(line, line[1:] + line[:1]):
            if (ay > y) != (by > y) and x < ax + (y - ay) / (by - ay) * (bx - ax): n += 1 if by > ay else -1
    return n


def random_shape(r):
    """An element, and a function that says how far a place is inside its fill and its stroke. Near 0 is too close to call."""
    kind = r.choice(["rect", "circle", "ellipse", "polygon", "line", "rings"])
    x, y, w, h = r.uniform(5, 60), r.uniform(5, 60), r.uniform(10, 35), r.uniform(10, 35)
    if kind == "rect": return f'<rect x="{x}" y="{y}" width="{w}" height="{h}"', lambda p, q: min(p - x, x + w - p, q - y, y + h - q), True
    if kind == "circle": return f'<circle cx="{x}" cy="{y}" r="{w / 2}"', lambda p, q: w / 2 - math.hypot(p - x, q - y), True
    if kind == "ellipse": return f'<ellipse cx="{x}" cy="{y}" rx="{w / 2}" ry="{h / 2}"', lambda p, q: (1 - math.hypot((p - x) / w * 2, (q - y) / h * 2)) * min(w, h) / 2, False
    if kind == "line":
        def away(p, q):
            t = max(0, min(1, ((p - x) * w + (q - y) * h) / (w * w + h * h)))
            return -math.hypot(p - x - t * w, q - y - t * h)
        return f'<line x1="{x}" y1="{y}" x2="{x + w}" y2="{y + h}"', away, True
    if kind == "polygon":
        return f'<polygon points="{x},{y} {x + w} {y}, {x},{y + h}"', lambda p, q: min(p - x, q - y, (1 - (p - x) / w - (q - y) / h) * w * h / math.hypot(w, h)), False
    a, b = w * .4, h * .3
    def ring(p, q):
        one = min(p - x, x + w - p, q - y, y + h - q)
        two = min(p - x - a, x + a + w - p, q - y - b, y + b + h - q)
        near = min(abs(one), abs(two))
        return near if (one > 0) != (two > 0) else -near
    return f'<path fill-rule="evenodd" d="M{x} {y}h{w}v{h}h{-w}z m{a} {b}h{w}v{h}h{-w}z"', ring, False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--count", type=int, default=80)
    args = parser.parse_args()
    binary = args.ottofont.resolve()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)

        def run(*lines, wrong=None):
            (folder / "s.txt").write_text("\n".join(lines) + "\n")
            done = subprocess.run([binary, "script", "s.txt", "f.ufo"], cwd=folder, capture_output=True, text=True, timeout=60)
            if wrong is None: assert done.returncode == 0, (lines, done.stderr)
            else: assert done.returncode != 0 and wrong in done.stderr, (wrong, done.stderr)

        def fresh(names):
            f = Font()
            f.info.familyName, f.info.styleName, f.info.unitsPerEm = "Drawn", "Regular", 1000
            f.info.ascender, f.info.descender, f.info.capHeight = 800, -200, 700
            for n in names: f.newGlyph(n)
            return f

        checked, inked = 0, 0
        names = [f"d{i}" for i in range(args.count)]
        fresh(names).save(folder / "f.ufo")
        pages, script = [], []
        for i, name in enumerate(names):
            r = random.Random(args.seed * 1000 + i)
            body, tests, style = [], [], []
            for k in range(r.randint(1, 4)):
                element, inside, strokes = random_shape(r)
                filled = r.random() < .8 and not element.startswith("<line")
                width = r.uniform(2, 6) if strokes and (not filled or r.random() < .3) else 0
                if not filled and not width: filled = True
                look = {"fill": "#123" if filled else "none", "stroke": "red" if width else "none", "stroke-width": width, "stroke-linecap": "round", "stroke-linejoin": "round"}
                turn, dx, dy, size = r.uniform(-40, 40), r.uniform(-10, 10), r.uniform(-10, 10), r.uniform(.6, 1.3)
                place = Transform().translate(dx, dy).rotate(math.radians(turn)).scale(size)
                how = r.randint(0, 3)
                words = "".join(f' {a}="{b}"' for a, b in look.items())
                if how == 1: words = ' style="' + ";".join(f"{a}: {b}" for a, b in look.items()) + '" fill="none"'
                if how == 2: style.append(f".c{k}{{" + ";".join(f"{a}:{b}" for a, b in look.items()) + "}"); words = f' class="x c{k}"'
                move = f' transform="translate({dx} {dy}) rotate({turn}) scale({size})"'
                if how == 3: body.append(f'<defs>{element}{words} id="u{k}"/></defs><g{move}><use href="#u{k}"/></g>')
                elif r.random() < .5: body.append(f"<g{move}>{element}{words}/></g>")
                else: body.append(f"{element}{words}{move}/>")
                tests.append((place.inverse(), inside, filled, width, size))
            w, h, ox, oy = r.choice([100, 120]), 100, r.choice([0, -10]), r.choice([0, 7])
            page = f'<?xml version="1.0"?>\n<!-- <rect/> --><svg xmlns="http://www.w3.org/2000/svg" width="2in" viewBox="{ox} {oy} {w} {h}"><style>{" ".join(style)}</style><rect width="9" height="9" display="none"/>{"".join(body)}</svg>'
            (folder / f"{name}.svg").write_text(page)
            pages.append((tests, w, ox, oy))
            script += [f"open {name}", f"import-svg {name}.svg"]
        run(*script, "save")
        f = Font.open(folder / "f.ufo")
        for i, name in enumerate(names):
            tests, w, ox, oy = pages[i]
            assert f[name].width == w * 10, name
            lines = flat(f[name])
            r = random.Random(i)
            for _ in range(250):
                x, y = r.uniform(-5, 105), r.uniform(-5, 105)
                want, sure = False, True
                for back, inside, filled, width, size in tests:
                    d = inside(*back.transformPoint((x, y)))
                    # Two thousandths of the page leave room for rounding and for circles made of curves.
                    slack = .25 / size
                    here = (filled and d > 0) or (width and abs(d) < width / 2)
                    edges = ([abs(d)] if filled else []) + ([abs(abs(d) - width / 2)] if width else [])
                    if min(edges) < slack and not (width and filled and -width / 2 + slack < d): sure = False
                    # Outside a corner the distance to a box is not that of its nearest side.
                    if width and d < 0 and -d < width * 1.5 and "line" not in str(inside): sure = sure and here is False and -d > width
                    want = want or bool(here)
                if not sure: continue
                checked += 1
                inked += want
                assert (winding(lines, (x - ox) * 10, 800 - (y - oy) * 10) != 0) == want, (name, x, y, want)

        f = fresh(["a", "b", "c", "q", "e"])
        r = random.Random(5)
        for n in ("a", "b"):
            pen = f[n].getPen()
            f[n].width = r.randint(300, 900)
            for _ in range(3):
                x, y = r.randint(0, 500), r.randint(-100, 500)
                pen.moveTo((x, y)); pen.lineTo((x + 80, y)); pen.curveTo((x + 90, y + 5), (x + 95, y + 40), (x + 95, y + 60)); pen.lineTo((x + 10, y + 90)); pen.curveTo((x + 3, y + 70), (x - 9, y + 20), (x, y)); pen.closePath()
        f["b"].components.append(Component("a", (1, 0, 0, 1, 30, 40)))
        pen = f["q"].getPen()
        pen.moveTo((0, 0)); pen.lineTo((100, 0)); pen.qCurveTo((150, 60), (90, 120), (0, 100)); pen.closePath()
        f["q"].width = 200
        shutil.rmtree(folder / "f.ufo")
        f.save(folder / "f.ufo")
        run("open b", "export-svg b.svg", "open c", "import-svg b.svg", "open q", "export-svg q.svg", "open e", "import-svg q.svg", "save")
        g = Font.open(folder / "f.ufo")
        points = lambda contours: [[(p.x, p.y, p.type) for p in c] for c in contours]
        moved = [[(p.x + 30, p.y + 40, p.type) for p in c] for c in f["a"]]
        assert g["c"].width == g["b"].width and points(g["c"]) == points(f["b"]) + moved, (points(g["c"]), points(f["b"]) + moved)
        pen = RecordingPen()
        SVGPath(folder / "b.svg").draw(pen)
        assert sum(n == "closePath" for n, _ in pen.value) == 6
        a = flat(g["e"])
        assert g["e"].width == 200 and winding(a, 90, 60) != 0 and winding(a, 140, 60) == 0 and winding(a, 118, 60) != 0

        put = lambda s: (folder / "x.svg").write_text(s)
        put('<svg><rect x="50" y="50" width="20" height="40"/><text>no</text></svg>')
        run("open e", "menu Select All", "menu Delete", "import-svg x.svg", "save")
        e = Font.open(folder / "f.ufo")["e"]
        assert sorted((p.x, p.y) for c in e for p in c) == [(0, 0), (0, 700), (350, 0), (350, 700)]
        for text, wrong in (("hello", "not an SVG"), ("<svg><text>x</text></svg>", "no shapes"), ('<svg viewBox="0 0 9 9"><g id="a"><use href="#a"/><use href="#a"/></g></svg>', "too large"), ("<svg><path d='M0 0L1e300 5L0 9z'/></svg>", "no shapes")):
            put(text)
            run("open e", "import-svg x.svg", wrong=wrong)
        run("import-svg x.svg", wrong="First open")
    print(f"{args.count} drawings: {inked} filled and {checked - inked} empty ones compared")


if __name__ == "__main__":
    main()
