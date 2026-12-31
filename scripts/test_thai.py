"""Compare Thai shaping with HarfBuzz and line breaks with ICU, and check Thai paragraphs."""

import argparse
import json
import random
import re
import struct
import subprocess
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from font_fixtures import sfnt, u16, u32
from test_shaping import HARFBUZZ, KEYS
from word_lists import words

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"
THAI = FONTS / "thai/NotoSansThai[wdth,wght].ttf"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"
SAMPLES = [
    "ภาษาไทย", "ที่นี่", "น้ำใจ", "กำ", "ก้ำ", "ปิ่น", "ญู", "ฐุ", "ฎุ", "ป่า", "ฝ้าย", "ฟื้น", "ปี่", "ปั้น", "เก็บ", "พันธุ์", "ศุกร์", "กิ๊ก", "จ๋า",
    "ํ", "ำ", "่", "ก\u0e4d\u0e48", "ก\u0e48\u0e4d", "ก\u0e3a\u0e38", "ก\u0e38\u0e3a", "๑๒๓ ฿", "ฯลฯ ต่างๆ", "Aำ", "กรุงเทพฯ 2026",
]
LETTERS = [chr(c) for c in range(0xE01, 0xE2F)]
MARKS = [chr(c) for c in (0xE31, *range(0xE33, 0xE3B), *range(0xE47, 0xE4F))]
# Expected line breaks from ICU 78, as pieces.
PIECES = [
    "ภาษา|ไทย|เป็น|ภาษา|ที่|สวยงาม",
    "ประเทศไทย|มี|อาหาร|อร่อย|มากมาย",
    "น้ำใจ |ฯลฯ |ต่างๆ",
]


def pua_font(codes):
    codes = sorted(codes)
    count = len(codes) + 1
    return sfnt(None, mapping=[(c, i + 1) for i, c in enumerate(codes)], extra_tables={
        "GPOS": None, "GDEF": None, "maxp": u32(0x10000) + u16(count) + bytes(26), "loca": bytes(2 * count + 2),
        "hmtx": b"".join(u16(500 + i, 0) for i in range(8)) + bytes(2 * (count - 8))})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--conformance", type=Path, required=True)
    parser.add_argument("--icu", type=Path, help="Reference built from tools/conformance/break_reference.c")
    parser.add_argument("--font", type=Path, action="append", default=[], help="Also compare another Thai font")
    parser.add_argument("--random", type=int, default=300)
    parser.add_argument("--breaks", type=int, default=6000)
    args = parser.parse_args()
    rng = random.Random(9)

    def compare(case):
        font, text, axes = case
        options = ["--variations", axes] if axes else []
        got = json.loads(subprocess.check_output([args.shape, font, text, "--script", "thai", *options]))
        want = json.loads(subprocess.check_output([
            HARFBUZZ, font, text, "--shapers=ot", "--script=thai", "--direction=ltr", "--utf8-clusters",
            "--no-glyph-names", "--output-format=json", *(["--variations=" + axes] if axes else [])]))
        got = [{k: g[k] for k in KEYS} for g in got]
        return None if got == want else (font.name, axes, text, [hex(ord(c)) for c in text], got, want)

    # HarfBuzz splits sara am before it sorts marks, so give it sorted ones.
    texts = list(SAMPLES)
    for _ in range(args.random):
        texts.append(unicodedata.normalize("NFC", "".join(rng.choice(LETTERS) + "".join(rng.choices(MARKS, k=rng.choice((0, 1, 1, 2, 3))))
                             for _ in range(rng.randrange(1, 6)))))
    with tempfile.TemporaryDirectory() as temp:
        plain = set(range(0xE01, 0xE3B)) | set(range(0xE3F, 0xE5C)) | {32}
        cases = [(font, t, "") for font in (THAI, *args.font) for t in texts]
        cases += [(THAI, t, "wdth=80,wght=700") for t in texts[:80]]
        for name, extra in (("windows", range(0xF700, 0xF71B)), ("mac", range(0xF884, 0xF89F)), ("none", ())):
            path = Path(temp) / (name + ".ttf")
            path.write_bytes(pua_font(plain | set(extra)))
            cases += [(path, unicodedata.normalize("NFC", t), "") for t in texts[:150]]
        with ThreadPoolExecutor(4) as pool:
            failures = [f for f in pool.map(compare, cases) if f]
    for failure in failures[:5]:
        print(failure)
    assert not failures, f"{len(failures)} of {len(cases)} shapes differ"

    def check_breaks(lines, expected):
        packed = b""
        for line, ends in zip(lines, expected):
            data = line.encode()
            packed += struct.pack(">BHH", 0, len(data), len(ends)) + data + struct.pack(f">{len(ends)}H", *ends)
        with tempfile.NamedTemporaryFile() as cases:
            cases.write(packed)
            cases.flush()
            result = subprocess.run([args.conformance, cases.name], capture_output=True)
        assert result.returncode == 0, (result.stdout, result.stderr)

    def ends(pieces):
        total, result = 0, []
        for piece in pieces:
            total += len(piece.encode())
            result.append(total)
        return result

    check_breaks([p.replace("|", "") for p in PIECES], [ends(p.split("|")) for p in PIECES])
    if args.icu:
        dictionary = words("thai")
        lines = [p.replace("|", "") for p in PIECES] + dictionary[::9]
        for _ in range(args.breaks):
            parts = []
            for _ in range(rng.randrange(1, 14)):
                roll = rng.random()
                if roll < 0.75:
                    parts.append(rng.choice(dictionary))
                elif roll < 0.85:
                    parts.append("".join(rng.choice(LETTERS + MARKS + list("เแโใไะาๆฯ")) for _ in range(rng.randrange(1, 7))))
                else:
                    parts.append(rng.choice([" ", "ๆ", "ฯ", "ๆ ", " (", ") ", "123", "๑๒", "OttoText", "-", "ฯลฯ", "฿"]))
            # ICU also groups words differently after a hyphen with a stray mark, which means nothing in Thai.
            lines.append(re.sub("-(?=[" + "".join(MARKS) + "])", "", "".join(parts)).strip() or "ก")
        output = subprocess.run([args.icu], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True).stdout
        assert len(output.splitlines()) == len(lines)
        # ICU can break between a repetition or abbreviation sign and a stray mark. OttoText never detaches a mark.
        torn = re.compile("[ๆฯ][" + "".join(m for m in MARKS if m != "ำ") + "]")
        expected = []
        for line, found in zip(lines, output.splitlines()):
            skip = {len(line[:m.start() + 1].encode()) for m in torn.finditer(line)}
            expected.append([n for n in map(int, found.split()) if n not in skip])
        check_breaks(lines, expected)
        checked = len(lines)

    def layout(text, *options, fonts=(THAI, SANS)):
        return json.loads(subprocess.check_output([args.otto, "layout", text, *fonts, "--size", "30", *map(str, options)]))["lines"]

    text = PIECES[0].replace("|", "")
    allowed = set(ends(PIECES[0].split("|")))
    data = text.encode()
    for width in (120, 160, 220, 300):
        lines = layout(text, "--width", width)
        stops = [max(r["end"] for r in line["runs"]) for line in lines]
        assert len(lines) > 1 and set(stops) <= allowed, (width, stops)
        assert not any(g["missing"] for line in lines for r in line["runs"] for g in r["glyphs"])
    faces = [r["face"] for r in layout("ภาษาไทย OttoText น้ำ", fonts=(SANS, THAI))[0]["runs"]]
    assert faces[0] == 1 and 0 in faces and faces[-1] == 1
    print(f"{len(cases)} Thai shapes matched HarfBuzz" + (f" and {checked} texts matched ICU" if args.icu else ""))


if __name__ == "__main__":
    main()
