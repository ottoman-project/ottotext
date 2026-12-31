"""Compare fonts that only map private symbols, such as Wingdings, with HarfBuzz."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from font_fixtures import sfnt, u16, u32
from test_shaping import HARFBUZZ, KEYS

ROOT = Path(__file__).resolve().parents[1]
SANS = ROOT / "tests/fonts/source-sans/SourceSans3-Regular.ttf"
MAC = Path("/System/Library/Fonts/Supplemental")
TYPED = "".join(map(chr, (*range(0x20, 0x7F), *range(0xA1, 0xAD), *range(0xAE, 0x100))))
TEXTS = [TYPED, "".join(chr(0xF000 + ord(c)) for c in TYPED), "A\u20ac\u2022\u0141 B", "\uf041A\uf042"]


def cmap(version, *encodings):
    """Every encoding is (platform, encoding, [(character, glyph)...])."""
    records, body = b"", b""
    for platform, encoding, mapping in encodings:
        records += u16(platform, encoding) + u32(4 + 8 * len(encodings) + len(body))
        if version == 12:
            body += u16(12, 0) + u32(16 + 12 * len(mapping), 0, len(mapping)) + b"".join(u32(c, c, g) for c, g in mapping)
        else:
            ends = [c for c, _ in mapping] + [65535]
            n = len(ends)
            power = 2 ** (n.bit_length() - 1)
            body += u16(4, 16 + n * 8, 0, n * 2, power * 2, power.bit_length() - 1, (n - power) * 2, *ends, 0, *ends)
            body += u16(*((g - c) & 65535 for c, g in mapping), 1) + bytes(n * 2)
    return u16(0, len(encodings)) + records + body


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()

    def shape(font, text):
        found = subprocess.run([args.shape, font, text, "--script", "latn"], capture_output=True)
        assert found.returncode == 0, (font.name, found.stderr)
        return [{k: g[k] for k in KEYS} for g in json.loads(found.stdout)]

    count = 0

    def compare(font, texts=TEXTS):
        nonlocal count
        for text in texts:
            want = json.loads(subprocess.check_output([
                HARFBUZZ, font, text, "--shapers=ot", "--script=latn", "--direction=ltr", "--utf8-clusters", "--no-glyph-names",
                "--output-format=json"]))
            got = shape(font, text)
            wrong = [(g, w) for g, w in zip(got, want) if g != w]
            assert len(got) == len(want) and not wrong, (font.name, ascii(text[:20]), len(got), len(want), wrong[:3])
            count += 1

    with tempfile.TemporaryDirectory() as folder:
        def fixture(name, *parts, **options):
            path = Path(folder) / name
            path.write_bytes(sfnt(None, extra_tables={"cmap": cmap(*parts), "GPOS": None, "GDEF": None}, **options))
            return path

        symbols = [(0xF020, 7), (0xF041, 1), (0xF042, 2), (0xF0E9, 5)]
        for version in (4, 12):
            compare(fixture(f"symbols-{version}.ttf", version, (3, 0, symbols)))
            # A character that the font maps itself is not replaced by the symbol.
            both = fixture(f"direct-{version}.ttf", version, (3, 0, [(0x41, 6)] + symbols))
            compare(both)
            assert [g["g"] for g in shape(both, "A\uf041B")] == [6, 1, 2]
            # Characters above U+00FF have no symbol, even when the font has private characters beyond that page.
            compare(fixture(f"beyond-{version}.ttf", version, (3, 0, symbols + [(0xF141, 6)])), ["\u0141A", "\uf141"])
            compare(fixture(f"elsewhere-{version}.ttf", version, (3, 0, [(0xF141, 6)])), ["A", "\uf141"])
            # A Unicode map is used alone, so letters do not turn into symbols.
            mixed = fixture(f"mixed-{version}.ttf", version, (3, 0, symbols), (3, 1, [(0x42, 5), (0xF041, 1)]))
            assert [g["g"] for g in shape(mixed, "AB\uf041")] == [0, 5, 1]

    installed = [MAC / f"{name}.ttf" for name in ("Webdings", "Wingdings", "Wingdings 2", "Wingdings 3")]
    installed = [font for font in installed if font.exists()]
    for font in installed:
        compare(font)

    def runs(text, *fonts):
        lines = json.loads(subprocess.check_output([args.otto, "layout", text, *fonts, "--size", "30"]))["lines"]
        return [r for line in lines for r in line["runs"]]

    for font in installed:
        assert [r["face"] for r in runs("Hi \uf04a", SANS, font)] == [0, 1]
        assert {r["face"] for r in runs("Hi", font, SANS)} == {0}
        with tempfile.TemporaryDirectory() as folder:
            for kind in ("png", "svg", "pdf"):
                out = Path(folder) / f"out.{kind}"
                subprocess.check_call([args.otto, "render", "AJ4", font, "--output", out], stdout=subprocess.DEVNULL)
                assert out.stat().st_size > 500, (font.name, kind)
    print(f"{count} symbol texts matched HarfBuzz, {len(installed)} installed fonts")


if __name__ == "__main__":
    main()
