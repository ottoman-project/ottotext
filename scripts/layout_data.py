"""Compile Unicode 17 paragraph properties and ordered UAX 14 rules from the pinned UCD."""

import argparse
import gzip
import hashlib
import html
import json
import re
import struct
from pathlib import Path

from universal_scripts import NAMES, SCRIPTS
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/unicode"
OUT = ROOT / "src"
UCD_HASH = "2066d1909b2ea93916ce092da1c0ee4808ea3ef8407c94b4f14f5b7eb263d28e"
INPUTS = [
    "extracted/DerivedBidiClass.txt",
    "LineBreak.txt",
    "VerticalOrientation.txt",
    "EastAsianWidth.txt",
    "BidiBrackets.txt",
    "emoji/emoji-data.txt",
    "auxiliary/LineBreakTest.html",
    "DerivedNormalizationProps.txt",
]
BIDI = (
    "L R AL EN ES ET AN CS B S WS ON NSM BN LRE RLE LRO RLO PDF LRI RLI FSI PDI".split()
)
SCRIPT = ["Common", "Inherited", "Latin", "Cyrillic", "Arabic", "Han", "Other", "Devanagari", "Hiragana", "Katakana", "Hangul", "Hebrew", "Thai", "Bengali", "Tamil", "Gujarati", "Gurmukhi", "Telugu", "Kannada", "Malayalam", "Khmer", "Myanmar", "Lao", "Oriya", "Syriac", "Thaana"]
FLAGS = dict(east=1, pi=2, pf=4, pict_unassigned=8, simple_nfc=16)
SIZE = 0x110000


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--archive", type=Path)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    def write(path, b):
        if args.check:
            if not path.exists() or path.read_bytes() != b:
                raise ValueError(str(path) + " differs")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b)

    if args.archive:
        if hashlib.sha256(args.archive.read_bytes()).hexdigest() != UCD_HASH:
            raise ValueError("UCD digest")
        with ZipFile(args.archive) as archive:
            hashes = {}
            for name in INPUTS:
                raw = archive.read(name)
                hashes[name] = hashlib.sha256(raw).hexdigest()
                write(
                    DATA / (name.replace("/", "_") + ".gz"), gzip.compress(raw, mtime=0)
                )
            write(
                DATA / "layout-manifest.json",
                (json.dumps(hashes, indent=2) + "\n").encode(),
            )
    hashes = json.loads((DATA / "layout-manifest.json").read_text())

    def read(name):
        raw = gzip.decompress((DATA / (name.replace("/", "_") + ".gz")).read_bytes())
        if name in hashes and hashlib.sha256(raw).hexdigest() != hashes[name]:
            raise ValueError(name)
        return raw.decode()

    def ranges(name):
        for line in read(name).splitlines():
            parts = line.split("#")[0].strip().split(";")
            if len(parts) >= 2:
                lo, *hi = parts[0].strip().split("..")
                yield int(lo, 16), int(hi[0] if hi else lo, 16) + 1, parts[1].strip()

    def setrange(buf, a, b, v):
        buf[a:b] = bytes([v]) * (b - a)

    bidi = bytearray(SIZE)
    script = bytearray([6]) * SIZE
    flags = bytearray(SIZE)
    lb = bytearray(SIZE)
    cats = bytearray(SIZE)
    raw_ucd = read("UnicodeData.txt")
    vertical_forms = {}
    for line in raw_ucd.splitlines():
        c, name, cat, _, _, decomp, *_ = line.split(";")
        c = int(c, 16)
        if 0xFE10 <= c <= 0xFE48 and decomp.startswith("<vertical>"):
            base = int(decomp.split()[1], 16)
            # CJK presentation forms correspond to the fullwidth punctuation.
            if base < 128:
                base += 0xFEE0
            vertical_forms[0xFE4F if c == 0xFE34 else base] = c
        val = 2 if cat in ("Mn", "Mc") else 1
        if name.endswith(", First>"):
            first = c
        elif name.endswith(", Last>"):
            setrange(cats, first, c + 1, val)
        else:
            cats[c] = val
        if cat == "Me":
            flags[c] |= 128
        if cat == "Pi":
            flags[c] |= FLAGS["pi"]
        if cat == "Pf":
            flags[c] |= FLAGS["pf"]
    write(OUT / "assets/vertical_forms.bin",
          b"".join(struct.pack("<II", a, b) for a, b in sorted(vertical_forms.items())))
    # NFC_Quick_Check defaults to Yes, including the interior of CJK First/Last ranges.
    uncertain = bytearray(SIZE)
    for line in read("DerivedNormalizationProps.txt").splitlines():
        parts = [v.strip() for v in line.split("#")[0].split(";")]
        if len(parts) < 3 or parts[1] != "NFC_QC" or parts[2] == "Y":
            continue
        bounds = parts[0].split("..")
        setrange(uncertain, int(bounds[0], 16), int(bounds[-1], 16) + 1, 1)
    for cp in range(SIZE):
        if not uncertain[cp]:
            flags[cp] |= FLAGS["simple_nfc"]
    missing = {
        "Left_To_Right": "L",
        "Right_To_Left": "R",
        "Arabic_Letter": "AL",
        "European_Terminator": "ET",
    }
    for lo, hi, k in re.findall(
        r"@missing: ([0-9A-F]+)\.\.([0-9A-F]+); (\w+)",
        read("extracted/DerivedBidiClass.txt"),
    ):
        setrange(bidi, int(lo, 16), int(hi, 16) + 1, BIDI.index(missing[k]))
    for a, b, k in ranges("extracted/DerivedBidiClass.txt"):
        setrange(bidi, a, b, BIDI.index(k))
    for a, b, k in ranges("Scripts.txt"):
        setrange(script, a, b, SCRIPT.index(k) if k in SCRIPT else len(SCRIPT) + NAMES.index(k) if k in NAMES else 6)
    for a, b, k in ranges("VerticalOrientation.txt"):
        orientation = {"R": 0, "U": 1, "Tu": 2, "Tr": 3}[k] << 5
        for i in range(a, b):
            flags[i] |= orientation
    for a, b, k in ranges("EastAsianWidth.txt"):
        if k in ("W", "H", "F"):
            for i in range(a, b):
                flags[i] |= FLAGS["east"]
    for a, b, k in ranges("emoji/emoji-data.txt"):
        if k == "Extended_Pictographic":
            for i in range(a, b):
                if not cats[i]:
                    flags[i] |= FLAGS["pict_unassigned"]
    presentation = sorted((a, b) for a, b, k in ranges("emoji/emoji-data.txt") if k == "Emoji_Presentation")
    write(OUT / "assets/emoji_presentation.bin", b"".join(struct.pack("<II", a, b) for a, b in presentation))
    classes = ["AL"] + sorted({k for _, _, k in ranges("LineBreak.txt")} - {"AL"})
    for a, b, k in ranges("LineBreak.txt"):
        if k in ("AI", "SG", "XX"):
            k = "AL"
        if k == "CJ":
            k = "NS"
        if k == "SA":
            for i in range(a, b):
                lb[i] = classes.index("CM" if cats[i] == 2 else "AL")
        else:
            setrange(lb, a, b, classes.index(k))
    pages = {}
    directory = bytearray()
    for base in range(0, SIZE, 256):
        page = bytearray(1024)
        for j, t in enumerate((bidi, script, lb, flags)):
            page[j::4] = t[base : base + 256]
        key = bytes(page)
        directory.extend(struct.pack("<H", pages.setdefault(key, len(pages))))
    write(OUT / "assets/layout_pages.bin", b"".join(pages))
    write(OUT / "assets/layout_index.bin", directory)
    brackets = bytearray()
    for line in read("BidiBrackets.txt").splitlines():
        v = line.split("#")[0].strip()
        if v:
            a, b, k = map(str.strip, v.split(";"))
            brackets.extend(struct.pack("<IIB", int(a, 16), int(b, 16), k == "o"))
    write(OUT / "assets/brackets.bin", brackets)
    constants = "// Generated from Unicode 17 by scripts/layout_data.py.\n"
    for prefix, items in [("bidi", BIDI), ("script", SCRIPT), ("lb", classes)]:
        for i, k in enumerate(items):
            constants += f"const {prefix}_{k.lower()}: Int = {i}\n"
    constants += f"const script_universal: Int = {len(SCRIPT)}\n"
    tags = b"".join(s[1].ljust(4).encode() for s in SCRIPTS)
    modes = bytes(("joins" in s) | ("rtl" in s) << 1 for s in SCRIPTS)
    for name, data in (("tags", tags), ("flags", modes)):
        constants += f'func universal_{name}() -> StaticBytes {{ return b"' + "".join(f"\\x{b:02x}" for b in data) + '" }\n'
    for k, i in FLAGS.items():
        constants += f"const flag_{k}: Int = {i}\n"
    write(OUT / "layout_constants.yugo", constants.encode())
    rules = re.findall(
        r"name='r([\d.]+)'.*?</th><td[^>]*>(.*?)</td><td>(.*?)</td><td>(.*?)</td>",
        read("auxiliary/LineBreakTest.html"),
    )
    specials = {
        "EastAsian": "east",
        "QU_Pi": "pi",
        "QU_Pf": "pf",
        "QUmPi": "pi",
        "QUmPf": "pf",
        "ExtPictUnassigned": "pict_unassigned",
    }

    def atom(token, index):
        ref = f"lb_info(rows,{index})"
        if token == "sot":
            return f"{index} < 0"
        if token == "eot":
            return f"{index} >= rows.count"
        if token == "Any":
            return "true"
        if token == "DottedCircle":
            return f"{ref}.code == 0x25cc"
        if token in specials:
            mask = f"({ref}.flags & flag_{specials[token]})"
            if token.startswith("QU"):
                return f"({ref}.kind == lb_qu && {mask} {'==' if 'm' in token else '!='} 0)"
            return f"{mask} != 0"
        if token.endswith("mEastAsian"):
            return f"({ref}.kind == lb_{token[:2].lower()} && ({ref}.flags & flag_east) == 0)"
        return f"{ref}.kind == lb_{token.lower()}"

    def expression(raw, left):
        raw = html.unescape(raw).strip()
        if not raw:
            return []
        if " | " in raw and "(" not in raw and "[" not in raw:
            raw = "(" + raw + ")"
        groups = re.findall(r"\([^)]*\)\*?|\[[^\]]*\]|\w+\*?", raw)
        index = "l" if left else "r"
        checks = []
        for g in reversed(groups) if left else groups:
            if g.endswith("*"):
                index = f"lb_info(rows,{index})." + (
                    "before_spaces" if g == "SP*" else "before_numeric"
                )
                continue
            terms = []
            for choice in g.strip("()").split("|"):
                tokens = re.findall(r"\w+", choice)
                check = " || ".join(atom(t, index) for t in tokens)
                if "^" in choice:
                    check = f"({index} >= 0 && {index} < rows.count && !({check}))"
                terms.append(check)
            check = " || ".join(terms)
            checks.append("(" + check + ")")
            index += " - 1" if left else " + 1"
        return checks

    out = "// Generated ordered UAX 14 rules for significant characters after LB9/LB10.\nfunc line_opportunity(_ rows: ReadSpan<LineChar>,_ r: Int) -> Bool {\n    let l = r-1\n"
    for n, left, op, right in rules:
        if float(n) <= 10:
            continue
        if n in ("30.11", "30.12"):
            if n == "30.11":
                out += "    if rows[l].kind == lb_ri && rows[r].kind == lb_ri { return rows[l].regional % 2 == 0 } // LB30a\n"
            continue
        tests = expression(left, True) + expression(right, False)
        if n == "999.0":
            break
        out += (
            "    if "
            + " && ".join(tests)
            + " { return "
            + ("true" if op == "÷" else "false")
            + " } // LB"
            + n
            + "\n"
        )
    write(OUT / "line_rules.yugo", (out + "    return true\n}\n").encode())


if __name__ == "__main__":
    main()
