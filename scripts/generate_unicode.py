#!/usr/bin/env python3
"""Generate compact shaping properties from the pinned Unicode 17 inputs."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import struct

from universal_scripts import components

ROOT = Path(__file__).resolve().parent.parent


def matra_place(cp, value):
    """Where a vowel sign sorts among the consonants. Zero is after below-base consonants."""
    left, last, below, before, main = 16, 32, 48, 64, 80
    if value == "Left":
        return left
    if cp == 0xA51:
        return below
    if 0x980 <= cp <= 0x9FF or 0xD00 <= cp <= 0xD7F:
        return last if value in ("Right", "Left_And_Right") or cp >= 0xD00 and value == "Bottom" else 0
    if 0xB00 <= cp <= 0xB7F:
        return main if value in ("Top", "Top_And_Left") else 0 if value == "Bottom" else last
    if 0xA00 <= cp <= 0xA7F:
        return last
    if 0xA80 <= cp <= 0xAFF or 0xB80 <= cp <= 0xBFF:
        return 0 if value == "Top" else last
    if 0xC00 <= cp <= 0xC7F:
        return 0 if value in ("Right", "Top_And_Right") and cp > 0xC42 else before
    if 0xC80 <= cp <= 0xCFF:
        return 0 if value in ("Right", "Top_And_Right") and 0xCC3 <= cp <= 0xCD6 else before
    return last if value in ("Right", "Left_And_Right") and cp >= 0x980 else 0


def indic_properties(sources):
    # The low nibble identifies a syllable component. The next three bits place a vowel sign.
    # Bit 7 marks a vowel sign that can follow a nasal sign. On component 14 it marks a
    # letter that stacks the next one instead of a dot reph.
    categories = {
        "Consonant": 1, "Vowel_Independent": 2, "Consonant_Placeholder": 3,
        "Number": 3, "Nukta": 4, "Virama": 5, "Joiner": 6, "Non_Joiner": 7,
        "Vowel_Dependent": 8, "Pure_Killer": 8, "Bindu": 9, "Visarga": 9, "Gemination_Mark": 9, "Cantillation_Mark": 10,
        "Consonant_With_Stacker": 14 | 128, "Avagraha": 11, "Consonant_Dead": 1, "Syllable_Modifier": 9,
        "Consonant_Preceding_Repha": 14, "Consonant_Medial": 15,
    }
    props = bytearray(0x110000)
    for name in ("IndicSyllabicCategory", "IndicPositionalCategory"):
        for line in sources[name + ".txt"].splitlines():
            fields = line.partition("#")[0].strip().split(";")
            if len(fields) != 2:
                continue
            bounds = fields[0].strip().split("..")
            value = fields[1].strip()
            for cp in range(int(bounds[0], 16), int(bounds[-1], 16) + 1):
                if not (0x900 <= cp <= 0xD7F or 0x1CD0 <= cp <= 0x1CFF or
                        0xA8E0 <= cp <= 0xA8FF or 0x11B00 <= cp <= 0x11B5F or
                        cp in (0xA0, 0x200C, 0x200D, 0x25CC)):
                    continue
                if name == "IndicSyllabicCategory":
                    props[cp] = categories.get(value, 0)
                elif props[cp] == 8:
                    props[cp] |= matra_place(cp, value)
    # Tone marks that behave like vowel signs, and the letters that carry Gurmukhi vowels.
    props[0xA51] = 8 | matra_place(0xA51, "Bottom")
    props[0xA40] |= 128
    for cp in (0xA72, 0xA73, 0x1CF5, 0x1CF6):
        props[cp] = 1
    props[0xAFB] = props[0xB55] = 4
    for cp in (0x2D, 0x9FC, 0xC80, 0xD04, *range(0x30, 0x3A), 0xD7, *range(0x2010, 0x2016), 0x2022, *range(0x25FB, 0x25FF)):
        props[cp] = 3
    for cp in (0x953, 0x954):
        props[cp] = 9
    for cp in (*range(0x1CE2, 0x1CE9), 0x1CED):
        props[cp] = 10
    for cp in (*range(0xA8F2, 0xA8F8), *range(0x1CE9, 0x1CED), *range(0x1CEE, 0x1CF2)):
        props[cp] = 11
    for cp in (0x930, 0x9B0, 0x9F0, 0xA30, 0xAB0, 0xB30, 0xBB0, 0xC30, 0xCB0, 0xD30):
        props[cp] = 12
    props[0x25CC] = 13
    return props


def southeast_properties(sources, props):
    """Syllable components of Khmer and Myanmar, numbered as in src/southeast.yugo."""
    shared = {"Consonant": 1, "Consonant_Dead": 1, "Consonant_Head_Letter": 1, "Vowel": 2, "Vowel_Independent": 2,
              "Consonant_Placeholder": 3, "Number": 3, "Tone_Mark": 4, "Nukta": 4, "Invisible_Stacker": 5, "Virama": 5,
              "Bindu": 9, "Visarga": 9, "Syllable_Modifier": 9, "Cantillation_Mark": 10, "Consonant_With_Stacker": 31}
    signs = {"Vowel_Dependent", "Pure_Killer", "Consonant_Killer"}
    sides = {"Top": 16, "Top_And_Left": 16, "Bottom": 17, "Top_And_Bottom": 17, "Top_And_Bottom_And_Left": 17, "Left": 18}
    places = {}
    for name in ("IndicPositionalCategory", "IndicSyllabicCategory"):
        for line in sources[name + ".txt"].splitlines():
            fields = [x.strip() for x in line.partition("#")[0].split(";")]
            if len(fields) != 2:
                continue
            bounds = fields[0].split("..")
            for cp in range(int(bounds[0], 16), int(bounds[-1], 16) + 1):
                if not (0x1000 <= cp <= 0x109F or 0x1780 <= cp <= 0x17FF or 0xA9E0 <= cp <= 0xA9FF or
                        0xAA60 <= cp <= 0xAA7F or 0x116D0 <= cp <= 0x116FF):
                    continue
                if name == "IndicPositionalCategory":
                    places[cp] = sides.get(fields[1], 19)
                else:
                    props[cp] = places[cp] if fields[1] in signs else shared.get(fields[1], 0)
    for value, codes in {
        12: (0x179A, 0x1004, 0x101B, 0x105A), 20: (0x17C9, 0x17CA, 0x17CC), 21: (0x17C6, 0x17CB, *range(0x17CD, 0x17D2)),
        22: (0x17C7, 0x17C8, 0x17D3, 0x17DD), 3: (0x17D9, 0x104A), 1: (0x104E,), 10: (0x1032, 0x1036), 23: (0x103A,), 24: (0x103E,),
        25: (0x103C,), 26: (0x103D, 0x1082), 27: (0x103B, 0x105E, 0x105F), 28: (0x1060,),
        29: (0x1063, 0x1064, *range(0x1069, 0x106E), 0xAA7B), 9: (0x1038, *range(0x1087, 0x108E), 0x108F, *range(0x109A, 0x109D)),
    }.items():
        for cp in codes:
            props[cp] = value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    directory = ROOT / "data/unicode"
    manifest = json.loads((directory / "manifest.json").read_text())
    sources = {}
    for name, info in manifest["files"].items():
        raw = gzip.decompress((directory / name).read_bytes())
        if hashlib.sha256(raw).hexdigest() != info["sha256"]:
            raise ValueError("Unicode checksum mismatch: " + name)
        sources[info["source"]] = raw.decode()
    joining, combining, flags = (bytearray(0x110000) for _ in range(3))
    letters = set()
    spacing = []
    # Symbols that Unicode counts as punctuation but that still take emphasis marks, from CSS Text Decoration.
    emphasized = set(map(ord, "#%‰‱٪؉؊&⁊@§¶⁋⁓〽﹟﹪﹠﹫＃％＆＠"))
    for line in sources["UnicodeData.txt"].splitlines():
        fields = line.split(";")
        code = int(fields[0], 16)
        if fields[2].startswith("L"): letters.add(code)
        combining[code] = int(fields[3])
        if fields[2] == "Nd": flags[code] |= 32  # automatic fraction numerator and denominator
        if fields[2].startswith("M"):
            flags[code] |= 1
        if fields[2][0] in "NPSZ" or fields[2] == "Cc":
            flags[code] |= 16  # permits the following Indic word-initial form
        if fields[2] in ("Mc", "Me"): spacing.append(code)
        if fields[2][0] in "ZPC" and code not in emphasized: flags[code] |= 128
        if fields[9] == "Y": flags[code] |= 4
        if fields[4] in ("L", "EN", "AN", "LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI", "B", "S"):
            flags[code] |= 8
    for filename in ("extracted/DerivedJoiningType.txt", "Scripts.txt", "DerivedCoreProperties.txt"):
        for line in sources[filename].splitlines():
            fields = [x.strip() for x in line.split("#")[0].split(";")]
            if len(fields) < 2:
                continue
            limits = fields[0].split("..")
            start, end = int(limits[0], 16), int(limits[-1], 16) + 1
            if filename.startswith("extracted"):
                value = {"U": 0, "R": 1, "L": 2, "D": 3, "C": 4, "T": 5}[fields[1]]
                joining[start:end] = bytes([value]) * (end - start)
            elif filename == "Scripts.txt" and fields[1] == "Arabic":
                for i in range(start, end):
                    if i in letters: flags[i] |= 64
            elif filename == "Scripts.txt" and fields[1] not in ("Arabic", "Common", "Inherited"):
                for i in range(start, end): flags[i] |= 8
            elif filename == "DerivedCoreProperties.txt" and fields[1] == "Default_Ignorable_Code_Point":
                for i in range(start, end): flags[i] |= 2
    for code in spacing: joining[code] |= 8
    # Reject line controls, while preserving NUL as an explicitly missing glyph.
    flags[9] |= 8
    indic = indic_properties(sources)
    southeast_properties(sources, indic)
    for cp, value in components(sources).items():
        indic[cp] = value
    unique, page_data, directory = {}, bytearray(), bytearray()
    for first in range(0, len(flags), 256):
        page = bytes(v for cp in range(first, first+256) for v in (joining[cp],combining[cp],flags[cp],indic[cp]))
        if page not in unique:
            unique[page] = len(unique)
            page_data.extend(page)
        directory.extend(struct.pack("<H",unique[page]))
    content = "// Generated by scripts/generate_unicode.py from Unicode 17.0.0.\n"
    mirrors = bytearray()
    for line in sources["BidiMirroring.txt"].splitlines():
        fields = line.split("#")[0].strip().split(";")
        if len(fields) == 2:
            mirrors.extend(struct.pack("<II", *(int(x.strip(), 16) for x in fields)))
    content += "\nfunc mirroring_data() -> StaticBytes {\n    return b\"" + "".join("\\x%02x" % x for x in mirrors) + "\"\n}\n"
    outputs = {"unicode_tables.yugo":content.encode(), "assets/shaping_index.bin":directory, "assets/shaping_pages.bin":page_data}
    for name,data in outputs.items():
        path = ROOT / "src" / name
        if args.check:
            if path.read_bytes() != data: raise ValueError("Unicode table needs regeneration: " + name)
        else: path.write_bytes(data)
    print(f"Unicode 17.0.0 shaping properties: {len(unique)} unique pages")

if __name__ == "__main__":
    main()
