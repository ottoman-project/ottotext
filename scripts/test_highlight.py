"""Check word highlighting through rendered images: colors, sweep direction, shapes and hidden text."""

import argparse
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from itertools import count
from pathlib import Path

from compare_gpu import image

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "tests/fonts"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"
NASKH = FONTS / "NotoNaskhArabic-Regular.ttf"
HAN = FONTS / "source-han/SourceHanSansTC-Regular.otf"
BENGALI = FONTS / "bengali/NotoSansBengali[wdth,wght].ttf"
SAMPLES = [
    ("latin", "An efficient office waffle", 4, [SANS, "--width", 190]),
    ("arabic", "السلام عليكم ورحمة", 3, [NASKH, "--width", 170]),
    ("bengali", "আমার সোনার বাংলা", 3, [BENGALI, "--width", 170]),
    ("mixed", "one عليكم two", 3, [SANS, NASKH, "--width", 260]),
    ("justified", "one two three four five six", 6, [SANS, "--width", 150, "--justify", "full", "--line-breaks", "optimal"]),
    ("underlined", "office waffle", 2, [SANS, "--width", 260, "--underline", "--italic", "--bold"]),
    ("rotated", "office waffle", 2, [SANS, "--width", 260, "--rotate", 30]),
    ("vertical", "東京Aに。", 4, [HAN, "--lang", "ja", "--writing-mode", "vertical-rl", "--height", 110]),
    ("cut", "one two three four five six", 6, [SANS, "--width", 110, "--max-lines", 2]),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        names = count()

        def render(source, *options):
            output = Path(temp) / f"{next(names)}.png"
            subprocess.run([args.otto, "render", source, *map(str, options), "--size", "30", "--output", output], check=True)
            return image(output)

        def alphas(picture):
            return picture[2][3::4]

        def amount(picture):
            return sum(r * a for r, a in zip(picture[2][0::4], picture[2][3::4])) / 255

        def check(sample):
            name, source, words, options = sample
            blue = [*options, "--color", "0000ff"]
            lit = [*blue, "--highlight", "ff0000", "--progress"]
            plain = render(source, *blue)
            assert render(source, *lit, 0) == plain, name
            assert render(source, *lit, words) == render(source, *options, "--color", "ff0000"), name
            last = -1
            for step in range(0, words * 4 + 1):
                shown = render(source, *lit, step / 4)
                assert max(abs(a - b) for a, b in zip(alphas(shown), alphas(plain))) <= 1, (name, step)
                # PNG colors are not premultiplied, so faint pixels round coarsely.
                assert all(g == 0 and (a == 0 or abs(r + b - 255) <= 2 + 510 / a)
                           for r, g, b, a in zip(*[iter(shown[2])] * 4)), (name, step)
                assert amount(shown) >= last - 1, (name, step)
                last = amount(shown)
            last = -1
            for step in range(0, words * 2 + 1):
                shown = render(source, *blue, "--highlight-mode", "reveal", "--progress", step / 2)
                assert shown[:2] == plain[:2] and all(a <= b for a, b in zip(alphas(shown), alphas(plain)))
                assert sum(alphas(shown)) >= last, (name, step)
                last = sum(alphas(shown))
                if step == 0:
                    assert last == 0
            assert shown == plain
            single = [render(source, *blue, "--highlight", "ff0000", "--highlight-mode", "word", "--progress", n) for n in range(words)]
            total = sum(amount(s) for s in single)
            whole = amount(render(source, *lit, words))
            # Underlines also cover spaces, which belong to no word.
            assert abs(total - whole) <= whole * (0.1 if name == "underlined" else 0.01), (name, total, whole)

        with ThreadPoolExecutor(4) as pool:
            list(pool.map(check, SAMPLES))

        # A sweep starts on the reading side of the word, also inside a joined word.
        for source, font, rtl in (("office", SANS, False), ("عليكم", NASKH, True)):
            w, h, data = render(source, font, "--color", "0000ff", "--highlight", "ff0000", "--progress", 0.5)
            columns = lambda channel: {i % w for i in range(w * h) if data[i * 4 + channel] > 128}
            red, blue = columns(0), columns(2)
            assert red and blue
            assert (min(red) >= max(blue) - 1) if rtl else (max(red) <= min(blue) + 1)
        base = [SANS, "--color", "ffffff", "--outline", 2, "--shadow", "2,2,3", "--width", 300, "--height", 90,
                "--anchor", "bottom-center"]
        plain = render("one two three", *base)
        assert render("one two three", *base, "--highlight-mode", "reveal", "--progress", 3) == plain
        assert not any(alphas(render("one two three", *base, "--highlight-mode", "reveal", "--progress", 0)))
        w, h, some = render("one two three", *base, "--highlight-mode", "reveal", "--progress", 1)
        # Compare the first letters, clear of the next word's shadow.
        left = min(i % w for i, a in enumerate(some[3::4]) if a)
        for y in range(h):
            row = slice((y * w + left) * 4, (y * w + left + 30) * 4)
            assert some[row] == plain[2][row]
        faded = [SANS, "--color", "0000ff80", "--highlight", "ff0000ff", "--progress", 0.5]
        w, h, data = render("office", *faded)
        assert not any(data[i] and data[i + 2] for i in range(0, len(data), 4))
        for bad in (["--progress", "-1", "--highlight", "ff0000"], ["--progress", "1"], ["--highlight", "ff0000"],
                    ["--highlight-mode", "word"], ["--progress", "1", "--highlight", "ff0000", "--highlight-mode", "sing"]):
            command = [args.otto, "render", "a", SANS, "--output", Path(temp) / "bad.png", *bad]
            assert subprocess.run(command, capture_output=True).returncode == 2, bad
    print(f"{len(SAMPLES)} highlighted samples checked")


if __name__ == "__main__":
    main()
