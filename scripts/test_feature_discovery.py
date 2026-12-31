"""Compare per-language feature discovery with the pinned HarfBuzz hb-info."""
import argparse
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

from font_fixtures import layout, sfnt
from test_paragraph import collection
from test_shaping import HARFBUZZ, ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()
    hb = shutil.which("hb-info") or HARFBUZZ.with_name("hb-info")
    assert "13.2.1" in subprocess.check_output([hb, "--version"], text=True)
    fonts = ROOT / "tests/fonts"
    latin = fonts / "source-sans/SourceSans3-Regular.ttf"
    cff2 = fonts / "source-sans/SourceSans3VF-Upright.otf"
    deva = fonts / "devanagari/NotoSansDevanagari[wdth,wght].ttf"

    def features(font, *options):
        rows = json.loads(subprocess.check_output([args.otto, "features", font, *options]))
        tags = [r["tag"] for r in rows]
        assert tags == sorted(set(tags)) and all(isinstance(r["required"], bool) for r in rows)
        return {r["tag"]: r["required"] for r in rows}

    def compare(font, script, language, *options, index=0):
        listing = subprocess.check_output([
            hb, "-q", "--list-features", "--ot-script=" + script, "--ot-language=" + language,
            "--face-index=" + str(index), font], text=True)
        # hb-info groups tags by table, and can append a localized feature name.
        expected = {line.split("\t")[1] for line in listing.splitlines() if line.startswith("\t")}
        actual = features(font, *options)
        assert expected == actual.keys(), (font, script, language, expected ^ actual.keys())
        return actual

    assert {"kern", "smcp", "liga"} <= compare(latin, "latn", "dflt").keys()
    compare(latin, "latn", "TRK ", "--lang", "tr-TR")
    compare(latin, "cyrl", "SRB ", "--script", "cyrl", "--lang", "sr")
    compare(cff2, "grek", "dflt", "--script", "grek")
    compare(cff2, "xxxx", "dflt", "--script", "xxxx")
    hindi = compare(deva, "dev2", "HIN ", "--script", "deva", "--lang", "hi-IN")
    marathi = compare(deva, "dev2", "MAR ", "--script", "dev2", "--language", "MAR ")
    assert features(deva, "--script", "deva", "--lang", "mr-IN") == marathi
    compare(deva, "deva", "HIN ", "--ot-script", "deva", "--lang", "hi")
    assert "locl" in marathi and "locl" not in hindi

    with tempfile.TemporaryDirectory() as tmp:
        ttc = Path(tmp) / "faces.ttc"
        collection([latin, deva], ttc)
        assert compare(ttc, "dev2", "HIN ", "--script", "deva", "--lang", "hi",
                       "--face-index", "1", index=1) == hindi
        # One required feature exists only in RequiredFeatureIndex. The other
        # tag appears in both tables and contains JSON string delimiters.
        odd = 'a"\\b'
        gsub = bytearray(layout({odd: [], "rlig": []}, [], required="rlig"))
        scripts = struct.unpack_from(">H", gsub, 4)[0]
        script = scripts + struct.unpack_from(">H", gsub, scripts + 6)[0]
        lang = script + struct.unpack_from(">H", gsub, script)[0]
        struct.pack_into(">HH", gsub, lang + 4, 1, 0)
        gpos = layout({odd: [], "rlig": []}, [])
        font = Path(tmp) / "required.ttf"
        font.write_bytes(sfnt(gsub, gpos))
        assert features(font, "--script", "arab") == {odd: False, "rlig": True}
        assert features(font, "--script", "latn") == {}
        struct.pack_into(">H", gsub, lang + 6, 65534)
        font.write_bytes(sfnt(gsub, gpos))
        invalid = subprocess.run([args.otto, "features", font, "--script", "arab"], capture_output=True)
        assert invalid.returncode == 1 and b"invalid_font" in invalid.stderr
    for options in [("--script", "bad"), ("--language", "Hindi"), ("--face-index", "-1")]:
        assert subprocess.run([args.otto, "features", latin, *options], capture_output=True).returncode == 2
    print("Feature discovery matched HarfBuzz for nine font, script and language selections.")


if __name__ == "__main__":
    main()
