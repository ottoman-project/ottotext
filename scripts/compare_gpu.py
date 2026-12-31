"""Compare inspector RGBA exports, allowing one UNORM rounding step per channel."""

import argparse
from pathlib import Path
import struct
import zlib


def image(path):
    data = path.read_bytes()
    at, idat = 8, bytearray()
    while at < len(data):
        n, typ = struct.unpack_from(">I4s", data, at)
        chunk = data[at + 8 : at + 8 + n]
        if typ == b"IHDR":
            width, height, depth, kind, _, _, interlace = struct.unpack(
                ">IIBBBBB", chunk
            )
            if (depth, kind, interlace) != (8, 6, 0):
                raise ValueError("expected RGBA8")
        if typ == b"IDAT":
            idat.extend(chunk)
        at += n + 12
    rows = zlib.decompress(idat)
    stride = 1 + width * 4
    if len(rows) != height * stride or any(rows[::stride]):
        raise ValueError("expected unfiltered PNG")
    return (
        width,
        height,
        b"".join(rows[i + 1 : i + stride] for i in range(0, len(rows), stride)),
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cpu", type=Path)
    ap.add_argument("gpu", type=Path)
    args = ap.parse_args()
    w, h, a = image(args.cpu)
    gw, gh, b = image(args.gpu)
    if (gw, gh) != (w, h) or not any(a[3::4]):
        raise ValueError("empty or mismatched frames")
    peak = max(abs(x - y) for x, y in zip(a, b))
    print(f"{w}x{h} RGBA, peak difference {peak}/255")
    return int(peak > 1)


if __name__ == "__main__":
    raise SystemExit(main())
