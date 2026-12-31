"""Compile UFO fonts with OttoFont and compare the outlines and tables with the sources, using fontTools."""

import argparse
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from compare_gpu import image as pixels

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ["--with", "ufoLib2==0.18.1", "--with", "fonttools==4.60.1"]
MAKE = r"""
import sys, ufoLib2
from fontTools.ttLib import TTFont
from fontTools.pens.pointPen import SegmentToPointPen
source, target, count = TTFont(sys.argv[1]), sys.argv[2], int(sys.argv[3])
ufo = ufoLib2.Font()
info = ufo.info
info.familyName, info.styleName, info.unitsPerEm = "Čevapi 🍢", "Semi Bold", source["head"].unitsPerEm
info.ascender, info.descender, info.xHeight, info.capHeight = source["hhea"].ascent, source["hhea"].descent, 500, 733
info.openTypeHheaLineGap = source["hhea"].lineGap
info.openTypeOS2WeightClass, info.versionMajor, info.versionMinor, info.copyright = 600, 2, 7, "© Test"
glyphs, cmap = source.getGlyphSet(), source.getBestCmap()
back = {}
for code, name in cmap.items(): back.setdefault(name, []).append(code)
names = source.getGlyphOrder()
step = max(1, len(names) // count)
for name in [".notdef"] + [n for n in names[1::step]]:
    if name in ufo or name == names[0] != ".notdef": continue
    g = ufo.newGlyph(name)
    g.width, g.unicodes = glyphs[name].width if name in glyphs else 500, back.get(name, [])
    if name in glyphs: glyphs[name].draw(SegmentToPointPen(g.getPointPen()))
from ufoLib2.objects import Component
some = [g for g in ufo if len(g) > 0 and g.name != ".notdef"][:2]
for new, parts in (("zz.pair", [(some[0].name, (1, 0, 0, 1, 10, 20)), (some[1].name, (.5, 0, 0, .5, 300, -7))]),
                   ("zz.nested", [("zz.pair", (0, 1, -1, 0, 5, 5))]), ("zz.big", [(some[0].name, (3, 0, 0, 3, 0, 0))])):
    g = ufo.newGlyph(new); g.width = 900
    g.components = [Component(b, t) for b, t in parts]
mixed = ufo.newGlyph("zz.mixed"); mixed.width = 700; mixed.unicodes = [0x1F373]
pen = mixed.getPen(); pen.moveTo((0, 0)); pen.lineTo((0, 50)); pen.lineTo((50, 50)); pen.closePath()
mixed.components = [Component(some[0].name, (1, 0, 0, 1, 100, 0))]
ufo.save(target)
"""
CHECK = r"""
import io, sys, ufoLib2
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.basePen import BasePen
ufo, made = ufoLib2.Font.open(sys.argv[1]), TTFont(sys.argv[2], checkChecksums=2, lazy=False)
for tag in made.keys():
    if tag != "GlyphOrder": made[tag]
made.save(io.BytesIO())
class Flat(BasePen):
    # Dense samples of each segment.
    def __init__(self, glyphs): super().__init__(glyphs); self.points = []; self.contours = []
    def _moveTo(self, p): self.points = [p]; self.contours.append(self.points)
    def _lineTo(self, p):
        a = self._getCurrentPoint()
        self.points += [(a[0] + (p[0] - a[0]) * t / 24, a[1] + (p[1] - a[1]) * t / 24) for t in range(1, 25)]
    def _curveToOne(self, b, c, d):
        a = self._getCurrentPoint()
        for i in range(1, 49):
            t = i / 48; s = 1 - t
            self.points.append(tuple(s*s*s*a[k] + 3*s*s*t*b[k] + 3*s*t*t*c[k] + t*t*t*d[k] for k in (0, 1)))
def segments_distance(p, line):
    best = 1e9
    for a, b in zip(line, line[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]; n = dx * dx + dy * dy
        t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n)) if n else 0
        best = min(best, (p[0] - a[0] - t * dx) ** 2 + (p[1] - a[1] - t * dy) ** 2)
        if best < .01: break
    return best ** .5
glyphs, best = made.getGlyphSet(), made.getBestCmap()
order = made.getGlyphOrder()
wanted = [g.name for g in ufo if g.name != ".notdef"]
assert order == [".notdef"] + [n for n in ufo.glyphOrder + sorted(set(wanted) - set(ufo.glyphOrder)) if n != ".notdef"] or sorted(order) == sorted([".notdef"] + wanted), order[:9]
worst = 0
for i, glyph in enumerate(ufo):
    if glyph.name == ".notdef": continue
    assert made["hmtx"][glyph.name][0] == round(glyph.width)
    for code in glyph.unicodes: assert best[code] == glyph.name, hex(code)
    if i % 9 and not glyph.name.startswith("zz"): continue
    a, b = Flat(ufo), Flat(glyphs)
    glyph.draw(a); glyphs[glyph.name].draw(b)
    a = [c + c[:1] for c in a.contours if len(c) > 1]; b = [c + c[:1] for c in b.contours if len(c) > 1]
    assert len(a) == len(b), glyph.name
    for x, y in zip(a, b):
        for one, two in ((x, y), (y, x)):
            for p in one[::7]: worst = max(worst, segments_distance(p, two))
limit = .001 * ufo.info.unitsPerEm + 1.2
print(f"largest distance {worst:.2f} units, allowed {limit:.2f}")
assert worst <= limit
glyf = made["glyf"]
kinds = [glyf[n].isComposite() for n in ('zz.pair', 'zz.nested', 'zz.big', 'zz.mixed')]
assert kinds == [True, True, False, False], kinds
for name in order:
    old = [getattr(glyf[name], k, 0) for k in ("xMin", "yMin", "xMax", "yMax")]
    if glyf[name].numberOfContours == 0: continue
    glyf[name].recalcBounds(glyf)
    new = [getattr(glyf[name], k) for k in ("xMin", "yMin", "xMax", "yMax")]
    assert all(abs(p - q) <= 2 for p, q in zip(old, new)), (name, old, new)
fields = {k: getattr(made["maxp"], k) for k in ("maxPoints", "maxContours", "maxCompositePoints", "maxCompositeContours", "maxComponentElements", "maxComponentDepth")}
made["maxp"].recalc(made)
assert fields == {k: getattr(made["maxp"], k) for k in fields}, fields
names = {n.nameID: n.toUnicode() for n in made["name"].names}
assert names[16] == "Čevapi 🍢" and names[17] == "Semi Bold" and names[2] == "Regular" and names[0] == "© Test" and names[5] == "Version 2.007"
assert made["OS/2"].usWeightClass == 600 and made["OS/2"].sxHeight == 500 and made["hhea"].ascent == ufo.info.ascender and made["head"].unitsPerEm == ufo.info.unitsPerEm
assert best[0x1F373] == "zz.mixed"
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ottofont", type=Path, required=True)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--uv", default="uv")
    args = parser.parse_args()
    python = [args.uv, "run", "--no-project", *PACKAGES, "python", "-c"]
    fonts = ROOT / "tests/fonts"
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)

        def check(case):
            index, (font, count, sample) = case
            ufo, made, script = temp / f"{index}.ufo", temp / f"{index}.ttf", temp / f"{index}.txt"

            def run(command):
                result = subprocess.run(command, capture_output=True, text=True)
                assert result.returncode == 0, result.stderr[-3000:]
                return result.stdout

            run([*python, MAKE, font, ufo, str(count)])
            script.write_text(f"export {made}\n")
            run([args.ottofont, "script", script, ufo])
            report = f"{font.name}: {run([*python, CHECK, ufo, made])}"
            if sample:
                images = []
                for name in (font, made):
                    image = temp / f"{name.stem}.png"
                    run([args.otto, "render", sample, name, "--size", "64", "--features", "kern=0,liga=0", "--output", image])
                    images.append(pixels(image))
                one, two = images
                assert one[:2] == two[:2], (one[:2], two[:2])
                worst = max(abs(a - b) for a, b in zip(one[2], two[2]))
                report += f"largest pixel difference {worst}/255\n"
                assert worst <= 8, worst
            return report

        cases = ((fonts / "source-han/SourceHanSansSC-Regular.otf", 300, None), (fonts / "source-sans/SourceSans3-Regular.ttf", 9999, "Office \u0106evapi, 60 & 7"))
        with ThreadPoolExecutor(2) as pool:
            for report in pool.map(check, enumerate(cases)):
                print(report, end="")
    print("Compiled fonts: all checks passed")


if __name__ == "__main__":
    main()
