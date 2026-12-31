"""Compare COLR version 1 glyphs with HarfBuzz's rasterizer, pixel by pixel."""

import argparse
import json
import struct
import subprocess
import tempfile
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from random import Random

from compare_gpu import image
from test_shaping import HARFBUZZ

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "tests/fonts/colr/test_glyphs-glyf_colr_1.ttf"
VARIABLE = ROOT / "tests/fonts/colr/test_glyphs-glyf_colr_1_variable.ttf"
# At this size the baseline falls on a whole pixel, so both programs sample the same points.
SIZE = 80
MARGIN = 64
# HarfBuzz puts the baseline here in its image: the margin and the ascent of these fonts.
BASELINE = MARGIN + 76
# HarfBuzz's rasterizer skips sweeps that start and end at one angle, though its cairo backend draws them.
SWEEPS = {0xF1200, *range(0xF1300, 0xF1318, 3)}
# It also accepts circles with a negative radius, which the format rules out.
CONES = {0xF0506, 0xF0507, 0xF0508}


def picture(data):
    if not data:
        # HarfBuzz writes nothing for text without ink.
        return 0, 0, []
    at, packed = 8, bytearray()
    while at < len(data):
        n, kind = struct.unpack_from(">I4s", data, at)
        if kind == b"IHDR":
            w, h, depth, color = struct.unpack_from(">IIBB", data, at + 8)
            assert depth == 8 and color == 6, (depth, color)
        if kind == b"IDAT":
            packed += data[at + 8:at + 8 + n]
        at += n + 12
    raw, out, last = zlib.decompress(packed), [], bytes(w * 4)
    for y in range(h):
        start = y * (w * 4 + 1)
        kind, row = raw[start], bytearray(raw[start + 1:start + 1 + w * 4])
        for i in range(w * 4 if kind else 0):
            a, d = (row[i - 4], last[i - 4]) if i >= 4 else (0, 0)
            b = last[i]
            p = a + b - d
            guess = (0, a, b, (a + b) // 2, min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - d), 2, d))[2])[kind]
            row[i] = row[i] + guess & 255
        last = bytes(row)
        for i in range(0, w * 4, 4):
            a = row[i + 3]
            if a < 255:
                for c in range(i, i + 3):
                    row[c] = (row[c] * a + 127) // 255
        out.append(bytes(row))
    return w, h, out


def tables(data):
    return {data[p:p + 4]: struct.unpack_from(">I", data, p + 8)[0]
            for p in range(12, 12 + 16 * struct.unpack_from(">H", data, 4)[0], 16)}


def characters(path):
    data = path.read_bytes()
    found = tables(data)
    colr = found[b"COLR"]
    graphs = colr + struct.unpack_from(">I", data, colr + 14)[0]
    painted = {struct.unpack_from(">H", data, graphs + 4 + 6 * i)[0]
               for i in range(struct.unpack_from(">I", data, graphs)[0])}
    cmap = found[b"cmap"]
    for i in range(struct.unpack_from(">H", data, cmap + 2)[0]):
        at = cmap + struct.unpack_from(">I", data, cmap + 8 + 8 * i)[0]
        if struct.unpack_from(">H", data, at)[0] == 12:
            groups = [struct.unpack_from(">3I", data, at + 16 + 12 * g)
                      for g in range(struct.unpack_from(">I", data, at + 12)[0])]
            return [chr(c) for a, b, first in groups for c in range(a, b + 1) if first + c - a in painted]
    raise AssertionError("no format 12 cmap")


def axes(path):
    data = path.read_bytes()
    at = tables(data)[b"fvar"]
    first, _, count, size = struct.unpack_from(">4H", data, at + 4)
    return [(data[p:p + 4].decode(), *(v / 65536 for v in struct.unpack_from(">3i", data, p + 4)))
            for p in range(at + first, at + first + count * size, size)]


def compare(job):
    otto, raster, out, font, char, palette, variations = job
    extra = ["--variations", variations] if variations else []
    options = [char, *extra, font, "--size", str(SIZE), "--palette", str(palette)]
    result = subprocess.run([otto, "render", *options, "--width", "300", "--height", "300", "--color", "336699",
                             "--output", out], capture_output=True, text=True)
    if result.returncode:
        return "error", result.stderr.strip()[:200]
    found = json.loads(subprocess.check_output([otto, "layout", *options]))
    ink, baseline = found["ink"], found["lines"][0]["baseline"]
    assert baseline == int(baseline), baseline
    other = subprocess.run([raster, font, char, f"--font-size={SIZE}", f"--margin={MARGIN}", "--logical",
                            "--background=00000000", "--foreground=336699ff", f"--font-palette={palette}", "-O", "png",
                            *([f"--variations={variations}"] if variations else [])], capture_output=True, check=True)
    aw, ah, a = picture(out.read_bytes())
    bw, bh, b = picture(other.stdout)
    # Our canvas grows to the left and up only for ink that leaves it.
    dx, dy = -min(0, int(ink[0])) - MARGIN, -min(0, int(ink[1])) + int(baseline) - BASELINE
    worst, inked = Counter(), 0

    # HarfBuzz crops ink beyond its margin, so compare inside its image.
    for y in range(bh):
        row = a[y + dy] if 0 <= y + dy < ah else bytes(aw * 4)
        p = (bytes(max(0, -dx) * 4) + row[max(0, dx) * 4:])[:bw * 4].ljust(bw * 4, b"\0")
        q = b[y]
        inked += sum(1 for v in q[3::4] if v)
        if p != q:
            for i in range(0, len(p), 4):
                if p[i:i + 4] != q[i:i + 4]:
                    worst[max(abs(c - d) for c, d in zip(p[i:i + 4], q[i:i + 4]))] += 1
    return "drawn", inked, sum(c for d, c in worst.items() if d > 24), sum(c for d, c in worst.items() if d > 64), max(worst, default=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--hb-raster", type=Path, default=HARFBUZZ.with_name("hb-raster"))
    parser.add_argument("--inspect", type=Path)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    # HarfBuzz keeps radii that an axis makes negative. The format raises them to zero.
    # It also swaps the edges of a clip box that an axis turns inside out, where nothing can be drawn.
    ends = [",".join(f"{t}={0 if t in ('GRR0', 'GRR1') and i == 0 else min(v[i], 300) if t == 'CLIO' else v[i]:g}"
                     for t, *v in axes(VARIABLE)) for i in (0, 2)]
    middle = ",".join(f"{t}={a * 0.15 + c * 0.85:g}" for t, a, _, c in axes(VARIABLE))
    cases = [(STATIC, char, palette, "") for palette in (0, 1) for char in characters(STATIC)
             if ord(char) not in SWEEPS | CONES]
    cases += [(VARIABLE, char, 0, v) for v in (*ends, middle) for char in characters(VARIABLE)
              if ord(char) not in SWEEPS | CONES]

    with tempfile.TemporaryDirectory() as temp:
        jobs = [(args.otto, args.hb_raster, Path(temp) / f"{n}.png", *case) for n, case in enumerate(cases)]
        with ProcessPoolExecutor(4) as pool:
            results = list(pool.map(compare, jobs, chunksize=8))

        def pixel(char, x, y):
            out = Path(temp) / "one.png"
            subprocess.run([args.otto, "render", char, STATIC, "--size", str(SIZE), "--width", "200", "--output", out], check=True)
            return tuple(picture(out.read_bytes())[2][y][x * 4:x * 4 + 4])

        # A sweep without width turns from its first color to its last at one angle, here straight up.
        first, last = pixel("\U000f1300", 46, 16), pixel("\U000f1300", 34, 16)
        assert first[3] == last[3] == 255 and first != last, (first, last)
        assert pixel("\U000f0506", 6, 36)[3] == 0

        page = Path(temp) / "page"
        for char in ("\U000f0200", "\U000f0a10"):
            for kind, mark in ((".svg", b"data:image/png;base64,"), (".pdf", b"/Subtype /Image")):
                subprocess.run([args.otto, "render", char, STATIC, "--size", "80", "--output", page.with_suffix(kind)], check=True)
                assert mark in page.with_suffix(kind).read_bytes(), (char, kind)

        data, broken = STATIC.read_bytes(), Path(temp) / "broken.ttf"
        start = tables(data)[b"COLR"]
        text = "".join(characters(STATIC)[::9])
        for n in range(120):
            random = Random(n)
            damaged = bytearray(data)
            for _ in range(random.randrange(1, 6)):
                damaged[start + random.randrange(12000) % (len(data) - start)] = random.randrange(256)
            broken.write_bytes(damaged)
            result = subprocess.run([args.otto, "render", text, broken, "--size", "20", "--output", page.with_suffix(".png")],
                                    capture_output=True, timeout=30)
            assert result.returncode == 0 or result.returncode == 1 and b"ShapeError" in result.stderr, (n, result)

        if args.inspect:
            shots = []
            for backend in ("cpu", "metal"):
                shot = Path(temp) / (backend + ".png")
                subprocess.run([args.inspect, STATIC, "--text", "\U000f0200\U000f0a10\U000f0600", "--backend", backend,
                                "--snapshot", shot], check=True, stdout=subprocess.DEVNULL)
                shots.append(image(shot))
            assert shots[0][:2] == shots[1][:2]
            assert max(abs(a - b) for a, b in zip(shots[0][2], shots[1][2])) <= 1
    bad = []
    for (font, char, palette, variations), result in zip(cases, results):
        # Edges may be smoothed differently. Whole areas may not differ.
        if result[0] == "error" or result[3] > 12 or result[2] > 40:
            bad.append((font.name, f"{ord(char):x}", palette, variations, *result))
    if args.verbose:
        for item in bad:
            print(*item)
    drawn = sum(1 for r in results if r[0] == "drawn" and r[1])
    assert drawn > len(cases) * 0.8, drawn
    assert not bad, f"{len(bad)} of {len(cases)} differ, such as {bad[:3]}"
    print(f"{len(cases)} color graphs matched HarfBuzz, {drawn} of them with ink")


if __name__ == "__main__":
    main()
