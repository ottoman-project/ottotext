"""Check top-to-bottom shaping, column geometry and rotated glyphs."""
import argparse
import json
import struct
import subprocess
import tempfile
from pathlib import Path

from compare_gpu import image
from font_fixtures import cov, layout, lookup, sfnt, u16, u32
from test_shaping import HARFBUZZ, ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", required=True, type=Path)
    parser.add_argument("--otto", required=True, type=Path)
    args = parser.parse_args()
    fonts = ROOT / "tests/fonts"
    han = fonts / "source-han/SourceHanSansTC-Regular.otf"
    latin = fonts / "source-sans/SourceSans3-Regular.ttf"
    variable = fonts / "source-sans/SourceSans3VF-Upright.otf"

    def compare(font, sample, script, lang="und", features="", axes=""):
        raw = [args.shape, font, sample, "--script", script, "--direction", "ttb"]
        hb = [HARFBUZZ, font, sample, "--shapers=ot", "--no-glyph-names", "-O", "json",
              "--utf8-clusters", "--direction=ttb", "--script=" + script, "--language=" + lang]
        if lang != "und":
            raw.extend(["--language", {"ja": "JAN ", "ko": "KOR ", "zh-tw": "ZHT ", "zh-cn": "ZHS "}[lang]])
        for flag, value in [("--features", features), ("--variations", axes)]:
            if value:
                raw.extend([flag, value])
                hb.append(flag + "=" + value)
        got = json.loads(subprocess.check_output(raw))
        expected = json.loads(subprocess.check_output(hb))
        bounds = sorted({g["cl"] for g in expected} | {len(sample.encode())})
        ends = dict(zip(bounds, bounds[1:]))
        assert got == [dict(g, end=ends[g["cl"]], missing=g["g"] == 0) for g in expected], (font, sample, got, expected)
        return got

    def paragraph(sample, *opts):
        return json.loads(subprocess.check_output([args.otto, "layout", sample, *opts]))["lines"]

    for lang in ["zh-cn", "zh-tw", "ja", "ko"]:
        compare(han, "骨直東京（）「。」", "hani", lang)
    for feature in ["", "vert=0", "vkrn=1"]:
        compare(han, "ひらがな カタカナ。、（）ー", "kana", "ja", feature)
    compare(han, "한글한", "hang", "ko")
    compare(latin, "AV A\u030b a\u0323\u0301 office", "latn")
    compare(variable, "AV café gyp", "latn", axes="wght=675")
    compare(fonts / "NotoNaskhArabic-Regular.ttf", "بَت", "arab")

    sample = "東京（AV）かな한글。"
    options = [latin, han, "--size", "40", "--height", "150", "--lang", "ja"]
    rl = paragraph(sample, *options, "--writing-mode", "vertical-rl")
    lr = paragraph(sample, *options, "--writing-mode", "vertical-lr")
    assert len(rl) == len(lr) > 1
    assert rl[0]["bounds"][0] > rl[-1]["bounds"][0] == lr[0]["bounds"][0] == 0
    assert lr[-1]["bounds"][0] > 0
    for a, b in zip(rl, lr):
        assert (a["start"], a["end"], a["advance"]) == (b["start"], b["end"], b["advance"])
        assert a["bounds"][1:] == b["bounds"][1:] and 0 < a["advance"] <= 150
    runs = [r for line in rl for r in line["runs"]]
    sideways, = [r for r in runs if r["sideways"]]
    assert (sideways["face"], sideways["start"], sideways["end"]) == (0, 9, 11)
    assert all(g["ay"] == 0 for g in sideways["glyphs"])
    assert all(r["face"] == 1 and all(g["ay"] < 0 for g in r["glyphs"]) for r in runs if not r["sideways"])
    # Disable the alternate on the second Tr grapheme only. Tu stays upright.
    transformed = paragraph("（（。", han, "--writing-mode", "vertical-rl", "--features", "vert[3:6]=0")
    assert [(r["start"], r["sideways"]) for r in transformed[0]["runs"]] == [(0, False), (3, True), (6, False)]
    assert len(paragraph("東\n\n", han, "--writing-mode", "vertical-lr")) == 3

    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        font = directory / "vertical.ttf"
        vhea = bytearray(36)
        struct.pack_into(">Ihh", vhea, 0, 0x10000, 500, -500)
        struct.pack_into(">H", vhea, 34, 2)
        # The last full advance is reused with successive top bearings.
        metrics = {"vhea": bytes(vhea), "vmtx": u16(900, 40, 800, 60, 70, 80, 90, 100, 110, 120)}
        mapping = [(65, 1), (66, 2)]
        gsub = layout({}, [])
        def write(tables, pos=None):
            font.write_bytes(sfnt(gsub, pos, mapping=mapping, extra_tables={**metrics, **tables}))
        write({})
        base = compare(font, "AB", "latn")
        assert [(g["ay"], g["dy"]) for g in base] == [(-800, -60), (-800, -70)]
        vorg = u16(1, 0, 820, 1, 2, 740)
        fvar = u32(0x10000) + u16(16, 2, 1, 20, 0, 8) + b"wght" + u32(0, 0, 65536) + u16(0, 256)
        store = u16(1) + u32(12) + u16(1) + u32(22) + u16(1, 1, 0, 16384, 16384) + u16(1, 1, 1, 0, 100)
        index_map = bytes([0, 0, 0, 1, 0])
        vvar = u32(0x10000, 24, 24 + len(store), 0, 0, 24 + len(store)) + store + index_map
        write({"VORG": vorg, "fvar": fvar, "VVAR": vvar})
        for axis, delta in [("wght=0", 0), ("wght=0.5", 50), ("wght=1", 100)]:
            glyphs = compare(font, "AB", "latn", axes=axis)
            assert [g["dy"] for g in glyphs] == [-820 - delta, -740 - delta]
        # Empty glyph 1 has four phantom points. Change its top and bottom by +60 and -20.
        deltas = bytes([0, 0x83, 3, 0, 0, 60, 236, 0])
        gvar = (u32(0x10000) + u16(1, 0) + u32(38) + u16(8, 0) + u32(38)
                + u16(0, 0, 9, 9, 9, 9, 9, 9, 9) + u16(1, 10, 7, 0xA000, 16384) + deltas)
        write({"fvar": fvar, "gvar": gvar})
        varied = compare(font, "AB", "latn", axes="wght=1")
        assert varied[0]["ay"] == -880 and varied[0]["dy"] == -120
        # USE_MY_METRICS references the child's top phantom even at the default instance.
        triangle = (struct.pack(">hhhhhHH", 1, 0, 0, 100, 100, 2, 0) + bytes([1, 1, 1])
                    + struct.pack(">hhhhhh", 0, 100, -100, 0, 0, 100) + bytes(1))
        compound = struct.pack(">hhhhhHHhh", -1, 0, 0, 100, 100, 0x203, 1, 0, 0)
        end = (len(triangle) + len(compound)) // 2
        deltas = bytes([0, 0x86, 6, 0, 0, 0, 0, 0, 60, 236])
        child_gvar = (gvar[:20] + u16(0, 0, *([10] * 7))
                      + u16(1, 10, len(deltas), 0xA000, 16384) + deltas)
        write({"glyf": triangle + compound, "loca": u16(0, 0, len(triangle) // 2, *([end] * 6)),
               "fvar": fvar, "gvar": child_gvar})
        for axes in ["wght=0", "wght=1"]:
            child, parent = compare(font, "AB", "latn", axes=axes)
            assert child["dy"] == parent["dy"]
        pair = u16(1, 18, 8, 0, 1, 12, 1, 2, 75) + cov(1)
        write({}, layout({"vkrn": [0]}, [lookup(2, pair)]).replace(b"arab", b"latn"))
        assert compare(font, "AB", "latn", features="vkrn=1")[0]["ay"] == -875
        for broken in [{"vmtx": bytes(4)}, {"vhea": bytes(36)}, {"VORG": u16(1, 0, 820, 1)}]:
            write(broken)
            rejected = subprocess.run([args.shape, font, "AB", "--script", "latn", "--direction", "ttb"],
                                      capture_output=True)
            assert rejected.returncode != 0 and b"invalid_font" in rejected.stderr

        frames = []
        for mode in ["horizontal-tb", "vertical-rl"]:
            path = directory / (mode + ".png")
            subprocess.run([args.otto, "render", "F", latin, "--size", "100", "--writing-mode", mode,
                            "--width", "160", "--height", "160", "--output", path], check=True)
            w, h, rgba = image(path)
            ink = {(x, y) for y in range(h) for x in range(w) if rgba[(y * w + x) * 4 + 3] > 127}
            if mode == "horizontal-tb":
                ink = {(-y, x) for x, y in ink}
            x0, y0 = min(x for x, _ in ink), min(y for _, y in ink)
            frames.append({(x-x0, y-y0) for x, y in ink})
        assert len(frames[0] & frames[1]) / len(frames[0] | frames[1]) > 0.94
    print("Vertical glyphs, origins, metrics, columns and rotation matched")


if __name__ == "__main__":
    main()
