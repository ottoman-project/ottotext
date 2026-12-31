"""Check tab stops in wrapped, justified, right-to-left, vertical and shortened lines."""

import argparse
import json
import subprocess
from pathlib import Path

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"
NASKH = FONTS / "NotoNaskhArabic-Regular.ttf"
HAN = FONTS / "source-han/SourceHanSansTC-Regular.otf"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()

    def layout(source, *options):
        return json.loads(subprocess.check_output(
            [args.otto, "layout", source, SANS, NASKH, HAN, "--size", "20", *map(str, options)]))["lines"]

    def near(a, b):
        # Advances are whole font units, and justification rounds once more.
        return abs(a - b) < 0.05

    def places(line, axis="x"):
        out = {}
        for r in line["runs"]:
            scale = r.get("size", 20) / 1000
            size = sum(g["ax"] if axis == "x" else -g["ay"] for g in r["glyphs"]) * scale
            out[r["start"]] = (r[axis], r[axis] + size)
        return out

    # A space is 200 units in Source Sans, so the usual stops are 32 px apart at this size.
    space = layout(" ")[0]["advance"]
    default = 8 * space
    at = places(layout("a\tb\t\tc")[0])
    assert near(at[2][0], default) and near(at[5][0], 3 * default), at
    assert near(places(layout("\tb")[0])[1][0], default)

    at = places(layout("a\tbb\tc\td", "--tab-width", 50, "--tab-stops", "70,180")[0])
    assert [round(at[k][0], 2) for k in (2, 5, 7)] == [70, 180, 200], at
    # Text that ends on a stop, or just before it, moves to the next one.
    width = layout("abc")[0]["advance"]
    assert near(places(layout("abc\td", "--tab-stops", f"{width},150")[0])[4][0], 150)
    assert near(places(layout("abc\td", "--tab-stops", f"{width + space * .4},150")[0])[4][0], 150)
    assert near(places(layout("abc\td", "--tab-stops", f"{width + space * .6},150")[0])[4][0], width + space * .6)

    lines = layout("one\ttwo", "--width", 60, "--tab-width", 50)
    assert [(l["start"], l["end"]) for l in lines] == [(0, 4), (4, 7)], lines
    assert all(l["advance"] <= 60.01 for l in lines)

    rows = layout("Name\tCity\nAlexandra\tRome\nJo\tOslo", "--tab-stops", 140)
    assert all(near(max(x for x, _ in places(l).values()), 140) for l in rows)

    line = layout("سلام\tبسم", "--tab-width", 100)[0]
    at = places(line)
    second = at[len("سلام\t".encode())]
    assert near(max(end for _, end in at.values()) - second[1], 100), at

    line = layout("東\t京", "--writing-mode", "vertical-rl", "--height", 400, "--tab-width", 90, "--lang", "ja")[0]
    assert near(places(line, "y")[4][0], 90), line

    source = "ab cd\tone two three four five six seven eight nine ten"
    for breaks in ("greedy", "optimal", "balanced"):
        lines = layout(source, "--width", 260, "--tab-width", 100, "--justify", "full", "--line-breaks", breaks)
        assert len(lines) > 1
        assert near(places(lines[0])[6][0], 100) and near(lines[0]["advance"], 260), lines[0]
        assert near(places(lines[0])[0][1], layout("ab cd")[0]["advance"])

    for width in range(60, 240, 7):
        line = layout(source, "--width", width, "--tab-width", 50, "--max-lines", 1)[0]
        assert line["advance"] <= width + 0.01, (width, line)

    for bad in (("--tab-width", "0"), ("--tab-width", "nan"), ("--tab-stops", "50,40"), ("--tab-stops", "0"),
                ("--tab-stops", "10,"), ("--tab-stops", "x")):
        assert subprocess.run([args.otto, "layout", "a", SANS, *bad], capture_output=True).returncode == 2, bad
    print("tab stops checked")


if __name__ == "__main__":
    main()
