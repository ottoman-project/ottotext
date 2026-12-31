"""Compare Hindi glyphs and both ends of their source ranges with the pinned oracle."""

import argparse
import json
from pathlib import Path
import struct
import subprocess
import tempfile

from compare_gpu import image
from font_fixtures import layout as layout_table, lookup, multiple_subtable, sfnt, single
from test_shaping import HARFBUZZ, ROOT

FONTS = ROOT / "tests/fonts"
FONT = FONTS / "devanagari/NotoSansDevanagari-Regular.ttf"
SENTENCE = "हिन्दी में आपका स्वागत है।"
SAMPLES = (
    "कि", "क्षि", "क्ति", "र्क", "क्र", "र्कि", "र्कं", "र्कीं", "श्री", "दृष्टि",
    "क़", "क़", "क़िताब", "क्", "क्ष्", "क्\u200dषि", "क्\u200cषि", "क्ष्\u200c",
    "र्\u200dक", "र्\u200cक", "ि", "िंः", "कंु", "अा", "आे", "१२३४५६७८९०",
    "अन्तर्राष्ट्रीय", "कुि", "◌ि", "ईँ", "क\u200cि", "र्इ", "र्ि", "िि़", "इ\u200dि", "्" + " " * 13 + "\u200d\u200d्",
    "क॒॑", "क॒॑", "अाआे", "कि अा ◌ि आे क्षि", SENTENCE,
)


def layout(binary, sample, fonts, *options):
    return json.loads(subprocess.check_output([binary, "layout", sample, *fonts, *options]))


def oracle(sample, ligatures, font=FONT):
    args = [HARFBUZZ, "--shapers=ot", "--script=deva", "--language=hi", "--direction=ltr",
            "--utf8-clusters", "--cluster-level=0", "--no-glyph-names", "--output-format=json"]
    if not ligatures:
        args.append("--features=liga=0,clig=0")
    glyphs = json.loads(subprocess.check_output([*args, font, sample]))
    starts = sorted({g["cl"] for g in glyphs} | {len(sample.encode())})
    ends = dict(zip(starts, starts[1:]))
    return [dict(g, end=ends[g["cl"]], missing=g["g"] == 0) for g in glyphs]


def fixture_copy(path, *, legacy):
    # Retag existing records to isolate selection while keeping outlines and cmap identical.
    data = bytearray(FONT.read_bytes())
    for i in range(struct.unpack_from(">H", data, 4)[0]):
        tag, _, base, _ = struct.unpack_from(">4sIII", data, 12 + i * 16)
        if tag not in (b"GSUB", b"GPOS"):
            continue
        script_list = base + struct.unpack_from(">H", data, base + 4)[0]
        for j in range(struct.unpack_from(">H", data, script_list)[0]):
            entry = script_list + 2 + j * 6
            if data[entry:entry + 4] != b"dev2":
                continue
            if legacy:
                data[entry:entry + 4] = b"dev1"
                continue
            script = script_list + struct.unpack_from(">H", data, entry + 4)[0]
            for k in range(struct.unpack_from(">H", data, script + 2)[0]):
                lang = script + 4 + k * 6
                if data[lang:lang + 4] == b"MAR ":
                    data[lang:lang + 4] = b"HIN "
    path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()
    version = subprocess.check_output([HARFBUZZ, "--version"], text=True).splitlines()[0]
    assert version.endswith("13.2.1"), version
    for sample in SAMPLES:
        for liga in (True, False):
            actual = json.loads(subprocess.check_output([
                args.shape, FONT, sample, "--script", "deva", "--language", "HIN ",
                *([] if liga else ["--no-liga"])]))
            expected = oracle(sample, liga)
            assert actual == expected, (sample, liga, actual, expected)
        result = layout(args.otto, sample, [FONT], "--lang", "hi-IN", "--width", "10000")
        runs = result["lines"][0]["runs"]
        prepared = [g for run in runs for g in run["glyphs"]]
        assert prepared == oracle(sample, True), (sample, prepared)
    too_long = subprocess.run([args.shape, FONT, "क" + "्क" * 130, "--script", "deva"], capture_output=True)
    assert too_long.returncode and b"limit" in too_long.stderr, too_long.stderr
    with tempfile.TemporaryDirectory() as temp:
        # Cross the 64-stage mask boundary. Only the expansion's second glyph
        # and an independently inserted dotted circle enable the last lookups.
        many_stages = Path(temp) / "many-stages.ttf"
        inactive = lookup(1, single(6, 6))
        lookups = [inactive] * 63 + [lookup(2, multiple_subtable(1, 2, 3)), inactive,
                                    lookup(1, single(3, 4)), lookup(1, single(5, 7))]
        table = layout_table({"nukt": range(len(lookups))}, lookups).replace(b"arab", b"dev2")
        many_stages.write_bytes(sfnt(table, mapping=[(0x915, 1), (0x93F, 2), (0x25CC, 5)]))
        for sample, ids in [("क", [2, 4]), ("ि", [2, 7])]:
            expected = oracle(sample, True, many_stages)
            assert [g["g"] for g in expected] == ids
            actual = json.loads(subprocess.check_output([args.shape, many_stages, sample,
                                                         "--script", "deva", "--language", "HIN "]))
            assert actual == expected, (sample, actual, expected)
        legacy = Path(temp) / "legacy.ttf"
        fixture_copy(legacy, legacy=True)
        partial = Path(temp) / "partial.ttf"
        table = layout_table({}, []).replace(b"arab", b"dev2")
        partial.write_bytes(sfnt(table, table, mapping=[(32, 7), (0x65, 2), (0x301, 3),
                                                        (0x915, 1), (0x951, 4)]))
        # This cluster is already NFC. The face only covers the decomposed é.
        sample = "é॑"
        expected = oracle(sample, True, partial)
        assert [g["g"] for g in expected] == [2, 3, 4]
        actual = json.loads(subprocess.check_output([args.shape, partial, sample, "--script", "deva"]))
        assert actual == expected
        # The dotted circle + halant and the following ka are two graphemes
        # in one shaping syllable. A later independent ka can use face zero.
        syllable = "◌्क"
        lines = layout(args.otto, syllable + " क", [partial, FONT], "--lang", "hi")["lines"]
        runs = lines[0]["runs"]
        assert runs[0]["face"] == 1 and runs[0]["end"] == len(syllable.encode())
        assert runs[-1]["face"] == 0
        localized = Path(temp) / "hindi-langsys.ttf"
        fixture_copy(localized, legacy=False)
        expected = oracle("ल", True, localized)
        assert expected != oracle("ल", True)
        for lang in ("hi", "HI-in"):
            runs = layout(args.otto, "ल", [localized], "--lang", lang)["lines"][0]["runs"]
            assert runs[0]["glyphs"] == expected
        for word in ("क्षि", "त्र्क", "र्त्र्य", "त्र्\u200dक", "ट्र्कि"):
            found = subprocess.check_output([args.shape, legacy, word, "--script", "deva", "--language", "HIN "])
            assert json.loads(found) == oracle(word, True, legacy), word
        fonts = [FONTS / "source-sans/SourceSans3-Regular.ttf", legacy, FONT,
                 FONTS / "nastaliq/NotoNastaliqUrdu-Regular.ttf"]
        sample = "English कि क्षि اردو हिन्दी।"
        lines = layout(args.otto, sample, fonts, "--size", "24", "--width", "85", "--lang", "hi")["lines"]
        assert len(lines) > 1
        raw = sample.encode()
        for word in ("कि", "क्षि"):
            start = raw.index(word.encode())
            end = start + len(word.encode())
            assert not any(start < line["end"] < end for line in lines)
        runs = [run for line in lines for run in line["runs"]]
        assert {r["face"] for r in runs} == {0, 1, 3}
        assert all((r["level"] % 2 == 1) == (r["face"] == 3) for r in runs)
        assert all(not g["missing"] for r in runs for g in r["glyphs"])
        output = Path(temp) / "hindi.png"
        subprocess.run([args.otto, "render", sample, *fonts, "--lang", "hi", "--size", "24",
                        "--width", "85", "--output", output], check=True)
        _, _, rgba = image(output)
        assert any(rgba[3::4])
    print(f"{len(SAMPLES)} Hindi samples matched across both ligature settings and paragraph layout")


if __name__ == "__main__":
    main()
