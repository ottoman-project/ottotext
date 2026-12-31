"""Check planned line breaks against every possible set of breaks, and against greedy lines."""

import argparse
import json
import random
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONTS = [ROOT / "tests/fonts" / name for name in (
    "source-sans/SourceSans3-Regular.ttf", "NotoNaskhArabic-Regular.ttf",
    "bengali/NotoSansBengali[wdth,wght].ttf", "source-han/SourceHanSansTC-Regular.otf")]
SIZE = 20
WORDS = "a I of the and some lines words evenly caption between typography considerable".split()
BENGALI = "আমার সোনার বাংলা আমি তোমায় ভালোবাসি চিরদিন তোমার আকাশ".split()


def cost(width, spaces, extent, last, mode):
    slack = max(0, extent - width)
    if mode == "balanced":
        return (slack / extent) ** 2
    if last:
        return max(0, 1 - width * 4 / extent) ** 2
    room = spaces / 2 if mode == "full" else 2 * SIZE
    ratio = min(slack / room, 100) if room else 100 * (slack > 0)
    return (0.1 + ratio ** 3) ** 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--random", type=int, default=60)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()

    def layout(source, *options):
        return json.loads(subprocess.check_output(
            [args.otto, "layout", source, *FONTS, "--size", str(SIZE), *map(str, options)]))["lines"]

    def stops(lines):
        return [line["end"] for line in lines]

    def exhaustive(source, extent, mode):
        raw = source.encode()
        line, = layout(source, "--width", 99999)
        widths = [0.0] * (len(raw) + 1)
        for run in line["runs"]:
            glyphs = run["glyphs"]
            # The line's advance is in pixels, and each run's glyphs are in its font's units.
            for g in glyphs:
                widths[g["cl"]] += g["ax"] * SIZE / 1000
        assert abs(sum(widths) - line["advance"]) < 1e-6
        ends = [i + 1 for i, b in enumerate(raw) if b == 32] + [len(raw)]
        best = []

        def visit(start, lines, total):
            for end in ends:
                if end <= start:
                    continue
                last = end == len(raw)
                space = 0 if last or mode == "full" else widths[end - 1]
                width = sum(widths[start:end if last else end - 1])
                if width + space > extent:
                    break
                gaps = sum(widths[i] for i in range(start, end - 1) if raw[i] == 32)
                now = total + cost(width, gaps, extent, last, mode)
                if last:
                    best.append((len(lines) + 1, now, lines + [end]))
                else:
                    visit(end, lines + [end], now)

        visit(0, [], 0)
        if not best:
            return None
        fewest = min(best)[0]
        ranked = sorted(b[1:] for b in best if b[0] == fewest)
        # Ties may go either way.
        return [lines for total, lines in ranked if total <= ranked[0][0] + 1e-9]

    def check(job):
        source, extent, mode = job
        options = ["--width", extent, "--line-breaks", "balanced" if mode == "balanced" else "optimal"]
        if mode == "full":
            options += ["--justify", "full"]
        expected = exhaustive(source, extent, mode)
        if expected is None:
            return None
        got = stops(layout(source, *options))
        assert got in expected, (source, extent, mode, got, expected)
        greedy = stops(layout(source, "--width", extent, *(["--justify", "full"] if mode == "full" else [])))
        assert len(got) == len(greedy)
        return got != greedy

    rng = random.Random(args.seed)
    jobs = []
    for i in range(args.random):
        words = BENGALI if i % 4 == 3 else WORDS
        source = " ".join(rng.choice(words) for _ in range(rng.randint(5, 13)))
        jobs += [(source, rng.randint(130, 260), mode) for mode in ("ragged", "full", "balanced")]
    with ThreadPoolExecutor(4) as pool:
        moved = [m for m in pool.map(check, jobs) if m is not None]
    assert len(moved) > len(jobs) // 2 and sum(moved) > len(moved) // 5

    text = "The quick brown fox shuffles efficiently past five sleeping dogs today"
    assert layout(text, "--width", 200) == layout(text, "--width", 200, "--line-breaks", "greedy")
    for mode in ("optimal", "balanced"):
        plan = ("--line-breaks", mode)
        halves = [layout(part, "--width", 200, *plan) for part in (text + "\n", text)]
        both = stops(layout(text + "\n" + text, "--width", 200, *plan))
        assert both == stops(halves[0][:-1]) + [len(text) + 1 + end for end in stops(halves[1])]
        assert layout("", "--width", 200, *plan) == layout("", "--width", 200)
        assert layout("a\n\nb\n", "--width", 200, *plan) == layout("a\n\nb\n", "--width", 200)
        long = layout("an incomprehensibilities word", "--width", 90, *plan)
        assert max(line["advance"] for line in long) <= 90 and long[-1]["end"] == 29
        cut = ("--width", 200, "--max-lines", 2)
        assert layout(text, *cut, *plan) == layout(text, *cut)
        whole = layout(text, "--width", 200, *plan)
        assert layout(text, "--width", 200, "--max-lines", len(whole), *plan) == whole
        soft = "ex\u00adtra\u00ador\u00addi\u00adnary ty\u00adpog\u00adra\u00adphy with af\u00adfec\u00adtion and ef\u00adfi\u00adcient of\u00adfices"
        hyphens = 0
        for width in range(80, 240, 5):
            for full in ((), ("--justify", "full")):
                lines = layout(soft, "--width", width, *full, *plan)
                assert max(line["advance"] for line in lines) <= width + 0.02 or full
                assert len(lines) <= len(layout(soft, "--width", width, *full))
                hyphens += sum(r.get("hyphen", False) for line in lines for r in line["runs"])
        assert hyphens > 10
        for source, *options in (
            ("بسم الله سلام عليكم بسم الله سلام عليكم", "--width", 110),
            ("東京に行きましょう。「楽しい旅です。」そうですね、はい。", "--width", 130, "--punctuation", "adjacent", "--lang", "ja"),
            ("東京に行きましょう。「楽しい旅です。」そうですね、はい。", "--writing-mode", "vertical-rl", "--height", 130, "--lang", "ja"),
        ):
            lines = layout(source, *options, *plan)
            assert lines[-1]["end"] == len(source.encode()) and len(lines) == len(layout(source, *options))
            assert max(line["advance"] for line in lines) <= options[options.index("--height") + 1 if "--height" in options else 1]
    spread = lambda lines: max(l["advance"] for l in lines) - min(l["advance"] for l in lines)
    caption = "I never thought we would make it this far together"
    assert spread(layout(caption, "--width", 380, "--line-breaks", "balanced")) < 60 < spread(layout(caption, "--width", 380))
    full = ("--width", 200, "--justify", "full", "--line-breaks")
    assert layout(text, *full, "balanced") == layout(text, *full, "optimal")
    print(f"{len(moved)} plans matched an exhaustive search; {sum(moved)} differed from greedy lines")


if __name__ == "__main__":
    main()
