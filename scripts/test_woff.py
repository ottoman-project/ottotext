"""Compare WOFF 1.0 loading with the original fonts using Python's zlib as the encoder."""

import argparse
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

from font_fixtures import ROOT, fixtures


def woff(font, metadata=b"", private=b""):
    count = struct.unpack_from(">H", font, 4)[0]
    records = [struct.unpack_from(">4sIII", font, 12 + 16 * i) for i in range(count)]
    result = bytearray(44 + 20 * count)
    size = 12 + 16 * count
    for index, (tag, checksum, offset, length) in sorted(enumerate(records), key=lambda x: x[1][2]):
        raw = font[offset:offset + length]
        payload = min(raw, zlib.compress(raw), key=len)
        struct.pack_into(">4sIIII", result, 44 + 20 * index, tag, len(result),
                         len(payload), length, checksum)
        result.extend(payload)
        result.extend(bytes(-len(payload) % 4))
        size += length + (-length % 4)
    if metadata:
        packed = zlib.compress(metadata)
        struct.pack_into(">III", result, 24, len(result), len(packed), len(metadata))
        result.extend(packed)
    if private:
        result.extend(bytes(-len(result) % 4))
        struct.pack_into(">II", result, 36, len(result), len(private))
        result.extend(private)
    struct.pack_into(">4s4sIHHI", result, 0, b"wOFF", font[:4], len(result), count, 0, size)
    return result


def check_errors(binary, temp):
    valid = woff(fixtures()["single"][0], b"<metadata/>", b"extra")
    path = temp / "test.woff"

    def reject(name, data, kind="invalid_font", *options, offset=None):
        path.write_bytes(data)
        result = subprocess.run([binary, path, "ب", *options], capture_output=True, timeout=10)
        assert result.returncode == 1 and kind.encode() in result.stderr, (name, result)
        if offset is not None:
            assert f"offset: {offset})".encode() in result.stderr, (name, result)

    reject("face index", valid, "invalid_font", "--face-index", "1")
    reject("short header", valid[:20])
    reject("truncated", valid[:-1])

    def change(name, offset, value, kind="invalid_font"):
        data = valid.copy()
        struct.pack_into(">I", data, offset, value)
        reject(name, data, kind)

    change("collection flavor", 4, int.from_bytes(b"ttcf", "big"), "unsupported_font")
    change("reserved", 12, int.from_bytes(valid[12:16], "big") | 1)
    change("empty directory", 12, 0)
    change("oversized directory", 12, 257 << 16)
    change("wrong sfnt size", 16, 100)
    change("expansion limit", 16, 0xfffffffc, "limit")
    change("metadata overlaps tables", 24, 44)
    change("private data out of bounds", 40, 0xffffffff)
    change("unclaimed bytes", 40, 1)
    change("duplicate tag", 64, int.from_bytes(valid[44:48], "big"))
    offset, stored, length, checksum = struct.unpack_from(">IIII", valid, 48)
    assert stored < length
    change("into directory", 48, 44)
    change("overlap", 68, offset)
    change("offset outside file", 48, 0xffffffff)
    change("larger than original", 52, length + 1)
    change("table expansion limit", 56, 0xffffffff, "limit")
    change("table checksum", 60, checksum ^ 1)
    # Keep totalSfntSize consistent so the decoder has to check the actual
    # output against origLength, both for overflow and for short output.
    size = struct.unpack_from(">I", valid, 16)[0]
    for delta in (-4, 4):
        bad = valid.copy()
        struct.pack_into(">I", bad, 16, size + delta)
        struct.pack_into(">I", bad, 56, length + delta)
        reject(f"wrong expanded length {delta:+}", bad)
    bad = valid.copy()
    bad[offset] ^= 1
    reject("zlib header", bad, offset=offset)
    bad = valid.copy()
    bad[offset + stored - 1] ^= 1
    reject("Adler-32", bad, offset=offset + stored - 4)
    bad = valid.copy()
    bad[offset + 2] |= 6
    reject("reserved DEFLATE block", bad)


def shape(binary, font, options, png):
    out = subprocess.check_output([binary, font, *options, "--png", png])
    return out, png.read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, action="append", required=True)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()
    fonts = ROOT / "tests/fonts"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        originals, wrapped = [], []
        for name, sample, script, axes in [
            ("source-sans/SourceSans3-Regular.ttf", "office AV", "latn", ""),
            ("NotoNaskhArabic-Regular.ttf", "بسم الله", "arab", ""),
            ("devanagari/NotoSansDevanagari[wdth,wght].ttf", "कि क्षि", "deva", "wdth=82,wght=675"),
            ("source-sans/SourceSans3VF-Upright.otf", "café AV", "latn", "wght=675"),
            ("source-han/SourceHanSansSC-Regular.otf", "北京", "hani", ""),
        ]:
            font = fonts / name
            target = tmp / (font.stem + ".woff")
            target.write_bytes(woff(font.read_bytes()))
            originals.append(font)
            wrapped.append(target)
            options = [sample, "--script", script]
            if axes:
                options.extend(["--variations", axes])
            for binary in args.shape:
                expected = shape(binary, font, options, tmp / "original.png")
                assert shape(binary, target, options, tmp / "wrapped.png") == expected, name

        wrapped[0] = tmp / "font.bin"
        wrapped[0].write_bytes(woff(originals[0].read_bytes(), b"<metadata/>", b"extra"))
        features = subprocess.check_output([args.otto, "features", originals[0]])
        assert subprocess.check_output([args.otto, "features", wrapped[0]]) == features
        layout = [args.otto, "layout", "AV بسم الله कि 北京"]
        assert subprocess.check_output([*layout, *originals]) == subprocess.check_output([*layout, *wrapped])
        for binary in args.shape:
            check_errors(binary, tmp)
    print("WOFF glyphs, PNGs, feature discovery, fallback and rejection checks passed")


if __name__ == "__main__":
    main()
