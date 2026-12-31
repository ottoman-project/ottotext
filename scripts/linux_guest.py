"""Run the cross-built ELF binaries in an ARM64 Linux guest with the project mounted."""

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "tests/fonts"
SAMPLE = "İstanbul عثمانلی ۱۴۵۳ — 北京，Скопје."


def main():
    with tempfile.TemporaryDirectory() as tmp:
        for mode in ("O0", "O2"):
            dest = Path(tmp) / "mixed.png"
            subprocess.run(
                [
                    ROOT / f"build/linux/otto-{mode}",
                    "render",
                    SAMPLE,
                    FONTS / "source-sans/SourceSans3-Regular.ttf",
                    FONTS / "nastaliq/NotoNastaliqUrdu-Regular.ttf",
                    FONTS / "source-han/SourceHanSansSC-Regular.otf",
                    "--output",
                    dest,
                ],
                check=True,
            )
            raw = dest.read_bytes()
            if raw != (ROOT / "build/mixed.png").read_bytes():
                raise ValueError("Linux mixed-paragraph PNG differs from macOS")
            print(mode, "mixed PNG", hashlib.sha256(raw).hexdigest(), flush=True)
            exe = ROOT / f"build/linux/otto-{mode}"
            options = ["بسم الله بسم الله سلام عليكم سلام عليكم", FONTS / "NotoNaskhArabic-Regular.ttf",
                       "--width", "105", "--size", "28", "--justify", "arabic"]
            assert hashlib.sha256(subprocess.check_output([exe, "layout", *options])).hexdigest() == (
                "bea6740a7a085c93ea49637210b30c6b6db403da3c4f3a4e05945c2da76d513d")
            subprocess.run([exe, "render", *options, "--output", dest], check=True)
            assert hashlib.sha256(dest.read_bytes()).hexdigest() == (
                "b90e97d9cd7b8abba2befddea24142f474bfd9fe0e1e0d49ad1f9959a8a9054f")
            subprocess.run(["python3", ROOT / "scripts/benchmark_editing.py", "--binary",
                            ROOT / f"build/linux/editing-{mode}", "--reps", "1"], check=True)
            print(mode, "justified JSON and PNG matched macOS; all edits matched cold layout", flush=True)
            for writing, layout_hash, image_hash in [
                ("vertical-rl", "e4a70746432b49bf618fa5e03e2bac9ede97b53d1cbda57a6d9c4c3a31811983",
                 "fc639811c9c8b9f045827d4151116cce1d5b76f8728cb31c0da1e098699836db"),
                ("vertical-lr", "2ebe25609379f0dc179460ebebe56934a587320a2ab37f988bae8b3678068d12",
                 "58f7b64773691bf3d5bbaeec0a8cb304d0771aa1c084c086b8acc0b7b2e021f9"),
            ]:
                exe = ROOT / f"build/linux/otto-{mode}"
                options = ["東京（AV）かな한글。", FONTS / "source-sans/SourceSans3-Regular.ttf",
                           FONTS / "source-han/SourceHanSansTC-Regular.otf", "--size", "40",
                           "--height", "150", "--lang", "ja", "--writing-mode", writing]
                assert hashlib.sha256(subprocess.check_output([exe, "layout", *options])).hexdigest() == layout_hash
                subprocess.run([exe, "render", *options, "--output", dest], check=True)
                assert hashlib.sha256(dest.read_bytes()).hexdigest() == image_hash
            print(mode, "vertical column JSON and PNG matched macOS", flush=True)
            glyphs = json.loads(
                subprocess.check_output(
                    [
                        ROOT / f"build/linux/shape-{mode}",
                        FONTS / "nastaliq/NotoNastaliqUrdu-Regular.ttf",
                        "عثمانلی",
                    ]
                )
            )
            if [g["g"] for g in glyphs] != [
                271,
                439,
                11,
                966,
                278,
                225,
                804,
                13,
                391,
                966,
                560,
            ]:
                raise ValueError("Linux shaping mismatch")
            sample = "क्षि र्क"
            hindi = FONTS / "devanagari/NotoSansDevanagari-Regular.ttf"
            shaped = json.loads(subprocess.check_output(
                [ROOT / f"build/linux/shape-{mode}", hindi, sample, "--script", "deva", "--language", "HIN "]))
            # HarfBuzz 13.2.1, Noto Sans Devanagari 2.007, UTF-8 cluster offsets.
            assert [(g["g"], g["cl"], g["end"], g["ax"], g["dx"]) for g in shaped] == [
                (551, 0, 12, 259, 0), (90, 0, 12, 717, 0), (3, 12, 13, 260, 0),
                (56, 13, 22, 768, 0), (506, 13, 22, 0, -221)]
            paragraph = json.loads(subprocess.check_output(
                [ROOT / f"build/linux/otto-{mode}", "layout", sample, hindi, "--lang", "hi-IN"]))
            assert paragraph["lines"][0]["runs"][0]["glyphs"] == shaped
            print(mode, "Hindi shaping and paragraph layout matched", flush=True)
            for font, sample, axes, script, glyph_hash, png_hash in [
                ("source-sans/SourceSans3VF-Upright.otf", "AV office 1⁄2", "wght=675", "latn",
                 "c737f3f2f0880f41ac8934488b67f881193519938cc10aa9ad8d41486860ed4b",
                 "b2102b46a348294a148f5d50cd361ac2d926674114b37a8bd60de9af39d6ef15"),
                ("devanagari/NotoSansDevanagari[wdth,wght].ttf", "कि क्षि", "wdth=82,wght=670", "deva",
                 "c392e0e6c3c0187e980262092d853c00f43ea9d1a402821573e4d80c42a17187",
                 "e101d41733b7819614ed5e974904c9f1afa2b59bba90b63d88622117f70b6233"),
            ]:
                options = [FONTS / font, sample, "--script", script, "--variations", axes, "--features", "kern=0"]
                exe = ROOT / f"build/linux/shape-{mode}"
                # Golden digests from the macOS renderer at the same design coordinates.
                assert hashlib.sha256(subprocess.check_output([exe, *options])).hexdigest() == glyph_hash
                subprocess.run([exe, *options, "--png", dest], check=True)
                assert hashlib.sha256(dest.read_bytes()).hexdigest() == png_hash
            print(mode, "variable TrueType and CFF2 matched macOS", flush=True)
            for dataset in (
                "LineBreakTest",
                "BidiCharacterTest",
                "BidiTest",
                "GraphemeBreakTest",
            ):
                subprocess.run(
                    [
                        ROOT / f"build/linux/conformance-{mode}",
                        ROOT / f"build/{dataset}.bin",
                    ],
                    check=True,
                )


if __name__ == "__main__":
    main()
