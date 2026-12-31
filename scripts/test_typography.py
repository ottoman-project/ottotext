"""Compare variable instances and feature ranges with the pinned shaping oracle."""

import argparse
import json
import struct
import subprocess
import tempfile
from pathlib import Path

from font_fixtures import cov, layout, lookup, sfnt, single, u16, u32
from test_shaping import HARFBUZZ, ROOT


def shape(binary, font, source, script, axes="", features="", instance=None):
    args = [binary, font, source, "--script", script]
    if axes:
        args.extend(["--variations", axes])
    if features:
        args.extend(["--features", features])
    if instance is not None:
        args.extend(["--instance", str(instance)])
    return json.loads(subprocess.check_output(args))


def reference(font, source, script, axes, features):
    command = [HARFBUZZ, "--shapers=ot", "--no-glyph-names", "-O", "json",
               "--utf8-clusters", "--language=und", "--script=" + script,
               "--direction=" + ("rtl" if script == "arab" else "ltr")]
    if axes:
        command.append("--variations=" + axes)
    if features:
        command.append("--features=" + features)
    result = json.loads(subprocess.check_output([*command, font, source]))
    bounds = sorted({g["cl"] for g in result} | {len(source.encode())})
    ends = dict(zip(bounds, bounds[1:]))
    return [dict(g, end=ends[g["cl"]], missing=g["g"] == 0) for g in result]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()
    fonts = ROOT / "tests/fonts"
    cff = fonts / "source-sans/SourceSans3VF-Upright.otf"
    tt = fonts / "devanagari/NotoSansDevanagari[wdth,wght].ttf"
    latin = fonts / "source-sans/SourceSans3-Regular.ttf"
    arabic = fonts / "NotoNaskhArabic-Regular.ttf"

    def compare(font, sample, script, axes="", features=""):
        actual = shape(args.shape, font, sample, script, axes, features)
        expected = reference(font, sample, script, axes, features)
        assert actual == expected, (font.name, sample, axes, features, actual, expected)

    for font, script, text, coordinates in [
        (cff, "latn", "AV café office 1⁄2", ["", "wght=200", "wght=600.5", "wght=900"]),
        (tt, "deva", "कि क्षि र्क हूँ", ["", "wdth=62.5,wght=100", "wdth=82,wght=675", "wdth=100,wght=900"]),
    ]:
        for axes in coordinates:
            compare(font, text, script, axes)
        assert shape(args.shape, font, text, script, instance=0) == reference(font, text, script, coordinates[1] if font == cff else "wght=100,wdth=100", "")
        assert shape(args.shape, font, text, script, "wght=675", instance=0) == reference(font, text, script, "wght=675", "")

    for sample, features in [
        ("AV", "kern[1:2]=0"), ("éabcd", "smcp=1,smcp[2:4]=0"),
        ("office", "liga[2:3]=0"), ("ab", "salt=2"), ("123", "tnum"),
        ("1⁄2 1⁄", ""), ("éab", "smcp[2:4]=1"), ("a\u0301bc", "smcp[3:5]=1"),
    ]:
        compare(latin, sample, "latn", features=features)
    compare(arabic, "بتبت", "arab", features="init[0:2]=0")
    off = shape(args.shape, latin, "1⁄2", "latn", features="frac=0")
    assert off == reference(latin, "1⁄2", "latn", "", "frac=0,numr=0,dnom=0")
    assert shape(args.shape, latin, "1⁄2", "latn", features="frac=0,frac=1") == shape(
        args.shape, latin, "1⁄2", "latn", features="frac=1")

    # A feature boundary between letters preserves the Arabic joining context.
    # Byte offsets also stay paragraph-relative across bidi itemization and wrapping.
    paragraph = json.loads(subprocess.check_output([
        args.otto, "layout", "abc بتبت abc", latin, arabic, "--features", "smcp[13:16]=1", "--width", "100"]))
    last = paragraph["lines"][-1]["runs"][-1]["glyphs"]
    assert [g["g"] for g in last] == [g["g"] for g in reference(latin, "abc", "latn", "", "smcp=1")]

    with tempfile.TemporaryDirectory() as tmp:
        font = Path(tmp) / "lookup.ttf"
        alternate = u16(1, 14, 1, 8, 2, 2, 3) + cov(1)
        # Two neighboring identical glyphs. A right-to-left pass changes the last
        # eligible glyph first, preventing its predecessor's lookahead from matching.
        reverse = u16(1, 14, 0, 1, 14, 1, 2) + cov(1)
        for kind, table, feature in [(3, alternate, "salt=2"), (8, reverse, "ss01=1")]:
            font.write_bytes(sfnt(layout({feature[:4]: [0]}, [lookup(kind, table)])))
            compare(font, "ببب", "arab", features=feature)

        # Positioning may widen a mark, but marks still take no room in the line.
        font.write_bytes(sfnt(layout({}, []), layout({"kern": [0]}, [lookup(1, u16(1, 8, 4, 25) + cov(3))])))
        compare(font, "بَب", "arab")
        assert shape(args.shape, font, "بَب", "arab")[1]["ax"] == 0

        # A synthetic weight axis has no HVAR. Vary the right phantom point
        # of an empty glyph to change its advance, and swap the calt lookup at 0.5.
        fvar = u32(0x10000) + u16(16, 2, 1, 20, 0, 8) + b"wght" + u32(0, 0, 65536) + u16(0, 256)
        glyph_data = u16(1, 10, 7, 0xA000, 16384) + bytes([0, 0, 0, 0, 100, 0x81, 0x83, 0])
        gvar = (u32(0x10000) + u16(1, 0) + u32(38) + u16(8, 0) + u32(38)
                + u16(0, 0, 9, 9, 9, 9, 9, 9, 9) + glyph_data)
        base = layout({"calt": []}, [lookup(1, single(1, 2))])
        offsets = struct.unpack_from(">3H", base, 4)
        variation = (u32(0x10000, 1, 16, 30) + u16(1) + u32(6) + u16(1, 0, 8192, 16384)
                     + u32(0x10000) + u16(1, 0) + u32(12) + u16(0, 1, 0))
        gsub = u32(0x10001) + u16(*(o + 4 for o in offsets)) + u32(len(base) + 4) + base[10:] + variation
        font.write_bytes(sfnt(gsub, extra_tables={"fvar": fvar, "gvar": gvar}))
        for coordinate in ["wght=0", "wght=0.25", "wght=0.5", "wght=1"]:
            compare(font, "ب", "arab", axes=coordinate)
        assert shape(args.shape, font, "ب", "arab", axes="wght=0.25")[0]["ax"] == 625

        # A compound inherits both phantom points from its component. Moving
        # the left and right points by +50 and +100 increases both widths by 50.
        triangle = (struct.pack(">hhhhhHH", 1, 0, 0, 100, 100, 2, 0) + bytes([1, 1, 1])
                    + struct.pack(">hhhhhh", 0, 100, -100, 0, 0, 100) + bytes(1))
        compound = struct.pack(">hhhhhHHhh", -1, 0, 0, 100, 100, 0x203, 1, 0, 0)
        end1 = len(triangle) // 2
        end2 = end1 + len(compound) // 2
        deltas = bytes([0, 6, 0, 0, 0, 50, 100, 0, 0, 0x86])
        simple_gvar = (gvar[:20] + u16(0, 0, 10, 10, 10, 10, 10, 10, 10)
                       + u16(1, 10, len(deltas), 0xA000, 16384) + deltas)
        font.write_bytes(sfnt(layout({}, []), mapping=[(65, 1), (66, 2)], extra_tables={
            "glyf": triangle + compound, "loca": u16(0, 0, end1, *([end2] * 6)),
            "fvar": fvar, "gvar": simple_gvar, "hmtx": u16(600, 0) * 8,
        }))
        compare(font, "AB", "latn", axes="wght=1")

        # One +100 region delta drives both the GPOS placement and the
        # ascender. At 100 px the paragraph baseline moves by up to 10 px.
        store = (u16(1) + u32(12) + u16(1) + u32(22)
                 + u16(1, 1, 0, 16384, 16384) + u16(1, 1, 1, 0, 100))
        gdef = u32(0x10003) + u16(0, 0, 0, 0, 0) + u32(18) + store
        mvar = u32(0x10000) + u16(0, 8, 1, 20) + b"hasc" + u32(0) + store
        placement = u16(1, 14, 0x10, 8, 0, 0, 0x8000) + cov(1)
        font.write_bytes(sfnt(layout({}, []), layout({"kern": [0]}, [lookup(1, placement)]),
                              extra_tables={"fvar": fvar, "GDEF": gdef, "MVAR": mvar}))
        for axes, baseline in [("wght=0", 80), ("wght=0.5", 85), ("wght=1", 90)]:
            compare(font, "ب", "arab", axes=axes)
            paragraph = json.loads(subprocess.check_output(
                [args.otto, "layout", "ب", "--size", "100", "--variations", axes, font]))
            assert paragraph["lines"][0]["baseline"] == baseline

        bad_preset = fvar[:12] + u16(1) + fvar[14:] + u16(257, 0) + u32(2 * 65536)
        font.write_bytes(sfnt(layout({}, []), extra_tables={"fvar": bad_preset}))
        rejected = subprocess.run([args.shape, font, "ب", "--instance", "0"], capture_output=True)
        assert rejected.returncode == 2 and b"Invalid font instance" in rejected.stderr

    for font, option, value in [(cff, "--variations", "xxxx=1"), (tt, "--instance", "9999"),
                                (latin, "--features", "smcp[1:2]=1"), (cff, "--variations", "wght=nan")]:
        assert subprocess.run([args.shape, font, "é", "--script", "latn", option, value],
                              capture_output=True).returncode != 0
    print("Variable shaping, named instances, numeric alternates, ranges and reverse substitution matched")


if __name__ == "__main__":
    main()
