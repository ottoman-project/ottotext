"""Compare every emoji sequence in Apple Color Emoji with HarfBuzz. Needs macOS and Unicode's emoji-test.txt."""

import argparse
import json
import random
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_shaping import HARFBUZZ

FONT = Path("/System/Library/Fonts/Apple Color Emoji.ttc")
BATCH = 120
CELL = 800  # Every emoji is one em wide.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--sequences", type=Path, required=True, help="emoji-test.txt from unicode.org")
    args = parser.parse_args()
    sequences = ["".join(chr(int(c, 16)) for c in line.split(";")[0].split())
                 for line in args.sequences.read_text().splitlines() if line and line[0] != "#"]
    assert len(sequences) > 4000
    rng = random.Random(5)
    dense = ["".join(rng.choice(sequences) for _ in range(12)) for _ in range(100)]
    batches = [group[i:i + BATCH] for group in (sequences, dense) for i in range(0, len(group), BATCH)]

    def compare(job):
        batch, direction = job
        text = " ".join(batch)
        ours = json.loads(subprocess.check_output(
            [args.shape, FONT, text, "--script", "latn" if direction == "ltr" else "hebr"]))
        theirs = json.loads(subprocess.check_output([
            HARFBUZZ, FONT, text, "--shapers=ot", "--script=latn", "--direction=ltr", "--utf8-clusters",
            "--no-glyph-names", "--output-format=json"]))

        def drawn(glyphs):
            """Final positions. Overlapping parts can be listed in either order, and invisible characters may remain."""
            pen, result = 0, []
            for g in glyphs:
                result.append((pen + g["dx"], g["dy"], g["g"]))
                pen += g["ax"]
            return [pen] + sorted(r for g, r in zip(glyphs, result) if g["ax"] or g["g"] != space)

        space = json.loads(subprocess.check_output([args.shape, FONT, " ", "--script", "latn"]))[0]["g"]
        a, b = drawn(ours), drawn(theirs)
        if direction == "rtl":
            # Right-to-left text mirrors the cells, but never the letters inside a flag.
            assert all(g["ax"] in (0, CELL) for g in theirs)
            b = b[:1] + sorted((b[0] - CELL - x, y, g) for x, y, g in b[1:])
        if a == b:
            return []
        return [(direction, text[:40], [(x, y) for x, y in zip(a, b) if x != y][:4])]

    with ThreadPoolExecutor(4) as pool:
        failures = sum(pool.map(compare, [(b, d) for b in batches for d in ("ltr", "rtl")]), [])
    for failure in failures[:10]:
        print(failure)
    assert not failures, f"{len(failures)} batches differ"
    print(f"{len(sequences)} emoji sequences matched in both directions")


if __name__ == "__main__":
    main()
