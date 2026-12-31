"""Compare Apple's morx, kerx, ankr and kern tables with HarfBuzz: random small fonts, and the fonts of macOS."""

import argparse
import json
import struct
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from random import Random

from font_fixtures import sfnt, u16, u32
from test_shaping import HARFBUZZ, KEYS

GLYPHS = 8
LETTERS = {"a": 1, "b": 2, "c": 3, "d": 4, "e": 5, "f": 6}
SYSTEM = Path("/System/Library/Fonts")
SAMPLES = (
    ("GeezaPro.ttc", "arab", ("السلام عليكم", "بِسْمِ اللَّهِ", "محمد", "لا")),
    ("Supplemental/Waseem.ttc", "arab", ("السلام عليكم", "محمد")),
    ("Supplemental/Diwan Thuluth.ttf", "arab", ("السلام عليكم", "محمد")),
    ("Supplemental/Farisi.ttf", "arab", ("السلام عليكم", "پاکستان")),
    ("Supplemental/Mishafi.ttf", "arab", ("بِسْمِ اللَّهِ",)),
    ("Supplemental/Al Nile.ttc", "arab", ("بِسْمِ اللَّهِ",)),
    ("Supplemental/Kailasa.ttc", "tibt", ("བཀྲ་ཤིས་བདེ་ལེགས།", "ཨོཾ་མ་ཎི་པདྨེ་ཧཱུྃ")),
    ("Supplemental/Kokonor.ttf", "tibt", ("བཀྲ་ཤིས་བདེ་ལེགས།",)),
    ("Supplemental/DevanagariMT.ttc", "deva", ("हिन्दी", "क्षत्रिय", "र्कि")),
    ("Supplemental/GujaratiMT.ttc", "gujr", ("ક્ષત્રિય", "સ્ત્રી")),
    ("Supplemental/Gurmukhi.ttf", "guru", ("ਪ੍ਰੇਮ ਸਿੰਘ",)),
    ("Supplemental/Thonburi.ttc", "thai", ("ที่นี่มีน้ำใจ",)),
    ("Supplemental/Hoefler Text.ttc", "latn", ("Office fijord", "x\u0302\u0323")),
    ("Supplemental/Zapfino.ttf", "latn", ("Zapfino", "the The Qu", "1st 2nd")),
    ("Helvetica.ttc", "latn", ("AVA To. We", "e\u0301 x\u0302\u0323", "Ω̣̈")),
    ("Supplemental/Skia.ttf", "latn", ("AVA To. We", "1/2")),
    ("Supplemental/NewPeninimMT.ttc", "hebr", ("בְּרֵאשִׁית",)),
)


def s16(value): return value & 65535


def values(random, choices):
    found = [random.choice(choices) for _ in range(GLYPHS)]
    kind = random.choice((0, 2, 4, 6, 8))
    if kind == 0: return u16(0, *found)
    if kind == 8:
        first = random.randrange(3)
        return u16(8, first, GLYPHS - first, *found[first:])
    if kind == 6:
        units = [(g, v) for g, v in enumerate(found) if random.random() < .8] or [(1, found[1])]
        size, body = 4, b"".join(u16(*x) for x in units)
    elif kind == 2:
        units = [(g + 1, g, found[g]) for g in range(0, GLYPHS, 2)]
        size, body = 6, b"".join(u16(*x) for x in units)
    else:
        units = [(3, 0), (GLYPHS - 1, 4)]
        size, start = 6, 12 + 6 * 3
        body = b"".join(u16(last, first, start + 2 * first) for last, first in units)
        return u16(4, 6, 2, 12, 1, 0) + body + u16(65535, 65535, 0) + u16(*found)
    power = 1
    while power * 2 <= len(units): power *= 2
    return u16(kind, size, len(units), size * power, power.bit_length() - 1, size * (len(units) - power)) + body + b"\xff\xff" * (size // 2)


def machine(random, entry, old=False):
    """A state machine whose steps are all random. It stays at a glyph only on the way to a later state, so it always ends."""
    classes, states = 7, 5
    entries, rows = [], []
    for state in range(states):
        row = []
        for _ in range(classes):
            stay = state < states - 1 and random.random() < .15
            entries.append((random.randrange(state + 1, states) if stay else random.randrange(states), stay, entry(random, stay)))
            row.append(len(entries) - 1)
        rows.append(row)
    if old:
        table = u16(1, GLYPHS - 1) + bytes(random.randrange(1, classes) for _ in range(GLYPHS - 1)) + b"\0"
        array = 10 + len(table)
        cells = bytes(i for row in rows for i in row) + b"\0"
        first = array + len(cells)
        body = b"".join(u16(array + state * classes, data[0] | (0x4000 if stay else 0)) for state, stay, data in entries)
        return classes, array, first, table, cells, body
    table = values(random, range(1, classes))
    table += bytes(-len(table) % 4)
    cells = u16(*(i for row in rows for i in row))
    cells += bytes(-len(cells) % 4)
    body = b"".join(u16(state, data[0] | (0x4000 if stay else 0), *data[1:]) for state, stay, data in entries)
    return classes, table, cells, body + bytes(-len(body) % 4)


def extended(parts, extra=()):
    classes, *tables = parts
    tables += extra
    at, offsets = 16 + 4 * len(extra), []
    for table in tables:
        offsets.append(at)
        at += len(table)
    return u32(classes, *offsets) + b"".join(tables)


def flags(random, *bits): return sum(b for b in bits if random.random() < .5)


def rearrangement(random):
    return 0, extended(machine(random, lambda r, _: (flags(r, 0x8000, 0x2000) | r.randrange(16),)))


def contextual(random):
    count = 3
    tables = [values(random, [1, 2, 3, 4, 5, 6, 65535]) for _ in range(count)]
    tables = [t + bytes(-len(t) % 4) for t in tables]
    at, offsets = 4 * count, []
    for t in tables:
        offsets.append(at)
        at += len(t)
    pick = lambda r: r.choice((*range(count), 65535, 65535))
    return 1, extended(machine(random, lambda r, _: (flags(r, 0x8000), pick(r), pick(r))), (u32(*offsets) + b"".join(tables),))


def ligatures(random):
    actions = b"".join(u32((random.randrange(3) << 30) | (random.randrange(0, 3) if i % 4 else 0)) for i in range(11)) + u32(0x80000000)
    parts = u16(*(random.randrange(3) for _ in range(12)))
    result = u16(*(random.randrange(1, 7) for _ in range(140)))
    return 2, extended(machine(random, lambda r, _: (flags(r, 0x8000, 0x2000), r.randrange(11))), (actions, parts, result))


def swash(random):
    return 4, values(random, [1, 2, 3, 4, 5, 6, 65535])


def insertion(random):
    def entry(r, stay):
        # A machine that stayed at glyphs it inserts would never end.
        now, marked = (0, 0) if stay else (r.randrange(3), r.randrange(3))
        return (flags(r, 0x8000, 0x2000, 0x1000, 0x800, 0x400) | now << 5 | marked, r.choice((0, 2, 65535)), r.choice((1, 3, 65535)))
    return 5, extended(machine(random, entry), (u16(*(random.randrange(1, 7) for _ in range(6))),))


def morx(random, kinds):
    body = b""
    for make in kinds:
        kind, data = make(random)
        data += bytes(-len(data) % 4)
        direction = random.choice((0x20000000, 0, 0x60000000, 0x10000000, 0x50000000))
        body += u32(12 + len(data), direction | kind, random.choice((1, 1, 2, 3))) + data
    features = u16(1, 2) + u32(1, 0xffffffff) + u16(1, 3) + u32(0, 0xfffffffe) + u16(37, 1) + u32(2, 0xffffffff)
    return u16(2, 0) + u32(1, 1, 16 + len(features) + len(body), 3, len(kinds)) + features + body


FEAT = u32(0x10000) + u16(2, 0) + u32(0) + u16(1, 2) + u32(36) + u16(0, 256) + u16(37, 2) + u32(44) + u16(0x8000, 257) + u16(2, 256, 3, 256, 0, 257, 1, 257)


def pairs(random):
    found = {(random.randrange(1, 7), random.randrange(1, 7)): random.randrange(-90, 90) for _ in range(12)}
    return 0, u32(len(found), 0, 0, 0) + b"".join(u16(a, b, s16(v)) for (a, b), v in sorted(found.items()))


def spacing(random, scale=1):
    entry = lambda r, _: (flags(r, 0x8000, 0x2000), r.choice((0, scale, 2 * scale, 3 * scale, 65535)))
    return 1, extended(machine(random, entry), (kerns(random),))


def kerns(random):
    # An odd number ends a list. One value resets shifts across the line.
    return u16(*(s16(random.choice((-32768, random.randrange(-60, 60) | random.randrange(2)))) for _ in range(11)), 1, 1, 1, 1, 1, 1, 1, 1)


def grid(random):
    left, right = values(random, (0, 3, 6)), values(random, (0, 1, 2))
    array = u16(*(s16(random.randrange(-90, 90)) for _ in range(9)))
    return 2, u32(6, 28, 28 + len(left), 28 + len(left) + len(right)) + left + right + array


def wide_grid(random):
    left, right = values(random, (0, 3, 6)), values(random, (0, 1, 2))
    array = u16(*(s16(random.randrange(-90, 90)) for _ in range(9)))
    return 6, u32(0) + u16(3, 3) + u32(32, 32 + len(left), 32 + len(left) + len(right)) + left + right + array


def attachment(random):
    kind = random.choice((1, 2))
    size = 4 if kind == 1 else 8
    points = b"".join(u16(*(random.randrange(2) if kind == 1 else s16(random.randrange(-300, 300)) for _ in range(size // 2))) for _ in range(3))
    classes, table, cells, body = machine(random, lambda r, _: (flags(r, 0x8000), r.choice((0, 1, 2, 65535))))
    head = 20
    where = head + len(table) + len(cells) + len(body)
    return 4, u32(classes, head, head + len(table), head + len(table) + len(cells), kind << 30 | where) + table + cells + body + points


def kerx(random, kinds, scale=1):
    body = b""
    for make in kinds:
        kind, data = make(random, scale) if make is spacing else make(random)
        data += bytes(-len(data) % 4)
        cross = 0x40000000 if kind in (0, 1, 2) and random.random() < .3 else 0
        backward = 0x10000000 if kind in (1, 4) and random.random() < .3 else 0
        body += u32(12 + len(data), kind | cross | backward, 0) + data
    return u16(2, 0) + u32(len(kinds)) + body


def anchors(random):
    points = b"".join(u32(2) + u16(*(s16(random.randrange(-300, 600)) for _ in range(4))) for _ in range(GLYPHS))
    lookup = u16(0, *(12 * g for g in range(GLYPHS)))
    lookup += bytes(-len(lookup) % 4)
    return u16(0, 0) + u32(12, 12 + len(lookup)) + lookup + points


def old_kern(random):
    body = b""
    count = random.choice((1, 2))
    for _ in range(count):
        numbers = kerns(random)
        shared = Random(random.random())
        # The list's place depends on the size of the machine, so build that once to measure it.
        def build(where):
            return machine(Random(seed), lambda r, _: (flags(r, 0x8000) | r.choice((0, 0, *(where + 2 * i for i in range(8)))),), old=True)
        seed = shared.random()
        classes, array, first, table, cells, entries = build(0)
        end = first + len(entries)
        classes, array, first, table, cells, entries = build(end)
        data = u16(classes, 10, array, first, end) + table + cells + entries + numbers
        data += bytes(-len(data) % 4)
        body += u32(8 + len(data)) + bytes([random.choice((0, 0x40)), 1]) + u16(0) + data
    return u32(0x10000, count) + body


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--keep", type=Path, help="keep the fonts in this folder")
    args = parser.parse_args()
    random = Random(args.seed)

    def compare(case):
        font, text, script, features = case
        ours = subprocess.run([args.shape, font, text, "--script", script, *(p for f in features for p in ("--features", f))],
                              capture_output=True)
        if ours.returncode: return font.name, ascii(text), script, features, ours.stderr
        theirs = json.loads(subprocess.check_output([
            HARFBUZZ, twin if (twin := font.with_name("twin-" + font.name)).exists() else font, text, "--shapers=ot", "--script=" + script, "--utf8-clusters", "--no-glyph-names",
            "--direction=" + ("rtl" if script in ("arab", "hebr") else "ltr"), "--output-format=json",
            *(["--features=" + ",".join(features)] if features else [])]))
        # HarfBuzz can leave a deleted glyph in the run. Here its bytes go to a neighbor.
        keys = [k for k in KEYS if k != "cl"] if any(g["g"] == 65535 for g in theirs) else KEYS
        runs = [[[g[k] for k in keys] for g in run if g["g"] != 65535] for run in (json.loads(ours.stdout), theirs)]
        if font.name.startswith(("mixed", "rearrangement")) and len(runs[0]) == len(runs[1]) and "cl" in keys:
            # Rules that move glyphs again join more of the text here.
            for a, b in zip(*runs):
                if a[1] <= b[1]: a[1] = b[1]
        return None if runs[0] == runs[1] else (font.name, ascii(text), script, features, *runs)

    mapping = [(32, 7), *((ord(c), g) for c, g in LETTERS.items()), *((0x5D0 + i, i + 1) for i in range(6))]
    substitutions = (rearrangement, contextual, ligatures, swash, insertion)
    # HarfBuzz also deletes what a font inserts next to a deleted glyph, so those rules stay apart.
    together = (substitutions[:4], (rearrangement, insertion))
    kernings = (pairs, spacing, grid, wide_grid, attachment)
    with tempfile.TemporaryDirectory() as temp:
        cases, damaged = [], []
        for number in range(args.rounds):
            for index in range(len(substitutions) + len(kernings) + 3):
                tables = {"feat": FEAT, "GPOS": None}
                # Without glyph classes, no glyph here is a mark. HarfBuzz gives an inserted glyph the class of its neighbor.
                if index in (4, 11, 12) or random.random() < .5: tables["GDEF"] = None
                if index < 5: name, tables["morx"] = substitutions[index].__name__, morx(random, [substitutions[index]])
                elif index < 10: name, kinds = kernings[index - 5].__name__, [kernings[index - 5]]
                elif index == 10: name, tables["kern"] = "old_kern", old_kern(random)
                else:
                    name = "mixed" + str(index)
                    tables["morx"] = morx(random, random.choices(random.choice(together), k=3))
                    kinds = random.choices(kernings, k=2)
                same = random.random()
                if 5 <= index < 10 or index > 10: tables["ankr"], tables["kerx"] = anchors(random), kerx(Random(same), kinds)
                if "kern" in tables: tables["morx"] = morx(random, [swash])
                path = Path(temp) / f"{name}-{number}.ttf"
                path.write_bytes(sfnt(None, mapping=mapping, extra_tables=tables))
                # HarfBuzz reads the lists of contextual kerning by byte. Apple's engine counts numbers, as with Kannada MN.
                if "kerx" in tables: tables["kerx"] = kerx(Random(same), kinds, 2)
                twin = Path(temp) / f"twin-{path.name}"
                twin.write_bytes(sfnt(None, mapping=mapping, extra_tables=tables))
                if args.keep: (args.keep / path.name).write_bytes(path.read_bytes())
                for script, first in (("latn", ord("a")), ("hebr", 0x5D0)):
                    for _ in range(2):
                        text = "".join(chr(first + random.randrange(6)) for _ in range(random.randrange(4, 9)))
                        # HarfBuzz kerns a mark that starts the text. Apple's own engine does not.
                        if index in (5, 7, 8): text = chr(first) + text + chr(first)
                        features = random.choice(([], [], ["liga=0"], ["smcp"], ["liga[2:4]=0"], ["kern=0"]))
                        cases.append((path, text, script, features))
                if number < 4:
                    data = bytearray(path.read_bytes())
                    broken = Path(temp) / f"broken-{name}-{number}.ttf"
                    for _ in range(6): data[random.randrange(300, len(data))] = random.choice((0, 1, 127, 128, 255))
                    broken.write_bytes(data)
                    damaged.append(broken)
        system = [(SYSTEM / name, text, script, []) for name, script, texts in SAMPLES if (SYSTEM / name).exists() for text in texts]
        with ThreadPoolExecutor(4) as pool:
            wrong = [x for x in pool.map(compare, cases + system) if x]
            for path, run in zip(damaged, pool.map(lambda f: subprocess.run([args.shape, f, "abcdef", "--script", "latn"],
                                                                         capture_output=True, timeout=20), damaged)):
                assert run.returncode in (0, 1), (path, run.returncode, run.stderr)
        for item in wrong[:8] if not args.keep else wrong: print(*item, sep="\n  ")
        assert not wrong, f"{len(wrong)} of {len(cases) + len(system)} differ: " + ", ".join(sorted({w[0].split('-')[0] for w in wrong}))
    print(f"{len(cases)} random and {len(system)} system cases of Apple's tables match HarfBuzz")


if __name__ == "__main__":
    main()
