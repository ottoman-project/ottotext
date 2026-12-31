"""Open random families in OttoFont, and compare what lies between their masters with the variation model of fontTools.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 python scripts/test_masters.py --ottofont build/release/ottofont
"""
import argparse
import random
import subprocess
import tempfile
from pathlib import Path

from fontTools.designspaceLib import AxisDescriptor, DesignSpaceDocument, SourceDescriptor
from fontTools.varLib.models import VariationModel, normalizeLocation
from fontTools.misc.vector import Vector
from ufoLib2 import Font


def draw(glyph, shapes, move):
    pen = glyph.getPen()
    for kind, points in shapes:
        points = [move(*p) for p in points]
        pen.moveTo(points[0])
        if kind == "cubic":
            pen.curveTo(*points[1:4])
            pen.lineTo(points[4])
        elif kind == "quadratic":
            pen.qCurveTo(*points[1:4])
            pen.lineTo(points[4])
        else:
            for p in points[1:]:
                pen.lineTo(p)
        pen.closePath() if kind != "open" else pen.endPath()


def family(folder, r):
    d = DesignSpaceDocument()
    for name, tag in [("Weight", "wght"), ("Width", "wdth"), ("Optical", "opsz")][:r.randint(1, 3)]:
        low, usual, high = sorted(r.sample(range(0, 1000), 3))
        if r.random() < .3: usual = r.choice([low, high])
        a = AxisDescriptor(name=name, tag=tag, minimum=low, default=usual, maximum=high)
        if r.random() < .5:
            values = sorted({low, usual, high, r.randint(low, high)})
            a.map = list(zip(values, sorted(r.sample(range(0, 500), len(values)))))
        d.addAxis(a)
    usual = {a.name: a.map_forward(a.default) for a in d.axes}
    places = [usual]
    wanted = r.randint(2, 6)
    while len(places) < wanted:
        p = {a.name: r.choice([usual[a.name], a.map_forward(a.minimum), a.map_forward(a.maximum), r.uniform(a.map_forward(a.minimum), a.map_forward(a.maximum)) // 1]) for a in d.axes}
        if p not in places: places.append(p)
    r.shuffle(places)
    main = places.index(usual)
    at = lambda: (r.randint(-100, 900), r.randint(-200, 800))
    names = [f"g{i}" for i in range(8)]
    shapes = {n: [(r.choice(["cubic", "quadratic", "line", "open"]), [at() for _ in range(5)]) for _ in range(r.randint(0, 3))] for n in names}
    missing = {n for n in names[:2]}
    sides = [(a, b) for a in ["g2", "g3", "public.kern1.A"] for b in ["g4", "g5", "public.kern2.B"]]
    fonts = []
    for i, p in enumerate(places):
        f = Font()
        f.info.unitsPerEm = 1000
        f.info.ascender, f.info.descender, f.info.xHeight, f.info.capHeight = r.randint(700, 900), -r.randint(100, 300), r.randint(400, 500), r.randint(600, 700)
        order = names[:]
        if i != main: r.shuffle(order)
        for n in order:
            if n in missing and i != main and r.random() < .5: continue
            g = f.newGlyph(n)
            g.width = r.randint(200, 1000)
            sx, sy, dx, dy = r.uniform(.5, 1.5), r.uniform(.5, 1.5), r.randint(-50, 50), r.randint(-50, 50)
            draw(g, shapes[n], lambda x, y: (round(x * sx + dx), round(y * sy + dy)))
            g.appendAnchor({"name": "top", "x": r.randint(0, 500), "y": r.randint(0, 800)})
        for k, n in enumerate(names):
            if n in f: f[n].unicodes = [0x61 + k]
        g = f.newGlyph("acute")
        g.unicodes = [0x301]
        g.width = 0
        draw(g, [("line", [(0, 500), (50, 500), (50, 600), (0, 600), (0, 550)])], lambda x, y: (x, y))
        g.appendAnchor({"name": "_top", "x": r.randint(0, 100), "y": r.randint(400, 600)})
        g = f.newGlyph("both")
        g.unicodes = [0x69]
        g.getPen().addComponent("g3", (1, 0, 0, 1, r.randint(0, 300), r.randint(0, 300)))
        f.groups["public.kern1.A"], f.groups["public.kern2.B"] = ["g2", "g6"], ["g4", "g7"]
        for pair in sides:
            if r.random() < .6: f.kerning[pair] = r.randint(-90, 90)
        f.save(folder / f"m{i}.ufo", overwrite=True)
        fonts.append(f)
        d.addSource(SourceDescriptor(filename=f"m{i}.ufo", name=f"m{i}", styleName=f"Master {i}", location=p))
    d.addInstanceDescriptor(styleName="Middle", name="middle", location=places[-1])
    d.write(folder / "f.designspace")
    return d, places, main, fonts


def kern(font, a, b):
    group = lambda s, start: next((k for k, v in font.groups.items() if k.startswith(start) and s in v), s)
    ga, gb = group(a, "public.kern1"), group(b, "public.kern2")
    for pair in ((a, b), (a, gb), (ga, b), (ga, gb)):
        if pair in font.kerning: return font.kerning[pair]
    return 0


def numbers(g):
    out = [g.width]
    for c in g.contours: out += [v for p in c for v in (p.x, p.y)]
    for c in g.components: out += list(c.transformation)
    for a in g.anchors: out += [a.x, a.y]
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    parser.add_argument("--families", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    binary = args.ottofont.resolve()
    checked = 0

    def run(folder, lines, fails=False):
        (folder / "s.txt").write_text("\n".join(lines) + "\n")
        done = subprocess.run([binary, "script", "s.txt", "f.designspace"], cwd=folder, capture_output=True, text=True, timeout=60)
        assert (done.returncode != 0) == fails, (folder, lines, done.stderr)
        return done.stderr

    for seed in range(args.seed, args.seed + args.families):
        r = random.Random(seed)
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            d, places, main_at, fonts = family(folder, r)
            triple = {a.name: tuple(a.map_forward(v) for v in (a.minimum, a.default, a.maximum)) for a in d.axes}
            normal = lambda p: {k: v for k, v in normalizeLocation(p, triple).items() if v}
            spots = []
            for _ in range(3):
                p = {a.name: round(r.uniform(triple[a.name][0], triple[a.name][2]), 2) for a in d.axes}
                if p not in places: spots.append(p)
            lines = []
            for i, p in enumerate(spots):
                lines += ["location " + " ".join(str(p[a.name]) for a in d.axes), f"save-as at{i}.ufo"]
            before = {f: f.read_bytes() for f in folder.rglob("*.*") if f.is_file()}
            run(folder, lines)
            assert all(f.read_bytes() == b for f, b in before.items()), "A preview changed the masters"
            for i, p in enumerate(spots):
                made = Font.open(folder / f"at{i}.ufo")
                assert set(made.keys()) == set(fonts[main_at].keys())
                for n in made.keys():
                    own = [k for k, f in enumerate(fonts) if n in f]
                    model = VariationModel([normal(places[k]) for k in own], axisOrder=[a.name for a in d.axes])
                    want = model.interpolateFromMasters(normal(p), [Vector(numbers(fonts[k][n])) for k in own])
                    got = numbers(made[n])
                    assert len(got) == len(want) and all(abs(a - b) < 1e-6 for a, b in zip(got, want)), (seed, n, p, got, list(want))
                    checked += len(got)
                model = VariationModel([normal(q) for q in places], axisOrder=[a.name for a in d.axes])
                for a in ("g2", "g3", "g6"):
                    for b in ("g4", "g5", "g7"):
                        want = model.interpolateFromMasters(normal(p), [kern(f, a, b) for f in fonts])
                        assert abs(kern(made, a, b) - want) < 1e-6, (seed, a, b, kern(made, a, b), want)
            second = (main_at + 1) % len(places)
            for f in folder.glob("at*.ufo"):
                for x in sorted(f.rglob("*"), reverse=True): x.unlink() if x.is_file() else x.rmdir()
                f.rmdir()
            where = lambda k: "location " + " ".join(str(places[k][a.name]) for a in d.axes)
            run(folder, ["width g3 111", "menu Next Master", "width g3 222", where(main_at), "undo", "redo", "save"])
            for k in range(len(places)):
                want = 111 if k == main_at else 222 if k == second else fonts[k]["g3"].width
                assert Font.open(folder / f"m{k}.ufo")["g3"].width == want, (seed, k)
            changed = [f for f, b in before.items() if f.read_bytes() != b]
            assert len(changed) == 2, changed
            a = d.axes[0]
            near = a.map_backward(places[main_at][a.name]) + .001 * (a.maximum - a.minimum)
            if all(p[a.name] == places[main_at][a.name] or abs(a.map_backward(p[a.name]) - near) > .01 * (a.maximum - a.minimum) for p in places):
                run(folder, [f"slide 0 {min(a.maximum, near)}", "open g3", "advance 333", "save"])
                assert Font.open(folder / f"m{main_at}.ufo")["g3"].width == 333, seed
            run(folder, ["location " + " ".join(str(v) for v in spots[0].values()), "open g3", "advance 5"], fails=True) if spots else None
            others = [k for k in range(len(places)) if k != second and k != main_at] + [main_at]
            if len(others) > 1:
                run(folder, [where(second), "open g3", "menu Reinterpolate", "save"])
                now = [Font.open(folder / f"m{k}.ufo") for k in range(len(places))]
                model = VariationModel([normal(places[k]) for k in others], axisOrder=[a.name for a in d.axes])
                want = [model.interpolateFromMasters(normal(places[second]), list(v)) for v in zip(*[numbers(now[k]["g3"]) for k in others])]
                assert all(abs(a - b) <= .5001 for a, b in zip(numbers(now[second]["g3"]), want)), (seed, "reinterpolate")
    print(f"{args.families} families, {checked} values between masters match")


if __name__ == "__main__":
    main()
