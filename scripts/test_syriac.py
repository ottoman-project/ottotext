"""Compare Syriac shaping with HarfBuzz, and check Syriac paragraphs."""

import argparse
import json
import random
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_shaping import HARFBUZZ, KEYS

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "tests/fonts/syriac/NotoSansSyriac[wght].ttf"
SANS = ROOT / "tests/fonts/source-sans/SourceSans3-Regular.ttf"
# Alaph changes after letters that do not join, and again after dalath and rish.
WORDS = ["ܠܫܢܐ ܣܘܪܝܝܐ", "ܫܠܡܐ", "ܐܪܐ", "ܕܐ", "ܘܐ", "ܐܐ", "ܒܐܒ", "ܒܐܐ", "ܡܠܟܐ", "ܐܒܓܕ", "ܡܫܝܚܐ", "ܒܪ̈ܝܫܝܬ", "ܐܲܒ݂ܵܐ", "ܪ̈ܐ",
         # The abbreviation mark draws a line over the word after it, however long.
         "\u070fܝܗ", "\u070fܐ", "\u070fܫܡܥܘܢ ܒ", "\u070fܩܕܝܫܘܬܐܫܠܡܐ", "ܒ \u070fܫܒ", "\u070f"]
LETTERS = [chr(c) for c in (*range(0x710, 0x711), *range(0x712, 0x730), 0x74D, 0x74E, 0x74F)]
MARKS = [chr(c) for c in (0x711, *range(0x730, 0x74B), 0x308, 0x307, 0x323)]


def random_text(rng):
    text = ""
    for _ in range(rng.randrange(1, 10)):
        text += rng.choice(LETTERS if rng.random() < 0.5 else "ܐܕܪܒܠܘ")
        text += "".join(rng.choices(MARKS, k=rng.choice((0, 0, 0, 1, 1, 2))))
        text += rng.choice(("", "", "", "", "", " ", "\u0640", "\u200c", "\u200d", "܂", "\u070f", "4"))
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--font", type=Path, default=FONT)
    parser.add_argument("--random", type=int, default=400)
    parser.add_argument("--seed", type=int, default=3)
    args = parser.parse_args()

    def reference(text, axes=""):
        return json.loads(subprocess.check_output([
            HARFBUZZ, args.font, text, "--shapers=ot", "--script=syrc", "--direction=rtl", "--utf8-clusters", "--no-glyph-names",
            "--output-format=json", *(["--variations=" + axes] if axes else [])]))

    def compare(case):
        text, axes = case
        result = subprocess.run([args.shape, args.font, text, "--script", "syrc", *(["--variations", axes] if axes else [])], capture_output=True)
        want = reference(text, axes)
        got = [{k: g[k] for k in KEYS} for g in json.loads(result.stdout)] if result.returncode == 0 else result.stderr
        return None if got == want else (case, got, want)

    rng = random.Random(args.seed)
    texts = WORDS + [random_text(rng) for _ in range(args.random)]
    cases = [(t, "") for t in texts] + [(t, "wght=700") for t in texts[:80] if "wght" in args.font.name]
    with ThreadPoolExecutor(4) as pool:
        failures = sorted((f for f in pool.map(compare, cases) if f), key=lambda f: len(f[0][0]))
    for (text, axes), got, want in failures[:5]:
        rows = [got] if isinstance(got, bytes) else [[tuple(g[k] for k in KEYS) for g in run] for run in (got, want)]
        print(axes, ascii(text), *rows, sep="\n  ")
    assert not failures, f"{len(failures)} of {len(cases)} differ"

    def layout(text, *options, fonts=(SANS, args.font)):
        return json.loads(subprocess.check_output([args.otto, "layout", text, *fonts, "--size", "30", *map(str, options)]))["lines"]

    for text in ["ܣܘܪܝܝܐ", "\u070fܫܡܥܘܢ"]:
        runs = layout(text)[0]["runs"]
        assert {r["face"] for r in runs} == {1} and all(r["level"] == 1 for r in runs), runs
        assert [g["g"] for r in runs for g in r["glyphs"]] == [g["g"] for g in reference(text)], text
    assert layout("ܫܠܡܐ") == layout("ܫܠܡܐ", "--letter-spacing", 5)
    assert layout("12 ܫܠܡܐ")[0]["runs"][-1]["level"] == 2
    lines = layout("ܠܫܢܐ ܣܘܪܝܝܐ " * 6, "--width", 250)
    assert len(lines) > 2 and not any(g["missing"] for line in lines for r in line["runs"] for g in r["glyphs"])
    print(f"{len(cases)} Syriac shapes matched HarfBuzz")


if __name__ == "__main__":
    main()
