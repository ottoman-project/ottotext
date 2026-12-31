"""Check images inside text, and text that follows a path."""

import argparse
import json
import math
import subprocess
import tempfile
from pathlib import Path

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"
NASKH = FONTS / "NotoNaskhArabic-Regular.ttf"
HAN = FONTS / "source-han/SourceHanSansTC-Regular.otf"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()

    def near(a, b, slack=0.05):
        return abs(a - b) < slack

    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)

        def draw(source, *options, kind="png"):
            path = temp / ("out." + kind)
            subprocess.check_call([args.otto, "render", source, SANS, NASKH, HAN, "--output", path, *map(str, options)])
            return path.read_bytes()

        def layout(source, *options):
            return json.loads(subprocess.check_output([args.otto, "layout", source, SANS, NASKH, HAN, "--size", "20", *map(str, options)]))

        picture = temp / "picture.png"
        picture.write_bytes(draw(" ", "--size", 20, "--width", 80, "--height", 40, "--box", "FF0000"))
        size = [int.from_bytes(picture.read_bytes()[k:k + 4]) for k in (16, 20)]
        ratio = size[0] / size[1]
        image = ("--image", picture)

        p = layout("ab\ufffccd", *image)
        box = p["objects"][0]
        runs = {r["start"]: r["x"] for r in p["lines"][0]["runs"]}
        baseline = p["lines"][0]["baseline"]
        assert box["start"] == 2
        x, y, w, h = box["bounds"]
        assert near(w, 20 * ratio) and near(h, 20) and near(x, runs[2]) and near(runs[5] - x, w) and near(y + h, baseline)
        p = layout("ab\ufffccd", *image, "--image-height", 70, "--image-descent", 25)
        x, y, w, h = p["objects"][0]["bounds"]
        assert near(h, 70) and near(y, 0) and near(y + h, p["lines"][0]["baseline"] + 25)
        p = layout("\ufffc" * 9, *image, "--width", int(20 * ratio * 2.5))
        assert [line["end"] - line["start"] for line in p["lines"]] == [6, 6, 6, 6, 3]
        p = layout("سلام \ufffc عليكم", *image)
        middle = p["objects"][0]["bounds"][0]
        assert min(r["x"] for r in p["lines"][0]["runs"]) < middle < max(r["x"] for r in p["lines"][0]["runs"])
        p = layout("東\ufffc京", *image, "--writing-mode", "vertical-rl", "--height", 300, "--lang", "ja")
        x, y, w, h = p["objects"][0]["bounds"]
        assert near(y, 20) and near(h, 20) and near(x + w / 2, p["lines"][0]["baseline_x"])
        for line in layout("one \ufffc two three \ufffc four five six seven", *image, "--justify", "full", "--width", 170)["lines"][:-1]:
            assert near(line["advance"], 170)
        page = draw("\ufffc\ufffc\ufffc", *image, kind="svg")
        assert page.count(b"<image ") == 1 and page.count(b'"#i0"') == 3, page.count(b'"#i0"')
        assert draw("a\ufffc", *image, kind="pdf").startswith(b"%PDF")

        source = "Straight text, ofﬁce"
        baseline = json.loads(subprocess.check_output([args.otto, "layout", source, SANS, NASKH, HAN, "--size", "40"]))["lines"][0]["baseline"]
        common = ("--size", 40, "--width", 500, "--height", 80, "--color", "336699")
        assert baseline == int(baseline)
        for extra in ((), ("--underline", "--strikethrough"), ("--progress", "1.4", "--highlight", "cc0000"), ("--bold", "--italic"),
                      ("--superscript", "0:3"), ("--outline", 2)):
            straight = draw(source, *common, *extra)
            assert straight == draw(source, *common, *extra, "--path", f"M 0 {baseline} H 500"), extra
        pages = {draw(source, "--size", 40, "--path", path, kind="svg") for path in
                 ("M 20 200 Q 200 20 380 200", "M20,200q180-180,360,0", "m 20 200 Q 2e2 20 380 200")}
        assert len(pages) == 1

        def ink(*options):
            return layout("Around the circle", *options)["ink"]

        circle = "M 200 100 a 100 100 0 1 1 0 200 100 100 0 1 1 0 -200 z"
        x, y, w, h = ink("--path", circle)
        assert y > 100 - 20 and x + w < 300 + 20 and near(y, 100 - 14, 3), (x, y, w, h)
        x, y, w, h = ink("--path", circle, "--align", "center")
        assert near(x + w / 2, 200, 3) and near(y + h, 300 + 14, 3)
        for angle in (0, 37, 90, 200):
            c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            x, y, w, h = ink("--path", f"M 400 400 L {400 + 300 * c} {400 + 300 * s}")
            length = 145 * abs(c)
            assert near(w, length + 18 * abs(s), 12), (angle, w)
        # Text runs on straight past the end of an open path.
        x, y, w, h = layout("Around the circle" * 2, "--path", "M 0 50 H 60", "--max-lines", 1, "--overflow", "clip")["ink"]
        assert w > 40
        for kind in ("svg", "pdf"):
            assert draw("Around \ufffc", *image, "--path", circle, "--underline", "--underline-style", "dotted", kind=kind)

        broken = temp / "broken.png"
        broken.write_bytes(picture.read_bytes()[:60])
        for bad, code in ((("--path", "M 0 0"), 1), (("--path", "L 1 1"), 1), (("--image", broken), 1), ((*image, "--image-height", "0"), 2),
                          (image, 2), (("--path", "M 0 0 H 90", "--writing-mode", "vertical-rl"), 1)):
            result = subprocess.run([args.otto, "layout", "a", SANS, *bad], capture_output=True)
            assert result.returncode == code and result.stderr, (bad, result)
    print("inline images and text paths checked")


if __name__ == "__main__":
    main()
