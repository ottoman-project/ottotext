"""Compare positions, actual glyph variants and cluster starts for the pinned desktop fonts."""

import argparse
import json
import subprocess
from pathlib import Path
from test_shaping import ROOT, HARFBUZZ, KEYS

FONTS = ROOT / "tests/fonts"
SAMPLES = [
    (
        "source-sans/SourceSans3-Regular.ttf",
        "latn",
        "und",
        None,
        ["AVATAR", "office affine", "e\u0301 é ç̧", "a\u0323\u0302", "İstanbul", "of\u200dfi\u200dce f\u200ci", "A\u200dV T\u200co"],
    ),
    (
        "source-sans/SourceSans3-It.ttf",
        "latn",
        "tr",
        "TRK ",
        ["İstanbul Iğdır", "fi ffi"],
    ),
    (
        "nastaliq/NotoNastaliqUrdu-Regular.ttf",
        "arab",
        "ota",
        "OTA ",
        ["عثمانلی", "پچژگڭ", "لا", "ب‌ب", "ب‍ب", "مُحَمَّد", "قُسْطَنْطِينِيَّه", "عثمانلی پچژگڭ"],
    ),
]
for face in ("Regular", "It"):
    for lang, tag in (("sr", "SRB "), ("mk", "MKD "), ("bg", "BGR ")):
        SAMPLES.append(
            (
                f"source-sans/SourceSans3-{face}.ttf",
                "cyrl",
                lang,
                tag,
                ["бгдпт", "ѓ ќ љ њ ћ џ", "България Македонија Србија"],
            )
        )
for face, lang, tag in (("SC", "zh-hans", "ZHS "), ("TC", "zh-hant", "ZHT ")):
    SAMPLES.append(
        (
            f"source-han/SourceHanSans{face}-Regular.otf",
            "hani",
            lang,
            tag,
            ["骨直令返", "漢字，北京。", "𠀀", "邊\U000e0100"],
        )
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", type=Path, required=True)
    args = ap.parse_args()
    errors = []
    count = 0
    for face, script, lang, tag, samples in SAMPLES:
        font = FONTS / face
        for sample in samples:
            actual = subprocess.check_output(
                [str(args.binary.resolve()), font, sample, "--script", script]
                + (["--language", tag] if tag else [])
            )
            expected = subprocess.check_output(
                [
                    str(HARFBUZZ),
                    "--shapers=ot",
                    "--utf8-clusters",
                    "--cluster-level=0",
                    "--no-glyph-names",
                    "--output-format=json",
                    "--direction=" + ("rtl" if script == "arab" else "ltr"),
                    "--script=" + script,
                    "--language=" + lang,
                    font,
                    sample,
                ]
            )
            got = [{k: g[k] for k in KEYS} for g in json.loads(actual)]
            want = json.loads(expected)
            count += 1
            if got != want:
                errors.append(
                    (
                        face,
                        lang,
                        sample,
                        next(
                            ((a, b) for a, b in zip(got, want) if a != b),
                            (len(got), len(want)),
                        ),
                    )
                )
    for error in errors:
        print(error)
    print(f"{count - len(errors)}/{count} script comparisons passed")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
