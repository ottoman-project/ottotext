"""Check automatic font lookup: every font found must be usable, local and quick to find."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from compare_gpu import image

ROOT = Path(__file__).resolve().parents[1]
SANS = ROOT / "tests/fonts/source-sans/SourceSans3-Regular.ttf"
HELVETICA = Path("/System/Library/Fonts/Helvetica.ttc")
GEEZA = Path("/System/Library/Fonts/GeezaPro.ttc")
DOWNLOADS = Path("/System/Library/AssetsV2/com_apple_MobileAsset_Font8")
SAMPLES = {
    "Arabic": "سلام عليكم", "pointed Arabic": "السَّلَامُ", "Thai": "ที่นี่มีน้ำใจ", "Bengali": "বিশ্ববিদ্যালয়", "Tamil": "க்ஷேத்திரம் கௌ", "Gujarati": "ક્ષત્રિય", "Punjabi": "ਪ੍ਰੇਮ ਸਿੰਘ",
    "Telugu": "స్త్రీ", "Kannada": "ಕ್ಷೇತ್ರ", "Malayalam": "സ്ത്രീ", "Hebrew": "שלום", "pointed Hebrew": "בְּרֵאשִׁית",
    "Hindi": "नमस्ते हिन्दी", "Chinese": "骨直令返，", "Japanese": "日本語です", "Korean": "한국어", "Emoji": "🎉🇮🇱👍🏽👨‍👩‍👧‍👦",
    "Symbols": "⌘∮➜", "Amharic": "አማርኛ", "Georgian": "ქართული", "Armenian": "Հայերեն", "stacked marks": "Ω̣̈ẍ̣",
    "Khmer": "ភាសាខ្មែរ", "Burmese": "မြန်မာဘာသာ", "Shan": "ၵႂၢမ်းတႆး", "Odia": "ଓଡ଼ିଆ ଭାଷା", "Lao": "ພາສາລາວ ນ້ຳ",
    "Sinhala": "ශ්‍රී ලංකාව", "Javanese": "ꦧꦱꦗꦮ", "Balinese": "ᬩᬲᬩᬮᬶ", "N'Ko": "ߒߞߏ", "Syriac": "ܫܠܡܐ",
    "Tibetan": "བཀྲ་ཤིས་བདེ་ལེགས།", "Thaana": "ދިވެހި",
}


def installed(text):
    codes = " ".join(sorted({f"{ord(c):x}" for c in text if c not in " \u200c\u200d\ufe0f"}))
    color = "true" if ord(max(text)) >= 0x1F000 else "false"
    return bool(subprocess.check_output(["fc-list", f":charset={codes}:color={color}:scalable=true", "file"]).strip())


def check_families(tool):
    names = subprocess.check_output([tool, "--list"], text=True).splitlines()
    assert names and names == sorted(set(names), key=lambda n: ([c.lower() if c.isascii() else c for c in n], n)), names
    for name in names[:: max(1, len(names) // 12)]:
        for options in ([], ["--bold", "--italic"]):
            path, index = subprocess.check_output([tool, name.upper(), *options], text=True).rstrip("\n").split("\t")
            assert Path(path).is_file() and int(index) >= 0, (name, path)
    # Fontconfig would put another family in its place.
    assert "Helvetica" in names or subprocess.run([tool, "Helvetica"], capture_output=True).returncode == 1
    return len(names)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--font", type=Path, help="otto-font, to check the list of families")
    args = parser.parse_args()
    mac = sys.platform == "darwin"
    samples = SAMPLES if mac else {name: text for name, text in SAMPLES.items() if installed(text)}
    if not mac and args.font: print(check_families(args.font), "families")

    def fetched():
        return sorted(p.name for p in DOWNLOADS.iterdir()) if DOWNLOADS.is_dir() else []

    def layout(text, *options, fonts=(SANS,), system=True):
        command = [args.otto, "layout", text, *fonts, *options, *(["--system-fonts"] if system else [])]
        # A font download or its prompt would block here.
        result = subprocess.run(command, capture_output=True, timeout=20)
        assert result.returncode == 0, (text, options, result)
        runs = [r for line in json.loads(result.stdout)["lines"] for r in line["runs"]]
        return runs, [g for r in runs for g in r["glyphs"]]

    before = fetched()
    with tempfile.TemporaryDirectory() as temp:
        def pixels(text, *options, fonts=(SANS,)):
            out = Path(temp) / "out.png"
            subprocess.run([args.otto, "render", text, *fonts, "--system-fonts", "--size", "40", *options,
                            "--output", out], check=True, timeout=20)
            return bytes(image(out)[2])

        for name, text in samples.items():
            for fonts in ((SANS,), ()):
                runs, glyphs = layout(text, fonts=fonts)
                assert glyphs and not any(g["missing"] for g in glyphs), (name, fonts, runs)
            assert any(pixels(text)[3::4]), name
        if "Arabic" in samples:
            assert len({r["face"] for r in layout(SAMPLES["Arabic"])[0] if r["glyphs"][0]["g"] != 1}) <= 2
            joined = {g["g"] for g in layout("ببب")[1]}
            assert len(joined) > 1, joined
        # Regional forms follow the language. Kana suggests Japanese when none is given.
        if mac or subprocess.check_output(["fc-list", "Noto Sans CJK JP"]).strip():
            regional = [pixels("骨直令判", "--lang", tag) for tag in ("zh-Hans", "zh-Hant", "ja", "ko")]
            assert len(set(regional)) == 4  # Noto only tells Japanese from Korean by the last character.
            assert pixels("骨") != pixels("骨", "--lang", "ja") and layout("骨の")[0][0]["face"] == 1
        if "Emoji" in samples:
            runs, _ = layout("😀 123", fonts=())
            assert runs[0]["face"] != runs[-1]["face"]

    assert layout("Hello, world")[0] == layout("Hello, world", system=False)[0]
    assert all(g["missing"] for g in layout("سلام", system=False)[1])
    for font, text in ((HELVETICA, "Ω̣̈"), (GEEZA, "بيت")):
        if font.exists():
            assert not any(g["missing"] for g in layout(text, fonts=(font,), system=False)[1])
    if HELVETICA.exists(): assert not any(g["missing"] for g in layout("e\u0301", fonts=(HELVETICA,), system=False)[1])
    for text in ("\u0800\u0801",) if mac or not installed("\u0800\u0801") else ():
        assert all(g["missing"] for g in layout(text)[1]), text
    start = time.monotonic()
    assert all(g["missing"] for g in layout("\U0010ffff\U000e1000\u0378" * 40)[1])
    assert time.monotonic() - start < 10
    assert fetched() == before, "a lookup downloaded fonts"
    print(f"{len(samples)} of {len(SAMPLES)} samples found usable local fonts")


if __name__ == "__main__":
    main()
