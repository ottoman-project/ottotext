"""Check gradient fills, glows and boxes in rendered images against an independent model."""

import argparse
import math
import subprocess
import tempfile
from pathlib import Path

from compare_gpu import image

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp) / "out.png"

        def render(text, *options, size=60):
            subprocess.run([args.otto, "render", text, SANS, "--size", str(size), *map(str, options), "--output", output], check=True)
            w, h, data = image(output)
            return w, h, [tuple(data[i:i + 4]) for i in range(0, len(data), 4)]

        w, h, plain = render("HHHH", "--color", "ff0000")
        inked = [(i % w, i // w) for i, p in enumerate(plain) if p[3]]
        x0, x1 = min(x for x, _ in inked), max(x for x, _ in inked) + 1
        y0, y1 = min(y for _, y in inked), max(y for _, y in inked) + 1
        for angle in (0, 35, 90, 180, 270):
            _, _, faded = render("HHHH", "--gradient", "ff0000,0000ff", "--gradient-angle", angle)
            assert [p[3] for p in faded] == [p[3] for p in plain], angle
            c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            length = abs(c) * (x1 - x0) + abs(s) * (y1 - y0)
            for x, y in inked:
                p = faded[y * w + x]
                if p[3] < 255:
                    continue
                at = 0.5 + ((x + 0.5 - (x0 + x1) / 2) * c + (y + 0.5 - (y0 + y1) / 2) * s) / length
                assert abs(p[2] - 255 * at) <= 255 * 1.5 / length + 1, (angle, x, y, p, at)
                assert abs(p[0] + p[2] - 255) <= 1

        look = ["--gradient", "ff0000,0000ff", "--gradient-angle", 20, "--box", "00ff00", "--box-padding", 5]
        w, h, full = render("one two three", *look)
        for progress in (0, 1, 1.4, 2.5):
            size = render("one two three", *look, "--highlight-mode", "reveal", "--progress", progress)
            assert size[:2] == (w, h)
            for a, b in zip(full, size[2]):
                assert a[3] == b[3]
                assert a == b or b[1] >= a[1], (progress, a, b)
        assert render("one two three", *look, "--highlight-mode", "reveal", "--progress", 3)[2] == full

        for fit in ("lines", "block"):
            w, h, boxed = render("one\ntwo words", "--color", "00000000", "--box", "ff000080", "--box-padding", "10,8", "--box-fit", fit)
            assert max(p[3] for p in boxed) == 128, fit
            solid = [sum(p[3] == 128 for p in boxed[y * w:(y + 1) * w]) for y in range(h)]
            widths = {n for n in solid if n}
            assert len(widths) == (2 if fit == "lines" else 1), (fit, widths)

        w, h, boxed = render("Low", "--width", 300, "--height", 200, "--anchor", "bottom-right", "--margin", 20,
                             "--box", "ff0000", "--box-padding", 12, "--glow", 6)
        inside = [(i % w, i // w) for i, p in enumerate(boxed) if p[3]]
        assert max(x for x, _ in inside) == w - 21 and max(y for _, y in inside) == h - 21

        w, h, lit = render("I", "--width", 200, "--height", 150, "--anchor", "center", "--glow", 16, "--glow-color", "00ff00")
        row = [p[3] for p in lit[75 * w:76 * w]]
        first = next(x for x, a in enumerate(row) if a)
        rise = row[first:row.index(255)]
        assert len(rise) > 10 and rise == sorted(rise), rise

        # Large text is painted in strips that join without a gap.
        w, h, big = render("HHHH", "--width", 2600, "--gradient", "ff0000,0000ff", size=900)
        assert [p[3] for p in big] == [p[3] for p in render("HHHH", "--width", 2600, size=900)[2]]
        assert w * h * 4 > 4 * 1024 * 1024 and h < 1500
        reds = [next(p[0] for p in big[y * w:(y + 1) * w] if p[3] == 255) for y in range(h) if any(p[3] == 255 for p in big[y * w:(y + 1) * w])]
        assert reds == sorted(reds, reverse=True) and max(a - b for a, b in zip(reds, reds[1:])) <= 1

        for bad in (["--gradient", "ff0000"], ["--gradient", "ff0000,"], ["--glow", "0"], ["--glow", "49"], ["--box", "red"],
                    ["--box-padding", "1,2,3"], ["--box-fit", "word"], ["--gradient", ",".join(["ffffff"] * 9)]):
            result = subprocess.run([args.otto, "render", "a", SANS, *bad, "--output", output], capture_output=True)
            assert result.returncode == 2, bad
    print("text effects passed")


if __name__ == "__main__":
    main()
