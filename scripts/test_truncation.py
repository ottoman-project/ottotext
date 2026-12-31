"""Check spacing, line limits and ellipsis placement against independently laid out text."""

import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "tests/fonts"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"
NASKH = FONTS / "NotoNaskhArabic-Regular.ttf"
NASTALIQ = FONTS / "nastaliq/NotoNastaliqUrdu-Regular.ttf"
DEVA = FONTS / "devanagari/NotoSansDevanagari-Regular.ttf"
HAN = FONTS / "source-han/SourceHanSansTC-Regular.otf"
SIZE = 28


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()

    def layout(source, *options, fonts=(SANS, NASKH, DEVA, HAN)):
        return json.loads(subprocess.check_output(
            [args.otto, "layout", source, *fonts, "--size", str(SIZE), *map(str, options)]))

    def glyphs(line):
        return [g for r in line["runs"] if not r.get("ellipsis") for g in r["glyphs"]]

    def inked(line, raw, start):
        return [(g["g"], g["cl"] - start, g["ax"], g["dx"], g["dy"]) for g in glyphs(line)
                if raw[g["cl"]:g["end"]] != b" "]

    # Source Sans has 1000 units per em, so 2.8 px is 100 units at this size.
    plain = glyphs(layout("AB C\u00a0D", "--features", "liga=0")["lines"][0])
    spaced = glyphs(layout("AB C\u00a0D", "--letter-spacing", "2.8", "--word-spacing", "5.6")["lines"][0])
    assert [b["ax"] - a["ax"] for a, b in zip(plain, spaced)] == [100, 100, 300, 100, 300, 100]
    assert len(glyphs(layout("ffi", "--letter-spacing", "1")["lines"][0])) == 3
    assert all(g["ax"] >= 0 for g in glyphs(layout("AB C", "--letter-spacing", "-900")["lines"][0]))
    base = glyphs(layout("q\u0301x")["lines"][0])
    wide = glyphs(layout("q\u0301x", "--letter-spacing", "2.8")["lines"][0])
    assert [(g["g"], g["dx"], g["dy"]) for g in base] == [(g["g"], g["dx"], g["dy"]) for g in wide]
    assert layout("سلام", "--letter-spacing", 5) == layout("سلام")
    arabic = [glyphs(layout("سلام سلام", *o)["lines"][0]) for o in ((), ("--word-spacing", 5))]
    assert sum(a["ax"] != b["ax"] for a, b in zip(*arabic)) == 1
    # Upright vertical glyphs advance along negative y.
    column = ("--writing-mode", "vertical-rl", "--height", 400)
    tall = [glyphs(layout("東京", *column, *o)["lines"][0]) for o in ((), ("--letter-spacing", 2.8))]
    assert [b["ay"] - a["ay"] for a, b in zip(*tall)] == [-100, -100]

    lines = layout("one\ntwo\nthree")["lines"]
    loose = layout("one\ntwo\nthree", "--line-spacing", 9)["lines"]
    assert all(abs(b["baseline"] - a["baseline"] - 9 * i) < 1e-8 for i, (a, b) in enumerate(zip(lines, loose)))

    samples = [("The office staff shuffled waffles efficiently today", ()),
               ("بسم الله الرحمن الرحيم سلام عليكم سلام", ()), ("abc سلام عليكم def سلام عليكم", ()),
               ("سلام abc عليكم def سلام عليكم", ()), ("हिन्दी में आपका स्वागत है क्षत्रिय विद्यार्थी", ("--lang", "hi")),
               ("北京歡迎您來到這裡參觀旅遊", ("--lang", "zh-Hant"))]
    checked = 0
    for source, options in samples:
        raw = source.encode()
        for fonts in ((SANS, NASKH, DEVA, HAN), (SANS, NASTALIQ, DEVA, HAN)):
            for width in (60, 97, 151, 230):
                full = layout(source, "--width", width, *options, fonts=fonts)["lines"]
                for limit in (1, 2, 50):
                    common = ("--width", width, "--max-lines", limit, *options)
                    clip = layout(source, *common, "--overflow", "clip", fonts=fonts)
                    assert clip["lines"] == full[:limit]
                    result = layout(source, *common, fonts=fonts)
                    if limit >= len(full):
                        assert "elided" not in result and result["lines"] == full
                        continue
                    last = result["lines"][-1]
                    cut = last["end"]
                    assert result["elided"] == [cut, len(raw)] and clip["elided"][1] == len(raw)
                    assert result["lines"][:-1] == full[:limit - 1]
                    assert last["advance"] <= width + 1e-8
                    kept = raw[last["start"]:cut].decode()
                    assert kept == kept.rstrip()
                    marks = [i for i, r in enumerate(last["runs"]) if r.get("ellipsis")]
                    level = last["runs"][marks[0]]["level"]
                    assert marks == [0 if level % 2 else len(last["runs"]) - 1]
                    if kept:
                        direction = "--rtl" if level % 2 else "--ltr"
                        alone = layout(kept, "--width", 9999, direction, *options, fonts=fonts)["lines"][0]
                        # Spaces inherit script and font from text before the cut-out sample.
                        assert inked(alone, kept.encode(), 0) == inked(last, raw, last["start"]), (source, width, kept)
                    checked += 1
    assert checked > 50

    # Trailing blank lines hide nothing. An explicit break before more text does.
    assert "elided" not in layout("one\n\n", "--max-lines", 1)
    broken = layout("one\ntwo", "--max-lines", 1)
    assert broken["elided"] == [3, 7] and broken["lines"][0]["runs"][-1]["ellipsis"]
    left = layout("one two three four", "--width", 100, "--max-lines", 1)["lines"][0]
    right = layout("one two three four", "--width", 100, "--max-lines", 1, "--align", "right")["lines"][0]
    assert abs(right["runs"][0]["x"] - (100 - left["advance"])) < 1e-8
    for mode in ("vertical-rl", "vertical-lr"):
        tail = layout("東京東京東京東京", "--writing-mode", mode, "--height", 100, "--max-lines", 1)["lines"]
        assert len(tail) == 1 and tail[0]["runs"][-1]["ellipsis"] and tail[0]["advance"] <= 100

    for bad in (("--max-lines", "0"), ("--overflow", "fade"), ("--letter-spacing", "nan"),
                ("--word-spacing", "x"), ("--line-spacing",)):
        run = subprocess.run([args.otto, "layout", "A", SANS, *bad], capture_output=True)
        assert run.returncode == 2, (bad, run)
    print(f"{checked} truncated lines checked")


if __name__ == "__main__":
    main()
