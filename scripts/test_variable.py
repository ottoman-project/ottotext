"""Export random families as variable fonts, and compare them in HarfBuzz with the masters at random places.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 --with uharfbuzz==0.53.0 --with numpy==2.3.5 \\
    python scripts/test_variable.py --ottofont build/release/ottofont
"""
import argparse
import copy
import random
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import uharfbuzz as hb
from fontTools.misc.vector import Vector
from fontTools.pens.basePen import BasePen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont
from fontTools.varLib.models import VariationModel, normalizeLocation

from test_masters import family, kern, numbers


class Lines(BasePen):
    def __init__(self):
        super().__init__(None)
        self.lines = []
    def _moveTo(self, p): self.start = self.at = p
    def _lineTo(self, p): self.lines.append((self.at, p)); self.at = p
    def _curveToOne(self, b, c, d):
        a = self.at
        for i in range(1, 61):
            t = i / 60; s = 1 - t
            self._lineTo(tuple(s ** 3 * a[k] + 3 * s * s * t * b[k] + 3 * s * t * t * c[k] + t ** 3 * d[k] for k in (0, 1)))
    def _closePath(self): self._lineTo(self.start)
    _endPath = _closePath


def far(points, lines):
    a, d = lines[:, 0], lines[:, 1] - lines[:, 0]
    size = np.maximum((d * d).sum(1), 1e-9)
    w = points[:, None] - a[None]
    t = np.clip((w * d).sum(2) / size, 0, 1)
    return np.linalg.norm(w - t[..., None] * d, axis=2).min(1).max()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    parser.add_argument("--families", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    binary = args.ottofont.resolve()
    outlines = values = 0
    worst = 0
    for seed in range(args.seed, args.seed + args.families):
        r = random.Random(seed)
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            d, places, main_at, fonts = family(folder, r)
            (folder / "s.txt").write_text("export-variable v.ttf\n")
            done = subprocess.run([binary, "script", "s.txt", "f.designspace"], cwd=folder, capture_output=True, text=True, timeout=60)
            assert done.returncode == 0 and done.stderr.strip() == "Exported", (seed, done.stderr)
            font = TTFont(folder / "v.ttf")
            for tag in font.keys():
                if tag != "GlyphOrder": font[tag]
            assert [(a.axisTag, a.minValue, a.defaultValue, a.maxValue) for a in font["fvar"].axes] == [(a.tag, a.minimum, a.default, a.maximum) for a in d.axes]
            assert [font["name"].getDebugName(a.axisNameID) for a in font["fvar"].axes] == [a.name for a in d.axes]
            named = font["fvar"].instances
            assert font["name"].getDebugName(named[0].subfamilyNameID) == "Middle"
            for a in d.axes: assert abs(named[0].coordinates[a.tag] - a.map_backward(places[-1][a.name])) < 1e-3
            order = font.getGlyphOrder()
            face = hb.Face((folder / "v.ttf").read_bytes())
            triple = {a.name: tuple(a.map_forward(v) for v in (a.minimum, a.default, a.maximum)) for a in d.axes}
            normal = lambda p: {k: v for k, v in normalizeLocation(p, triple).items() if v}
            # Fonts keep the places of masters in 14 bits too, which matters where two are very close.
            stored = lambda p: {k: round(v * 16384) / 16384 for k, v in normal(p).items()}
            axes = [a.name for a in d.axes]
            whole = VariationModel([stored(p) for p in places], axisOrder=axes)
            # Rounding once for each master that adds something, and a little for the 14 bits of a place.
            slack = 1.5 + .5 * len(places)
            spots = places + [{a.name: r.uniform(triple[a.name][0], triple[a.name][2]) for a in d.axes} for _ in range(4)]
            for p in spots:
                shaper = hb.Font(face)
                shaper.set_variations({a.tag: a.map_backward(p[a.name]) for a in d.axes})
                # Fonts store places in 14 bits, and a steep map of an axis enlarges that error.
                ideal, at = normal(p), {}
                for a, v in zip(d.axes, shaper.get_var_coords_normalized()):
                    curve = sorted(font["avar"].segments[a.tag].items()) if "avar" in font else [(-1, -1), (1, 1)]
                    steep = max((y - x[1]) / (k - x[0]) for x, (k, y) in zip(curve, curve[1:]))
                    assert abs(v - ideal.get(a.name, 0)) <= 2 * (steep + 1) / 16384, (seed, a.name, v, ideal)
                    if v: at[a.name] = v
                mix = lambda numbers_of: whole.interpolateFromMasters(at, [Vector(numbers_of(f)) for f in fonts])
                for n in fonts[main_at].keys():
                    own = [k for k, f in enumerate(fonts) if n in f]
                    model = VariationModel([stored(places[k]) for k in own], axisOrder=axes)
                    want = list(model.interpolateFromMasters(at, [Vector(numbers(fonts[k][n])) for k in own]))
                    index = order.index(n)
                    assert abs(shaper.get_glyph_h_advance(index) - max(0, want[0])) <= slack, (seed, n, p, shaper.get_glyph_h_advance(index), want[0])
                    values += 1
                    if n == "both": continue
                    g = fonts[main_at][n]
                    g = copy.deepcopy(g)
                    i = 1
                    for c in g.contours:
                        for q in c: q.x, q.y = want[i], want[i + 1]; i += 2
                    a, b = Lines(), Lines()
                    g.draw(a)
                    pen = RecordingPen()
                    shaper.draw_glyph_with_pen(index, pen)
                    pen.replay(b)
                    assert bool(a.lines) == bool(b.lines), (seed, n)
                    if not a.lines: continue
                    x, y = np.array(a.lines, float), np.array(b.lines, float)
                    off = max(far(x[:, 0], y), far(y[:, 0], x))
                    worst = max(worst, off)
                    # Curves may move by a thousandth of the em, and the test cuts them into short lines.
                    assert off < slack + 1.5, (seed, n, p, off)
                    outlines += 1

                def shape(text):
                    buffer = hb.Buffer()
                    buffer.add_str(text)
                    buffer.guess_segment_properties()
                    hb.shape(shaper, buffer)
                    return [order[i.codepoint] for i in buffer.glyph_infos], buffer.glyph_positions
                for a in "cdg":
                    for b in "efh":
                        names = [f"g{ord(c) - 97}" for c in a + b]
                        got = shape(a + b)[1][0].x_advance - shaper.get_glyph_h_advance(order.index(names[0]))
                        want = mix(lambda f: [kern(f, *names)])[0]
                        assert abs(got - want) <= slack, (seed, names, p, got, want)
                        values += 1
                for c in "cdefgh":
                    n = f"g{ord(c) - 97}"
                    found, place = shape(c + "\u0301")
                    assert found == [n, "acute"], found
                    spot = lambda f, g, a: next((x.x, x.y) for x in f[g].anchors if x.name == a)
                    want = mix(lambda f: Vector(spot(f, n, "top")) - Vector(spot(f, "acute", "_top")))
                    got = (place[1].x_offset + place[0].x_advance, place[1].y_offset)
                    assert all(abs(x - y) <= 2 * slack for x, y in zip(got, want)), (seed, n, p, got, want)
                    values += 2
                g = [Lines(), Lines()]
                for pen, n in zip(g, ("both", "g3")): shaper.draw_glyph_with_pen(order.index(n), pen)
                if g[1].lines:
                    want = mix(lambda f: f["both"].components[0].transformation[4:6])
                    move = np.array(g[0].lines[0][0]) - np.array(g[1].lines[0][0])
                    assert np.abs(move - np.array(list(want))).max() <= slack, (seed, "both", move, want)
    print(f"{args.families} families: {outlines} outlines, {values} advances, kerns and accents match, outlines within {worst:.2f} units")


if __name__ == "__main__":
    main()
