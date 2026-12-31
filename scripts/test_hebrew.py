"""Compare pointed and unpointed Hebrew with HarfBuzz, and check Hebrew paragraphs."""

import argparse
import json
import random
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_shaping import HARFBUZZ, KEYS

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"
HEBREW = FONTS / "hebrew/NotoSansHebrew[wdth,wght].ttf"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"
NASKH = FONTS / "NotoNaskhArabic-Regular.ttf"
SAMPLES = [
    "שלום עולם", "מזל טוב!", "שָׁלוֹם", "בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ׃",
    "יְרוּשָׁלַ\u05b4ם", "יְרוּשָׁלַ\u034f\u05b4ם", "לַ\u05bdְ", "לָ\u05bdִ", "מִצְוֹת", "עָו\u05baן", "ש\u05c1\u05bc\u05b8", "ש\u05b8\u05bc\u05c1",
    "\ufb2a\ufb2b\ufb2c\ufb2d", "\ufb2a\u05bc", "\ufb35\ufb4b\ufb1d\ufb1f\ufb2e\ufb2f", "ייִדיש פֿאַר אַלע", "צה״ל ג׳ירפה", "(שלום) [א]", "וַיֹּ֥אמֶר אֱלֹהִ֖ים",
    "₪", "א\u200dב", "אָ\u0307",
]
LETTERS = [chr(c) for c in range(0x5D0, 0x5EB)] + list("\ufb2a\ufb2b\ufb35\ufb49")
POINTS = [chr(c) for c in (*range(0x5B0, 0x5BE), 0x5BF, 0x5C1, 0x5C2, 0x5C7)]
ACCENTS = [chr(c) for c in range(0x591, 0x5AF)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--font", type=Path, action="append", default=[], help="Also compare another Hebrew font")
    parser.add_argument("--random", type=int, default=250)
    parser.add_argument("--seed", type=int, default=5)
    args = parser.parse_args()

    def ours(font, text, axes=""):
        return json.loads(subprocess.check_output([args.shape, font, text, "--script", "hebr",
                                                   *(["--variations", axes] if axes else [])]))

    def reference(font, text, axes=""):
        return json.loads(subprocess.check_output([
            HARFBUZZ, font, text, "--shapers=ot", "--script=hebr", "--direction=rtl", "--utf8-clusters",
            "--cluster-level=0", "--no-glyph-names", "--output-format=json", *(["--variations=" + axes] if axes else [])]))

    def compare(case):
        font, text, axes = case
        got = [{k: g[k] for k in KEYS} for g in ours(font, text, axes)]
        want = reference(font, text, axes)
        return None if got == want else (font.name, axes, text, [hex(ord(c)) for c in text], got, want)

    rng = random.Random(args.seed)
    texts = list(SAMPLES)
    for _ in range(args.random):
        words = []
        for _ in range(rng.randrange(1, 6)):
            marks = rng.sample(POINTS, rng.choice((0, 1, 1, 2, 3))) + rng.sample(ACCENTS, rng.choice((0, 0, 0, 1)))
            rng.shuffle(marks)
            words.append(rng.choice(LETTERS) + "".join(marks))
        texts.append("".join(words))
    cases = [(font, t, "") for font in (HEBREW, *args.font) for t in texts]
    cases += [(HEBREW, t, "wdth=80,wght=700") for t in texts[:80]]
    with ThreadPoolExecutor(4) as pool:
        failures = [f for f in pool.map(compare, cases) if f]
    for failure in failures[:5]:
        print(failure)
    assert not failures, f"{len(failures)} of {len(cases)} differ"

    # Without mark positioning, letters and points become ready-made glyphs where the font has them.
    with tempfile.TemporaryDirectory() as temp:
        old = Path(temp) / "old.ttf"
        data = HEBREW.read_bytes()
        assert data.count(b"mark") == 1
        old.write_bytes(data.replace(b"mark", b"zzzz"))
        for text in ("שׁ", "שׂ", "שּׁ", "שּׂ", "בּ", "וֹ", "אַ", "אָ", "יִ", "ײַ", "פֿ", "כֿ", "בֿ", "שׁ\u05b8", "חּ", "\ufb49\u05c1"):
            got = [(g["g"], g["cl"]) for g in ours(old, text)]
            assert got == [(g["g"], g["cl"]) for g in reference(old, text)], (text, got)

    def layout(text, *options, fonts=(HEBREW, SANS)):
        return json.loads(subprocess.check_output([args.otto, "layout", text, *fonts, "--size", "30", *map(str, options)]))["lines"]

    def glyphs(run):
        return [{k: g[k] for k in KEYS if k != "cl"} for g in run["glyphs"]]

    line, = layout("שָׁלוֹם")
    run, = line["runs"]
    assert run["level"] == 1 and glyphs(run) == [{k: g[k] for k in KEYS if k != "cl"} for g in reference(HEBREW, "שָׁלוֹם")]
    line, = layout("שלום OttoText 123")
    order = [(r["start"], r["level"]) for r in line["runs"]]
    assert line["runs"][-1]["start"] == 0 and any(level == 2 for _, level in order)
    text = "בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ׃"
    data = text.encode()
    for width in (150, 200, 260):
        lines = layout(text, "--width", width, "--justify", "full")
        assert len(lines) > 1
        for l in lines[:-1]:
            source = data[l["start"]:l["end"]]
            assert source.endswith(b" ")
            assert abs(l["advance"] - width) < 0.05 if source.count(b" ") > 1 else l["advance"] < width
    plain, spaced = layout("שָׁלוֹם")[0], layout("שָׁלוֹם", "--letter-spacing", 3)[0]
    assert abs(spaced["advance"] - plain["advance"] - 4 * 3) < 0.13
    mixed, = layout("שלום سلام", fonts=(HEBREW, NASKH))
    assert {r["face"] for r in mixed["runs"]} == {0, 1} and not any(g["missing"] for r in mixed["runs"] for g in r["glyphs"])
    for tag in ("he", "yi", "he-IL"):
        assert layout("שלום", "--lang", tag)
    print(f"{len(cases)} Hebrew comparisons passed")


if __name__ == "__main__":
    main()
