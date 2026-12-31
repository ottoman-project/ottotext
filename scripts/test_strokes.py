"""Expand strokes, change weights and round corners in OttoFont, and compare the results with distances to the original outline.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 --with numpy==2.3.5 \\
    python scripts/test_strokes.py --ottofont build/release/ottofont
"""
import argparse
import math
import random
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from fontTools.pens.areaPen import AreaPen
from ufoLib2 import Font

import test_overlap as overlap

FONTS = overlap.FONTS


def segments(contours, closed=True):
    out = []
    for c in contours:
        points = overlap.flat(c)
        around = closed and not c.open
        out += list(zip(points, points[1:] + points[:1] if around else points[1:]))
    return np.array(out, float).reshape(-1, 2, 2)


def distance(points, lines):
    a, d = lines[:, 0], lines[:, 1] - lines[:, 0]
    size = np.maximum((d * d).sum(1), 1e-12)
    best = np.full(len(points), np.inf)
    for i in range(0, len(lines), 64):
        w = points[:, None] - a[None, i:i + 64]
        t = np.clip((w * d[i:i + 64]).sum(2) / size[i:i + 64], 0, 1)
        best = np.minimum(best, np.linalg.norm(w - t[..., None] * d[i:i + 64], axis=2).min(1))
    return best


def winding(points, contours):
    total = np.zeros(len(points), int)
    x, y = points[:, 0], points[:, 1]
    for (ax, ay), (bx, by) in segments(contours):
        if ay == by: continue
        hit = ((ay <= y) != (by <= y)) & (ax + (y - ay) / (by - ay) * (bx - ax) > x)
        total += np.where(hit, 1 if by > ay else -1, 0)
    return total


def grid(contours, margin, r):
    points = segments(contours).reshape(-1, 2)
    low, high = points.min(0) - margin, points.max(0) + margin
    n = 45
    at = np.stack(np.meshgrid(np.linspace(low[0], high[0], n), np.linspace(low[1], high[1], n)), -1).reshape(-1, 2)
    return at + np.array([r.random(), r.random()]) + .013


def skeleton(font, i, r, quadratic):
    g = font.newGlyph(f"s{i}")
    g.width = 1000
    for _ in range(r.randint(1, 2)):
        pen = g.getPen()
        at = lambda: (r.randrange(0, 70) * 10, r.randrange(0, 70) * 10)
        pen.moveTo(at())
        for _ in range(r.randint(1, 4)):
            kind = r.random()
            if kind < .4: pen.lineTo(at())
            elif quadratic: pen.qCurveTo(at(), at())
            else: pen.curveTo(at(), at(), at())
        if r.random() < .4: pen.closePath()
        else: pen.endPath()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--glyphs", type=int, default=120)
    args = parser.parse_args()
    binary = args.ottofont.resolve()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)

        def run(lines, *font):
            (folder / "s.txt").write_text("\n".join(lines) + "\n")
            done = subprocess.run([binary, "script", "s.txt", *font], cwd=folder, capture_output=True, text=True, timeout=250)
            assert done.returncode == 0, done.stderr

        def check(label, font, field, value, judge):
            names = [n for n in font.keys() if len(font[n].contours)]
            font.save(folder / f"{label}.ufo", overwrite=True)
            run([x for n in names for x in (f"open {n}", f"{field} {value}")] + [f"save-as {label}-{field}{value}.ufo"], f"{label}.ufo")
            made, bad, points = Font.open(folder / f"{label}-{field}{value}.ufo"), [], 0
            for n in names:
                r = random.Random(n)
                before, after = list(font[n].contours), list(made[n].contours)
                at = grid(before, abs(value) + 10 if field != "corners" else 5, r)
                wrong = judge(at, before, after)
                points += len(at)
                if wrong > 0: bad.append((n, int(wrong)))
            print(f"{label}, {field} {value}: {len(names)} glyphs, {points} places, {len(bad)} glyphs differ", bad[:8])
            return bad

        def stroke(width):
            def judge(at, before, after):
                far, wind = distance(at, segments(before)), winding(at, after)
                # A unit of slack for rounding, and what is inside is wound around once.
                return ((far < width / 2 - 1) & (np.abs(wind) != 1)).sum() + ((far > width / 2 + 1) & (wind != 0)).sum()
            return judge

        def offset(by):
            def judge(at, before, after):
                far, was, now = distance(at, segments(before)), winding(at, before) != 0, winding(at, after)
                if by > 0: return ((was | (far < by - 1)) & (now == 0)).sum() + (~was & (far > by * 4.1 + 1) & (now != 0)).sum() + (np.abs(now) > 1).sum()
                return ((~was | (far < -by - 1)) & (now != 0)).sum() + (was & (far > -by * 4.1 + 1) & (now == 0)).sum() + (np.abs(now) > 1).sum()
            return judge

        def corners(radius):
            def judge(at, before, after):
                far, was, now = distance(at, segments(before)), winding(at, before), winding(at, after)
                square = AreaPen()
                after[-1].draw(square)
                assert abs(abs(square.value) - 200 ** 2 + (4 - math.pi) * radius ** 2) < 40, square.value
                return ((far > radius * 3) & (was != now)).sum()
            return judge

        r = random.Random(args.seed)
        failed = []
        for quadratic in (False, True):
            font = Font()
            for i in range(args.glyphs): skeleton(font, i, r, quadratic)
            for width in (20, 81): failed += check("quadratic" if quadratic else "cubic", font, "stroke", width, stroke(width))
        for name, count in (("source-sans/SourceSans3VF-Upright.otf", 90), ("nastaliq/NotoNastaliqUrdu-Regular.ttf", 90)):
            label = Path(name).stem
            run([f"save-as {label}-all.ufo"], FONTS / name)
            font = Font.open(folder / f"{label}-all.ufo")
            names = sorted(n for n in font.keys() if len(font[n].contours))
            keep = set(random.Random(args.seed).sample(names, count))
            for n in list(font.keys()):
                if n not in keep: del font[n]
            for by in (12, -12): failed += check(label, font, "offset", by, offset(by))
            failed += check(label, font, "stroke", 30, stroke(30))
            for g in font:
                pen = g.getPen()
                pen.moveTo((3000, 0)); pen.lineTo((3200, 0)); pen.lineTo((3200, 200)); pen.lineTo((3000, 200)); pen.closePath()
            failed += check(label, font, "corners", 15, corners(15))
        assert not failed, len(failed)


if __name__ == "__main__":
    main()
