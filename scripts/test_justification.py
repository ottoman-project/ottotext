"""Compare justified line breaks, tatweel insertion sites and reshaped glyphs with the source and HarfBuzz."""
import argparse
import json
import subprocess
from pathlib import Path
from test_shaping import HARFBUZZ, ROOT


def hb(font, source):
    return json.loads(subprocess.check_output([
        HARFBUZZ, font, source, "--shapers=ot", "--direction=rtl", "--script=arab",
        "--language=und", "--safe-to-insert-tatweel", "--show-flags",
        "--utf8-clusters", "--no-glyph-names", "-O", "json",
    ]))


def check_run(font, raw, run, original):
    a, b = run["start"], run["end"]
    part = raw[a:b]
    sites = [s - a for s in run.get("tatweels", [])]
    words = [part[:s].count(b" ") for s in sites]
    assert len(set(words)) == len(sites), (part, sites)
    flags = hb(font, part.decode())
    safe = {g["cl"] for g in flags if g.get("fl", 0) & 4}
    assert set(sites) <= safe, (font, part, sites, safe)
    if not sites:
        assert len(original["glyphs"]) == len(run["glyphs"])
        for before, after in zip(original["glyphs"], run["glyphs"]):
            assert all(before[k] == after[k] for k in ("g", "cl", "end", "ay", "dx", "dy"))
            if raw[after["cl"]:after["end"]] == b" ":
                assert before["ax"] <= after["ax"] <= 1.5 * before["ax"]
            else:
                assert before["ax"] == after["ax"]
        return 0
    expanded = bytearray()
    offsets = {}
    prior_cluster = 0
    for p in range(len(part)):
        if p in sites:
            offsets[len(expanded)] = prior_cluster
            expanded.extend("ـ".encode())
        offsets[len(expanded)] = p
        expanded.append(part[p])
        if any(g["cl"] == p for g in flags):
            prior_cluster = p
    explicit = hb(font, expanded.decode())
    assert len(explicit) == len(run["glyphs"]), (font, part)
    for g, expected in zip(run["glyphs"], explicit):
        cl = offsets[expected["cl"]]
        assert g["cl"] == a + cl, (part, g, expected, offsets)
        assert all(g[k] == expected[k] for k in ("g", "ay", "dx", "dy")), (part, g, expected)
        if part[cl:cl+1] == b" ":
            assert expected["ax"] <= g["ax"] <= 1.5 * expected["ax"]
        else:
            assert g["ax"] == expected["ax"], (part, g, expected)
        assert g["end"] in {o["end"] for o in original["glyphs"]}
    return len(sites)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()
    assert "13.2.1" in subprocess.check_output([HARFBUZZ, "--version"], text=True).splitlines()[0]
    fonts = ROOT / "tests/fonts"
    for font in (fonts / "NotoNaskhArabic-Regular.ttf", fonts / "nastaliq/NotoNastaliqUrdu-Regular.ttf"):
        def layout(source, width, *opts):
            return json.loads(subprocess.check_output([args.otto, "layout", source, font,
                "--width", str(width), "--size", "28", *opts]))
        total = 0
        for source in ("بسم الله بسم الله سلام عليكم سلام عليكم", "بِسْمِ الله سلام عثمانلی سلام عليكم",
                       "لَا سـلام بب\u200cبت بب\u200dبت بسم الله كلمة", "بسم الله بسم\nبسم الله بسم الله"):
            raw = source.encode()
            for width in (105, 150, 197):
                natural = layout(source, width)["lines"]
                lines = layout(source, width, "--justify", "arabic")["lines"]
                assert [(l["start"], l["end"]) for l in lines] == [(l["start"], l["end"]) for l in natural]
                for i, (line, old) in enumerate(zip(lines, natural)):
                    if i == len(lines)-1 or raw[line["start"]:line["end"]].endswith(b"\n"):
                        assert line == old
                    else:
                        assert old["advance"] - 1e-8 <= line["advance"] <= max(width, old["advance"]) + 1e-8
                        for run, before in zip(line["runs"], old["runs"]):
                            total += check_run(font, raw, run, before)
        if "Naskh" in font.name:
            assert total > 0
            sample = "بسم الله بسم الله سلام عليكم"
            marked = layout(sample, 105, "--justify", "arabic", "--features", "liga[2:6]=0")
            sites = [s for line in marked["lines"] for r in line["runs"] for s in r.get("tatweels", [])]
            assert 2 not in sites and 6 not in sites
            line = layout(sample, 105, "--justify", "arabic", "--ltr")["lines"][0]
            assert line["runs"][0]["x"] == 0
            rtl = layout(sample, 105, "--justify", "arabic", "--rtl")["lines"][0]
            assert abs(rtl["runs"][0]["x"] + rtl["advance"] - 105) < 1e-8
        for sample in ("١٢ ٣٤ ٥٦ ٧٨ ٩٠", "A B C D E F G", "ـ ـ ـ ـ ـ ـ"):
            assert layout(sample, 40) == layout(sample, 40, "--justify", "arabic")
        for mode in ("vertical-lr", "vertical-rl"):
            options = ("--writing-mode", mode, "--height", "80")
            assert layout("بسم الله سلام", 80, *options) == layout("بسم الله سلام", 80, *options, "--justify", "arabic")
        print(f"{font.name}: {total} automatic insertions checked against HarfBuzz")
    assert subprocess.run([args.otto, "layout", "ب", font, "--justify", "invalid"], capture_output=True).returncode == 2


if __name__ == "__main__":
    main()
