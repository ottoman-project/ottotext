"""Check the glyphs, position and spacing of ruby readings against plain layouts and rendered images."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from compare_gpu import image

ROOT = Path(__file__).resolve().parents[1]
SANS = ROOT / "tests/fonts/source-sans/SourceSans3-Regular.ttf"
HAN = ROOT / "tests/fonts/source-han/SourceHanSansTC-Regular.otf"
NASKH = ROOT / "tests/fonts/NotoNaskhArabic-Regular.ttf"
FACES = [SANS, HAN, NASKH]
SIZE = 40
UNIT = SIZE / 1000  # every face here has 1000 units per em
SAMPLES = [
    [("東", "とう"), ("京", "きょう"), ("に", ""), ("行", "い"), ("きましょう。", ""), ("明日", "あした"), ("は", ""), ("承", "うけたまわ"), ("る", "")],
    [("北", "běi"), ("京", "jīng"), ("歡", "huān"), ("迎", "yíng"), ("您，", ""), ("世界", "world")],
    [("A ", ""), ("gloss", "an explanation"), (" above ", ""), ("سلام", "peace"), (" and ", ""), ("office", "ok"), (" words", "")],
    [("سلام ", ""), ("عليكم", "a rather long reading"), (" سلام", "")],
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()

    def layout(source, *options, size=SIZE):
        return json.loads(subprocess.check_output(
            [args.otto, "layout", source, *FACES, "--size", str(size), "--lang", "ja", *map(str, options)]))["lines"]

    def shapes(runs):
        return [(r["face"], g["g"]) for r in runs for g in r["glyphs"]]

    def extent(run, axis):
        length = sum(-g["ay"] if axis == "y" and not run["sideways"] else g["ax"] for g in run["glyphs"])
        return run[axis], run[axis] + length * run.get("size", SIZE / 2 if "ruby" in run else SIZE) / 1000

    def clusters(line, start, end, axis):
        spans = []
        for run in line["runs"]:
            if "ruby" in run:
                continue
            pen = run[axis]
            for g in run["glyphs"]:
                step = (-g["ay"] if axis == "y" and not run["sideways"] else g["ax"]) * UNIT
                if start <= g["cl"] < end:
                    spans.append((pen, pen + step))
                pen += step
        return min(a for a, b in spans), max(b for a, b in spans)

    checked = 0
    for pieces in SAMPLES:
        markup = "".join(f"{{{base}|{reading}}}" if reading else base for base, reading in pieces)
        plain = "".join(base for base, _ in pieces)
        ranges = []
        at = 0
        for base, reading in pieces:
            if reading:
                ranges.append((at, at + len(base.encode()), reading))
            at += len(base.encode())
        for mode in ("horizontal-tb", "vertical-rl", "vertical-lr"):
            axis = "x" if mode == "horizontal-tb" else "y"
            along = "--width" if axis == "x" else "--height"
            alone = {reading: layout(reading, along, 9999, "--writing-mode", mode, size=SIZE // 2)[0] for *_, reading in ranges}
            for width in (190, 240, 300, 420, 2000):
                for extra in ((), ("--justify", "full"), ("--line-breaks", "optimal")):
                    lines = layout(markup, "--ruby", along, width, "--writing-mode", mode, *extra)
                    assert lines[-1]["end"] == len(plain.encode())
                    seen = []
                    for line in lines:
                        ends = []
                        groups = {}
                        for run in line["runs"]:
                            if "ruby" in run:
                                groups.setdefault(tuple(run["ruby"]), []).append(run)
                                assert run["start"] == run["end"] == run["ruby"][0]
                        for (start, end), runs in groups.items():
                            reading, = [r for a, b, r in ranges if (a, b) == (start, end)]
                            seen.append(reading)
                            assert line["start"] <= start and end <= line["end"], (markup, width)
                            assert shapes(runs) == shapes(alone[reading]["runs"]), reading
                            left, right = clusters(line, start, end, axis)
                            a = min(extent(r, axis)[0] for r in runs)
                            b = max(extent(r, axis)[1] for r in runs)
                            assert left - 0.1 <= a and b <= right + 0.1, (reading, left, a, b, right)
                            assert abs((a + b) - (left + right)) < 0.3, (reading, left, a, b, right)
                            if ord(reading[0]) > 0x3000:
                                assert abs((b - a) - (right - left)) < 0.3, reading
                            ends.append((a, b))
                            checked += 1
                        ends.sort()
                        assert all(p[1] <= q[0] + 0.1 for p, q in zip(ends, ends[1:])), (markup, width)
                    assert sorted(seen) == sorted(r for *_, r in ranges)

    base = lambda lines: [[r for r in line["runs"] if "ruby" not in r] for line in lines]
    strip = lambda lines: [[(r["x"], r["glyphs"]) for r in line] for line in base(lines)]
    assert strip(layout("{行|い}く{明日|あ}", "--ruby", "--width", 300)) == strip(layout("行く明日", "--width", 300))
    marks = layout(r"a\{b|c\} {d} {xy||z}", "--ruby", "--width", 900)
    assert marks[0]["end"] == len("a{b|c} {d} xy")
    assert [r["ruby"] for r in marks[0]["runs"] if "ruby" in r] == [[12, 13]]
    assert layout("{a|b}", "--width", 900)[0]["end"] == 5
    for width in range(60, 260, 10):
        line, = layout("東{京都府|きょうとふ}に行く予定です", "--ruby", "--width", width, "--max-lines", 1)
        drawn = {g["cl"] for r in line["runs"] if "ruby" not in r and not r.get("ellipsis") for g in r["glyphs"]}
        shown = any("ruby" in r for r in line["runs"])
        assert (drawn & {3, 6, 9}) == ({3, 6, 9} if shown else set()), (width, drawn, shown)
    cut = layout("{京都府京都府|きょうと}", "--ruby", "--width", 90)
    assert len(cut) > 1 and [any("ruby" in r for r in line["runs"]) for line in cut] == [True] + [False] * (len(cut) - 1)

    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp) / "ruby.png"

        def render(source, *options):
            subprocess.run([args.otto, "render", source, *FACES, "--size", str(SIZE), "--lang", "ja", "--ruby", "--output", output,
                            *map(str, options)], check=True)
            return image(output)

        for source in ("{東京国際|とうきょうこくさい}", "{歡迎|huānyíng}", "{gloss|gyp}"):
            for mode in ("horizontal-tb", "vertical-rl", "vertical-lr"):
                along = "--width" if mode == "horizontal-tb" else "--height"
                w, h, data = render(source, along, 260, "--writing-mode", mode)
                ink = [i // 4 for i in range(3, len(data), 4) if data[i] > 40]
                used = {i // w for i in ink} if mode == "horizontal-tb" else {i % w for i in ink}
                gaps = [n for n in range(min(used), max(used)) if n not in used]
                assert gaps, (source, mode)
        w, h, data = render("{東京|とうきょう}", "--highlight-mode", "reveal", "--progress", 0)
        assert not any(data[3::4])
        lit = render("{東京|とうきょう}", "--highlight", "ff0000", "--progress", 2)
        assert lit == render("{東京|とうきょう}", "--color", "ff0000")
        half = render("{東京|とうきょう}", "--highlight", "ff0000", "--progress", 1)[2]
        red = [i // 4 % w for i in range(0, len(half), 4) if half[i] > 128 and half[i + 3] > 128]
        black = [i // 4 % w for i in range(0, len(half), 4) if half[i] < 128 and half[i + 3] > 128]
        assert max(red) <= min(black) + 1
    for bad in ("{京都府|きょう|と}", "{|a}"):
        result = subprocess.run([args.otto, "layout", bad, HAN, "--ruby"], capture_output=True)
        assert result.returncode == 1 and b"Ruby" in result.stderr
    print(f"{checked} readings checked")


if __name__ == "__main__":
    main()
