"""Compare fullwidth punctuation trimming with the fonts' own half-width data, read through HarfBuzz."""

import argparse
import itertools
import json
import random
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_shaping import HARFBUZZ

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"
SC, TC = (FONTS / f"source-han/SourceHanSans{r}-Regular.otf" for r in ("SC", "TC"))
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"
MARKS = "、。，：；・「」『』（）【】《》“”\u3000"
SIZE = 20


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--harfbuzz", type=Path, default=HARFBUZZ)
    parser.add_argument("--seed", type=int, default=5)
    args = parser.parse_args()

    def layout(source, *options, fonts=(SC,), size=SIZE):
        return json.loads(subprocess.check_output(
            [args.otto, "layout", source, *fonts, "--size", str(size), *map(str, options)]))["lines"]

    def side(font, mark, vertical):
        """Read the blank half from the half-width feature: -1 after the ink, 1 before it, 0 on both sides."""
        if mark == "\u3000":
            return "space"
        plain, half = (json.loads(subprocess.check_output([
            args.harfbuzz, font, mark, "--shapers=ot", "--script=hani", "--no-glyph-names", "--output-format=json",
            "--direction=" + ("ttb" if vertical else "ltr"), f"--features={'vhal' if vertical else 'halt'}={on}"]))[0]
            for on in (0, 1))
        advance, offset = ("ay", "dy") if vertical else ("ax", "dx")
        if plain[advance] == half[advance]:
            return "whole"
        moved = abs(half[offset] - plain[offset])
        return {0: "closing", 250: "middle", 500: "opening"}[moved]

    def glyphs(line):
        return [(g, r) for r in line["runs"] for g in r["glyphs"]]

    def check_marks(font, vertical):
        upright, flat = ({m: side(font, m, v) for m in MARKS} for v in (vertical, False))
        options = ("--writing-mode", "vertical-rl") if vertical else ()
        rng = random.Random(args.seed)
        cases = ["".join(p) for p in itertools.product(MARKS, repeat=2)]
        # Several pairs share one layout. The ideographs keep them apart.
        rng.shuffle(cases)
        cases = ["漢" + "漢".join(cases[i:i + 12]) + "漢" for i in range(0, len(cases), 12)]
        cases += ["漢" + "".join(rng.choice(MARKS + "漢あ") for _ in range(20)) + "漢" for _ in range(8)]
        for text in cases:
            whole, = layout(text, "--width", 9000, *options, fonts=(font,))
            tight, = layout(text, "--width", 9000, "--punctuation", "adjacent", *options, fonts=(font,))
            assert len(glyphs(whole)) == len(glyphs(tight)) == len(text), text
            # Marks without a vertical form lie on their side, so their horizontal shape applies.
            turned = [vertical and g["ay"] == 0 for g, _ in glyphs(whole)]
            kinds = [(flat if t else upright).get(c) for c, t in zip(text, turned)]
            for i, ((a, _), (b, _)) in enumerate(zip(glyphs(whole), glyphs(tight))):
                axis, offset, sign = ("ay", "dy", -1) if vertical and not turned[i] else ("ax", "dx", 1)
                kind = kinds[i]
                before = kinds[i - 1] if i else None
                after = kinds[i + 1] if i + 1 < len(text) else None
                trim = (kind == "opening" and before in ("opening", "closing", "middle", "space")) or \
                    (kind == "closing" and after in ("closing", "middle", "space"))
                assert sign * (a[axis] - b[axis]) == 500 * trim, (font.name, vertical, text, i)
                assert sign * (a[offset] - b[offset]) == 500 * (trim and kind == "opening"), (text, i)
        return len(cases)

    with ThreadPoolExecutor(4) as pool:
        checked = sum(pool.map(lambda c: check_marks(*c), itertools.product((SC, TC), (False, True))))

    def split(text, em, *options, **kw):
        lines = layout(text, "--width", round(em * SIZE), *options, **kw)
        data = text.encode()
        return [data[l["start"]:l["end"]].decode() for l in lines], [round(l["advance"] / SIZE, 3) for l in lines]

    adjacent, edges = ("--punctuation", "adjacent"), ("--punctuation", "edges")
    # A closing mark gives up its blank half only when that keeps it on the line.
    assert split("漢漢漢。漢", 3.5) == (["漢漢", "漢。漢"], [2, 3])
    assert split("漢漢漢。漢", 3.5, *adjacent) == (["漢漢漢。", "漢"], [3.5, 1])
    assert split("漢漢漢。漢", 4, *adjacent) == (["漢漢漢。", "漢"], [4, 1])
    assert split("漢漢漢。", 3.5, *adjacent) == (["漢漢漢。"], [3.5])
    assert split("漢漢漢。\n漢", 3.5, *adjacent) == (["漢漢漢。\n", "漢"], [3.5, 1])
    assert split("漢漢漢」。漢", 4, *adjacent) == (["漢漢漢」。", "漢"], [4, 1])
    assert split("漢漢漢。漢", 3.5, *adjacent, fonts=(TC,)) == (["漢漢", "漢。漢"], [2, 3])
    assert split("漢漢。「漢", 3, *adjacent) == (["漢漢。", "「漢"], [3, 2])
    assert split("漢漢。「漢", 3, *edges) == (["漢漢。", "「漢"], [2.5, 1.5])
    assert split("「漢」", 9, *edges) == (["「漢」"], [2])
    assert split("「漢」", 9, *adjacent) == (["「漢」"], [3])
    filled = layout("漢漢漢。「漢字」漢漢漢", "--width", 114, "--justify", "full", *edges)
    assert len(filled) > 1 and all(abs(l["advance"] - 114) < SIZE / 500 for l in filled[:-1])
    cut = layout("漢漢、「漢漢漢漢漢", "--width", 5 * SIZE, "--max-lines", 1, *adjacent)[0]
    assert cut["runs"][-1]["ellipsis"] and cut["advance"] <= 5 * SIZE
    # A font feature that already trims pairs is not applied twice.
    assert split("漢。「漢", 9, *adjacent, "--features", "chws=1")[1] == split("漢。「漢", 9, "--features", "chws=1")[1]
    rng = random.Random(args.seed)
    text = "".join(rng.choice("漢字あア" * 3 + "、。「」（）Ab1 ") for _ in range(300))
    for em in (4.0, 5.5, 7.3, 10.0, 13.7):
        counts = []
        for options in ((), adjacent, edges, (*edges, "--autospace"), (*adjacent, "--autospace", "--justify", "full")):
            lines = layout(text, "--width", round(em * SIZE), *options, fonts=(SC, SANS))
            assert all(l["advance"] <= em * SIZE + SIZE / 500 for l in lines), (em, options)
            assert [l["end"] for l in lines[:-1]] == [l["start"] for l in lines[1:]]
            counts.append(len(lines))
        assert counts[1] <= counts[0] and counts[2] <= counts[0], (em, counts)

    def gaps(text, *options, fonts=(SC, SANS)):
        plain, spaced = (layout(text, "--width", 9000, *options, *extra, fonts=fonts)[0] for extra in ((), ("--autospace",)))
        return round((spaced["advance"] - plain["advance"]) / SIZE * 8, 2)

    for text, count in (("漢A漢", 2), ("漢12あ", 2), ("カAー", 2), ("漢 A", 0), ("漢，A", 0), ("漢Ａ", 0), ("한A", 0),
                        ("A漢", 1), ("漢(A)", 0)):
        assert gaps(text) == count, (text, gaps(text))
    assert gaps("漢A漢", fonts=(SANS, SC)) == 2
    assert gaps("漢हिन", fonts=(SC, FONTS / "devanagari/NotoSansDevanagari-Regular.ttf")) == 1
    assert gaps("漢A漢", "--writing-mode", "vertical-rl") == 2
    parts, widths = split("漢漢A漢", 2, "--autospace")
    assert parts[0] == "漢漢" and widths[0] == 2
    print(f"{checked} punctuation lines matched the fonts' half-width data")


if __name__ == "__main__":
    main()
