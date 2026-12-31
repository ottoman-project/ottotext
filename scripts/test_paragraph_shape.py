"""Check indents, paragraph spacing, superscripts, subscripts and underline styles."""

import argparse
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"
NASKH = FONTS / "NotoNaskhArabic-Regular.ttf"
HAN = FONTS / "source-han/SourceHanSansTC-Regular.otf"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()

    def layout(source, *options, width=200):
        return json.loads(subprocess.check_output(
            [args.otto, "layout", source, SANS, NASKH, HAN, "--size", "20", "--width", str(width), *map(str, options)]))["lines"]

    def near(a, b):
        return abs(a - b) < 0.05

    def left(line, axis="x"):
        return min(r[axis] for r in line["runs"])

    source = "one two three four five six seven\nalpha beta gamma delta epsilon zeta"
    second = source.index("\n") + 1
    for breaks in ("greedy", "optimal", "balanced"):
        for justify in ("none", "full"):
            common = ("--line-breaks", breaks, "--justify", justify)
            for indent in (30, -30):
                lines = layout(source, "--indent", indent, *common)
                assert len(lines) >= 4
                for i, line in enumerate(lines):
                    opens = line["start"] in (0, second)
                    want = 30 if opens == (indent > 0) else 0
                    assert near(left(line), want), (breaks, justify, indent, line)
                    last = i + 1 == len(lines) or lines[i + 1]["start"] == second
                    if justify == "full" and not last:
                        assert near(want + line["advance"], 200), line
                    trailing = line["end"] < len(source) and source[line["end"] - 1] in " \n"
                    assert want + line["advance"] <= 200.05 + (4 if trailing else 0), line
    lines = layout("one\u2028two", "--indent", 30)
    assert [left(line) for line in lines] == [30, 0]

    line = layout("abc", "--indent", 30, "--align", "center")[0]
    assert near(left(line), 30 + (170 - line["advance"]) / 2)
    line = layout("abc", "--indent", 30, "--align", "right")[0]
    assert near(left(line) + line["advance"], 200)
    for align in (("--align", "right"), ("--justify", "full")):
        lines = layout("سلام عليكم ورحمة الله وبركاته سلام", "--indent", 30, *align, width=120)
        assert len(lines) > 1
        assert near(left(lines[0]) + lines[0]["advance"], 90), lines[0]
        assert near(left(lines[-1]) + lines[-1]["advance"], 120), lines[-1]
    lines = layout("東京都\n京都", "--writing-mode", "vertical-rl", "--height", 50, "--indent", 10, "--paragraph-spacing", 6)
    assert [left(line, "y") for line in lines] == [10, 0, 10]
    assert near(lines[1]["bounds"][0] - lines[2]["bounds"][0] - lines[2]["bounds"][2], 6)

    plain, spaced = layout(source), layout(source, "--paragraph-spacing", 13)
    for a, b in zip(plain, spaced):
        assert near(b["baseline"] - a["baseline"], 13 if a["start"] >= second else 0)

    # A tab after a bullet reaches the hanging indent. Stops do not move with an indent.
    line = layout("-\tabc", "--indent", -40)[0]
    assert near(line["runs"][-1]["x"], 40), line
    line = layout("-\tabc", "--indent", -40, "--tab-stops", 25)[0]
    assert near(line["runs"][-1]["x"], 25), line
    line = layout("-\tabc", "--indent", 30, "--tab-stops", 100)[0]
    assert near(line["runs"][-1]["x"], 100), line
    for width in range(70, 200, 9):
        line = layout(source, "--indent", 50, "--max-lines", 1, width=width)[0]
        assert 50 + line["advance"] <= width + 0.01, (width, line)

    data = SANS.read_bytes()
    tables = {data[p:p + 4]: struct.unpack_from(">2I", data, p + 8) for p in range(12, 12 + 16 * struct.unpack_from(">H", data, 4)[0], 16)}
    os2 = tables[b"OS/2"][0]
    normal = layout("x2y")[0]
    for flag, at, sign in (("--superscript", 18, 1), ("--subscript", 10, -1)):
        size, move = (struct.unpack_from(">h", data, os2 + at + k)[0] / 1000 for k in (2, 6))
        assert 0.4 < size < 0.85 and move > 0
        line = layout("x2y", flag, "1:2")[0]
        a, b, c = line["runs"]
        assert near(b["size"], 20 * size) and near(line["baseline"] - b["y"], sign * 20 * move), line
        assert a["size"] == c["size"] == 20 and a["y"] == c["y"] == line["baseline"]
        assert line["baseline"] >= normal["baseline"]
    line = layout("ab2222222222222222", "--superscript", "2:18", "--max-lines", 1, width=60)[0]
    end = [r for r in line["runs"] if r.get("ellipsis")][0]
    assert end["size"] == 20 and end["y"] == line["baseline"], line

    with tempfile.TemporaryDirectory() as temp:
        def page(style, *options):
            path = Path(temp) / "page.svg"
            subprocess.check_call([args.otto, "render", "under x2 line", SANS, "--size", "64", "--width", "600", "--output", path,
                                   "--underline-style", style, "--underline-color", "12ab34", *options])
            return path.read_text()

        shapes = {}
        for style in ("solid", "double", "dotted", "dashed", "wavy"):
            pages = [page(style, *extra) for extra in ((), ("--superscript", "7:8"))]
            assert all("12ab34" in p.lower() for p in pages), style
            shapes[style] = pages[0]
        assert len(set(shapes.values())) == 5

    # Runs past 64 KiB are measured in parts. Lines around the seam match a layout that starts just before it.
    for unit in ("the quick brown fox jumps over a lazy dog and ", "unbroken"):
        # Linux takes at most 128 KiB in one argument.
        long = (unit * 9000)[:140000 if sys.platform == "darwin" else 131000]
        lines = layout(long, width=600)
        assert lines[0]["start"] == 0 and lines[-1]["end"] == len(long)
        assert all(a["end"] == b["start"] for a, b in zip(lines, lines[1:]))
        for seam in range(65536, len(long), 65536):
            at = max(i for i, line in enumerate(lines) if line["start"] < seam) - 3
            first = lines[at]["start"]
            fresh = layout(long[first:first + 2000], width=600)[:8]
            assert [line["end"] + first for line in fresh] == [line["end"] for line in lines[at:at + 8]], (unit[:3], seam)
    # One line is still a single run, so it keeps the limit.
    refused = subprocess.run([args.otto, "layout", "word " * 16000, SANS, "--width", "9999999"], capture_output=True)
    assert refused.returncode == 1 and b"limit" in refused.stderr, refused.stderr

    for bad in (("--indent", "nan"), ("--paragraph-spacing", "-1"), ("--underline-style", "curly"), ("--underline-color", "red"),
                ("--superscript", "2"), ("--superscript", "2:2"), ("--superscript", "0:99"), ("--superscript", "0:-1")):
        assert subprocess.run([args.otto, "layout", "abc", SANS, *bad], capture_output=True).returncode == 2, bad
    line = layout("abc", "--superscript", "0:2", "--subscript", "1:3")[0]
    above = [line["baseline"] - r["y"] for r in line["runs"]]
    assert len(above) == 2 and above[0] > 0 > above[1], line
    print("paragraph shapes checked")


if __name__ == "__main__":
    main()
