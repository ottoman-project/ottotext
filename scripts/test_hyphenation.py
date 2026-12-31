"""Compare soft hyphens and TeX pattern breaks with an independent implementation of Liang's algorithm."""

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SANS = ROOT / "tests/fonts/source-sans/SourceSans3-Regular.ttf"
NASKH = ROOT / "tests/fonts/NotoNaskhArabic-Regular.ttf"
SHY = "\u00ad"
SIZE = 28
# A few of the patterns from The TeXbook, with minimums and an exception list.
SMALL = r"""% hyphenmins:
%   typesetting:
%     left: 2
%     right: 3
\message{Sample patterns}
\patterns{ % comment
hy3ph he2n hena4 hen5at 1na n2at 1tio 2io o2n 1ß
.ü1b2e ü2be2r1 }
\hyphenation{
ta-ble
nation
}
\endinput 1a1b1c
"""


def parse(source):
    body = re.sub("%.*", "", source)
    section = lambda name: re.findall(r"\\" + name + r"\{(.*?)\}", body, re.S)
    patterns = {}
    for token in " ".join(section("patterns")).split():
        levels = [int(v or 0) for v in re.split(r"[^\d]", token)]
        patterns[re.sub(r"\d", "", token)] = levels
    exceptions = {w.replace("-", ""): w for w in " ".join(section("hyphenation")).split()}
    mins = [int(re.search(rf"^%\s*{side}:\s*(\d)", source, re.M)[1]) for side in ("left", "right")]
    return patterns, exceptions, mins


def breaks(word, rules):
    patterns, exceptions, (left, right) = rules
    lower = "".join(c.lower() if len(c.lower()) == 1 else c for c in word)
    if lower in exceptions:
        parts = exceptions[lower].split("-")
        found = {sum(map(len, parts[:i])) for i in range(1, len(parts))}
    else:
        dotted = f".{lower}."
        points = [0] * (len(dotted) + 1)
        for i in range(len(dotted)):
            for j in range(i + 1, len(dotted) + 1):
                for k, level in enumerate(patterns.get(dotted[i:j], [])):
                    points[i + k] = max(points[i + k], level)
        found = {i - 1 for i, level in enumerate(points) if level % 2}
    return {p for p in found if left <= p <= len(word) - right}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--patterns", type=Path, help="Also check a full hyph-utf8 file")
    parser.add_argument("--words", nargs="*", default=[])
    args = parser.parse_args()

    def layout(source, *options, fonts=(SANS, NASKH)):
        return json.loads(subprocess.check_output(
            [args.otto, "layout", source, *fonts, "--size", str(SIZE), *map(str, options)]))["lines"]

    def marks(line):
        return [r for r in line["runs"] if r.get("hyphen")]

    def sweep(words, path):
        rules = parse(path.read_text())
        source = "\n".join(words)
        starts, at = {}, 0
        for word in words:
            starts[at] = word
            at += len(word.encode()) + 1
        found = {word: set() for word in words}
        for width in range(30, 420, 5):
            for line in layout(source, "--width", width, "--hyphenate", path):
                if marks(line):
                    assert line["advance"] <= width + 1e-8
                    if line["start"] in starts:
                        word = starts[line["start"]]
                        found[word].add(len(word.encode()[:line["end"] - line["start"]].decode()))
        for word in words:
            assert found[word] == breaks(word, rules), (word, found[word], breaks(word, rules))

    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "small.tex"
        path.write_text(SMALL)
        sweep(["hyphenation", "Hyphenation", "HYPHENATION", "table", "nation", "stations", "überall", "Straße", "cat"], path)
        rules = parse(SMALL)
        assert breaks("hyphenation", rules) == {2, 6} and breaks("table", rules) == {2}
        plain = Path(temp) / "plain.txt"
        plain.write_text("hy3ph he2n hena4 hen5at 1na n2at 1tio 2io o2n")
        assert layout("hyphenation", "--width", 100, "--hyphenate", plain) == \
            layout("hyphenation", "--width", 100, "--hyphenate", path)
        # Soft hyphens in a word replace its automatic breaks.
        line = layout("hyphena" + SHY + "tion", "--width", 115, "--hyphenate", path)[0]
        assert line["end"] == len(("hyphena" + SHY).encode()) and marks(line)
        assert not marks(layout("hyphena" + SHY + "tion", "--width", 75, "--hyphenate", path)[0])
        for content in ("", "% nothing\n", "\\message{x}"):
            bad = Path(temp) / "bad.tex"
            bad.write_text(content)
            assert subprocess.run([args.otto, "layout", "a", SANS, "--hyphenate", bad], capture_output=True).returncode == 1

        # An unused soft hyphen changes no advance. A used one adds a hyphen after its byte range.
        source = "extra" + SHY + "ordinary"
        whole, plain_word = layout(source)[0], layout("extraordinary")[0]
        assert abs(whole["advance"] - plain_word["advance"]) < 1e-8 and not marks(whole)
        first, second = layout(source, "--width", 110)
        mark, = marks(first)
        assert first["end"] == second["start"] == 7 and mark["start"] == mark["end"] == 7
        assert mark is not None and first["runs"][-1] == mark and not marks(second)
        kept = layout("extra\u2010")[0]
        assert abs(kept["advance"] - first["advance"]) <= SIZE / 1000
        spaced = "an " + source
        tight = layout("an extra")[0]["advance"]
        assert layout(spaced, "--width", int(tight) + 2)[0]["end"] == 3
        # A right-to-left paragraph keeps the hyphen on the right of the Latin word.
        rtl = layout("سلام " + source, "--width", 150, "--rtl")[0]
        latin = next(r for r in rtl["runs"] if r["level"] == 2 and r["glyphs"] and not r.get("hyphen"))
        assert marks(rtl)[0]["x"] > latin["x"]
        filled = layout("one two " + source + " three", "--width", 190, "--justify", "full")
        assert marks(filled[0]) and abs(filled[0]["advance"] - 190) < SIZE / 1000
        column = layout(source, "--writing-mode", "vertical-rl", "--height", 110)
        assert marks(column[0]) and column[0]["advance"] <= 110
        cut = layout(source, "--width", 110, "--max-lines", 1)
        assert not marks(cut[0]) and cut[0]["runs"][-1]["ellipsis"]
        assert not any(marks(l) for l in layout("سلامسلامسلام", "--width", 60, "--hyphenate", path))
    if args.patterns:
        sweep(args.words, args.patterns)
    print("Soft hyphens and pattern breaks matched")


if __name__ == "__main__":
    main()
