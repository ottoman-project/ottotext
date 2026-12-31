"""Check emphasis marks and upright numbers in columns."""

import argparse
import json
import subprocess
from pathlib import Path

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"
HAN = FONTS / "source-han/SourceHanSansTC-Regular.otf"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()

    def layout(source, *options, fonts=(HAN,)):
        return json.loads(subprocess.check_output(
            [args.otto, "layout", source, *fonts, "--size", "40", "--lang", "ja", *map(str, options)]))["lines"]

    def column(source, *options, **more):
        return layout(source, "--writing-mode", "vertical-rl", "--height", 700, *options, **more)

    def near(a, b, slack=0.06):
        return abs(a - b) < slack

    def marks(lines):
        return {r["ruby"][0]: r for line in lines for r in line["runs"] if "ruby" in r}

    # Letters and digits carry marks. Spaces and punctuation do not, except for signs such as % and &.
    source = "重要、点 50%＆（々）ーa."
    want = [i for i, c in enumerate(source) if c in "重要点50%＆々ーa"]
    offsets = [len(source[:i].encode()) for i in want]
    lines = layout(source, "--emphasis", "dot")
    assert sorted(marks(lines)) == offsets, marks(lines)
    plain = layout(source)
    text = [r for r in lines[0]["runs"] if "ruby" not in r]
    assert [(r["x"], r["start"]) for r in text] == [(r["x"], r["start"]) for r in plain[0]["runs"]]
    assert lines[0]["advance"] == plain[0]["advance"]
    first = marks(lines)[0]
    assert first["size"] == 20 and near(first["x"] + first["glyphs"][0]["ax"] * 0.02 / 2, 20)
    assert first["y"] < lines[0]["baseline"] - 40 * 0.8
    assert lines[0]["baseline"] >= plain[0]["baseline"]
    # Chinese lines carry their marks below, but columns have them on the right.
    for language in ("zh-Hans", "zh-Hant"):
        lines = layout("重要", "--emphasis", "circle", "--lang", language)
        assert all(r["y"] > lines[0]["baseline"] for r in marks(lines).values())
    line = column("重要", "--emphasis", "sesame", "--lang", "zh-Hant")[0]
    assert all(r["x"] > line["baseline_x"] for r in marks([line]).values()) and len(marks([line])) == 2
    shapes = {marks(layout("重", "--emphasis", prefix + name))[0]["glyphs"][0]["g"]
              for prefix in ("", "open-") for name in ("dot", "circle", "double-circle", "triangle", "sesame")}
    assert len(shapes) == 10, shapes
    # A reading takes the place of the marks on its text.
    lines = layout("{重要|じゅうよう}点", "--ruby", "--emphasis", "dot")
    assert sorted(marks(lines)) == [0, 6] and marks(lines)[0]["ruby"] == [0, 6]
    assert sorted(marks(layout("重要な点", "--emphasis", "dot[3:9]", "--width", 90))) == [3, 6]
    hebrew = marks(layout("אבג", "--emphasis", "dot", fonts=(SANS, FONTS.parent / "fonts/NotoNaskhArabic-Regular.ttf", HAN)))
    assert [hebrew[k]["x"] for k in (0, 2, 4)] == sorted((r["x"] for r in hebrew.values()), reverse=True)

    def upright(line):
        return {(r["start"], r["end"]): r for r in line["runs"] if not r["sideways"]}

    source = "第5章12年345号6789"
    for digits, combined in ((1, {"5"}), (2, {"5", "12"}), (3, {"5", "12", "345"}), (4, {"5", "12", "345", "6789"})):
        line = column(source, "--combine-digits", digits)[0]
        found = {source.encode()[a:b].decode() for a, b in upright(line) if source.encode()[a:b].isdigit()}
        assert found == combined, (digits, found)
        for (a, b), run in upright(line).items():
            if not source.encode()[a:b].isdigit():
                continue
            scale = run["size"] / 1000
            assert near(-sum(g["ay"] for g in run["glyphs"]) * scale, 40), run
            left = min(g["dx"] for g in run["glyphs"]) * scale
            right = -left
            assert right - left <= 40.05
            assert near(run["x"], line["baseline_x"])
    assert layout(source, "--combine-digits", 2) == layout(source)
    line = column("第A4判", "--combine", "3:5")[0]
    assert (3, 5) in upright(line)
    assert (3, 5) not in upright(column("第A4判", "--combine-digits", 4)[0])
    # A combined number counts as one character when lines are filled and is never split.
    for height in range(80, 400, 23):
        for line in column(source * 3, "--combine-digits", 4, "--justify", "full", "--height", height):
            assert line["advance"] <= height + 0.06
    line = column("一二12三四五六七八九", "--combine-digits", 2, "--justify", "full", "--height", 210)[0]
    # Five squares fill 210 pixels with four equal gaps.
    starts = sorted({round(r["y"], 2) for r in line["runs"]})
    assert near(line["advance"], 210) and near(upright(line)[(6, 8)]["y"], 2 * 42.5, 0.2), (starts, line)

    for bad in (("--emphasis", "star"), ("--emphasis", "dot[1]"), ("--emphasis", "dot[0:3"), ("--emphasis", "dot[0:99]"),
                ("--combine-digits", "0"), ("--combine-digits", "5"), ("--combine", "3")):
        assert subprocess.run([args.otto, "layout", "重", HAN, *bad], capture_output=True).returncode == 2, bad
    print("emphasis marks and upright numbers checked")


if __name__ == "__main__":
    main()
