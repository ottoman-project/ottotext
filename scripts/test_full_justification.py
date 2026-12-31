"""Check that full justification fills wrapped lines evenly without changing any glyphs."""

import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONTS = [ROOT / "tests/fonts" / name for name in (
    "source-sans/SourceSans3-Regular.ttf", "NotoNaskhArabic-Regular.ttf",
    "devanagari/NotoSansDevanagari-Regular.ttf", "source-han/SourceHanSansTC-Regular.otf")]
SIZE = 28
UNIT = SIZE / 1000  # every face here has 1000 units per em


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()

    def layout(source, *options):
        return json.loads(subprocess.check_output(
            [args.otto, "layout", source, *FONTS, "--size", str(SIZE), *map(str, options)]))["lines"]

    def glyphs(line):
        return [g for r in line["runs"] for g in r["glyphs"]]

    samples = [
        ("The quick brown fox shuffles efficiently past five sleeping dogs today", ()),
        ("हिन्दी में आपका स्वागत है और यह एक लंबा वाक्य है", ("--lang", "hi")),
        ("北京歡迎您，這裡有很多東西可以參觀。請慢慢欣賞城市風光！", ("--lang", "zh-Hant")),
        ("在2024年使用Swift語言編寫程式非常有趣而且很快", ("--lang", "zh-Hant")),
        ("東京 にようこそ。ゆっくり 楽しんで ください", ("--lang", "ja")),
        ("one two\nthree four five six seven\neight nine ten eleven twelve", ()),
    ]
    filled = 0
    for source, options in samples:
        raw = source.encode()
        for width in (110, 163, 240):
            lines = layout(source, "--width", width, "--justify", "full", *options)
            assert lines[0]["start"] == 0 and lines[-1]["end"] == len(raw)
            assert all(a["end"] == b["start"] for a, b in zip(lines, lines[1:]))
            for i, line in enumerate(lines):
                part = raw[line["start"]:line["end"]]
                shown = part.rstrip(b" \n")
                alone, = layout(shown.decode(), "--width", 9999, *options)
                after = [g for g in glyphs(line) if g["cl"] - line["start"] < len(shown)]
                before = glyphs(alone)
                # Leading context can give isolated spaces another font, so compare inked glyphs only.
                ink = [[(g["g"], g["dx"], g["dy"]) for g in side if data[g["cl"]:g["end"]] != b" "]
                       for side, data in ((after, raw), (before, shown))]
                assert ink[0] == ink[1], (source, width, part)
                assert alone["advance"] <= width + 1e-8
                if i + 1 == len(lines) or part.endswith(b"\n"):
                    assert [g["ax"] for g in after] == [g["ax"] for g in before]
                    continue
                gaps = [b["ax"] - a["ax"] for a, b in zip(before, after)]
                opened = [g for g in gaps if g]
                if not opened:
                    assert b" " not in shown or abs(alone["advance"] - width) < UNIT, part
                    continue
                assert abs(line["advance"] - width) <= UNIT, (part, line["advance"], width)
                assert min(opened) > 0 and max(opened) - min(opened) <= 1, (part, gaps)
                assert gaps[-1] == 0
                for g, gap in zip(after, gaps):
                    char = raw[g["cl"]:g["end"]]
                    following = raw[g["end"]:g["end"] + 1]
                    if char == b" ":
                        assert gap
                    elif char.isalnum() and following.isalnum():
                        assert not gap, (part, char)
                filled += 1
                rest = raw[line["end"]:].decode().split("\n")[0]
                more = rest.split(" ")[0]
                if source.isascii():
                    longer, = layout(part.decode() + more, "--width", 9999)
                    assert longer["advance"] > width
    assert filled > 30

    # Arabic uses the bounded extension first and then opens its spaces.
    arabic = "بسم الله بسم الله سلام عليكم سلام عليكم"
    for options in ((), ("--rtl",)):
        lines = layout(arabic, "--width", 150, "--justify", "full", *options)
        assert len(lines) > 2 and any("tatweels" in r for line in lines for r in line["runs"])
        for line in lines:
            assert abs(line["runs"][0]["x"] + line["advance"] - 150) < 2 * UNIT
        assert all(abs(line["advance"] - 150) < 2 * UNIT for line in lines[:-1])
    word = layout("incomprehensibilities", "--width", 100, "--justify", "full")
    assert word == layout("incomprehensibilities", "--width", 100)
    # Alignment places the last line. A truncated line is a last line too.
    text = "one two three four five six seven"
    last = layout(text, "--width", 130, "--justify", "full", "--align", "right")[-1]
    assert abs(last["runs"][0]["x"] + last["advance"] - 130) < UNIT
    cut = layout(text, "--width", 130, "--justify", "full", "--max-lines", 2)
    assert abs(cut[0]["advance"] - 130) < UNIT and cut[1]["runs"][-1]["ellipsis"]
    for mode in ("vertical-rl", "vertical-lr"):
        columns = layout("東京に行きましょう。楽しい旅です", "--writing-mode", mode, "--height", 150,
                         "--justify", "full", "--lang", "ja")
        assert len(columns) > 2 and all(abs(c["advance"] - 150) < 2 * UNIT for c in columns[:-1])
    print(f"{filled} filled lines checked")


if __name__ == "__main__":
    main()
