"""Check WOFF2 rendering, transformations, shared tables and invalid inputs offline."""

import argparse
import struct
import subprocess
import tempfile
from pathlib import Path

from font_fixtures import ROOT, layout, sfnt, u16, u32
from test_woff import shape

SAMPLE = ROOT / "tests/woff2/triangle.woff2"


def triangle():
    # Glyph 1 is a triangle, glyph 2 a translated composite. Both have
    # nonzero bearings that the hmtx transform can omit.
    simple = u16(1, 10, 0, 220, 200, 2, 0) + bytes([51, 55, 23, 10, 90, 120, 200, 200])
    composite = u16(65535, 60, 0, 270, 200, 3, 1, 50, 0)
    loca = u16(0, 0, 11, 20, 20, 20, 20, 20, 20)
    metrics = b"".join(u16(w, b) for w, b in zip(
        (600, 600, 500, 0, 0, 900, 700, 250), (0, 10, 60, 0, 0, 0, 0, 0)))
    return sfnt(layout({}, []), extra_tables={"glyf": simple + composite, "loca": loca, "hmtx": metrics})


def base128(value):
    encoded = bytes([value & 127])
    while value > 127:
        value >>= 7
        encoded = bytes([128 | (value & 127)]) + encoded
    return encoded


def stored_brotli(data):
    # Window bits 16, uncompressed meta-blocks, then a final empty block.
    result = bytearray()
    for i in range(0, len(data), 65536):
        part = data[i:i + 65536]
        shift = 4 if i == 0 else 3
        result.extend(((65536 + len(part) - 1) << shift).to_bytes(3, "little"))
        result.extend(part)
    return result + b"\x03"


def wrap(font, collection=False):
    count = struct.unpack_from(">H", font, 4)[0]
    entries = {}
    for i in range(count):
        name, _, offset, length = struct.unpack_from(">4sIII", font, 12 + 16 * i)
        entries[name] = font[offset:offset + length]
    records = sorted(entries.items(), key=lambda pair: (pair[0] not in (b"glyf", b"loca"), pair[0]))
    directory = bytearray()
    if collection:
        hmtx = entries[b"hmtx"]
        records.append((b"hmtx", hmtx[:4] + u16(777) + hmtx[6:]))
    for name, data in records:
        if name in (b"glyf", b"loca"):
            directory.append(202 if name == b"glyf" else 203)
        else:
            directory.extend(b"\x3f" + name)
        directory.extend(base128(len(data)))
    if collection:
        indices = bytearray(range(count))
        directory.extend(u32(0x20000) + bytes([2, count]) + font[:4] + indices)
        indices[[name for name, _ in records].index(b"hmtx")] = count
        directory.extend(bytes([count]) + font[:4] + indices)
    payload = stored_brotli(b"".join(data for _, data in records))
    size = 48 + len(directory) + len(payload)
    header = b"wOF2" + (b"ttcf" if collection else font[:4]) + u32(size)
    # The reserved field and totalSfntSize are deliberately noncanonical.
    header += u16(len(records), 1) + u32(1, len(payload)) + bytes(24)
    return header + directory + payload


def check(binary, tmp):
    path = tmp / "font.bin"
    original = tmp / "triangle.ttf"
    original.write_bytes(triangle())
    expected = shape(binary, original, ["بت"], tmp / "original.png")
    path.write_bytes(wrap(triangle()))
    for font in (SAMPLE, path):
        assert shape(binary, font, ["بت"], tmp / "wrapped.png") == expected

    path.write_bytes(wrap(triangle(), collection=True))
    assert shape(binary, path, ["بت"], tmp / "collection.png") == expected
    second = subprocess.check_output([binary, path, "ب", "--face-index", "1"])
    assert b'"ax":777' in second

    variable = ROOT / "tests/fonts/source-sans/SourceSans3VF-Upright.otf"
    path.write_bytes(wrap(variable.read_bytes()))
    args = ["office AV", "--script", "latn", "--variations", "wght=675"]
    assert shape(binary, path, args, tmp / "wrapped.png") == shape(binary, variable, args, tmp / "original.png")

    def reject(name, data, kind="invalid_font", *options):
        path.write_bytes(data)
        result = subprocess.run([binary, path, "ب", *options], capture_output=True, timeout=10)
        assert result.returncode == 1 and kind.encode() in result.stderr, (name, result)

    valid = SAMPLE.read_bytes()
    reject("truncated", valid[:-1])
    reject("face index", valid, "invalid_font", "--face-index", "1")
    for name, pos, replacement, kind in [
        ("compressed length", 20, u32(0xffffffff), "invalid_font"),
        ("metadata overlap", 28, u32(48, 5, 8), "invalid_font"),
        ("unknown transform", 48, b"\x5a", "unsupported_font"),
        ("overlong integer", 49, b"\x80", "invalid_font"),
        ("integer overflow", 49, b"\xff\xff\xff\xff\x7f", "invalid_font"),
        ("stream limit", 49, base128(2**28 + 1), "limit"),
        ("duplicate table", 50, valid[48:49], "invalid_font"),
        ("expanded length", 49, bytes([valid[49] + 1]), "invalid_font"),
    ]:
        bad = bytearray(valid)
        bad[pos:pos + len(replacement)] = replacement
        reject(name, bad, kind)

    stored = bytearray(wrap(triangle()))
    stream = len(stored) - struct.unpack_from(">I", stored, 20)[0]
    stored[stream] = 0x11
    reject("invalid window", stored)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, action="append")
    parser.add_argument("--regenerate", action="store_true", help="requires fontTools and brotli")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if args.regenerate:
            from fontTools.ttLib import woff2
            source = tmp / "sample.ttf"
            source.write_bytes(triangle())
            woff2.compress(source, SAMPLE, transform_tables={"glyf", "loca", "hmtx"})
        for binary in args.shape or []:
            check(binary, tmp)
            print(f"{binary} WOFF2 checks passed")


if __name__ == "__main__":
    main()
