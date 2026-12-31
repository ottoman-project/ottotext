"""Trace pictures of known shapes in OttoFont, and measure how far the outlines are from them.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 --with numpy==2.3.5 python scripts/test_trace.py --ottofont build/release/ottofont
"""
import argparse
import math
import random
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

import numpy as np
from fontTools.pens.recordingPen import RecordingPen
from ufoLib2 import Font


def png(path, gray, alpha=None):
    h, w = gray.shape
    rows = gray[:, :, None] if alpha is None else np.dstack([gray, alpha])
    raw = b"".join(b"\0" + rows[y].tobytes() for y in range(h))
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0 if alpha is None else 4, 0, 0, 0)) + part(b"IDAT", zlib.compress(raw)) + part(b"IEND", b""))


def outline(glyph):
    lines, counts = [], []
    for contour in glyph:
        pen = RecordingPen()
        contour.draw(pen)
        line, at, n = [], None, 0
        for name, args in pen.value:
            if name in ("moveTo", "lineTo"): at = args[0]; line.append(at); n += name == "lineTo"
            elif name == "curveTo":
                a, (b, c, d) = at, args
                for i in range(1, 25):
                    t = i / 24; u = 1 - t
                    line.append(tuple(u**3 * a[k] + 3*u*u*t * b[k] + 3*u*t*t * c[k] + t**3 * d[k] for k in (0, 1)))
                at, n = d, n + 1
        lines.append(line)
        counts.append(n)
    return lines, counts


def filled(lines, x, y):
    n = np.zeros(x.shape, int)
    for line in lines:
        for (ax, ay), (bx, by) in zip(line, line[1:] + line[:1]):
            if ay == by: continue
            hit = ((ay > y) != (by > y)) & (x < ax + (y - ay) / (by - ay) * (bx - ax))
            n += np.where(hit, 1 if by > ay else -1, 0)
    return n


def shape(r, size):
    """How far places are inside a shape, in pixels. Exact near its edge."""
    x0, y0 = r.uniform(.3, .7) * size, r.uniform(.3, .7) * size
    a, b = r.uniform(.12, .25) * size, r.uniform(.12, .25) * size
    turn = r.uniform(0, math.pi)
    def place(x, y):
        x, y = x - x0, y - y0
        return x * math.cos(turn) + y * math.sin(turn), y * math.cos(turn) - x * math.sin(turn)
    kind = r.choice(["disc", "ring", "box", "wedge"])
    if kind == "disc": return lambda x, y: a - np.hypot(x - x0, y - y0)
    if kind == "ring": return lambda x, y: np.minimum(a - np.hypot(x - x0, y - y0), np.hypot(x - x0, y - y0) - a * .5)
    def box(x, y):
        u, v = place(x, y)
        return np.minimum(a - abs(u), b - abs(v))
    if kind == "box": return box
    def wedge(x, y):
        u, v = place(x, y)
        return np.minimum(np.minimum(v + b, (a - u) * .8 - v * .6), (a + u) * .8 - v * .6)
    return wedge


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--count", type=int, default=40)
    args = parser.parse_args()
    binary = args.ottofont.resolve()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)

        def run(*lines, wrong=None):
            (folder / "s.txt").write_text("\n".join(lines) + "\n")
            done = subprocess.run([binary, "script", "s.txt", "f.ufo"], cwd=folder, capture_output=True, text=True, timeout=100)
            if wrong is None: assert done.returncode == 0, done.stderr
            else: assert done.returncode != 0 and wrong in done.stderr, (wrong, done.stderr)

        def picture(name, inside, w, h, kind=0):
            n = 6
            x, y = np.meshgrid((np.arange(w * n) + .5) / n, (np.arange(h * n) + .5) / n)
            ink = (inside(x, y) > 0).reshape(h, n, w, n).mean(axis=(1, 3))
            if kind == 0: png(folder / name, np.round(255 - 255 * ink).astype(np.uint8))
            elif kind == 1: png(folder / name, np.round(200 - 160 * ink).astype(np.uint8))
            else: png(folder / name, np.zeros((h, w), np.uint8), np.round(255 * ink).astype(np.uint8))

        f = Font()
        f.info.unitsPerEm, f.info.ascender, f.info.descender = 1000, 800, -200
        f.info.familyName, f.info.styleName = "Traced", "Regular"
        names = [f"t{i}" for i in range(args.count)]
        for n in names + ["disc", "box", "other"]: f.newGlyph(n)
        f.save(folder / "f.ufo")
        script, truth = [], {}
        for i, name in enumerate(names):
            r = random.Random(args.seed * 1000 + i)
            size = r.choice([150, 250, 400])
            parts = [shape(r, size) for _ in range(r.randint(1, 3))]
            inside = lambda x, y, parts=parts: np.maximum.reduce([p(x, y) for p in parts])
            picture(f"{name}.png", inside, size, size, i % 3)
            truth[name] = inside, size
            script += [f"open {name}", f"trace {name}.png"]
        picture("disc.png", lambda x, y: 80 - np.hypot(x - 100, y - 100), 200, 200)
        picture("box.png", lambda x, y: np.minimum(60 - abs(x - 100), 40 - abs(y - 100)), 200, 200)
        run(*script, "open disc", "trace disc.png", "open box", "trace box.png", "save")
        f = Font.open(folder / "f.ufo")

        lines, counts = outline(f["disc"])
        assert counts and len(counts) == 1 and counts[0] <= 8, counts
        off = max(abs(math.hypot(x - 500, y - 300) - 400) for x, y in lines[0])
        assert off < 2.5, off
        corners = sorted((p.x, p.y) for c in f["box"] for p in c)
        assert len(corners) == 4 and all(abs(a - b) <= 2 for p, q in zip(corners, [(200, 100), (200, 500), (800, 100), (800, 500)]) for a, b in zip(p, q)), corners

        worst, share, segments = 0, [], 0
        for name in names:
            inside, size = truth[name]
            assert f[name].width == 1000, name
            lines, counts = outline(f[name])
            segments += sum(counts)
            n = 3
            x, y = np.meshgrid((np.arange(size * n) + .5) / n, (np.arange(size * n) + .5) / n)
            far = np.minimum(inside(x, y), np.minimum(np.minimum(x, size - x), np.minimum(y, size - y)))
            wind = filled(lines, x * 1000 / size, 800 - y * 1000 / size)
            assert wind.min() >= 0 and wind.max() <= 1, (name, wind.min(), wind.max())
            wrong = (wind != 0) != (far > 0)
            share.append(wrong.sum() / (far > 0).sum())
            if wrong.any(): worst = max(worst, (abs(far) * wrong).max())
            assert share[-1] < .03, (name, share[-1])
            assert (abs(far) * wrong).max() < 2, (name, (abs(far) * wrong).max())

        png(folder / "flat.png", np.full((30, 30), 90, np.uint8))
        (folder / "bad.png").write_text("no picture")
        run("open other", "trace flat.png", wrong="only one color")
        run("open other", "trace bad.png", wrong="could not be read")
        run("open other", "trace none.png", wrong="could not be read")
        run("trace box.png", wrong="First open")
        run("open other", "trace box.png", "undo", "save")
        other = Font.open(folder / "f.ufo")["other"]
        assert len(other) == 0 and other.width == f["other"].width
    print(f"{args.count} pictures: {100 * sum(share) / len(share):.2f}% of the area differs on average, {100 * max(share):.2f}% at most, "
          f"no place more than {worst:.1f} pixels from the edge; {segments / args.count:.1f} segments each")


if __name__ == "__main__":
    main()
