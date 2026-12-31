"""Compare Khmer, Burmese and Lao with HarfBuzz, and check their paragraphs."""

import argparse
import json
import random
import struct
import subprocess
import tempfile
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_indic import chars
from test_shaping import HARFBUZZ, KEYS
from word_lists import words

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"

SCRIPTS = {
    "khmr": {
        "font": FONTS / "khmer/NotoSansKhmer[wdth,wght].ttf", "lang": "km", "list": "khmer", "stack": "\u17d2", "letters": chars((0x1780, 0x17A2)), "ra": "រ",
        "vowels": chars((0x17A5, 0x17B3)), "signs": chars((0x17B6, 0x17C5)), "tops": chars((0x17C9, 0x17D1), 0x17DD), "ends": chars(0x17C6, 0x17C7, 0x17C8),
        # In each script's pieces, | marks a line break from ICU 78.
        "pieces": ["ភាសាខ្មែរ|ជា|ភាសាផ្លូវការ|របស់|ប្រទេស|កម្ពុជា", "ខ្ញុំ|ចូលចិត្ត|រៀន|ភាសាបរទេស |និង|ធ្វើដំណើរ"],
        "words": ["ភាសាខ្មែរ", "ព្រះរាជាណាចក្រកម្ពុជា", "ស្ត្រី", "ក្រៅ", "កោះ", "ក្រោម", "ញ្ញូ", "ញ៉ាំ", "ប៉ា", "ប៊ី", "ធម៌", "ស៊ើ", "ង្រ្គ", "ង្គ្រ", "កេះ", "កៀក",
                  "កើត", "ខ្លឿ", "កៅអី", "◌េ", "េ", "្ក", "្", "ក្", "ក\u200dើ", "ក\u200c៉ី", "ក្ក្ក្រ", "ឲ្យ", "១២៣", "៛១០០", "កំាំ", "ហ្វ៊ី", "ចុះ។", "ឳ្ក", "កេេ", "ក្រេ្រ"],
    },
    "mymr": {
        "font": FONTS / "myanmar/NotoSansMyanmar[wdth,wght].ttf", "lang": "my", "list": "burmese", "stack": "\u1039", "letters": chars((0x1000, 0x1021), 0x103F, 0x104E, (0x1075, 0x1081)),
        "ra": "ရ", "vowels": chars((0x1023, 0x102A)), "signs": chars((0x102B, 0x1032), 0x1036, (0x1084, 0x1086)), "tops": chars((0x103B, 0x103E), 0x105E, 0x1060, 0x1082),
        "ends": chars(0x1037, 0x1038, 0x103A, 0x1063, 0x1064, 0x1087, 0x1089, 0xAA7B),
        "pieces": ["မြန်မာဘာသာ|စကား|သည်|မြန်မာနိုင်ငံ၏ရုံးသုံးဘာသာ|စကား|ဖြစ်သည်", "ကျွန်တော်|စာအုပ်|ဖတ်|ရ|တာ|ကြိုက်|တယ်။"],
        "words": ["မြန်မာဘာသာ", "ကျေးဇူးတင်ပါတယ်", "မင်္ဂလာပါ", "သင်္ကြန်", "ရန်ကုန်မြို့", "ကြွေ", "ကြေ", "ေ", "◌ေ", "ကွှော်", "ဩ", "ဥ\u102e", "ဦး", "ဿ", "င်္", "င်္က", "င်္◌",
                  "တ္တေ", "ဗုဒ္ဓ", "ကိုယ့်", "မြွှေ့", "ကို\u1037", "၁၂၃", "၊။", "ကေေ", "က\ufe00ေ", "ကေ\ufe00", "က္", "္က", "ျ", "ႁႂ်ႈ", "ၵႂၢမ်းတႆး", "က\u200c္က", "က\u200d", "့်", "က့်"],
    },
    "laoo": {
        "font": FONTS / "lao/NotoSansLao[wdth,wght].ttf", "lang": "lo", "list": "lao", "stack": "\u0ebc", "letters": chars((0xE81, 0xEAE)), "ra": "ຣ", "vowels": chars((0xEC0, 0xEC4), 0xEDC, 0xEDD),
        "signs": chars(0xEB0, 0xEB1, (0xEB2, 0xEBD)), "tops": chars((0xEC8, 0xECD)), "ends": chars(0xEB3, 0xEC6, 0xEAF),
        "pieces": ["ພາສາ|ລາວ|ເປັນ|ພາສາ|ທາງການ|ຂອງ|ປະເທດ|ລາວ", "ຂ້ອຍ|ມັກ|ອ່ານ|ປຶ້ມ |ແລະ|ທ່ອງທ່ຽວ"],
        "words": ["ພາສາລາວ", "ສະບາຍດີ", "ນ້ຳ", "ກໍ່", "ຫຼວງພະບາງ", "ຄຳ", "ຄຳ້", "ຄ້ຳ", "ຳ", "ເຮັດວຽກ", "ຢູ່", "ຄັ້ງ", "ໜ້າ", "໑໒໓", "ກັ່ຳ", "ຊື້", "ຍິ້ມ"],
    },
}


def ends(pieces):
    total, result = 0, []
    for piece in pieces:
        total += len(piece.encode())
        result.append(total)
    return result


def random_text(rng, s):
    text = ""
    for _ in range(rng.randrange(1, 4)):
        text += rng.choice(s["vowels"]) if rng.random() < 0.1 else ""
        for i in range(rng.choice((1, 1, 1, 2, 2, 3, 4))):
            # A subscript Ro takes its own path, so test it often.
            text += (s["stack"] if i else "") + (rng.choice(s["letters"]) if rng.random() < 0.7 else s["ra"])
        parts = rng.choices(s["tops"], k=rng.choice((0, 0, 1, 1, 2))) + rng.choices(s["signs"], k=rng.choice((0, 1, 1, 2)))
        if rng.random() < 0.2:
            parts.insert(rng.randrange(len(parts) + 1), s["stack"] if s["lang"] == "lo" else rng.choice(("\u200c", "\u200d", s["stack"])))
        if rng.random() < 0.2:
            rng.shuffle(parts)
        text += "".join(parts) + (rng.choice(s["ends"]) if rng.random() < 0.3 else "")
        text += "င်္" if s["ra"] == "ရ" and rng.random() < 0.1 else ""
        text += rng.choice(("", "", "", "", " ", "-", "2", "◌"))
    # HarfBuzz shapes Lao sara am differently when marks come in an unusual order. OttoText sorts them first.
    return unicodedata.normalize("NFC", text) if s["lang"] == "lo" else text


def random_sentence(rng, s, dictionary):
    parts = []
    for _ in range(rng.randrange(1, 12)):
        roll = rng.random()
        if roll < 0.75:
            parts.append(rng.choice(dictionary))
        elif roll < 0.88:
            parts.append("".join(rng.choices(s["letters"] + s["signs"] + s["vowels"], k=rng.randrange(1, 7))))
        else:
            parts.append(rng.choice((" ", " (", ") ", "123", "OttoText", "-", " ")))
    return "".join(parts).strip() or s["words"][0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--font", nargs=2, action="append", default=[], metavar=("SCRIPT", "FILE"), help="Also compare another font")
    parser.add_argument("--conformance", type=Path, required=True)
    parser.add_argument("--icu", type=Path, help="Reference built from tools/conformance/break_reference.c")
    parser.add_argument("--breaks", type=int, default=4000)
    parser.add_argument("--script", choices=SCRIPTS, action="append", help="Check only these scripts")
    parser.add_argument("--random", type=int, default=500)
    parser.add_argument("--seed", type=int, default=5)
    args = parser.parse_args()

    def reference(tag, font, text, axes=""):
        return json.loads(subprocess.check_output([
            HARFBUZZ, font, text, "--shapers=ot", "--script=" + tag, "--direction=ltr", "--utf8-clusters",
            "--no-glyph-names", "--output-format=json", *(["--variations=" + axes] if axes else [])]))

    def compare(case):
        tag, font, text, axes = case
        result = subprocess.run([args.shape, font, text, "--script", tag, *(["--variations", axes] if axes else [])], capture_output=True)
        want = reference(tag, font, text, axes)
        got = [{k: g[k] for k in KEYS} for g in json.loads(result.stdout)] if result.returncode == 0 else result.stderr
        return None if got == want else (case, got, want)

    chosen = {t: s for t, s in SCRIPTS.items() if not args.script or t in args.script}
    cases = []
    for tag, s in chosen.items():
        rng = random.Random(args.seed)
        texts = s["words"] + [random_text(rng, s) for _ in range(args.random)]
        cases += [(tag, font, t, "") for font in (s["font"], *(Path(f) for t, f in args.font if t == tag)) for t in texts]
        cases += [(tag, s["font"], t, "wdth=80,wght=700") for t in texts[:100]]
    with ThreadPoolExecutor(4) as pool:
        failures = [f for f in pool.map(compare, cases) if f]
    failures.sort(key=lambda f: len(f[0][2]))
    seen = Counter()
    for (tag, font, text, axes), got, want in failures:
        seen[font.name] += 1
        if seen[font.name] <= 6:
            rows = [got] if isinstance(got, bytes) else [[tuple(g[k] for k in KEYS) for g in run] for run in (got, want)]
            print(font.name, axes, ascii(text), *rows, sep="\n  ")
    assert not failures, f"{len(failures)} of {len(cases)} differ: {seen}"

    def layout(text, *options, fonts):
        return json.loads(subprocess.check_output([args.otto, "layout", text, *fonts, "--size", "30", *map(str, options)]))["lines"]

    for tag, s in chosen.items():
        text = s["words"][0]
        run, = layout(text, "--lang", s["lang"], fonts=(SANS, s["font"]))[0]["runs"]
        assert run["face"] == 1
        strip = [{k: g[k] for k in KEYS if k != "cl"} for g in run["glyphs"]]
        assert strip == [{k: g[k] for k in KEYS if k != "cl"} for g in reference(tag, s["font"], text)], text
    def check_breaks(lines, expected):
        packed = b""
        for line, ends in zip(lines, expected):
            data = line.encode()
            packed += struct.pack(">BHH", 0, len(data), len(ends)) + data + struct.pack(f">{len(ends)}H", *ends)
        with tempfile.NamedTemporaryFile() as file:
            file.write(packed)
            file.flush()
            result = subprocess.run([args.conformance, file.name], capture_output=True)
        assert result.returncode == 0, (result.stdout[-600:], result.stderr[-600:])

    for s in chosen.values():
        check_breaks([p.replace("|", "") for p in s["pieces"]], [ends(p.split("|")) for p in s["pieces"]])
        for pieces in s["pieces"]:
            text = pieces.replace("|", "")
            widest = max(layout(p, fonts=(s["font"], SANS))[0]["advance"] for p in pieces.split("|"))
            for width in (int(widest) + 2, int(widest * 1.3), int(widest * 1.7)):
                lines = layout(text, "--width", width, fonts=(s["font"], SANS))
                stops = {max(r["end"] for r in line["runs"]) for line in lines}
                assert len(lines) > 1 and stops <= set(ends(pieces.split("|"))), (width, stops)
                assert not any(g["missing"] for line in lines for r in line["runs"] for g in r["glyphs"])
        if args.icu:
            rng, dictionary = random.Random(args.seed), words(s["list"])
            lines = [w.replace(" ", "") for w in dictionary[::29]] + [random_sentence(rng, s, dictionary) for _ in range(args.breaks)]
            output = subprocess.run([args.icu], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True).stdout.splitlines()
            assert len(output) == len(lines)
            check_breaks(lines, [list(map(int, found.split())) for found in output])
            print(f"{len(lines)} {s['list']} texts broke where ICU breaks them")
    print(f"{len(cases)} shapes in {len(chosen)} scripts matched HarfBuzz")


if __name__ == "__main__":
    main()
