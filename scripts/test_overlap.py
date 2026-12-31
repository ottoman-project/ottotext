"""Combine contours in OttoFont, and compare the results with scanlines through the contours before.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 \\
    python scripts/test_overlap.py --ottofont build/release/ottofont
"""
import argparse
import math
import random
import subprocess
import tempfile
import time
from pathlib import Path

from fontTools.pens.basePen import decomposeQuadraticSegment
from fontTools.misc.bezierTools import splitCubicAtT
from fontTools.pens.pointPen import ReverseContourPointPen
from fontTools.pens.recordingPen import RecordingPen
from ufoLib2 import Font
from ufoLib2.objects import Glyph

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"
MENUS = {"Remove Overlap": lambda a, b: a or b, "Subtract": lambda a, b: a and not b, "Intersect": lambda a, b: a and b, "Exclude": lambda a, b: a != b}


def flat(contour):
    pen = RecordingPen()
    contour.draw(pen)
    out = []
    for verb, points in pen.value:
        if verb in ("moveTo", "lineTo"): out.append(points[0])
        elif verb == "curveTo":
            a, (b, c, d) = out[-1], points
            for k in range(1, 33):
                t = k / 32
                u = 1 - t
                out.append(tuple(u ** 3 * a[i] + 3 * u * u * t * b[i] + 3 * u * t * t * c[i] + t ** 3 * d[i] for i in (0, 1)))
        elif verb == "qCurveTo":
            if points[-1] is None:
                start = tuple((points[0][i] + points[-2][i]) / 2 for i in (0, 1))
                out.append(start)
                points = (*points[:-1], start)
            for b, c in decomposeQuadraticSegment(points):
                a = out[-1]
                for k in range(1, 25):
                    t = k / 24
                    out.append(tuple((1 - t) ** 2 * a[i] + 2 * (1 - t) * t * b[i] + t * t * c[i] for i in (0, 1)))
    return out


def edges(contours, side):
    out = []
    for c in contours:
        points = flat(c)
        out += [(a, b, side) for a, b in zip(points, points[1:] + points[:1]) if a[1] != b[1]]
    return out


def spans(lines, y, inside):
    at = sorted((a[0] + (y - a[1]) / (b[1] - a[1]) * (b[0] - a[0]), side, 1 if b[1] > a[1] else -1) for a, b, side in lines if (a[1] <= y) != (b[1] <= y))
    out, wind, start = [], [0, 0], None
    for x, side, way in at:
        wind[side] += way
        now = inside(wind)
        if now and start is None: start = x
        if not now and start is not None:
            out.append((start, x))
            start = None
    return out


def difference(one, two):
    marks = sorted([(x, i, s) for i, list_ in enumerate((one, two)) for a, b in list_ for x, s in ((a, 1), (b, -1))])
    total, state, last = 0, [0, 0], None
    for x, i, s in marks:
        if last is not None and (state[0] > 0) != (state[1] > 0): total += x - last
        state[i] += s
        last = x
    return total


def compare(before, second, after, how, way):
    """The area that differs, the area that is still covered twice, and the length of the outline."""
    old = [e for c, s in zip(before, second) for e in edges([c], int(s))]
    new = edges(after, 0)
    ys = [y for a, b, _ in old for y in (a[1], b[1])] or [0]
    low, high, off, twice = min(ys), max(ys), 0, 0
    step = max((high - low) / 90, .01)
    y = low + step * .4871
    while y < high:
        want = spans(old, y, lambda w: how(w[0] != 0, w[1] != 0))
        off += difference(want, spans(new, y, lambda w: w[0] != 0)) * step
        # Without overlap, everything is wound around once, and holes not at all.
        twice += difference(spans(new, y, lambda w: w[0] == way), spans(new, y, lambda w: w[0] != 0)) * step
        y += step
    return off, twice, sum(math.dist(a, b) for a, b, _ in new) + sum(math.dist(a, b) for a, b, _ in old)


def shape(pen, r, quadratic):
    grid = r.choice((1, 10, 50, 100))
    at = lambda: (r.randrange(0, 700 // grid) * grid, r.randrange(0, 700 // grid) * grid)
    kind = r.random()
    if kind < .3:
        (a, b), (w, h) = at(), at()
        points = [(a, b), (a + w + 50, b), (a + w + 50, b + h + 50), (a, b + h + 50)]
        pen.moveTo(points[0])
        for p in points[1:]: pen.lineTo(p)
    elif kind < .6:
        (x, y), s, t = at(), r.randrange(1, 6) * 50, r.randrange(1, 6) * 50
        k, m = round(s * .55), round(t * .55)
        pen.moveTo((x + s, y))
        if quadratic: pen.qCurveTo((x + s, y + t), (x - s, y + t), (x - s, y - t), (x + s, y - t), (x + s, y))
        else:
            pen.curveTo((x + s, y + m), (x + k, y + t), (x, y + t)); pen.curveTo((x - k, y + t), (x - s, y + m), (x - s, y))
            pen.curveTo((x - s, y - m), (x - k, y - t), (x, y - t)); pen.curveTo((x + k, y - t), (x + s, y - m), (x + s, y))
    else:
        pen.moveTo(at())
        for _ in range(r.randint(2, 5)):
            if r.random() < .5: pen.lineTo(at())
            elif quadratic: pen.qCurveTo(*[at() for _ in range(r.randint(2, 4))])
            else: pen.curveTo(at(), at(), at())
    pen.closePath()


def near_copy(g, r):
    old = g.contours[-1]
    copy = Glyph("x")
    old.drawPoints(ReverseContourPointPen(copy.getPointPen()) if r.random() < .5 else copy.getPointPen())
    dx, dy = r.choice(((0, 0), (0, 0), (1, 0), (0, 1), (1, 1), (50, 0)))
    for p in copy.contours[0]: p.x, p.y = p.x + dx, p.y + dy
    if r.random() < .5:
        half = Glyph("x")
        pen = half.getPen()
        split = RecordingPen()
        copy.contours[0].draw(split)
        at = None
        for verb, points in split.value:
            if verb == "curveTo":
                for one in splitCubicAtT(at, *points, r.choice((.3, .5))): pen.curveTo(*one[1:])
            else: getattr(pen, verb)(*points)
            if points: at = points[-1]
        copy = half
    g.appendContour(copy.contours[0])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    parser.add_argument("--glyphs", type=int, default=250)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--fonts", action="store_true", help="also remove the overlap in real fonts")
    parser.add_argument("--keep-going", action="store_true")
    args = parser.parse_args()
    binary = args.ottofont.resolve()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)

        def run(lines, *font):
            (folder / "s.txt").write_text("\n".join(lines) + "\n")
            done = subprocess.run([binary, "script", "s.txt", *font], cwd=folder, capture_output=True, text=True, timeout=250)
            assert done.returncode == 0, done.stderr

        def check(label, font, path, menu, op, limit, way):
            names = [g.name for g in font if len(g.contours) > (menu != "Remove Overlap")]
            start = time.time()
            made = f"{path.stem}-{menu.split()[0]}.ufo"
            run([x for n in names for x in (f"open {n}", f"menu {menu}")] + [f"save-as {made}"], path.name)
            took = time.time() - start
            result, bad, kept = Font.open(folder / made), [], 0
            for n in names:
                before = list(font[n].contours)
                off, twice, reach = compare(before, [menu != "Remove Overlap" and k > 0 for k in range(len(before))], result[n].contours, op, way)
                # Whole units move each point by up to half a unit.
                if off > .2 * reach + 5 or twice > .2 * reach + 5: bad.append((n, round(off), round(twice), round(reach)))
                kept += [[(p.x, p.y, p.type, p.smooth) for p in c] for c in before] == [[(p.x, p.y, p.type, p.smooth) for p in c] for c in result[n].contours]
            print(f"{label}, {menu}: {len(names)} glyphs, {len(bad)} differ, {kept} unchanged, {took:.1f} s", bad[:6])
            assert args.keep_going or len(bad) <= limit * len(names), (label, menu, bad[:20])
            return bad

        for quadratic in (False, True):
            r = random.Random(args.seed * 2 + quadratic)
            font = Font()
            for i in range(args.glyphs):
                g = font.newGlyph(f"g{i}")
                g.width = 1000
                for _ in range(r.randint(1 if i % 3 == 0 else 2, 4)):
                    if len(g.contours) and r.random() < .3: near_copy(g, r)
                    else: shape(g.getPen(), r, quadratic)
            path = folder / f"random{int(quadratic)}.ufo"
            font.save(path)
            for menu, op in MENUS.items(): check("quadratic" if quadratic else "cubic", font, path, menu, op, 0, 1 if quadratic else -1)
        if not args.fonts: return
        for name, count in (("source-sans/SourceSans3VF-Upright.otf", 700), ("source-sans/SourceSans3-It.ttf", 300), ("nastaliq/NotoNastaliqUrdu-Regular.ttf", 500), ("devanagari/NotoSansDevanagari[wdth,wght].ttf", 500)):
            path = folder / (Path(name).stem.split("[")[0] + ".ufo")
            run([f"save-as {path.name}"], FONTS / name)
            font = Font.open(path)
            for n in sorted(font.keys())[count:]: del font[n]
            quadratic = name.endswith("ttf")
            font.save(folder / f"some-{path.name}")
            check(path.stem, font, folder / f"some-{path.name}", "Remove Overlap", MENUS["Remove Overlap"], 0, 1 if quadratic else -1)


if __name__ == "__main__":
    main()
