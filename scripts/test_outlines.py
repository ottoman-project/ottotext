"""Clean up the outlines of real fonts with OttoFont, and check the results with fontTools.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 \\
    python scripts/test_outlines.py --ottofont build/release/ottofont
"""
import argparse
import random
import subprocess
import tempfile
from pathlib import Path

from fontTools.pens.areaPen import AreaPen
from fontTools.pens.boundsPen import BoundsPen
from ufoLib2 import Font

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"


def area(contour):
    pen = AreaPen()
    contour.draw(pen)
    return pen.value


def bounds(contour):
    pen = BoundsPen(None)
    contour.draw(pen)
    return pen.bounds


def length(contour):
    left, bottom, right, top = bounds(contour)
    return 2 * (right - left + top - bottom)


def places(contour): return [(p.x, p.y, p.type, p.smooth) for p in contour]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    binary = parser.parse_args().ottofont.resolve()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)

        def run(lines, font):
            (folder / "s.txt").write_text("\n".join(lines) + "\n")
            done = subprocess.run([binary, "script", "s.txt", font], cwd=folder, capture_output=True, text=True, timeout=100)
            assert done.returncode == 0, done.stderr

        for case, path in enumerate(("source-sans/SourceSans3VF-Upright.otf", "source-sans/SourceSans3-It.ttf", "nastaliq/NotoNastaliqUrdu-Regular.ttf")):
            r = random.Random(case)
            path = FONTS / path
            run([f"save-as {case}f.ufo"], path)
            font = Font.open(folder / f"{case}f.ufo")
            # Overlapping contours have no depth to go by.
            names = [g.name for g in font if len(g.contours) and all(abs(area(c)) > 50 for c in g.contours)]
            names = r.sample(names, min(250, len(names)))
            right, turned = {}, 0
            for name in names:
                g = font[name]
                right[name] = [area(c) > 0 for c in g.contours]
                for c in g.contours:
                    if r.random() < .5:
                        # Not all of a glyph of plain lines can tell which way the font runs, so some stay.
                        turned += 1
                        c.points[:] = reversed_points(c)
            font.save(folder / f"{case}g.ufo")

            def after(command):
                lines = [x for name in names for x in (f"open {name}", f"menu {command}")]
                run([*lines, f"save-as {case}{command.split()[0]}.ufo"], f"{case}g.ufo")
                return Font.open(folder / f"{case}{command.split()[0]}.ufo")

            fixed, more, even, tidy, smooth = (after(c) for c in ("Correct Directions", "Add Points at Extremes", "Balance Handles", "Tidy Up", "Harmonize"))
            wrong = added = changed = 0
            for name in names:
                old = font[name]
                got = [area(c) > 0 for c in fixed[name].contours]
                # One direction for the whole font is as good as the other.
                if got != right[name] and got != [not v for v in right[name]]: wrong += 1
                assert [sorted(p[:2] for p in places(c)) for c in fixed[name]] == [sorted(p[:2] for p in places(c)) for c in old]
                assert [places(c) for c in tidy[name]] == [places(c) for c in old] or len(tidy[name].contours) <= len(old.contours)
                for a, b in zip(old, more[name], strict=True):
                    slack = length(a) + 1
                    assert abs(area(a) - area(b)) <= slack and all(abs(p - q) <= 1 for p, q in zip(bounds(a), bounds(b))), (name, area(a), area(b))
                    assert (b[0].x, b[0].y) == (a[0].x, a[0].y) or a[0].type is None or b[0].type is None, name
                    on = [(p.x, p.y) for p in b if p.type]
                    if on:
                        left, bottom, right_side, top = bounds(b)
                        reach = (min(x for x, _ in on), min(y for _, y in on), max(x for x, _ in on), max(y for _, y in on))
                        assert all(abs(p - q) <= 1.5 for p, q in zip(reach, (left, bottom, right_side, top))), (name, reach, bounds(b))
                    added += len(b) - len(a)
                for a, b, c in zip(old, even[name], smooth[name], strict=True):
                    assert len(a) == len(b) == len(c) and [p.type for p in a] == [p.type for p in b] == [p.type for p in c]
                    assert all(p.type is None or (p.x, p.y) == (q.x, q.y) for p, q in zip(a, b)), name
                    assert all((p.type == "curve" and p.smooth) or (p.x, p.y) == (q.x, q.y) for p, q in zip(a, c)), name
                    changed += places(a) != places(b) or places(a) != places(c)
            print(f"{path.name}: {len(names)} glyphs, {turned} contours turned, {wrong} glyphs with other directions, {added} points added, {changed} contours evened out")
            assert turned > 100 and (changed > 100 or path.suffix == ".ttf") and wrong <= len(names) // 50 and added > 0


def reversed_points(contour):
    from fontTools.pens.pointPen import ReverseContourPointPen
    from ufoLib2.objects import Glyph
    g = Glyph("x")
    contour.drawPoints(ReverseContourPointPen(g.getPointPen()))
    return g.contours[0].points


if __name__ == "__main__":
    main()
