"""Compare fitted TrueType outlines with FreeType's interpreter, for real fonts and for random programs."""

import argparse
import random
import struct
import subprocess
import tempfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "tests/fonts"
SYSTEM = Path("/System/Library/Fonts/Supplemental")
MODES = ("vertical", "full")
# Font, sizes, one glyph in so many, and axis values.
REAL = [
    (FONTS / "source-sans/SourceSans3-Regular.ttf", (9, 13, 17.5, 32), 3),
    (FONTS / "source-sans/SourceSans3-It.ttf", (12, 21), 3),
    (FONTS / "devanagari/NotoSansDevanagari-Regular.ttf", (16,), 5),
    (FONTS / "devanagari/NotoSansDevanagari[wdth,wght].ttf", (15, 40), 5, "wdth=62.5,wght=900"),
    (SYSTEM / "Arial.ttf", (11, 16, 24.25), 7),
    (SYSTEM / "Times New Roman Italic.ttf", (14, 37), 7),
    (SYSTEM / "Verdana.ttf", (10, 12), 7),
    (SYSTEM / "Tahoma Bold.ttf", (13,), 7),
    (SYSTEM / "Skia.ttf", (20,), 2, "wght=3.2,wdth=1"),
]
# Lines that nearly coincide cross far away, and the last bit of a direction moves the crossing.
MAX_DIFFERENT = 0.005


def outlines(exe, font, size, mode, step, axes=()):
    out = subprocess.run([exe, font, "0", str(size), mode, str(step), *axes], capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise SystemExit(f"{exe} failed for {font} at {size}: {out.returncode} {out.stderr}")
    return out.stdout.splitlines()


def far(a, b):
    """The largest difference in 1/64 pixel, or none when the outlines don't correspond."""
    a, b = a.split(), b.split()
    if len(a) != len(b) or "error" in (a[-1], b[-1]):
        return None
    return max(abs(int(x) - int(y)) for x, y in zip(a, b))


# What each instruction takes, from the bottom of the stack: a point, control value, storage place, distance,
# small number, zone, contour or direction. `*` stands for as many points as the loop counter says.
TAKES = {
    **dict.fromkeys(range(0x00, 0x06), ""), 0x0C: "", 0x0D: "", 0x0E: "", 0x0F: "ppppp",
    0x10: "p", 0x11: "p", 0x12: "p", 0x13: "z", 0x14: "z", 0x15: "z", 0x16: "z", 0x18: "", 0x19: "", 0x1A: "n", 0x1D: "n",
    0x1E: "n", 0x1F: "d", 0x20: "d", 0x21: "d", 0x23: "dd", 0x24: "", 0x25: "n", 0x26: "n", 0x27: "pp", 0x29: "p", 0x2E: "p",
    0x2F: "p", 0x30: "", 0x31: "", 0x32: "*", 0x33: "*", 0x34: "c", 0x35: "c", 0x36: "z", 0x37: "z", 0x38: "*n", 0x39: "*",
    0x3A: "pd", 0x3B: "pd", 0x3C: "*", 0x3D: "", 0x3E: "pv", 0x3F: "pv", 0x42: "sd", 0x43: "s", 0x44: "vd", 0x45: "v",
    0x46: "p", 0x47: "p", 0x48: "pd", 0x49: "pp", 0x4A: "pp", 0x4B: "", 0x4C: "", 0x4D: "", 0x4E: "",
    **dict.fromkeys(range(0x50, 0x56), "dd"), 0x56: "d", 0x57: "d", 0x5A: "nn", 0x5B: "nn", 0x5C: "n", 0x5E: "n", 0x5F: "n",
    0x60: "dd", 0x61: "dd", 0x62: "dd", 0x63: "dd", 0x64: "d", 0x65: "d", 0x66: "d", 0x67: "d", 0x68: "d", 0x6C: "d",
    0x70: "vd", 0x76: "b", 0x77: "b", 0x7A: "", 0x7C: "", 0x7D: "", 0x80: "*", 0x81: "pp", 0x82: "pp", 0x88: "d", 0x8A: "ddd",
    0x8B: "dd", 0x8C: "dd", 0x8E: "ii", **dict.fromkeys(range(0xC0, 0xE0), "p"), **dict.fromkeys(range(0xE0, 0x100), "pv"),
    0x5D: "e", 0x71: "e", 0x72: "e", 0x73: "k", 0x74: "k", 0x75: "k",
}
# Directions that need rounding, where the last bit may differ.
SLANTED = {0x06: "pp", 0x07: "pp", 0x08: "pp", 0x09: "pp", 0x0A: "dd", 0x0B: "dd", 0x86: "pp", 0x87: "pp"}
POINTS, CONTROLS, STORED, TWILIGHT = 12, 8, 6, 5


def push(*values):
    out = b""
    for v in values:
        out += bytes([0xB0, v]) if 0 <= v < 256 else b"\xb8" + struct.pack(">h", v)
    return out


def program(rng, slanted, calls=True, depth=0):
    out = b""
    for _ in range(rng.randint(3, 25)):
        roll = rng.random()
        if roll < 0.05 and depth < 2:
            inner = program(rng, slanted, calls, depth + 1)
            out += push(rng.randint(0, 1)) + b"\x58" + inner
            out += (b"\x1b" + program(rng, slanted, calls, depth + 1) if rng.random() < 0.5 else b"") + b"\x59"
        elif roll < 0.1 and calls:
            out += push(rng.randint(0, 1)) + b"\x2b" if rng.random() < 0.5 else push(rng.randint(0, 4), rng.randint(0, 1)) + b"\x2a"
        elif roll < 0.12:
            skipped = push(rng.randint(0, 9), 5)
            out += push(len(skipped) + 1, rng.randint(0, 1)) + rng.choice([b"\x78", b"\x79"]) + skipped
        else:
            table = SLANTED if slanted and rng.random() < 0.2 else TAKES
            op = rng.choice(list(table))
            for kind in table[op]:
                if kind == "*":
                    n = rng.randint(1, 4)
                    out += push(*(rng.randint(0, POINTS + 4) for _ in range(n)), n) + b"\x17"
                elif kind in "ek":
                    n = rng.randint(0, 3)
                    limit = POINTS + 4 if kind == "e" else CONTROLS
                    out += push(*(x for _ in range(n) for x in (rng.randint(0, 255), rng.randint(0, limit))), n)
                else:
                    out += push(rng.randint(*{"p": (0, POINTS + 4), "v": (-1, CONTROLS), "s": (0, STORED), "d": (-700, 700), "n": (0, 6),
                                              "z": (0, 1), "c": (0, 3), "b": (0, 255), "i": (1, 4)}[kind]))
            out += bytes([op])
    return out


def sfnt(tables):
    out = struct.pack(">IHHHH", 0x10000, len(tables), 16, 0, 0)
    at = 12 + 16 * len(tables)
    body = b""
    for name, data in sorted(tables.items()):
        out += struct.pack(">4sIII", name.encode(), 0, at + len(body), len(data))
        body += data + bytes(-len(data) % 4)
    return out + body


def outline(rng, instructions):
    points = [(rng.randint(-100, 900), rng.randint(-300, 900)) for _ in range(POINTS)]
    flags = bytes(1 if i % 4 == 0 else rng.randint(0, 1) for i in range(POINTS))
    moves = [b"".join(struct.pack(">h", p[k] - (points[i - 1][k] if i else 0)) for i, p in enumerate(points)) for k in (0, 1)]
    box = [f(p[k] for p in points) for f in (min, max) for k in (0, 1)]
    return struct.pack(">5h3HH", 3, *box, 3, 7, 11, len(instructions)) + instructions + flags + moves[0] + moves[1], box[0]


def random_font(rng, glyphs, slanted, damaged):
    data = b""
    places = [0]
    metrics = b""
    for i in range(glyphs):
        if i >= 4 and rng.random() < 0.25:
            parts = b""
            left = 0
            for last in (0, 1):
                scaled = rng.random() < 0.3
                flags = 0x0003 | (0x0008 if scaled else 0) | rng.choice([0, 4]) | (0x0100 if last else 0x0020)
                parts += struct.pack(">HHhh", flags, rng.randint(0, 3), rng.randint(-300, 300), rng.randint(-300, 300))
                parts += struct.pack(">h", rng.randint(4096, 24576)) if scaled else b""
            code = program(rng, slanted)
            glyph = struct.pack(">5h", -1, 0, -300, 900, 900) + parts + struct.pack(">H", len(code)) + code
        else:
            code = rng.randbytes(rng.randint(1, 60)) if damaged else program(rng, slanted)
            glyph, left = outline(rng, code)
        data += glyph + bytes(-len(glyph) % 4)
        places.append(len(data))
        metrics += struct.pack(">Hh", rng.randint(200, 1200), left)
    define = lambda n: push(n) + b"\x2c" + program(rng, slanted, calls=False) + b"\x2d"
    head = bytearray(54)
    struct.pack_into(">IIIIHH", head, 0, 0x10000, 0, 0, 0x5F0F3CF5, rng.choice([0, 8]), rng.choice([1000, 1024, 2048]))
    struct.pack_into(">h", head, 50, 1)
    hhea = struct.pack(">I3h13H", 0x10000, 800, -200, 0, *([0] * 12), glyphs)
    cmap = struct.pack(">HHHHIHH", 0, 1, 3, 10, 12, 12, 0) + struct.pack(">IIIIII", 28, 0, 1, 65, 65 + glyphs - 1, 0)
    return sfnt({
        "head": bytes(head), "hhea": hhea, "hmtx": metrics, "cmap": cmap, "glyf": data,
        "loca": struct.pack(f">{glyphs + 1}I", *places),
        "maxp": struct.pack(">I14H", 0x10000, glyphs, POINTS, 3, 2 * POINTS, 6, 2, TWILIGHT, STORED, 8, 0, 200, 4000, 2, 1),
        "cvt ": struct.pack(f">{CONTROLS}h", *(rng.randint(-500, 900) for _ in range(CONTROLS))),
        "fpgm": define(0) + define(1), "prep": program(rng, slanted),
    })


def gray(png):
    data = png.read_bytes()
    at, body = 8, b""
    while at < len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        if kind == b"IHDR":
            width, height, _, color = struct.unpack(">IIBB", data[at + 8:at + 18])
        if kind == b"IDAT":
            body += data[at + 8:at + 8 + size]
        at += size + 12
    raw = zlib.decompress(body)
    n = {6: 4, 4: 2}[color]
    rows, last = [], bytes(width * n)
    for y in range(height):
        kind, row = raw[y * (width * n + 1)], bytearray(raw[y * (width * n + 1) + 1:(y + 1) * (width * n + 1)])
        for x in range(len(row)):
            a, b, c = row[x - n] if x >= n else 0, last[x], last[x - n] if x >= n else 0
            near = min((a, b, c), key=lambda v: abs(a + b - c - v))
            row[x] = (row[x] + (0, a, b, (a + b) // 2, near)[kind]) & 255
        rows.append(row[n - 1::n])
        last = bytes(row)
    return rows


def check_rendering(otto, directory):
    font = FONTS / "source-sans/SourceSans3-Regular.ttf"
    failures = []

    def render(name, *options):
        out = directory / f"{name}.png"
        done = subprocess.run([otto, "render", "zEHTfe zEHTfe", font, "--size", "13", "--output", out, *options], capture_output=True, text=True)
        return gray(out) if done.returncode == 0 else None

    plain, none, vertical, full = (render(*a) for a in (("plain",), ("none", "--hinting", "none"), ("vertical", "--hinting", "vertical"),
                                                       ("full", "--hinting", "full")))
    if None in (plain, none, vertical, full):
        return ["rendering with --hinting failed"]
    if plain != none:
        failures.append("--hinting none changed the picture")

    def blurred(rows):
        partial = sum(min(v, 255 - v) for row in rows for v in row)
        return partial / max(1, sum(map(sum, rows)))

    if not blurred(full) < blurred(vertical) < blurred(plain):
        failures.append(f"fitted text is no crisper: {blurred(plain):.3f} {blurred(vertical):.3f} {blurred(full):.3f}")
    turned = [render(f"turned{i}", "--rotate", "20", "--hinting", mode) for i, mode in enumerate(("none", "full"))]
    if turned[0] != turned[1]:
        failures.append("rotated text was fitted")
    if render("wrong", "--hinting", "sideways") is not None:
        failures.append("an unknown kind of hinting was accepted")
    return failures


def check_hostile(hints, otto, directory):
    failures = []
    forever = push(0, 1, 1) + b"\x21\x21" + push(-9, 1) + b"\x78"
    programs = {
        "loop": push(1) + push(-8, 1) + b"\x78",
        "jump": forever,
        "calls": push(32767, 0) + b"\x2a",
        "stack": push(1) + b"\x20" * 5000,
        "far": push(1, 32767) + b"\x48" + push(1) + b"\x17" + push(*([5] * 9)) + b"\x38" * 9,
        "short": b"\x40",
        "return": b"\x2d",
    }
    for name, code in programs.items():
        rng = random.Random(5)
        glyph, left = outline(rng, code)
        glyph += bytes(-len(glyph) % 4)
        font = random_font(rng, 40, False, False)
        # Only glyph 1, the letter B, has an outline. The font program has a function that calls itself.
        tables = {font[12 + 16 * i:16 + 16 * i].decode(): struct.unpack(">II", font[20 + 16 * i:28 + 16 * i]) for i in range(struct.unpack(">H", font[4:6])[0])}
        tables = {k: font[a:a + n] for k, (a, n) in tables.items()}
        tables |= {"glyf": glyph, "loca": struct.pack(">41I", *([0, 0] + [len(glyph)] * 39)), "prep": b"",
                   "fpgm": push(0) + b"\x2c" + push(0) + b"\x2b\x2d"}
        path = directory / f"hostile-{name}.ttf"
        path.write_bytes(sfnt(tables))
        for mode in MODES:
            run = subprocess.run([hints, path, "0", "20", mode, "1"], capture_output=True, text=True, timeout=10)
            if run.returncode or len(run.stdout.splitlines()) != 40:
                failures.append(f"{name} {mode}: exit {run.returncode}")
            drawn = subprocess.run([otto, "render", "B", path, "--hinting", mode, "--output", directory / "hostile.png"], capture_output=True, timeout=10)
            if drawn.returncode or not any(map(any, gray(directory / "hostile.png"))):
                failures.append(f"{name} {mode} could not be drawn: {drawn.stderr.decode()}")
    return failures


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("otto", "hints", "oracle"):
        ap.add_argument("--" + key, type=Path, required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--rounds", type=int, default=40)
    args = ap.parse_args()
    failures = []
    with tempfile.TemporaryDirectory() as directory, ThreadPoolExecutor(4) as pool:
        directory = Path(directory)

        def compare(job):
            font, size, mode, step, axes = job
            ours = outlines(args.hints, font, size, mode, step, axes)
            theirs = outlines(args.oracle, font, size, mode, step, axes)
            return job, ours, theirs

        jobs = [(f, size, mode, step, axes) for f, sizes, step, *axes in REAL if f.exists() for size in sizes for mode in MODES]
        total = worse = 0
        for (font, size, mode, *_), ours, theirs in pool.map(compare, jobs):
            if len(ours) != len(theirs):
                failures.append(f"{font.name} at {size} {mode}: {len(ours)} glyphs, not {len(theirs)}")
                continue
            apart = [far(a, b) for a, b in zip(ours, theirs)]
            bad = [a.split()[0] for a, d in zip(ours, apart) if d is None or d > 1]
            total += len(ours)
            worse += len(bad)
            if len(bad) > max(1, MAX_DIFFERENT * len(ours)):
                failures.append(f"{font.name} at {size} {mode}: glyphs {bad[:8]} differ")
        rng = random.Random(args.seed)
        made = []
        for n in range(args.rounds):
            kind = ("straight", "slanted", "damaged")[n % 3]
            path = directory / f"{n}-{kind}.ttf"
            path.write_bytes(random_font(rng, 40, kind != "straight", kind == "damaged"))
            made += [(path, rng.randint(8, 60), mode, 1, ()) for mode in MODES]
        counts = {}
        for (font, size, mode, *_), ours, theirs in pool.map(compare, made):
            kind = font.stem.split("-")[1]
            if ours == ["unhinted"]:
                counts.setdefault(kind + " off", []).append(0)
                continue
            apart = [far(a, b) for a, b in zip(ours, theirs)]
            counts.setdefault(kind, []).extend(0 if d is not None and d <= 1 else 1 for d in apart)
            if kind == "straight":
                failures += [f"seed {args.seed} {font.name} at {size} {mode}: glyph {i} differs by {d}" for i, d in enumerate(apart) if d != 0]
        # FreeType can round a direction differently and reuse flags on phantom points.
        # Later instructions can amplify either difference.
        for kind, limit in (("slanted", 0.2), ("damaged", 0.06)):
            if sum(counts[kind]) > limit * len(counts[kind]):
                failures.append(f"{sum(counts[kind])} of {len(counts[kind])} glyphs with {kind} programs differ")
        failures += check_rendering(args.otto, directory)
        failures += check_hostile(args.hints, args.otto, directory)
    print(f"{total} glyphs of real fonts, {worse} more than 1/64 pixel apart;", {k: (len(v), sum(v)) for k, v in counts.items()})
    for f in failures[:40]:
        print(f)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
