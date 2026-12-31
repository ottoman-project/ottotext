"""Check mixed paragraph output, collection face selection and deterministic export."""

import argparse
import json
import struct
import subprocess
import tempfile
from pathlib import Path
from compare_gpu import image

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "tests/fonts"


def collection(fonts, target):
    # In a TTC, table offsets are relative to the start of the collection.
    data = bytearray(
        struct.pack(">4sII", "ttcf".encode(), 0x10000, len(fonts))
        + bytes(4 * len(fonts))
    )
    for i, file in enumerate(fonts):
        while len(data) % 4:
            data.append(0)
        at = len(data)
        struct.pack_into(">I", data, 12 + 4 * i, at)
        face = bytearray(file.read_bytes())
        for t in range(struct.unpack_from(">H", face, 4)[0]):
            offset = 12 + 16 * t + 8
            struct.pack_into(
                ">I", face, offset, at + struct.unpack_from(">I", face, offset)[0]
            )
        data.extend(face)
    target.write_bytes(data)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--otto", type=Path, required=True)
    ap.add_argument("--shape", type=Path, required=True)
    args = ap.parse_args()
    sans = FONTS / "source-sans/SourceSans3-Regular.ttf"
    italic = FONTS / "source-sans/SourceSans3-It.ttf"
    arab = FONTS / "nastaliq/NotoNastaliqUrdu-Regular.ttf"
    han = FONTS / "source-han/SourceHanSansTC-Regular.otf"
    text = "İstanbul عثمانلی ۱۴۵۳ — 北京，Скопје."
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        common = [text, sans, arab, han, "--width", "300"]
        layout = json.loads(subprocess.check_output([args.otto, "layout", *common]))
        lines = layout["lines"]
        assert (
            len(lines) > 1
            and lines[0]["start"] == 0
            and lines[-1]["end"] == len(text.encode())
        )
        runs = [r for l in lines for r in l["runs"]]
        assert {r["face"] for r in runs} == {0, 1, 2} and any(
            r["level"] % 2 for r in runs
        )
        assert all(not g["missing"] for r in runs for g in r["glyphs"])
        assert all(a["end"] == b["start"] for a, b in zip(lines, lines[1:]))
        for name in ("first", "second"):
            subprocess.run(
                [args.otto, "render", *common, "--output", tmp / (name + ".png")],
                check=True,
            )
        w, h, rgba = image(tmp / "first.png")
        assert (
            w >= 300
            and h > 0
            and any(rgba[3::4])
            and (tmp / "first.png").read_bytes() == (tmp / "second.png").read_bytes()
        )
        ttc = tmp / "fonts.ttc"
        collection([sans, italic], ttc)

        def gids(font, *extra):
            return json.loads(
                subprocess.check_output(
                    [
                        args.shape,
                        font,
                        "бгдпт",
                        "--script",
                        "cyrl",
                        "--language",
                        "SRB ",
                        *extra,
                    ]
                )
            )

        assert gids(italic) == gids(ttc, "--face-index", "1")
        assert gids(sans) == gids(ttc)
        assert (
            subprocess.run(
                [args.shape, ttc, "x", "--face-index", "2"], capture_output=True
            ).returncode
            != 0
        )
        assert json.loads(
            subprocess.check_output(
                [args.otto, "layout", "бгдпт", "--face-index", "1", ttc, "--lang", "sr"]
            )
        ) == json.loads(
            subprocess.check_output(
                [args.otto, "layout", "бгдпт", italic, "--lang", "sr"]
            )
        )
        otc = tmp / "regional.otc"
        sc = FONTS / "source-han/SourceHanSansSC-Regular.otf"
        collection([sc, han], otc)
        sample = "骨直令返"
        for source, options in ((han, []), (otc, ["--face-index", "1"])):
            dest = tmp / (source.stem + ".png")
            subprocess.run(
                [
                    args.otto,
                    "render",
                    sample,
                    *options,
                    source,
                    "--lang",
                    "zh-Hant",
                    "--output",
                    dest,
                ],
                check=True,
            )
        assert (tmp / (han.stem + ".png")).read_bytes() == (
            tmp / "regional.png"
        ).read_bytes()
    print(
        "Mixed fallback, wrapping, deterministic export and collection face selection passed"
    )


if __name__ == "__main__":
    main()
