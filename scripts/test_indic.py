"""Compare Bengali, Tamil and five more Indic scripts with HarfBuzz, and check their paragraphs."""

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

from test_shaping import HARFBUZZ, KEYS

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"


def chars(*ranges):
    return [chr(c) for r in ranges for c in (range(r[0], r[1] + 1) if isinstance(r, tuple) else (r,))
            if unicodedata.category(chr(c)) != "Cn"]


SCRIPTS = {
    "beng": {
        "font": FONTS / "bengali/NotoSansBengali[wdth,wght].ttf", "lang": "bn", "halant": "\u09cd", "nukta": "\u09bc", "ra": "র",
        "letters": chars((0x995, 0x9A8), (0x9AA, 0x9B0), 0x9B2, (0x9B6, 0x9B9), 0x9CE, 0x9DC, 0x9DD, 0x9DF, 0x9F0, 0x9F1),
        "vowels": chars((0x985, 0x98C), 0x98F, 0x990, 0x993, 0x994, 0x9E0, 0x9E1),
        "signs": chars((0x9BE, 0x9C4), 0x9C7, 0x9C8, 0x9CB, 0x9CC, 0x9D7, 0x9E2, 0x9E3), "ends": chars((0x981, 0x983), 0x9BD, 0x9FE),
        "words": ["আমার সোনার বাংলা", "আমি তোমায় ভালোবাসি", "রবীন্দ্রনাথ ঠাকুর", "কর্ম", "র্ক্ষি", "র‍্যাব", "র্যাব", "ক্ষুধা", "স্ত্রী", "কৌ", "কোঁ",
                  "শ্রদ্ধা", "বিশ্ববিদ্যালয়", "ড়", "ড\u09bc", "ঢ়া", "য়", "য\u09bc", "ৎ", "অ্যা", "এ্যা", "দুঃখ", "চাঁদ", "১৯৭১ সালে", "উজ্জ্বল", "ৰ্ক",
                  "কর্তৃক", "পূর্ণিমা", "ন্ত্ৰ", "অা", "ঋৃ", "◌ি", "ি", "ক্\u200cষ", "ক্\u200dষ", "গুরু", "হৃদয়", "রূপ", "শুভ", "কি।", "র্", "নির্মাণ"],
    },
    "taml": {
        "font": FONTS / "tamil/NotoSansTamil[wdth,wght].ttf", "lang": "ta", "halant": "\u0bcd", "nukta": "", "ra": "ர",
        "letters": chars(0xB95, 0xB99, 0xB9A, 0xB9C, 0xB9E, 0xB9F, 0xBA3, 0xBA4, (0xBA8, 0xBAA), (0xBAE, 0xBB9)),
        "vowels": chars(0xB83, (0xB85, 0xB8A), (0xB8E, 0xB90), (0xB92, 0xB94)),
        "signs": chars((0xBBE, 0xBC2), (0xBC6, 0xBC8), (0xBCA, 0xBCC), 0xBD7), "ends": chars(0xB82),
        "words": ["தமிழ்", "யாதும் ஊரே யாவரும் கேளிர்", "க்ஷ", "க்ஷே", "ஸ்ரீ", "ஶ்ரீ", "கொ", "கோ", "கௌ", "க\u0bc6\u0bbe", "க\u0bc7\u0bbe", "க\u0bc6\u0bd7", "ஔ",
                  "ஒ\u0bd7", "டி", "டீ", "து", "தூ", "னை", "ஃபோன்", "வணக்கம்", "நன்றி", "அூ", "◌ெ", "ெ", "க்\u200cஷ", "க்\u200dஷ", "௧௨௩", "கெ க ௐ ௹", "கா2"],
    },
    "orya": {
        "font": FONTS / "oriya/NotoSansOriya[wdth,wght].ttf", "lang": "or", "halant": "\u0b4d", "nukta": "\u0b3c", "ra": "ର",
        "letters": chars((0xB15, 0xB28), (0xB2A, 0xB30), 0xB32, 0xB33, (0xB35, 0xB39), 0xB5C, 0xB5D, 0xB5F, 0xB71),
        "vowels": chars((0xB05, 0xB0C), 0xB0F, 0xB10, 0xB13, 0xB14, 0xB60, 0xB61),
        "signs": chars((0xB3E, 0xB44), 0xB47, 0xB48, 0xB4B, 0xB4C, 0xB56, 0xB57, 0xB62, 0xB63), "ends": chars((0xB01, 0xB03), 0xB3D, 0xB55),
        "words": ["ଓଡ଼ିଆ ଭାଷା", "କର୍ମ", "ର୍କି", "ର୍କିଁ", "କିଁ", "କ୍ଷେତ୍ର", "ସ୍ତ୍ରୀ", "ଶ୍ରୀ", "ଜ୍ଞାନ", "କୋ", "କୈ", "କୌ", "କ\u0b47\u0b3e", "କ\u0b47\u0b56", "କ\u0b47\u0b57",
                  "ର୍\u200dକ", "କ୍\u200cଷ", "କ୍\u200dଷ", "ଅା", "ଏ\u0b57", "ଓ\u0b57", "◌ି", "େ", "୧୨୩", "ୱ", "କ୍ୱ", "ଢ଼", "ଓଡିଶା", "ବିଦ୍ୟାର୍ଥୀ", "ର୍", "ୟ", "ଯ଼"],
    },
    "gujr": {
        "font": FONTS / "gujarati/NotoSansGujarati[wdth,wght].ttf", "lang": "gu", "halant": "\u0acd", "nukta": "\u0abc", "ra": "ર",
        "letters": chars((0xA95, 0xAA8), (0xAAA, 0xAB0), 0xAB2, 0xAB3, (0xAB5, 0xAB9), 0xAF9),
        "vowels": chars((0xA85, 0xA8D), (0xA8F, 0xA91), 0xA93, 0xA94, 0xAE0, 0xAE1),
        "signs": chars((0xABE, 0xAC5), (0xAC7, 0xAC9), (0xACB, 0xACC), 0xAE2, 0xAE3), "ends": chars((0xA81, 0xA83), 0xABD, (0xAFA, 0xAFF)),
        "words": ["ગુજરાતી ભાષા", "ક્ષત્રિય", "શ્રી", "જ્ઞાન", "કર્મ", "ર્કિ", "સ્ત્રી", "વિદ્યાર્થી", "ર્\u200dક", "ક્\u200cષ", "ક્\u200dષ", "ફ઼િ", "અા", "અૉ",
                  "ૅા", "◌િ", "િ", "ર્", "પ્રેમ", "ટ્ર", "દ્ધિ", "હૃદય", "રૂપિયા", "૧૨૩", "ૐ", "કૉફી", "ર્કો્"],
    },
    "guru": {
        "font": FONTS / "gurmukhi/NotoSansGurmukhi[wdth,wght].ttf", "lang": "pa", "halant": "\u0a4d", "nukta": "\u0a3c", "ra": "ਰ",
        "letters": chars((0xA15, 0xA28), (0xA2A, 0xA30), 0xA32, 0xA33, 0xA35, 0xA36, 0xA38, 0xA39, (0xA59, 0xA5C), 0xA5E),
        "vowels": chars((0xA05, 0xA0A), 0xA0F, 0xA10, 0xA13, 0xA14, 0xA72, 0xA73),
        "signs": chars((0xA3E, 0xA42), 0xA47, 0xA48, 0xA4B, 0xA4C, 0xA51), "ends": chars((0xA01, 0xA03), 0xA70, 0xA71, 0xA75),
        "words": ["ਪੰਜਾਬੀ ਬੋਲੀ", "ਸ੍ਰੀ", "ਪ੍ਰੇਮ", "ਗੁਰਮੁਖੀ", "ਪੜ੍ਹਨਾ", "ਸ੍ਵੈ", "ਸਿੰਘ", "ਕਿ੍", "ਖ਼ੁਸ਼ੀ", "ਗ਼ਲਤ", "ਅੱਖ", "ਸਾਂੀ", "ਕੵ", "ਕੵਿ", "ਅਾ", "ੲਿ", "ੳੁ",
                  "◌ਿ", "ਿ", "ਰ੍ਕ", "ਕ੍\u200cਰ", "ਕ੍\u200dਰ", "ੴ", "੧੨੩", "ਕੑੁ", "ਤ੍ਰਿ"],
    },
    "telu": {
        "font": FONTS / "telugu/NotoSansTelugu[wdth,wght].ttf", "lang": "te", "halant": "\u0c4d", "nukta": "\u0c3c", "ra": "ర",
        "letters": chars((0xC15, 0xC28), (0xC2A, 0xC39), (0xC58, 0xC5A), 0xC5D),
        "vowels": chars((0xC05, 0xC0C), (0xC0E, 0xC10), (0xC12, 0xC14), 0xC60, 0xC61),
        "signs": chars((0xC3E, 0xC44), (0xC46, 0xC48), (0xC4A, 0xC4C), 0xC55, 0xC56, 0xC62, 0xC63), "ends": chars((0xC00, 0xC04), 0xC3D),
        "words": ["తెలుగు భాష", "స్త్రీ", "క్షేత్రం", "కర్మ", "ర్\u200dక", "ర్\u200dకి", "ర్\u200d", "క్\u200cష", "క్\u200dష", "జ్ఞానం", "కై", "క\u0c46\u0c56",
                  "కౌ", "ప్రేమ", "రాష్ట్రం", "విద్యార్థి", "ఒౌ", "ఒ\u0c55", "ి\u0c55", "◌ి", "ి", "౧౨౩", "కృష్ణ", "ర్క్", "స్వాతంత్ర్యం"],
    },
    "knda": {
        "font": FONTS / "kannada/NotoSansKannada[wdth,wght].ttf", "lang": "kn", "halant": "\u0ccd", "nukta": "\u0cbc", "ra": "ರ",
        "letters": chars((0xC95, 0xCA8), (0xCAA, 0xCB3), (0xCB5, 0xCB9), 0xCDE, 0xCDD),
        "vowels": chars((0xC85, 0xC8C), (0xC8E, 0xC90), (0xC92, 0xC94), 0xCE0, 0xCE1),
        "signs": chars((0xCBE, 0xCC4), (0xCC6, 0xCC8), (0xCCA, 0xCCC), 0xCD5, 0xCD6, 0xCE2, 0xCE3), "ends": chars((0xC80, 0xC83), 0xCBD, 0xCF3),
        "words": ["ಕನ್ನಡ ಭಾಷೆ", "ಸ್ತ್ರೀ", "ಕ್ಷೇತ್ರ", "ಕರ್ಮ", "ರ್ಕಿ", "ರ್\u200dಕ", "ರ\u200d್ಕ", "ಕ್\u200cಷ", "ಕ್\u200dಷ", "ಜ್ಞಾನ", "ಕೋ", "ಕ\u0cc6\u0cc2\u0cd5",
                  "ಕೀ", "ಕೇ", "ಕೈ", "ಕೊ", "ರ್", "ಉಾ", "ಒೌ", "ೱಕ", "ಕೱ", "ೲ", "◌ಿ", "ಿ", "೧೨೩", "ಕೃಷ್ಣ", "ಚ್ಚ್", "ವಿದ್ಯಾರ್ಥಿ", "ರ್ಕೋ್"],
    },
    "mlym": {
        "font": FONTS / "malayalam/NotoSansMalayalam[wdth,wght].ttf", "lang": "ml", "halant": "\u0d4d", "nukta": "", "ra": "ര",
        "letters": chars((0xD15, 0xD3A), (0xD7A, 0xD7F), (0xD54, 0xD56)),
        "vowels": chars((0xD05, 0xD0C), (0xD0E, 0xD10), (0xD12, 0xD14), 0xD60, 0xD61),
        "signs": chars((0xD3E, 0xD44), (0xD46, 0xD48), (0xD4A, 0xD4C), 0xD57, 0xD62, 0xD63), "ends": chars((0xD00, 0xD04), 0xD3B, 0xD3C, 0xD3D, 0xD4E),
        "words": ["മലയാളം ഭാഷ", "സ്ത്രീ", "ക്ഷേത്രം", "പ്രേമം", "ക്രി", "ക്രോ", "ൎക", "ൎക്ര", "ൎ", "ൎഅ", "കർമ്മം", "കൎമ്മം", "കൊ", "കോ", "കൌ", "ക\u0d46\u0d3e",
                  "ക്യ", "ക്വ", "ക്ല", "സ്ല", "ന്റെ", "ന്\u200d", "ന്\u200c", "ക്\u200cഷ", "ക്\u200dഷ", "ഇൗ", "എെ", "ഒാ", "◌ി", "െ", "൧൨൩", "സ്വാതന്ത്ര്യം", "ശ്രീ", "ക്ക്രെ"],
    },
}


def random_text(rng, s):
    text = ""
    for _ in range(rng.randrange(1, 4)):
        if rng.random() < 0.08:
            text += rng.choice(s["vowels"])
        else:
            for i in range(rng.choice((1, 1, 2, 2, 3, 4))):
                if i:
                    text += s["halant"] + rng.choice(("", "", "", "", "", "\u200d", "\u200c"))
                # Ra takes several forms, so test it often.
                text += rng.choice(s["letters"]) if rng.random() < 0.75 else s["ra"]
                text += s["nukta"] if rng.random() < 0.05 else ""
        text += "".join(rng.choices(s["signs"], k=rng.choice((0, 1, 1, 1, 1, 2))))
        text += s["halant"] if rng.random() < 0.1 else ""
        text += rng.choice(s["ends"]) if rng.random() < 0.15 else ""
        text += rng.choice(("", "", "", " ", "।", "-", "২"))
    return text


# What the scripts were called in fonts before 2005, with other rules.
OLD = {b"dev2": b"deva", b"bng2": b"beng", b"tml2": b"taml", b"gjr2": b"gujr", b"gur2": b"guru", b"tel2": b"telu", b"knd2": b"knda",
       b"mlm2": b"mlym", b"ory2": b"orya"}


def aged(source, target):
    data = bytearray(source.read_bytes())
    for i in range(struct.unpack_from(">H", data, 4)[0]):
        name, _, table, _ = struct.unpack_from(">4sIII", data, 12 + 16 * i)
        if name not in (b"GSUB", b"GPOS"):
            continue
        at = table + struct.unpack_from(">H", data, table + 4)[0]
        records = [struct.unpack_from(">4sH", data, at + 2 + 6 * n) for n in range(struct.unpack_from(">H", data, at)[0])]
        both = {n for n, _ in records}
        records = sorted((OLD[n] if n in OLD and OLD[n] not in both else n[:3] + b"~" if n in OLD else n, p) for n, p in records)
        for n, record in enumerate(records):
            struct.pack_into(">4sH", data, at + 2 + 6 * n, *record)
    target.write_bytes(data)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--font", nargs=2, action="append", default=[], metavar=("SCRIPT", "FILE"), help="Also compare another font")
    parser.add_argument("--script", choices=SCRIPTS, action="append", help="Check only these scripts")
    parser.add_argument("--random", type=int, default=400)
    parser.add_argument("--seed", type=int, default=3)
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

    folder = tempfile.TemporaryDirectory()
    cases, old = [], {}
    chosen = {t: s for t, s in SCRIPTS.items() if not args.script or t in args.script}
    for tag, s in chosen.items():
        rng = random.Random(args.seed)
        texts = s["words"] + [random_text(rng, s) for _ in range(args.random)]
        cases += [(tag, font, t, "") for font in (s["font"], *(Path(f) for t, f in args.font if t == tag)) for t in texts]
        cases += [(tag, s["font"], t, "wdth=80,wght=700") for t in texts[:100]]
        old[tag] = aged(s["font"], Path(folder.name) / f"{tag}-old.ttf")
        cases += [(tag, old[tag], t, "") for t in texts[:200]]
    with ThreadPoolExecutor(4) as pool:
        failures = [f for f in pool.map(compare, cases) if f]
    counts = Counter((c[0], c[1].name, c[3]) for c, _, _ in failures)
    failures.sort(key=lambda f: len(f[0][2]))
    seen = Counter()
    for (tag, font, text, axes), got, want in failures:
        seen[font.name] += 1
        if seen[font.name] <= 4:
            rows = [got] if isinstance(got, bytes) else [[tuple(g[k] for k in KEYS) for g in run] for run in (got, want)]
            print(font.name, axes, ascii(text), *rows, sep="\n  ")
    assert not failures, f"{len(failures)} of {len(cases)} differ: {counts}"

    def layout(text, *options, fonts):
        return json.loads(subprocess.check_output([args.otto, "layout", text, *fonts, "--size", "30", *map(str, options)]))["lines"]

    for tag, s in chosen.items():
        text = s["words"][0]
        run, = layout(text, "--lang", s["lang"], fonts=(s["font"], SANS))[0]["runs"]
        strip = [{k: g[k] for k in KEYS if k != "cl"} for g in run["glyphs"]]
        assert strip == [{k: g[k] for k in KEYS if k != "cl"} for g in reference(tag, s["font"], text)], text
        aging = layout(text, "--lang", s["lang"], fonts=(SANS, old[tag]))[0]["runs"]
        assert {r["face"] for r in aging} == {1}, text
        tags = [f["tag"] for f in json.loads(subprocess.check_output([args.otto, "features", old[tag], "--script", tag]))]
        assert "blwf" in tags or "half" in tags or "abvs" in tags, tags
        faces = {r["face"] for r in layout(text + " OttoText", fonts=(SANS, s["font"]))[0]["runs"]}
        assert faces == {0, 1}
        text = " ".join((s["words"] * 2)[:6])
        spaces = {i + 1 for i, b in enumerate(text.encode()) if b == 32} | {len(text.encode())}
        for width in (170, 230, 300):
            lines = layout(text, "--width", width, fonts=(s["font"], SANS))
            stops = {max(r["end"] for r in line["runs"]) for line in lines}
            assert len(lines) > 1 and stops <= spaces, (tag, width, stops, spaces)
            assert not any(g["missing"] for line in lines for r in line["runs"] for g in r["glyphs"])
    both = layout("বাংলা தமிழ்", fonts=(SCRIPTS["beng"]["font"], SCRIPTS["taml"]["font"]))[0]["runs"]
    assert both[0]["face"] == 0 and both[-1]["face"] == 1
    folder.cleanup()
    print(f"{len(cases)} shapes in {len(chosen)} scripts matched HarfBuzz")


if __name__ == "__main__":
    main()
