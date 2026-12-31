"""Compare kerning from old kern tables with HarfBuzz."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from random import Random

from font_fixtures import cov, layout, lookup, sfnt, u16, u32
from test_shaping import HARFBUZZ, KEYS


def pairs(values):
    body = u16(len(values), 0, 0, 0)
    for (left, right), value in sorted(values.items()):
        body += u16(left, right, value & 65535)
    return 0, body


def classes(left, right, rows, header):
    """Format 2 adds two byte offsets, counted from the start of the subtable."""
    width = 2 * len(rows[0])
    tables = [u16(1, len(left), *(16 + header + c * width for c in left)), u16(1, len(right), *(c * 2 for c in right))]
    array = header + 8 + sum(map(len, tables))
    first = u16(1, len(left), *(array + c * width for c in left))
    body = u16(width, header + 8, header + 8 + len(first), array) + first + tables[1]
    return 2, body + b"".join(u16(v & 65535) for row in rows for v in row)


def compact(left, right, rows):
    values = sorted({v for row in rows for v in row})
    body = u16(len(left)) + bytes([len(values), len(rows), len(rows[0]), 0]) + u16(*(v & 65535 for v in values))
    return 3, body + bytes(left) + bytes(right) + bytes(values.index(v) for row in rows for v in row)


def table(apple, *parts, coverage=None):
    out = u32(0x10000, len(parts)) if apple else u16(0, len(parts))
    for kind, body in parts:
        if apple:
            out += u32(8 + len(body)) + bytes([coverage or 0, kind]) + u16(0) + body
        else:
            out += u16(0, 6 + len(body)) + bytes([kind, 1 if coverage is None else coverage]) + body
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--font", type=Path, action="append", default=[], help="also compare this font")
    args = parser.parse_args()
    letters = "abcdef"
    mapping = [(32, 7), *((ord(c), g) for c, g in zip(letters, (1, 2, 5, 6, 0, 0)) if g), (0x5D0, 1), (0x5D1, 2), (0x5D2, 5),
               (0x200B, 7), (0x200D, 7)]
    values = {(1, 2): -81, (2, 1): 40, (2, 5): -7, (5, 5): 33, (6, 1): -120, (7, 1): 9}
    rows = [[0, -50, 31], [-9, 70, -121]]
    left, right = [0, 1, 0, 0, 1, 1, 0], [0, 1, 0, 0, 2, 0, 1]
    cases = 0

    def compare(font, text, script, *features):
        nonlocal cases
        cases += 1
        options = [f"--features={f}" for f in features]
        ours = json.loads(subprocess.check_output([args.shape, font, text, "--script", script,
                                                   *(p for f in features for p in ("--features", f))]))
        theirs = json.loads(subprocess.check_output([
            HARFBUZZ, font, text, "--shapers=ot", "--script=" + script, "--utf8-clusters", "--no-glyph-names",
            "--output-format=json", *options]))
        ours, theirs = ([[g[k] for k in KEYS] for g in run] for run in (ours, theirs))
        assert ours == theirs, (font, text, features, ours, theirs)
        return ours

    with tempfile.TemporaryDirectory() as temp:
        fonts = []

        def font(name, kern, gpos=None):
            fonts.append(Path(temp) / (name + ".ttf"))
            fonts[-1].write_bytes(sfnt(layout({}, []).replace(b"arab", b"DFLT", 1), gpos, mapping=mapping,
                                       extra_tables={"kern": kern}))
            return fonts[-1]

        for apple in (False, True):
            header = 8 if apple else 6
            name = "apple" if apple else "plain"
            first = font(name + "0", table(apple, pairs(values)))
            font(name + "2", table(apple, classes(left, right, rows, header)))
            font(name + "3", table(apple, compact([0, *left], [0, *right], rows)))
            font(name + "all", table(apple, pairs(values), classes(left, right, rows, header), compact([0, *left], [0, *right], rows)))
            # Shifts across the line and vertical pairs do not space letters.
            font(name + "down", table(apple, pairs(values), coverage=0x80 if apple else 0))
        assert compare(first, "ab", "latn")[0][2] == 600 - 41
        random = Random(5)
        for path in fonts:
            for script, alphabet in (("latn", "abcd \u200d"), ("hebr", "\u05d0\u05d1\u05d2 ")):
                for _ in range(6):
                    # HarfBuzz kerns a letter against an invisible joiner that starts the text.
                    text = random.choice(alphabet[:3]) + "".join(random.choice(alphabet) for _ in range(8))
                    compare(path, text, script)
            compare(path, "abcabdab", "latn", "kern=0")
            compare(path, "abababab", "latn", "kern[2:5]=0")
        # Kerning in GPOS takes the place of the old table.
        pair = u16(1, 18, 4, 0, 1, 12) + u16(1, 2, 65536 - 200) + cov(1)
        modern = layout({"kern": [0]}, [lookup(2, pair)]).replace(b"arab", b"DFLT", 1)
        assert compare(font("both", table(False, pairs(values)), modern), "abab", "latn")[0][2] == 400
        good = table(False, pairs(values), classes(left, right, rows, 6), compact([0, *left], [0, *right], rows))
        for n in range(80):
            damaged = bytearray(good)
            for _ in range(3):
                damaged[random.randrange(len(damaged))] = random.randrange(256)
            result = subprocess.run([args.shape, font("bad", bytes(damaged[:random.randrange(4, len(damaged) + 1)])), "abcabd",
                                     "--script", "latn"], capture_output=True)
            assert result.returncode == 0 or b"ShapeError" in result.stderr, result
    for path in args.font:
        for text in ("AVATAR To. Yes, WAVE", "LT Ty P. \u201cA\u201d 1171"):
            compare(path, text, "latn")
    print(f"{cases} kerned runs matched HarfBuzz")


if __name__ == "__main__":
    main()
