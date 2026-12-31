"""Check sbix and CBDT images, PNG decoding and morx shaping with small synthetic fonts."""

import argparse
import itertools
import json
import random
import re
import struct
import subprocess
import tempfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from compare_gpu import image
from font_fixtures import layout, sfnt, u16, u32
from test_color import glyphs
from test_shaping import HARFBUZZ

ROOT = Path(__file__).resolve().parents[1]
SANS = ROOT / "tests/fonts/source-sans/SourceSans3-Regular.ttf"
SMILE, WOMAN, LAPTOP, ZWJ = "\U0001f600", "\U0001f469", "\U0001f4bb", "\u200d"
MAPPING = [(32, 7), (0x200D, 7), (0x1F469, 2), (0x1F4BB, 6), (0x1F600, 1)]
CLEAR = (0, 0, 0, 0)


ADAM7 = [(0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)]


def png(pixels, kind=6, depth=8, interlace=0, filters=range(5), split=1, cut=None):
    size = len(pixels)
    palette = sorted({p for row in pixels for p in row})
    pick = {0: lambda p: p[:1], 2: lambda p: p[:3], 3: lambda p: (palette.index(p),),
            4: lambda p: (p[0], p[3]), 6: lambda p: p}[kind]
    step = max(1, len(pick(pixels[0][0])) * depth // 8)

    def pack(row):
        values = [v for p in row for v in pick(p)]
        if kind != 3:
            values = [v * ((1 << depth) - 1) // 255 for v in values]
        bits = "".join(f"{v:0{depth}b}" for v in values)
        bits += "0" * (-len(bits) % 8)
        return bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))

    raw = b""
    for x, y, across, down in ADAM7 if interlace else [(0, 0, 1, 1)]:
        lines = [pack(row[x::across]) for row in pixels[y::down] if row[x::across]]
        before = bytes(len(lines[0])) if lines else b""
        for n, line in enumerate(lines):
            way = list(filters)[n % len(filters)]
            out = bytearray([way])
            for i, v in enumerate(line):
                a = line[i - step] if i >= step else 0
                b, c = before[i], before[i - step] if i >= step else 0
                p = a + b - c
                nearest = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
                out.append((v - {0: 0, 1: a, 2: b, 3: (a + b) // 2}.get(way, nearest)) & 255)
            raw, before = raw + out, line

    def chunk(name, data):
        return u32(len(data)) + name + data + u32(zlib.crc32(name + data))

    packed = zlib.compress(raw)[:cut]
    result = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", u32(size, size) + bytes([depth, kind, 0, 0, interlace]))
    if kind == 3:
        result += chunk(b"PLTE", b"".join(bytes(p[:3]) for p in palette)) + chunk(b"tRNS", bytes(p[3] for p in palette))
    part = -(-len(packed) // split)
    for i in range(0, len(packed), part):
        result += chunk(b"IDAT", packed[i:i + part])
    return result + chunk(b"IEND", b"")


def sbix(strikes):
    """Strikes maps ppem to {glyph: (type, data, x, y)}."""
    offsets, body = [], b""
    for ppem, records in strikes.items():
        offsets.append(8 + 4 * len(strikes) + len(body))
        at, places, data = 4 + 4 * 9, [], b""
        for glyph in range(9):
            places.append(at + len(data))
            if glyph in records:
                kind, payload, x, y = records[glyph]
                data += u16(x & 65535, y & 65535) + kind + payload
        body += u16(ppem, 72) + u32(*places) + data
    return u16(1, 1) + u32(len(strikes), *offsets) + body


def cbdt(strikes, index=1, form=17):
    """Strikes map ppem to {glyph: (data, x, y)}, where y is the top. Return CBLC and CBDT."""
    data, sizes, lists = u32(0x30000), b"", b""
    for ppem, records in strikes.items():
        glyphs_ = sorted(records)
        first, last = glyphs_[0], glyphs_[-1]
        small = lambda g: bytes((ppem, ppem, records[g][1] & 255, records[g][2] & 255, 0))
        blob = {g: {17: small(g), 18: small(g) + bytes(3), 19: b""}[form] + u32(len(records[g][0])) + records[g][0] for g in glyphs_}
        size = max(map(len, blob.values()))
        if index in (2, 5):
            blob = {g: b + bytes(size - len(b)) for g, b in blob.items()}
        start, at, places = len(data), 0, {}
        for g in range(first, last + 1):
            places[g] = at
            if g in blob or index == 2:
                piece = blob.get(g, bytes(size))
                data, at = data + piece, at + len(piece)
        places[last + 1] = at
        same = u32(size) + small(first) + bytes(3)
        body = u16(index, form) + u32(start) + {
            1: lambda: u32(*places.values()), 2: lambda: same, 3: lambda: u16(*places.values()),
            4: lambda: u32(len(glyphs_)) + b"".join(u16(g, places[g]) for g in glyphs_) + u16(0, at),
            5: lambda: same + u32(len(glyphs_)) + u16(*glyphs_)}[index]()
        body += bytes(-len(body) % 4)
        # An array with a range that holds nothing, then the real one.
        entry = u16(0, 0) + u32(16) + u16(first, last) + u32(16 + 16)
        listing = entry + u16(1, 17) + u32(4, 0, 0) + body
        sizes += u32(8 + 48 * len(strikes) + len(lists), len(listing), 2, 0) + bytes(24) + u16(0, last) + bytes((ppem, ppem, 32, 1))
        lists += listing
    return u32(0x30000, len(strikes)) + sizes + lists, data


def table(kind, values):
    items = sorted(values.items())
    first, last = items[0][0], items[-1][0]
    search = lambda size, count: u16(size, count, 0, 0, 0)
    if kind == 0:
        return u16(0, *(values.get(g, g) for g in range(8)))
    if kind == 2:
        return u16(2) + search(6, len(items)) + b"".join(u16(g, g, v) for g, v in items) + u16(65535, 65535, 0)
    if kind == 4:
        return u16(4) + search(6, len(items)) + b"".join(
            u16(g, g, 12 + 6 * len(items) + 2 * i) for i, (g, _) in enumerate(items)) + u16(*(v for _, v in items))
    if kind == 6:
        return u16(6) + search(4, len(items)) + b"".join(u16(g, v) for g, v in items) + u16(65535, 65535)
    return u16(8, first, last - first + 1, *(values.get(g, g) for g in range(first, last + 1)))


def machine(classes, states, entries, *tails):
    """An extended state table. Classes 0 to 3 are reserved."""
    count = max(classes.values()) + 1
    parts = [table(6, classes), b"".join(u16(*row) for row in states), b"".join(u16(*e) for e in entries), *tails]
    offsets, at = [], 4 + 4 * len(parts)
    for i, part in enumerate(parts):
        parts[i] = part + bytes(-len(part) % 4)
        offsets.append(at)
        at += len(parts[i])
    return u32(count, *offsets) + b"".join(parts)


def morx(*subtables):
    body = b""
    for kind, data, *coverage in subtables:
        data += bytes(-len(data) % 4)
        body += u32(12 + len(data), (coverage[0] if coverage else 0x20000000) | kind, 1) + data
    return u16(2, 0) + u32(1, 1, 16 + len(body), 0, len(subtables)) + body


LIGATURE = machine(
    {2: 4, 6: 6, 7: 5},
    [(0, 0, 0, 0, 1, 0, 0), (0, 0, 0, 0, 1, 0, 0), (0, 0, 0, 0, 1, 2, 0), (0, 0, 0, 0, 1, 0, 3)],
    [(0, 0, 0), (2, 0x8000, 0), (3, 0x8000, 0), (0, 0xA000, 0)],
    u32(0, 0, 0xC0000000), u16(*[0] * 9), u16(5))
CONTEXT = machine(
    {1: 4}, [(0, 0, 0, 0, 1), (0, 0, 0, 0, 1), (0, 0, 0, 0, 2)],
    [(0, 0, 65535, 65535), (2, 0x8000, 65535, 65535), (0, 0, 0, 1)],
    u32(8, 8 + len(table(6, {1: 6}))) + table(6, {1: 6}) + table(6, {1: 2}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--inspect", type=Path)
    args = parser.parse_args()
    rng = random.Random(11)

    def picture(size, colors):
        return [[rng.choice(colors) for _ in range(size)] for _ in range(size)]

    def flat(size, color):
        return [[color] * size for _ in range(size)]

    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)

        def font(strikes, name="font.ttf", shaping=None):
            path = temp / name
            path.write_bytes(sfnt(None, mapping=MAPPING, extra_tables={
                **glyphs(), "GPOS": layout({}, []), "sbix": strikes and sbix(strikes), "morx": shaping}))
            return path

        def render(text, *options, fonts, size=20):
            out = temp / "out.png"
            subprocess.run([args.otto, "render", text, *fonts, "--size", str(size), "--width", "200",
                            *options, "--output", out], check=True)
            w, h, data = image(out)
            return lambda x, y: tuple(data[4 * (y * w + x):][:4])

        solid = [(rng.randrange(256), rng.randrange(256), rng.randrange(256), 255) for _ in range(40)]
        gray = [(v, v, v, 255) for v in rng.sample(range(256), 40)]
        for kind, colors in ((0, gray), (2, solid), (3, solid + [CLEAR]), (4, gray + [CLEAR]), (6, solid + [CLEAR])):
            pixels = picture(20, colors)
            path = font({20: {1: (b"png ", png(pixels, kind, split=3), 0, 0), 2: (b"flip", u16(1), 0, 0),
                              6: (b"dupe", u16(1), 0, 0)}})
            for text, row in ((SMILE, lambda r: r), (WOMAN, lambda r: r[::-1]), (LAPTOP, lambda r: r)):
                at = render(text, fonts=(path,))
                assert [[at(x, y) for x in range(20)] for y in range(20)] == [row(r) for r in pixels], (kind, text)

        levels = lambda depth: [(v, v, v, 255) for v in (n * 255 // ((1 << depth) - 1) for n in range(1 << depth))]
        few = [(rng.randrange(256), rng.randrange(256), rng.randrange(256), a) for a in (255, 255, 0, 255)]
        for size in (20, 9, 3, 1):
            for interlace in (0, 1):
                for kind, depth, tints in ((0, 1, levels(1)), (0, 2, levels(2)), (0, 4, levels(4)), (0, 16, gray), (2, 16, solid),
                                          (3, 1, few[:2]), (3, 2, few), (3, 4, solid[:16]), (4, 16, gray), (6, 16, solid), (6, 8, solid)):
                    pixels = picture(size, tints)
                    path = font({20: {1: (b"png ", png(pixels, kind, depth, interlace), 0, 16 - size)}})
                    at = render(SMILE, fonts=(path,))
                    want = [[p if p[3] else CLEAR for p in row] for row in pixels]
                    assert [[at(x, y) for x in range(size)] for y in range(size)] == want, (size, interlace, kind, depth)

        # The smallest strike that needs no enlargement wins, or the largest one.
        colors = {10: (200, 0, 0, 255), 20: (0, 200, 0, 255), 40: (0, 0, 200, 255)}
        path = font({n: {1: (b"png ", png(flat(n, colors[n])), 0, 0)} for n in (40, 10, 20)})
        for size, strike in ((8, 10), (10, 10), (11, 20), (20, 20), (30, 40), (90, 40)):
            assert render(SMILE, fonts=(path,), size=size)(size // 2, size // 2) == colors[strike], size
        # Glyphs without an image keep their outline: glyph 6 is a square of the text color.
        assert render(LAPTOP, "--color", "0a141e", fonts=(path,), size=100)(30, 50) == (10, 20, 30, 255)
        # A stored offset moves the image from the origin. Baseline 80, four strike pixels up and two right.
        path = font({20: {1: (b"png ", png(flat(10, colors[20])), 2, 4)}})
        at = render(SMILE, fonts=(path,), size=100)
        assert [at(35, y) for y in (5, 15, 55, 65)] == [CLEAR, colors[20], colors[20], CLEAR]
        assert [at(x, 30) for x in (5, 15, 55, 65)] == [CLEAR, colors[20], colors[20], CLEAR]
        # Text opacity applies, but text color, bold and italic do not.
        path = font({20: {1: (b"png ", png(flat(20, colors[20])), 0, 0)}}, "color.ttf")
        assert abs(render(SMILE, "--color", "ff000080", fonts=(path,))(10, 10)[3] - 128) <= 1
        styled = render(SMILE, "--bold", "--italic", "--color", "ff0000", fonts=(path,))
        assert [styled(x, 10) for x in (0, 19, 20)] == [colors[20], colors[20], CLEAR]
        at = render(SMILE, "--outline", "3", "--outline-color", "0000ff", fonts=(path,))
        assert [at(x, 13) for x in (1, 13, 24)] == [(0, 0, 255, 255), colors[20], (0, 0, 255, 255)]

        # CBDT images sit by their upper left corner. Every index and image format finds the same ones.
        def stored(path, tables, outlines=True):
            shapes = glyphs() if outlines else {"glyf": None, "loca": None}
            path.write_bytes(sfnt(None, mapping=MAPPING, extra_tables={
                **shapes, "GPOS": layout({}, []), "CBLC": tables[0], "CBDT": tables[1]}))
            return path

        tiles = {g: [[(*rng.sample(range(256), 3), 255) for _ in range(20)] for _ in range(20)] for g in (1, 2, 6)}
        for index in range(1, 6):
            for form in (17, 18, 19) if index in (2, 5) else (17, 18):
                strikes = {n: {g: (png(p if n == 20 else flat(n, colors[n])), 0, 16 * n // 20) for g, p in tiles.items()} for n in (40, 20, 10)}
                path = stored(temp / "stored.ttf", cbdt(strikes, index, form), index % 2 == 0)
                for text, glyph in ((SMILE, 1), (WOMAN, 2), (LAPTOP, 6)):
                    at = render(text, fonts=(path,))
                    assert [[at(x, y) for x in range(20)] for y in range(20)] == tiles[glyph], (index, form, text)
                assert render(SMILE, fonts=(path,), size=10)(5, 5) == colors[10] and render(SMILE, fonts=(path,), size=36)(15, 15) == colors[40]
        # Twice the size, two strike pixels right and with the top ten above the baseline, which is 32 down.
        path = stored(temp / "stored.ttf", cbdt({20: {1: (png(flat(20, colors[20])), 2, 10)}}))
        at = render(SMILE, fonts=(path,), size=40)
        assert [at(20, y) for y in (10, 14)] == [CLEAR, colors[20]] and [at(x, 20) for x in (2, 6, 42, 46)] == [CLEAR, *[colors[20]] * 2, CLEAR]
        whole = cbdt({20: {1: (png(flat(20, colors[20])), 0, 16)}})

        def cut(job):
            n, end = job
            tables = [*whole]
            tables[n] = whole[n][:end]
            result = subprocess.run([args.otto, "render", SMILE, stored(temp / f"cut{n}-{end}.ttf", tables), "--size", "20",
                                     "--output", temp / f"cut{n}-{end}.png"], capture_output=True)
            assert result.returncode in (0, 1) and (result.returncode == 0 or b"ShapeError" in result.stderr), (n, end, result)

        with ThreadPoolExecutor(4) as pool:
            list(pool.map(cut, [(n, end) for n in (0, 1) for end in sorted({*range(0, 130, 3), *rng.sample(range(len(whole[n])), 20)})]))

        def faces(text, fonts):
            data = json.loads(subprocess.check_output([args.otto, "layout", text, *fonts]))
            return [r["face"] for line in data["lines"] for r in line["runs"]]

        mono = temp / "mono.ttf"
        mono.write_bytes(sfnt(layout({}, []), mapping=MAPPING, extra_tables=glyphs()))
        assert faces(SMILE, (mono, path)) == [1] and faces(SMILE + "\ufe0e", (path, mono)) == [1]

        # A keycap belongs to the emoji font, even one without positioning tables.
        keys = temp / "keys.ttf"
        whole = cbdt({20: {g: (png(flat(20, colors[20])), 0, 16) for g in (1, 2)}})
        keys.write_bytes(sfnt(None, mapping=[(32, 7), (0x37, 1), (0x20E3, 2)], extra_tables={"CBLC": whole[0], "CBDT": whole[1], "GPOS": None}))
        assert faces("7\ufe0f\u20e3", (SANS, keys)) == [1] and faces("7", (SANS, keys)) == [0]
        assert faces("7\ufe0f", (SANS, keys)) == [1]

        swap = {1: 6, 2: 1}
        image_table = {20: {1: (b"png ", png(flat(20, colors[20])), 0, 0)}}
        shapings = {f"lookup {n}": morx((4, table(n, swap))) for n in (0, 2, 4, 6, 8)}
        shapings |= {"ligature": morx((2, LIGATURE)), "context": morx((1, CONTEXT)),
                     "backwards": morx((1, CONTEXT, 0x60000000)), "vertical": morx((4, table(6, swap), 0x80000000)),
                     "chain": morx((2, LIGATURE), (1, CONTEXT), (4, table(6, {5: 1})))}
        texts = [SMILE * n for n in range(1, 6)] + [WOMAN + ZWJ + LAPTOP, WOMAN + WOMAN + ZWJ + LAPTOP + SMILE]
        texts += ["".join(t) for t in itertools.product((SMILE, WOMAN, LAPTOP, ZWJ, " "), repeat=3)]
        texts = [t for t in texts if ZWJ not in t[0] and " " + ZWJ not in t and ZWJ + ZWJ not in t]
        rng.shuffle(texts)

        def reshape(item):
            name, shaping = item
            path = font(image_table, name.replace(" ", "-") + ".ttf", shaping)
            changed = False
            for text in texts[:60] + [WOMAN + ZWJ + LAPTOP, SMILE * 3]:
                ours = json.loads(subprocess.check_output([args.shape, path, text, "--script", "latn"]))
                theirs = json.loads(subprocess.check_output([
                    HARFBUZZ, path, text, "--shapers=ot", "--script=latn", "--direction=ltr", "--utf8-clusters",
                    "--no-glyph-names", "--output-format=json"]))
                # HarfBuzz gives a whole joined sequence one cluster, even when no ligature forms.
                start = {m.start() + i: m.start() for m in re.finditer(
                    rb"(?s)[\xf0-\xf4]...(?:\xe2\x80\x8d[\xf0-\xf4]...)*|.", text.encode())
                         for i in range(len(m.group()))}
                # Unused joiners may remain as empty glyphs.
                a, b = ([(g["g"], start[g["cl"]], g["ax"], g["dx"]) for g in run if g["ax"]] for run in (ours, theirs))
                assert a == b, (name, text, a, b)
                nominal = [dict(MAPPING)[ord(c)] for c in text if c != ZWJ]
                changed |= [g[0] for g in a] != nominal
            assert changed == (name != "vertical"), name

        with ThreadPoolExecutor(4) as pool:
            list(pool.map(reshape, shapings.items()))

        good = png(flat(20, colors[20]))
        one = lambda kind, data: {20: {1: (kind, data, 0, 0)}}
        broken = {
            "signature": (one(b"png ", b"x" + good[1:]), b"invalid_font"),
            "short stream": (one(b"png ", png(flat(20, colors[20]), cut=12)), b""),
            "no end": (one(b"png ", good[:-12]), b"invalid_font"),
            "filter": (one(b"png ", good[:41] + zlib.compress(b"\5" * 1620)), b"invalid_font"),
            "odd depth": (one(b"png ", good[:24] + b"\3" + good[25:]), b"invalid_font"),
            "color in one bit": (one(b"png ", good[:24] + b"\1" + good[25:]), b"invalid_font"),
            "interlace method": (one(b"png ", good[:28] + b"\2" + good[29:]), b"invalid_font"),
            "huge": (one(b"png ", good[:16] + u32(1 << 30, 1 << 30) + good[24:]), b"limit"),
            "jpeg": (one(b"jpg ", good), b"unsupported_font"),
            "flip range": (one(b"flip", u16(900)), b"invalid_font"),
            "flip loop": (one(b"flip", u16(1)), b"unsupported_font"),
        }
        for name, (strikes, message) in broken.items():
            result = subprocess.run([args.otto, "render", SMILE, font(strikes, "bad.ttf"), "--size", "20", "--width",
                                     "50", "--output", temp / "bad.png"], capture_output=True)
            assert result.returncode == 1 and message in result.stderr, (name, result)
        def shorten(job):
            tag, whole, ends = job
            for end in ends:
                path = temp / f"{tag}{ends[0]}.ttf"
                path.write_bytes(sfnt(None, mapping=MAPPING, extra_tables={
                    **glyphs(), "GPOS": layout({}, []), "sbix": sbix(image_table), "morx": shapings["chain"],
                    tag: whole[:end]}))
                result = subprocess.run([args.otto, "render", SMILE * 2 + WOMAN + ZWJ + LAPTOP, path, "--size", "20",
                                         "--width", "100", "--output", path.with_suffix(".png")], capture_output=True)
                assert result.returncode in (0, 1) and (result.returncode == 0 or b"ShapeError" in result.stderr), (
                    tag, end, result)

        jobs = []
        for tag, whole in (("sbix", sbix(image_table)), ("morx", shapings["chain"])):
            ends = sorted({*range(0, 60), *rng.sample(range(len(whole)), 40)})
            jobs += [(tag, whole, ends[i::4]) for i in range(4)]
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(shorten, jobs))

        if args.inspect:
            pixels = [[(*rng.sample(range(256), 3), rng.choice((0, 90, 255))) for _ in range(20)] for _ in range(20)]
            path = font({20: {1: (b"png ", png(pixels), 0, 0), 2: (b"flip", u16(1), 0, 0)}}, "color.ttf")
            for mode in ("horizontal-tb", "vertical-rl"):
                shots = []
                for backend in ("cpu", "metal"):
                    shot = temp / (backend + ".png")
                    subprocess.run([args.inspect, SANS, path, "--text", f"A{SMILE}b{WOMAN}{SMILE}c", "--backend",
                                    backend, "--writing-mode", mode, "--snapshot", shot], check=True,
                                   stdout=subprocess.DEVNULL)
                    shots.append(image(shot))
                (w, h, a), (*size, b) = shots
                assert [w, h] == size
                # Compare what reaches the screen. Straight colors magnify rounding at low alpha.
                for i in range(0, len(a), 4):
                    assert abs(a[i + 3] - b[i + 3]) <= 1
                    assert all(abs(a[i + c] * a[i + 3] - b[i + c] * b[i + 3]) <= 2 * 255 for c in range(3))
                assert any(a[i + 3] and a[i] != a[i + 1] for i in range(0, len(a), 4))
    print("Images, PNG layouts, strikes, CBDT formats, flips, effects, metamorphosis and malformed tables matched")


if __name__ == "__main__":
    main()
