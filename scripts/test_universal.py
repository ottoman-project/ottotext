"""Compare scripts of the Universal Shaping Engine with HarfBuzz, and check their paragraphs."""

import argparse
import gzip
import json
import random
import struct
import subprocess
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_shaping import HARFBUZZ, KEYS
from universal_scripts import SCRIPTS, components, ranges

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "tests/fonts"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"
INCLUDED = {
    "sinh": FONTS / "sinhala/NotoSansSinhala[wdth,wght].ttf",
    "tibt": FONTS / "tibetan/NotoSerifTibetan[wght].ttf",
    "java": FONTS / "javanese/NotoSansJavanese[wght].ttf",
    "bali": FONTS / "balinese/NotoSansBalinese[wght].ttf",
    "nko ": FONTS / "nko/NotoSansNKo-Regular.ttf",
    "adlm": FONTS / "adlam/NotoSansAdlam[wght].ttf",
}
WORDS = {
    "sinh": ["සිංහල භාෂාව", "ශ්\u200dරී ලංකාව", "ක්\u200dෂ", "කර්\u200dම", "කො", "කෝ", "කෞ", "ක\u0dd9\u0dcf", "ක\u0dd9\u0dcf\u0dca", "ධර්මය", "ප්\u200dරේමය", "අා", "එ\u0dca",
             "ඥාණය", "ඳ", "ක්‍ය", "ෙ", "◌ෙ", "්", "ර්\u200dක", "ද්\u200dවි", "බුද්ධ"],
    "tibt": ["བོད་སྐད།", "བཀྲ་ཤིས་བདེ་ལེགས།", "རྒྱལ་པོ", "སྤྱོད", "ཧཱུྃ", "ༀ་མ་ཎི་པདྨེ་ཧཱུྃ༔", "\u0f73", "ཀཱི", "ཛྙཱ", "ྐ", "གྲྭ", "༡༢༣", "ཀྵ", "\u0f69", "ཌྷ", "ི"],
    "java": ["ꦧꦱꦗꦮ", "ꦄꦏ꧀ꦱꦫꦗꦮ", "ꦏꦺꦴ", "ꦏꦿ", "ꦏꦽ", "ꦱꦼꦭꦩꦠ꧀", "ꦏꦺ", "꧋ꦱꦸꦒꦼꦁ꧉", "ꦤ꧀ꦢꦺ", "ꦺ", "꧀ꦏ"],
    "bali": ["ᬩᬲᬩᬮᬶ", "ᬅᬓ᭄ᬱᬭ", "ᬓᭀ", "ᬓᭁ", "ᬓᬾ", "ᬒᬁ", "ᬓᬺ", "ᬫᬗ᭄ᬓᬶᬦ᭄", "ᬾ", "ᬆ"],
    "nko ": ["ߒߞߏ", "ߓߊ߲ߡߊ߲ߞߊ߲", "ߌ ߣߌ߫ ߛߐ߯ߡߊ߫", "߁߂߃", "ߞߊ߬ߙߊ߲", "߫"],
    "adlm": ["𞤀𞤣𞤤𞤢𞤥", "𞤆𞤵𞤤𞤢𞤪", "𞤔𞤢𞤥 𞤱𞤢𞤤𞤭", "𞥑𞥒𞥓", "𞤃𞤢𞥄𞤲𞤣𞤫"],
}
# Conjuncts and stacks appear once a stacker stands between two letters.
STACKERS = {12, 44, 48, 53}


def alphabet(tag):
    data = ROOT / "data/unicode"
    sources = {n: gzip.decompress((data / (n + ".gz")).read_bytes()).decode() for n in (
        "IndicSyllabicCategory.txt", "IndicPositionalCategory.txt", "ArabicShaping.txt", "DerivedCoreProperties.txt", "UnicodeData.txt",
        "Scripts.txt")}
    name = next(s[0] for s in SCRIPTS if s[1] == tag.strip())
    mine = [cp for cp, script in ranges(sources["Scripts.txt"]) if script == name]
    kinds = components(sources)
    categories = {int(line.split(";")[0], 16): line.split(";")[2] for line in sources["UnicodeData.txt"].splitlines()}
    marks = [chr(c) for c in mine if categories[c][0] == "M" and kinds[c] not in STACKERS]
    return ([chr(c) for c in mine if categories[c][0] == "L"], [chr(c) for c in mine if kinds[c] in STACKERS], marks,
            [chr(c) for c in mine if categories[c][0] not in "LM"])


def mapped(font):
    data = font.read_bytes()
    tables = {data[i:i + 4]: struct.unpack(">II", data[i + 8:i + 16]) for i in range(12, 12 + 16 * struct.unpack(">H", data[4:6])[0], 16)}
    base = tables[b"cmap"][0]
    found = set()
    for i in range(struct.unpack(">H", data[base + 2:base + 4])[0]):
        at = base + struct.unpack(">I", data[base + 8 + 8 * i:base + 12 + 8 * i])[0]
        kind = struct.unpack(">H", data[at:at + 2])[0]
        if kind == 12:
            for j in range(struct.unpack(">I", data[at + 12:at + 16])[0]):
                first, last, _ = struct.unpack(">III", data[at + 16 + 12 * j:at + 28 + 12 * j])
                found.update(range(first, last + 1))
        elif kind == 4:
            count = struct.unpack(">H", data[at + 6:at + 8])[0] // 2
            for j in range(count):
                last, = struct.unpack(">H", data[at + 14 + 2 * j:at + 16 + 2 * j])
                first, = struct.unpack(">H", data[at + 16 + 2 * (count + j):at + 18 + 2 * (count + j)])
                found.update(range(first, min(last, 0xFFFE) + 1))
    return found


def random_text(rng, parts, joiners):
    letters, stackers, marks, others = parts
    text = ""
    for _ in range(rng.randrange(1, 5)):
        for i in range(rng.choice((1, 1, 1, 2, 2, 3))):
            if i and stackers:
                text += rng.choice(stackers) + (rng.choice(("", "", "\u200d", "\u200c")) if joiners else "")
            text += rng.choice(letters)
        if marks:
            text += "".join(rng.choices(marks, k=rng.choice((0, 0, 1, 1, 2, 3))))
        if stackers and rng.random() < 0.1:
            text += rng.choice(stackers)
        text += rng.choice(("", "", "", "", " ", "-", "2", "◌", rng.choice(others or [" "])))
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--font", nargs=2, action="append", default=[], metavar=("TAG", "FILE"), help="Compare another font instead")
    parser.add_argument("--script", action="append", help="Check only these OpenType script tags")
    parser.add_argument("--random", type=int, default=400)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    fonts = {tag.ljust(4): Path(f) for tag, f in args.font} or \
        {t: f for t, f in INCLUDED.items() if not args.script or t.strip() in args.script}
    rtl = {s[1].ljust(4) for s in SCRIPTS if "rtl" in s}

    def reference(tag, font, text, axes=""):
        # HarfBuzz knows N'Ko by its ISO code.
        return json.loads(subprocess.check_output([
            HARFBUZZ, font, text, "--shapers=ot", "--script=" + {"nko ": "nkoo"}.get(tag, tag), "--utf8-clusters", "--no-glyph-names",
            "--direction=" + ("rtl" if tag in rtl else "ltr"), "--output-format=json", *(["--variations=" + axes] if axes else [])]))

    def compare(case):
        tag, font, text, axes = case
        result = subprocess.run([args.shape, font, text, "--script", tag, *(["--variations", axes] if axes else [])], capture_output=True)
        want = reference(tag, font, text, axes)
        got = [{k: g[k] for k in KEYS} for g in json.loads(result.stdout)] if result.returncode == 0 else result.stderr
        return None if got == want else (case, got, want)

    cases = []
    for tag, font in fonts.items():
        rng = random.Random(args.seed)
        have = mapped(font)
        parts = [[c for c in part if ord(c) in have] for part in alphabet(tag)]
        texts = WORDS.get(tag, []) + [random_text(rng, parts, tag == "sinh") for _ in range(args.random)]
        cases += [(tag, font, t, "") for t in texts]
        if "wght" in font.name:
            cases += [(tag, font, t, "wght=700") for t in texts[:80]]
    with ThreadPoolExecutor(4) as pool:
        failures = [f for f in pool.map(compare, cases) if f]
    failures.sort(key=lambda f: len(f[0][2]))
    seen = Counter()
    for (tag, font, text, axes), got, want in failures:
        seen[tag] += 1
        if seen[tag] <= 4:
            rows = [got] if isinstance(got, bytes) else [[tuple(g[k] for k in KEYS) for g in run] for run in (got, want)]
            print(font.name, axes, ascii(text), *rows, sep="\n  ")
    assert not failures, f"{len(failures)} of {len(cases)} differ: {seen}"

    def layout(text, *options, fonts):
        return json.loads(subprocess.check_output([args.otto, "layout", text, *fonts, "--size", "30", *map(str, options)]))["lines"]

    for tag, font in fonts.items():
        for text in WORDS.get(tag, [])[:2]:
            runs = layout(text, fonts=(SANS, font))[0]["runs"]
            assert {r["face"] for r in runs} == {1}, (text, runs)
            glyphs = [{k: g[k] for k in KEYS if k != "cl"} for r in runs for g in r["glyphs"]]
            assert glyphs == [{k: g[k] for k in KEYS if k != "cl"} for g in reference(tag, font, text)], text
    print(f"{len(cases)} shapes in {len(fonts)} scripts matched HarfBuzz")


if __name__ == "__main__":
    main()
