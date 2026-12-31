"""Draw exported SVG and PDF pages with WebKit and PDFKit, and compare them with the PNG renderer and the source text."""

import argparse
import json
import re
import struct
import subprocess
import tempfile
import unicodedata
import xml.etree.ElementTree as ElementTree
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from compare_gpu import image

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "tests/fonts"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"
VARIABLE = FONTS / "source-sans/SourceSans3VF-Upright.otf"
NASKH = FONTS / "NotoNaskhArabic-Regular.ttf"
HAN = FONTS / "source-han/SourceHanSansTC-Regular.otf"
BENGALI = FONTS / "bengali/NotoSansBengali[wdth,wght].ttf"
EMOJI = Path("/System/Library/Fonts/Apple Color Emoji.ttc")
SAMPLES = [
    ("latin", "Office café, über & <waffles>", [SANS, "--width", 420, "--color", "c03020"]),
    ("lines", "The quick brown fox jumps over the lazy dog", [SANS, "--width", 200, "--justify", "full"]),
    ("cff", "Variable Ågypten", ["--variations", "wght=750", VARIABLE, "--width", 420]),
    ("arabic", "السلام عليكم ورحمة", [NASKH, "--width", 420]),
    ("bengali", "আমার সোনার বাংলা কর্ম", [BENGALI, "--width", 420]),
    ("styles", "Bold slanted words", [SANS, "--width", 420, "--bold", "--italic", "--underline", "--strikethrough"]),
    ("swept bar", "Office waffles", [SANS, "--width", 420, "--color", "2040c0", "--underline", "--highlight", "ff8000", "--progress", 0.6]),
    ("clear bar", "Ruled", [SANS, "--width", 420, "--color", "2040c080", "--underline"]),
    ("clear", "Half clear", [SANS, "--width", 420, "--color", "2040c080", "--bold"]),
    ("vertical", "東京Aに。行く", [HAN, "--lang", "ja", "--writing-mode", "vertical-rl", "--height", 150]),
    ("ruby", "{東京|とう|きょう}に{行|い}く", [HAN, "--lang", "ja", "--ruby", "--width", 420], "東京に行く"),
    ("sweep", "Office waffles", [SANS, "--width", 420, "--color", "2040c0", "--highlight", "ff8000", "--progress", 0.6]),
    ("arabic sweep", "السلام عليكم", [NASKH, "--width", 420, "--color", "2040c0", "--highlight", "ff8000", "--progress", 0.5]),
    ("reveal", "one two three", [SANS, "--width", 420, "--highlight-mode", "reveal", "--progress", 1.5]),
    ("rotated", "Turned office", [SANS, "--width", 420, "--rotate", 20, "--highlight", "ff8000", "--progress", 0.5]),
    ("outline", "Outlined text", [SANS, "--width", 420, "--color", "ffffff", "--outline", 3, "--outline-color", "204080a0"]),
    ("anchored", "Two\ncentered lines", [SANS, "--width", 420, "--height", 160, "--anchor", "bottom-center", "--align", "center", "--margin", 10,
                                       "--color", "ffd040", "--outline", 2.5, "--shadow", "4,5,0", "--shadow-color", "00000080"]),
    ("cut", "A long title that does not fit", [SANS, "--width", 170, "--max-lines", 1], None),
    ("gradient", "Golden waffles", [SANS, "--width", 420, "--bold", "--underline", "--gradient", "ffe060,ff4060"]),
    ("ruled shadow", "Ruled", [SANS, "--width", 420, "--color", "ffffff", "--underline", "--shadow", "0,9,0", "--shadow-color", "000000ff"]),
    ("fading", "Fading out", [SANS, "--width", 420, "--gradient", "2040c0,ff8000,2040c000", "--gradient-angle", 0]),
    ("clear fade", "Even glass", [SANS, "--width", 420, "--gradient", "2040c080,ff800080", "--gradient-angle", 30]),
    ("turned fade", "Turned fade", [SANS, "--width", 420, "--rotate", 25, "--gradient", "ff2020,2020ff", "--box", "ffffff60",
                                    "--box-padding", 6, "--box-radius", 9]),
    ("swept fade", "Office waffles", [SANS, "--width", 420, "--gradient", "00a040,2020ff", "--highlight", "ff8000", "--progress", 0.6]),
    ("boxes", "One line\nand a longer one", [SANS, "--width", 420, "--height", 200, "--align", "center", "--anchor", "center", "--color", "ffffff",
                                             "--box", "102040a0", "--box-padding", "14,3", "--box-radius", 12, "--box-fit", "lines"]),
    ("column box", "東京Aに。行く", [HAN, "--lang", "ja", "--writing-mode", "vertical-rl", "--height", 150, "--width", 200, "--anchor", "center",
                                     "--box", "ffd040", "--box-padding", "12,4", "--box-radius", 40, "--box-fit", "lines"]),
]
BLURRED = [
    ("shadow", "Soft shadow", [SANS, "--width", 420, "--color", "ffffff", "--outline", 2, "--shadow", "3,4,8", "--shadow-color", "000000ff"]),
    ("glow", "Glowing", [SANS, "--width", 420, "--color", "ffffff", "--outline", 5, "--outline-color", "ff40a0", "--blur", 6]),
    ("neon", "Neon sign", [SANS, "--width", 420, "--height", 140, "--anchor", "center", "--gradient", "ffffff,80ffff", "--glow", 14,
                            "--glow-color", "00a0ff", "--outline", 1, "--outline-color", "0060c0"]),
    ("fuzzy", "Out of focus", [SANS, "--width", 420, "--blur", 5]),
]


def pixels(path):
    data = path.read_bytes()
    return *struct.unpack("<2I", data[:8]), data[8:]


def premultiplied(path):
    w, h, data = image(path)
    out = bytearray(data)
    for i in range(0, len(data), 4):
        a = data[i + 3]
        if a < 255:
            for c in range(3):
                out[i + c] = (data[i + c] * a + 127) // 255
    return w, h, bytes(out)


def difference(a, b):
    """The mean difference over inked pixels, and the largest mean over a block of 6 by 6."""
    assert a[:2] == b[:2], (a[:2], b[:2])
    w, h = a[:2]
    total = inked = worst = 0
    sums = {}
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 4
            p, q = a[2][i:i + 4], b[2][i:i + 4]
            if p[3] or q[3]:
                d = sum(abs(m - n) for m, n in zip(p, q)) / 4
                total += d
                inked += 1
                key = (x // 6, y // 6)
                sums[key] = sums.get(key, 0) + d
    worst = max(sums.values(), default=0) / 36
    return total / max(1, inked), worst


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    samples = [(*s, s[1])[:4] for s in SAMPLES]
    if EMOJI.exists():
        samples.append(("emoji", "Hi 🎉👩‍👩‍👧", [SANS, EMOJI, "--width", 420], "Hi 🎉👩‍👩‍👧"))
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)

        def render(job):
            name, source, options, *_ = job
            for kind in ("png", "svg") + (() if job in BLURRED else ("pdf",)):
                subprocess.run([args.otto, "render", source, *map(str, options), "--size", "40", "--output",
                                temp / f"{name}.{kind}"], check=True)

        jobs = samples + BLURRED
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(render, jobs))
        paths = [temp / f"{job[0]}.{kind}" for job in jobs for kind in ("svg", "pdf") if (temp / f"{job[0]}.{kind}").exists()]
        found = subprocess.run([args.reference], input="\n".join(map(str, paths)), text=True, capture_output=True, check=True).stdout
        texts = dict(zip(paths, map(json.loads, found.splitlines())))
        assert len(texts) == len(paths)
        for name, source, *rest in jobs:
            plain = premultiplied(temp / f"{name}.png")
            for kind in ("svg", "pdf"):
                path = temp / f"{name}.{kind}"
                if not path.exists():
                    continue
                mean, worst = difference(plain, pixels(Path(f"{path}.raw")))
                if args.verbose:
                    print(f"{name:14}{kind}  mean {mean:5.1f}  worst {worst:5.1f}  {texts[path][0]!r}" if kind == "pdf"
                          else f"{name:14}{kind}  mean {mean:5.1f}  worst {worst:5.1f}")
                else:
                    # Edges are smoothed differently, so compare averages, which a missing or misplaced shape would exceed.
                    # Emoji shrink from a large picture, and each program shrinks differently.
                    assert mean < 10 and worst < (30 if name == "emoji" else 20), (name, kind, mean, worst)
            path = temp / f"{name}.pdf"
            if path.exists() and rest[1] is not None:
                squash = lambda s: re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip()
                got, want = squash(texts[path][0]), squash(rest[1])
                if name in ("vertical", "column box"):
                    got, want = got.replace(" ", ""), want.replace(" ", "")
                if args.verbose:
                    if got != want: print("TEXT", name, ascii(got), ascii(want))
                else:
                    assert got == want, (name, got, want)
            tree = ElementTree.parse(temp / f"{name}.svg").getroot()
            if len(rest) > 1 and rest[1]:
                assert tree.get("aria-label") == rest[1].replace("\n", " ")
        data = (temp / "ruby.pdf").read_bytes()
        table = int(re.search(rb"startxref\n(\d+)\n%%EOF\n$", data)[1])
        assert data[table:table + 5] == b"xref\n"
        offsets = [int(line[:10]) for line in data[table:].split(b"\n")[3:] if line.endswith(b" 00000 n ")]
        assert offsets and all(data[at:].startswith(b"%d 0 obj\n" % (n + 1)) for n, at in enumerate(offsets))
        for kind in ("svg", "pdf"):
            for name in ("clear bar", "swept bar"):
                w, h, data = pixels(temp / f"{name}.{kind}.raw")
                rows = [[data[(y * w + x) * 4 + 3] for x in range(w)] for y in range(h)]
                full = 128 if name == "clear bar" else 255
                solid = [y for y in range(41, h) if sum(abs(a - full) < 3 for a in rows[y]) > 60]
                assert solid, (name, kind)
                for y in solid:
                    ink = [x for x, a in enumerate(rows[y]) if a]
                    assert min(rows[y][ink[0] + 1:ink[-1]]) > full - 3, (name, kind, y)
            w, h, data = pixels(temp / f"arabic sweep.{kind}.raw")
            for i in range(0, len(data), 4):
                red, _, blue, alpha = data[i:i + 4]
                if i // 4 % w > 145:
                    assert blue <= 12, ("fringe", kind, i // 4 % w, i // 4 // w, red, blue, alpha)
        for blurred in (["--blur", "2"], ["--shadow", "1,1,3"], ["--glow", "4"]):
            output = temp / "blurred.pdf"
            result = subprocess.run([args.otto, "render", "a", SANS, *blurred, "--output", output], capture_output=True)
            assert result.returncode == 1 and b"blur" in result.stderr and not output.exists()
        for kind in ("svg", "pdf"):
            subprocess.run([args.otto, "render", "", SANS, "--output", temp / f"empty.{kind}"], check=True)
    print(f"{len(paths)} pages compared")


if __name__ == "__main__":
    main()
