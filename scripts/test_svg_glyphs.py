"""Compare SVG glyphs with rsvg-convert, pixel by pixel, and check palettes, documents and damage."""

import argparse
import base64
import gzip
import json
import random
import re
import shutil
import struct
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from font_fixtures import layout, sfnt, u16, u32
from test_bitmap import png
from test_color_graphs import picture, tables

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "tests/fonts/colr/samples-picosvgz.ttf"
SANS = ROOT / "tests/fonts/source-sans/SourceSans3-Regular.ttf"
NAMES = 'xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"'
# At this size one pixel is ten units and the baseline falls on a whole pixel.
SIZE = 100
rng = random.Random(7)
PIXELS = [[(*rng.sample(range(256), 3), 255) for _ in range(6)] for _ in range(6)]
PICTURE = "data:image/png;base64," + base64.b64encode(png(PIXELS)).decode()
RAMP = '<stop offset="0" stop-color="#f00"/><stop offset=".4" stop-color="rgb(0,200,40)"/><stop offset="100%" stop-color="blue"/>'
ZIGZAG = "M100-100L300-600L420-150L500-620L620-120"

# Each is drawn as the contents of <g id="glyph1">, unless it names the glyph itself.
CASES = {
    "path commands": '<path d="M50-50h200v-100l-50,-50H100V-90z m300 0q50-200 100 0t100 0T700-50M100-300C100-500 300-500 300-300S500-100 500-300 '
                     's100-100 150 0A60 90 30 1 0 700-500a50 50 0 01-90-40z"/>',
    "even-odd": '<path fill-rule="evenodd" d="M100-100H600V-600H100zM200-200H500V-500H200z"/><path fill="red" d="M250-250H450V-450H250zM300-300H400V-400H300z"/>',
    "shapes": '<rect x="50" y="-700" width="200" height="100" rx="30"/><rect x="300" y="-700" width="200" height="100" rx="500" ry="20" fill="red"/>'
              '<circle cx="150" cy="-400" r="90" fill="teal"/><ellipse cx="400" cy="-400" rx="140" ry="60" fill="orange"/>'
              '<polygon points="50,-50 250,-50 150,-250" fill="navy"/><polyline points="300,-50 500 -50 400-250" fill="#0a8c"/>',
    "colors": "".join(f'<rect x="{i % 5 * 100}" y="{-700 + i // 5 * 100}" width="90" height="90" fill="{c}"/>' for i, c in enumerate(
        ("#123", "#1238", "#12345678", "rgb(10%,50%,100%)", "rgba(200, 100, 0, 0.5)", "RebeccaPurple", "greenyellow", "transparent", "none",
         "lightgoldenrodyellow", "rgb(300,-5,20)", "grey"))),
    "transforms": '<g transform="translate(300 -300) rotate(30)"><rect width="200" height="80"/><g transform="skewX(20),scale(.5 2)">'
                  '<rect y="50" width="200" height="80" fill="red"/></g></g><rect transform="rotate(45,500,-500)" x="450" y="-550" width="100" height="100"/>'
                  '<rect transform="matrix(1 .3 -.2 1 0 0) skewY(-10)" x="50" y="-650" width="90" height="90" fill="green"/>',
    "miter": f'<path d="{ZIGZAG}" fill="none" stroke="black" stroke-width="40"/>',
    "miter limit": f'<path d="{ZIGZAG}" fill="none" stroke="black" stroke-width="40" stroke-miterlimit="10"/>',
    "round": f'<path d="{ZIGZAG}" fill="none" stroke="black" stroke-width="60" stroke-linejoin="round" stroke-linecap="round"/>',
    "bevel": f'<path d="{ZIGZAG}" fill="none" stroke="black" stroke-width="60" stroke-linejoin="bevel" stroke-linecap="square"/>',
    "closed stroke": '<path d="M100-100L500-100L300-500zM600-100V-600" fill="gold" stroke="#246" stroke-width="50"/>'
                     '<circle cx="300" cy="-300" r="50" stroke="red" stroke-width="8" fill="none"/>',
    "uneven stroke": '<g transform="scale(1 .3)"><path d="M100-300C200-2000 500-2000 600-300" fill="none" stroke="black" stroke-width="90"/></g>',
    "dashes": '<g fill="none" stroke="black" stroke-width="30"><path stroke-dasharray="100 50" d="M50-650H650"/>'
              '<path stroke-dasharray="90 30 20" stroke-dashoffset="40" d="M50-550H650"/><path stroke-dasharray="60,60" stroke-dashoffset="-30" d="M50-450H650"/>'
              '<path stroke-dasharray="1 70" stroke-linecap="round" d="M100-100C200-500 500-500 600-100"/><rect stroke-dasharray="40 32" x="250" y="-200" width="200" height="150"/></g>',
    "dots": '<path d="M100-100h0M300-100h0" stroke="black" stroke-width="80" stroke-linecap="round"/>',
    "group opacity": '<g opacity=".5"><rect x="100" y="-600" width="300" height="300"/><rect x="250" y="-450" width="300" height="300" fill="red"/></g>'
                     '<g opacity="50%"><g opacity=".5"><circle cx="150" cy="-150" r="90"/></g></g>'
                     '<rect x="500" y="-200" width="100" height="100" fill="blue" stroke="lime" stroke-width="40" opacity=".5"/>',
    "part opacity": '<rect x="100" y="-600" width="300" height="300" fill="blue" stroke="lime" stroke-width="60" fill-opacity=".5" stroke-opacity="25%"/>',
    "linear": f'<defs><linearGradient id="a">{RAMP}</linearGradient><linearGradient id="b" href="#a" xlink:href="#a" x1="0" y1="0" x2="1" y2="1"/>'
              f'<linearGradient id="c" xlink:href="#a" gradientUnits="userSpaceOnUse" x1="200" x2="300" y1="-200" y2="-150" spreadMethod="reflect"/>'
              f'<linearGradient id="d" xlink:href="#c" spreadMethod="repeat" gradientTransform="rotate(30)"/></defs>'
              + "".join(f'<rect x="{50 + 160 * i}" y="-600" width="140" height="{300 + 50 * i}" fill="url(#{n})"/>' for i, n in enumerate("abcd")),
    "radial": f'<defs><radialGradient id="a">{RAMP}</radialGradient><radialGradient id="b" xlink:href="#a" fx=".3" fy=".3"/>'
              f'<radialGradient id="c" xlink:href="#a" gradientUnits="userSpaceOnUse" cx="400" cy="-300" r="60" spreadMethod="repeat"/></defs>'
              + "".join(f'<rect x="{50 + 200 * i}" y="-600" width="180" height="{300 + 50 * i}" fill="url(#{n})"/>' for i, n in enumerate("abc")),
    "clear stops": '<linearGradient id="a"><stop stop-color="red" stop-opacity="0"/><stop offset="1" style="stop-color:blue;stop-opacity:.8"/></linearGradient>'
                   '<rect x="50" y="-600" width="600" height="300" fill="url(#a)"/><rect x="50" y="-200" width="600" height="100" fill="url(#none) red"/>',
    "one stop": '<linearGradient id="a"><stop stop-color="teal"/></linearGradient>'
                '<rect x="50" y="-600" width="200" height="300" fill="url(#a)"/>',
    "gradient stroke": f'<linearGradient id="a">{RAMP}</linearGradient><path d="M100-100Q300-900 500-100" fill="none" stroke="url(#a)" stroke-width="60"/>',
    "clip": '<clipPath id="a"><circle cx="300" cy="-300" r="200"/><rect x="50" y="-700" width="100" height="650"/></clipPath>'
            '<clipPath id="b"><path clip-rule="evenodd" d="M100-100H600V-600H100zM200-200H500V-500H200z"/></clipPath>'
            '<g clip-path="url(#a)"><g clip-path="url(#b)"><rect y="-800" width="700" height="800" fill="purple"/></g></g>',
    "clip box": '<clipPath id="a" clipPathUnits="objectBoundingBox"><circle cx=".5" cy=".5" r=".5"/></clipPath>'
                '<rect x="100" y="-600" width="400" height="200" clip-path="url(#a)"/><rect x="100" y="-300" width="200" height="200" fill="red" clip-path="url(#a)"/>',
    "mask": f'<linearGradient id="g"><stop stop-color="white"/><stop offset="1" stop-color="black"/></linearGradient><mask id="a" maskUnits="userSpaceOnUse" x="0" y="-800" width="800" height="800">'
            '<rect x="50" y="-700" width="600" height="600" fill="url(#g)"/><circle cx="500" cy="-400" r="90" fill="yellow"/></mask>'
            '<g mask="url(#a)"><rect x="50" y="-700" width="600" height="600" fill="red"/><rect x="150" y="-600" width="400" height="400" fill="blue"/></g>',
    "use": '<defs><g id="a"><rect width="90" height="90"/><circle cx="100" cy="100" r="30" fill="red"/></g><symbol id="s" viewBox="0 0 10 10"><path d="M0 0H10L5 10z"/></symbol></defs>'
           '<use xlink:href="#a" x="50" y="-700"/><use href="#a" xlink:href="#a" fill="green" transform="translate(300 -500) scale(2)"/>'
           '<use xlink:href="#s" x="50" y="-300" width="200" height="200" fill="blue"/><use xlink:href="#s" x="300" y="-250" width="300" height="100" fill="navy"/>',
    "inner viewport": '<svg x="100" y="-600" width="400" height="300" viewBox="0 0 100 100" preserveAspectRatio="xMinYMax meet"><circle cx="50" cy="50" r="50"/></svg>'
                      '<svg x="100" y="-200" width="400" height="100" viewBox="0 0 10 10" preserveAspectRatio="none"><circle cx="5" cy="5" r="5" fill="red"/></svg>',
    "percent": '<svg width="500" height="400" y="-600"><rect x="10%" y="10%" width="80%" height="50%"/><circle cx="50%" cy="80%" r="10%" fill="red"/></svg>',
    "style": '<style type="text/css"><![CDATA[ /* note */ .st0{fill:#e00;} .st1, #x { stroke : blue !important; stroke-width:20px } rect{fill:lime} ]]></style>'
             '<rect class="st0 st1" x="100" y="-600" width="200" height="200"/><rect id="x" x="400" y="-600" width="200" height="200"/>'
             '<rect class="st0" style="fill:gold;opacity:.5" fill="black" x="100" y="-300" width="200" height="200"/>',
    "hidden": '<rect display="none" x="100" y="-600" width="200" height="200"/><g visibility="hidden"><rect x="100" y="-600" width="100" height="100"/>'
              '<rect visibility="visible" x="400" y="-600" width="100" height="100"/></g><metadata><rect width="500" height="500"/></metadata>',
    "picture": f'<image x="100" y="-600" width="240" height="240" xlink:href="{PICTURE}"/>',
    "notes": '<!-- <rect width="900" height="900"/> --><title>a > b</title><desc><rect y="-500" width="300" height="300"/></desc><rect x="100" y="-300" width="200" height="200"><title/></rect><?php > ?>',
    "bad path": '<path d="M100-100H400V-400 X 9 9 L0 0z"/><path d="L 5 5" fill="red"/><rect x="200" y="-700" width="-5" height="10"/>',
}
WHOLE = {
    "root is the glyph": f'<svg {NAMES} id="glyph1"><rect x="100" y="-500" width="300" height="300"/></svg>',
    "around the glyph": f'<svg {NAMES}><g fill="red" transform="translate(100 -100)" opacity=".5"><rect width="50" height="50" id="glyph2"/>'
                        '<g id="glyph1"><circle r="90"/><rect y="-200" width="50" height="50"/></g></g></svg>',
    "root viewport": f'<svg {NAMES} viewBox="0 100 100 100"><circle id="glyph1" cx="50" cy="50" r="40"/></svg>',
}


def table(*documents):
    at, records, data = 2 + 12 * len(documents), b"", b""
    for first, last, content in documents:
        records += u16(first, last) + u32(at + len(data), len(content))
        data += content
    return u16(0) + u32(10, 0) + u16(len(documents)) + records + data


def documents(path):
    data = path.read_bytes()
    found = tables(data)[b"SVG "]
    at = found + struct.unpack_from(">I", data, found + 2)[0]
    for i in range(struct.unpack_from(">H", data, at)[0]):
        first, last, p, n = struct.unpack_from(">HHII", data, at + 2 + 12 * i)
        content = data[at + p:at + p + n]
        content = (gzip.decompress(content) if content[:2] == b"\x1f\x8b" else content).decode()
        yield from ((g, content) for g in range(first, last + 1) if f'id="glyph{g}"' in content)


def palettes(*rows):
    records = b"".join(bytes((b, g, r, a)) for row in rows for r, g, b, a in row)
    n = len(rows[0])
    return u16(0, n, len(rows), n * len(rows)) + u32(12 + 2 * len(rows)) + u16(*(n * i for i in range(len(rows)))) + records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--reference", type=Path, default=shutil.which("rsvg-convert") or next(Path("/opt/homebrew/bin").glob("rsvg-convert"), None),
                        help="rsvg-convert from librsvg, without which no pictures are compared")
    parser.add_argument("--only")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)

        def font(svg, name="font.ttf", mapping=((32, 7), (65, 1), (66, 2), (67, 3)), **extra):
            path = temp / name
            path.write_bytes(sfnt(None, mapping=list(mapping), extra_tables={"GPOS": layout({}, []), "SVG ": svg, **extra}))
            return path

        def draw(path, *options, text="A", size=SIZE):
            out = temp / (path.name + ".png")
            subprocess.run([args.otto, "render", text, path, "--size", str(size), "--width", "400", *options, "--output", out], check=True)
            return picture(out.read_bytes())

        def corner(path):
            ink = json.loads(subprocess.check_output([args.otto, "layout", "A", path, "--size", str(SIZE)]))["ink"]
            return min(0, int(ink[0])), min(0, int(ink[1]))

        def compare(job):
            name, document = job
            stem = re.sub(r"\W", "-", name)
            path = font(table((1, 1, document.encode())), stem + ".ttf")
            w, h, ours = draw(path)
            left, top = corner(path)
            # The document's origin is on the baseline, 80 pixels down.
            head = re.match(r"<svg ([^>]*)>", document)[1]
            if "viewBox" in head:
                document = document.replace("<svg", '<svg width="1000" height="1000"', 1)
            document = document.replace("<svg", '<svg overflow="visible"', 1)
            if "glyph2" in document:
                document = document.replace('id="glyph2"', 'display="none"')
            page = temp / (stem + ".svg")
            page.write_text(f'<svg {NAMES} width="{w}" height="{h}" viewBox="{left * 10} {top * 10 - 800} {w * 10} {h * 10}">{document}</svg>')
            data = subprocess.run([args.reference, page], check=True, capture_output=True).stdout
            theirs = picture(data)[2]
            off, inked, worst = 0, 0, 0
            for a, b in zip(ours, theirs):
                for i in range(0, w * 4, 4):
                    inked += a[i + 3] > 0
                    gap = max(abs(a[i + c] - b[i + c]) for c in range(4))
                    worst = max(worst, gap)
                    off += gap > 48
            return name, inked, off, worst

        if args.reference:
            whole = {k: f'<svg {NAMES}><g id="glyph1">{v}</g></svg>' for k, v in CASES.items()} | WHOLE
            for glyph, content in documents(SAMPLES):
                start, end = re.search(r"<svg[^>]*>", content).end(), content.rindex("</svg>")
                content = re.sub(r'id="glyph(?!%d")' % glyph, 'id="other', content[start:end]).replace(f'"glyph{glyph}"', '"glyph1"')
                content = re.sub(r'<(g|path|use)(?=[^>]*id="other)', r'<\1 display="none"', content)
                whole[f"sample {glyph}"] = f"<svg {NAMES}>{content}</svg>"
            jobs = [(k, v) for k, v in whole.items() if not args.only or args.only in k]
            with ThreadPoolExecutor(4) as pool:
                results = list(pool.map(compare, jobs))
            for result in results:
                if args.only or result[2] or not result[1]:
                    print(*result)
            assert all(inked and not off for _, inked, off, _ in results)
        if args.only:
            return

        def flat(content, **attributes):
            return f'<svg {NAMES}><g id="glyph1">{content}</g></svg>'.encode()

        square = '<rect x="100" y="-500" width="300" height="300" {}/>'.format
        at = lambda shot, x=25, y=55: tuple(shot[2][y][4 * x:4 * x + 4])

        path = font(table((1, 1, flat(square('fill="currentColor"')))))
        assert at(draw(path, "--color", "0a141e")) == (10, 20, 30, 255)
        assert at(draw(path, "--color", "ff000080"))[3] in (127, 128, 129)
        path = font(table((1, 1, flat(f'<g color="lime">{square("fill=" + chr(34) + "currentColor" + chr(34))}</g>'))))
        assert at(draw(path, "--color", "0a141e")) == (0, 255, 0, 255)
        document = table((1, 1, flat(square('fill="var(--color1, #010203)"'))))
        colors = palettes([(9, 9, 9, 255), (200, 10, 20, 255)], [(9, 9, 9, 255), (5, 210, 20, 255)])
        path = font(document, CPAL=colors)
        assert at(draw(path)) == (200, 10, 20, 255) and at(draw(path, "--palette", "1")) == (5, 210, 20, 255)
        assert at(draw(font(document))) == (1, 2, 3, 255)

        # What rsvg-convert draws differently from the specification: a clip path that is clipped, square caps without
        # a line, a gradient without length, and a turned box to clip with.
        def colors_at(content, *points):
            shot = draw(font(table((1, 1, flat(content)))))
            return [at(shot, *p) for p in points]

        clear, black = (0, 0, 0, 0), (0, 0, 0, 255)
        assert colors_at('<clipPath id="a"><rect y="-300" width="300" height="300"/></clipPath><clipPath id="b" clip-path="url(#a)">'
                         '<rect x="200" y="-600" width="400" height="600"/></clipPath><rect y="-800" width="800" height="800" clip-path="url(#b)"/>',
                         (25, 60), (15, 60), (35, 60), (25, 40)) == [black, clear, clear, clear]
        assert colors_at('<path d="M500-100h0" stroke="red" stroke-width="80" stroke-linecap="square"/>', (47, 67), (53, 73), (55, 70)) == [
            (255, 0, 0, 255), (255, 0, 0, 255), clear]
        assert colors_at(f'<linearGradient id="b" x1="1" x2="1">{RAMP}</linearGradient>' + square('fill="url(#b)"'), (25, 55)) == [(0, 0, 255, 255)]
        assert colors_at('<clipPath id="a" clipPathUnits="objectBoundingBox"><rect width=".5" height="1"/></clipPath><g transform="rotate(90 300 -300)">'
                         '<rect x="200" y="-400" width="200" height="200" clip-path="url(#a)"/></g>', (30, 45), (30, 55)) == [black, clear]
        assert colors_at('<style>g > rect { fill: red } g rect { fill: red }</style>' + square(""), (25, 55)) == [black]

        red, blue = (flat(square(f'fill="{c}"')) for c in ("red", "blue"))
        both = red.replace(b"</svg>", b'<rect id="glyph3" x="100" y="-500" width="300" height="300" fill="lime"/></svg>')
        path = font(table((1, 1, gzip.compress(both)), (2, 2, blue.replace(b"glyph1", b"glyph2")), (3, 3, gzip.compress(both))))
        shot = draw(path, text="ABC")
        assert [at(shot, x) for x in (25, 85, 135)] == [(255, 0, 0, 255), (0, 0, 255, 255), (0, 255, 0, 255)]
        # A glyph without a document, or that its document does not draw, keeps its outline, here an empty one.
        assert not any(any(row) for row in draw(font(table((2, 3, red))))[2])
        assert not any(any(row) for row in draw(font(table((1, 1, red.replace(b"glyph1", b"glyph12")))))[2])

        assert any(any(row) for row in draw(SAMPLES, text="gradient_stop_opacity")[2])

        path = font(table((1, 1, red)))
        for kind, mark in (("svg", b"data:image/png"), ("pdf", b"/Image")):
            out = temp / ("page." + kind)
            subprocess.run([args.otto, "render", "A", path, "--size", "50", "--output", out], check=True)
            assert mark in out.read_bytes(), kind
        found = json.loads(subprocess.check_output([args.otto, "layout", "A\u2603", SANS, font(table((1, 1, red)), mapping=[(0x2603, 1)])]))
        assert [r["face"] for r in found["lines"][0]["runs"]] == [0, 1]

        packed = gzip.compress(red)
        strange = {
            "use loop": flat('<g id="a"><use xlink:href="#b"/></g><g id="b"><use xlink:href="#a"/></g>'),
            "clip loop": flat('<clipPath id="a" clip-path="url(#a)"><rect width="9" height="9" clip-path="url(#a)"/></clipPath>' + square('clip-path="url(#a)"')),
            "gradient loop": flat('<linearGradient id="a" xlink:href="#a"/>' + square('fill="url(#a)"')),
            "doubling": flat("".join(f'<g id="n{i}"><use xlink:href="#n{i + 1}"/><use xlink:href="#n{i + 1}"/></g>' for i in range(30)) + '<g id="n30"><rect width="9" height="9"/></g>'),
            "deep": flat("<g>" * 500 + square("") + "</g>" * 500),
            "far": flat('<rect x="-9999999" y="-9999999" width="16000000" height="16000000"/>'),
            "short dashes": flat('<path d="M0 0H900" stroke="red" stroke-width="9" stroke-dasharray=".000001"/>'),
            "zero dashes": flat('<path d="M0 0H900" stroke="red" stroke-width="9" stroke-dasharray="0 0"/>'),
            "size bomb": packed[:-4] + struct.pack("<I", 1 << 31),
            "wrong size": packed[:-4] + struct.pack("<I", len(red) + 1),
            "empty": b"", "text": b"hello", "open": b"<svg", "quote": b'<svg id="glyph1',
        }
        for name, content in strange.items():
            result = subprocess.run([args.otto, "render", "A", font(table((1, 1, content)), "bad.ttf"), "--size", "50", "--width", "100",
                                     "--output", temp / "bad.png"], capture_output=True, timeout=20)
            assert result.returncode in (0, 1) and (result.returncode == 0 or b"ShapeError" in result.stderr), (name, result)
            assert result.returncode == (name in ("doubling", "deep", "size bomb", "wrong size", "far")), (name, result)
        sample = f'<svg {NAMES}><g id="glyph1">{CASES["clip"]}{CASES["style"]}{CASES["dashes"]}{CASES["linear"]}{CASES["use"]}{CASES["mask"]}</g></svg>'.encode()

        def damage(n):
            own = random.Random(n)
            content = bytearray(sample if n % 3 else gzip.compress(sample))
            if n % 2:
                del content[own.randrange(len(content)):]
            else:
                for _ in range(own.randrange(1, 12)):
                    content[own.randrange(len(content))] = own.choice(b'<>/"= #()0129-.,%\xff\0' + bytes([own.randrange(256)]))
            path = font(table((1, 1, bytes(content))), f"cut{n}.ttf")
            result = subprocess.run([args.otto, "render", "A", path, "--size", "40", "--width", "80", "--output", temp / f"cut{n}.png"],
                                    capture_output=True, timeout=20)
            path.unlink()
            assert result.returncode in (0, 1) and (result.returncode == 0 or b"ShapeError" in result.stderr), (n, result)
            return result.returncode

        with ThreadPoolExecutor(4) as pool:
            failed = sum(pool.map(damage, range(240)))
        whole = font(table((1, 1, red))).read_bytes()
        start = next(struct.unpack_from(">I", whole, p + 8)[0] for p in range(12, 300, 16) if whole[p:p + 4] == b"SVG ")
        for i in range(24):
            data = bytearray(whole)
            data[start + i] ^= 0xFF
            path = temp / "bytes.ttf"
            path.write_bytes(data)
            result = subprocess.run([args.otto, "render", "A", path, "--output", temp / "bytes.png"], capture_output=True, timeout=20)
            assert result.returncode in (0, 1) and (result.returncode == 0 or b"ShapeError" in result.stderr), (i, result)
    print(f"{len(results) if args.reference else 0} documents matched rsvg-convert; "
          f"palettes, compression, pages, {len(strange)} strange documents and 264 damaged ones passed ({failed} refused)")


if __name__ == "__main__":
    main()
