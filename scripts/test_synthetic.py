#!/usr/bin/env python3
"""Exercise OpenType handlers with independently constructed small fonts."""
import argparse
import json
from pathlib import Path
from ottoman_passages import UNWRAPPED_WIDTH_PX
from test_shaping import run, KEYS, ROOT, HARFBUZZ


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--binary", type=Path, help="one-shot ottoshape executable")
    mode.add_argument("--layout", type=Path, help="otto executable using prepared paragraph workers")
    parser.add_argument("--fixtures", type=Path, default=ROOT / "build/fixtures", help="what font_fixtures.py wrote")
    args = parser.parse_args()
    cases = json.loads((args.fixtures / "cases.json").read_text())
    failures = 0
    for case in cases:
        font = args.fixtures / (case["name"] + ".ttf")
        expected = run([str(HARFBUZZ), "--shapers=ot", "--direction=rtl", "--script=arab", "--language=und", "--utf8-clusters", "--cluster-level=0", "--font-size=1000", "--no-glyph-names", "--output-format=json", str(font), case["text"]])
        if args.layout:
            paragraph = run([args.layout.resolve(), "layout", case["text"], font,
                             "--rtl", "--lang", "und", "--width", str(UNWRAPPED_WIDTH_PX)])
            line, = paragraph["lines"]
            actual = [glyph for span in line["runs"] for glyph in span["glyphs"]]
        else:
            actual = run([args.binary.resolve(), font, case["text"]])
        normalized = [{key: glyph[key] for key in KEYS} for glyph in actual]
        if normalized != expected:
            failures += 1
            print(case["name"], json.dumps({"expected": expected, "actual": normalized}), flush=True)
    print(f"Synthetic fonts: {len(cases) - failures}/{len(cases)} matched")
    raise SystemExit(bool(failures))


if __name__ == "__main__": main()
