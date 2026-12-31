"""Compare unhinted coverage in a shared baseline coordinate system with FreeType."""

import argparse
import json
import struct
import subprocess
import tempfile
from pathlib import Path

from font_fixtures import layout, sfnt
from test_color import box

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    ("source-sans/SourceSans3-Regular.ttf", "latn", "AV office é Å ậ"),
    ("source-sans/SourceSans3-It.ttf", "cyrl", "бгдпт ѓ ќ"),
    ("devanagari/NotoSansDevanagari-Regular.ttf", "deva", "कि क्षि र्क हूँ"),
    ("NotoNaskhArabic-Regular.ttf", "arab", "مُحَمَّد"),
    ("nastaliq/NotoNastaliqUrdu-Regular.ttf", "arab", "عثمانلی پچژگڭ"),
    ("source-han/SourceHanSansSC-Regular.otf", "hani", "北京骨直令返"),
    ("source-sans/SourceSans3VF-Upright.otf", "latn", "AV é ậ", "wght=675"),
    ("devanagari/NotoSansDevanagari[wdth,wght].ttf", "deva", "कि क्षि र्क हूँ", "wdth=82,wght=670"),
    ("source-han/SourceHanSansTC-Regular.otf", "hani", "繁體字邊"),
]
# Normalize by the visible union to include extra ink and missing thin strokes.
# FreeType's analytic antialiasing and Yugo's eight subrows quantize differently.
MAX_MEAN_ALPHA_ERROR = 0.04
MAX_INK_AREA_ERROR = 0.08


def pixels(exe, font, gid, size, output, axes=()):
    left, top, w, h = json.loads(
        subprocess.check_output([exe, font, str(gid), str(size), output, *axes])
    )
    raw = output.read_bytes()
    if len(raw) != w * h:
        raise ValueError("mask length")
    return {(left + i % w, top + i // w): a for i, a in enumerate(raw) if a}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("shape", "mask", "oracle"):
        ap.add_argument("--" + key, type=Path, required=True)
    args = ap.parse_args()
    worst_mean = worst_area = 0
    count = 0
    errors = []
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "mask"
        for file, script, sample, *axes in CASES:
            font = ROOT / "tests/fonts" / file
            shaped = json.loads(
                subprocess.check_output([args.shape, font, sample, "--script", script, *(["--variations", axes[0]] if axes else [])])
            )
            for gid in sorted({g["g"] for g in shaped}):
                for size in (18, 54):
                    a = pixels(args.mask, font, gid, size, path, axes)
                    b = pixels(args.oracle, font, gid, size, path, axes)
                    keys = a.keys() | b.keys()
                    mean = sum(abs(a.get(k, 0) - b.get(k, 0)) for k in keys) / max(
                        1, 255 * len(keys)
                    )
                    area = abs(sum(a.values()) - sum(b.values())) / max(
                        255, sum(b.values())
                    )
                    count += 1
                    worst_mean = max(worst_mean, mean)
                    worst_area = max(worst_area, area)
                    if mean > MAX_MEAN_ALPHA_ERROR or area > MAX_INK_AREA_ERROR:
                        errors.append((file, gid, size, round(mean, 4), round(area, 4)))
        # The outline starts 200 units in, but the metrics leave no space before it, and they decide.
        square = box(200, 400)
        moved = Path(directory) / "moved.ttf"
        size = len(square) // 2
        moved.write_bytes(sfnt(layout({}, []), extra_tables={"glyf": square, "loca": struct.pack(">9H", 0, 0, 0, 0, 0, *[size] * 4)}))
        a, b = (pixels(exe, moved, 4, 50, path) for exe in (args.mask, args.oracle))
        if a != b or min(x for x, _ in a) != 0:
            errors.append("a glyph was not moved to its left bearing")
    print(
        f"{count} mask comparisons, max mean alpha error {worst_mean:.4f}, max relative ink error {worst_area:.4f}"
    )
    for e in errors:
        print(e)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
