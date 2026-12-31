"""Compare Thaana shaping with HarfBuzz, and check Thaana paragraphs."""

import argparse
import json
import random
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_shaping import HARFBUZZ, KEYS

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "tests/fonts/thaana/NotoSansThaana[wght].ttf"
SANS = ROOT / "tests/fonts/source-sans/SourceSans3-Regular.ttf"
WORDS = ["ދިވެހި", "ދިވެހިބަސް", "ދިވެހިރާއްޖެ", "މާލެ", "ތާނަ", "ޝުކުރިއްޔާ", "އައްސަލާމް", "ﷲ", "އަލްޙަމްދު", "ކިޔުން، ލިޔުން", "ޱ"]
LETTERS = [chr(c) for c in (*range(0x780, 0x7A6), 0x7B1)]
VOWELS = [chr(c) for c in range(0x7A6, 0x7B1)]


def random_text(rng):
    text = ""
    for _ in range(rng.randrange(1, 10)):
        text += rng.choice(LETTERS) + "".join(rng.choices(VOWELS, k=rng.choice((0, 1, 1, 1, 1, 2))))
        text += rng.choice(("", "", "", "", "", " ", "\u200c", "\u200d", "،", "؟", "\u0308"))
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--font", type=Path, default=FONT)
    parser.add_argument("--random", type=int, default=300)
    parser.add_argument("--seed", type=int, default=3)
    args = parser.parse_args()

    def reference(text, axes=""):
        return json.loads(subprocess.check_output([
            HARFBUZZ, args.font, text, "--shapers=ot", "--script=thaa", "--direction=rtl", "--utf8-clusters", "--no-glyph-names",
            "--output-format=json", *(["--variations=" + axes] if axes else [])]))

    def compare(case):
        text, axes = case
        result = subprocess.run([args.shape, args.font, text, "--script", "thaa", *(["--variations", axes] if axes else [])], capture_output=True)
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

    runs = layout("ދިވެހި")[0]["runs"]
    assert {r["face"] for r in runs} == {1} and all(r["level"] == 1 for r in runs), runs
    assert [g["g"] for r in runs for g in r["glyphs"]] == [g["g"] for g in reference("ދިވެހި")]
    assert layout("12 ދިވެހި")[0]["runs"][-1]["level"] == 2
    assert [r["face"] for r in layout("OK ދިވެހި")[0]["runs"]] == [0, 1]
    lines = layout("ދިވެހި ބަސް " * 6, "--width", 250)
    assert len(lines) > 2 and not any(g["missing"] for line in lines for r in line["runs"] for g in r["glyphs"])
    for line in layout("ދިވެހިރާއްޖެ", "--width", 30):
        first = line["start"]
        assert not 0x7A6 <= ord("ދިވެހިރާއްޖެ".encode()[first:first + 2].decode()) < 0x7B1, line
    print(f"{len(cases)} Thaana shapes matched HarfBuzz")


if __name__ == "__main__":
    main()
