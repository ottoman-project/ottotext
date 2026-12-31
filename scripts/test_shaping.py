#!/usr/bin/env python3
"""Compare the real Yugo shaper with the pinned HarfBuzz OpenType oracle."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parent.parent
KEYS = ("g", "cl", "ax", "ay", "dx", "dy")
HARFBUZZ = Path(shutil.which("hb-shape") or "/opt/homebrew/opt/harfbuzz/bin/hb-shape")


def run(command):
    result = subprocess.run(command, capture_output=True, timeout=15)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace") + result.stdout.decode(errors="replace"))
    return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, action="append", required=True)
    parser.add_argument("--harfbuzz", type=Path, default=HARFBUZZ)
    parser.add_argument("--random", type=int, default=0)
    args = parser.parse_args()
    version = subprocess.check_output([str(args.harfbuzz), "--version"], text=True).splitlines()[0]
    if not version.endswith("13.2.1"):
        raise RuntimeError("expected HarfBuzz 13.2.1, got " + version)
    font = ROOT / "tests/fonts/NotoNaskhArabic-Regular.ttf"
    manifest = json.loads((font.parent / "manifest.json").read_text())
    if hashlib.sha256(font.read_bytes()).hexdigest() != manifest["font_sha256"]:
        raise RuntimeError("font checksum mismatch")
    cases = json.loads((ROOT / "tests/corpus.json").read_text())
    rng = random.Random(67)
    alphabet = "ابتثجحخدذرزسشصضطظعغفقكلمنهويپچژگڭَُِّْـ\u200c\u200d "
    cases += ["".join(rng.choice(alphabet) for _ in range(rng.randrange(1, 32))) for _ in range(args.random)]
    failures = 0
    comparisons = 0

    def shape(command):
        try:
            return run(command)
        except RuntimeError as error:
            return error

    pool = ThreadPoolExecutor(4)
    for binary in args.binary:
        for liga in (True, False):
            command = [str(args.harfbuzz), "--shapers=ot", "--direction=rtl", "--script=arab", "--language=und",
                       "--utf8-clusters", "--cluster-level=0", "--font-size=1000", "--no-glyph-names", "--output-format=json"]
            if not liga: command += ["--features=liga=0,clig=0"]
            wanted = pool.map(lambda text: shape(command + [str(font), text]) if text else [], cases)
            shaped = pool.map(lambda text: shape([str(binary.resolve()), str(font), text] + ([] if liga else ["--no-liga"])), cases)
            for text, expected, actual in zip(cases, wanted, shaped):
                comparisons += 1
                if isinstance(expected, Exception): raise expected
                try:
                    if isinstance(actual, Exception): raise actual
                    if [{k: g[k] for k in KEYS} for g in actual] != expected:
                        pairs = list(zip(expected, actual))
                        different = [(i, a, b) for i, (a, b) in enumerate(pairs) if a != {k: b[k] for k in KEYS}]
                        raise ValueError(json.dumps({"lengths": [len(expected), len(actual)], "first_difference": different[:1]}, ensure_ascii=False))
                    boundaries = {0}
                    for c in text: boundaries.add(max(boundaries) + len(c.encode()))
                    for g in actual:
                        if g["cl"] not in boundaries or g["end"] not in boundaries or g["end"] <= g["cl"]:
                            raise ValueError("invalid source cluster range")
                except (ValueError, RuntimeError) as error:
                    failures += 1
                    if failures <= 12: print(f"FAIL {binary} liga={liga} {text!r}: {error}", flush=True)
        for tag, language in (("FAR ", "fa"), ("URD ", "ur"), ("SND ", "sd"), ("RHG ", "rhg")):
            for text in ("ک ی ه", "بکب بیب بهب", "پچژگڭ"):
                comparisons += 1
                expected = run([str(args.harfbuzz), "--shapers=ot", "--direction=rtl", "--script=arab", "--language=" + language,
                    "--utf8-clusters", "--cluster-level=0", "--font-size=1000", "--no-glyph-names", "--output-format=json", str(font), text])
                actual = run([str(binary.resolve()), str(font), text, "--language", tag])
                if [{k: g[k] for k in KEYS} for g in actual] != expected:
                    failures += 1
                    print(f"FAIL {binary} language={tag!r} {text!r}", flush=True)
        print(f"{binary}: completed {len(cases) * 2 + 12} comparisons", flush=True)
    report = {"harfbuzz": version, "font_sha256": manifest["font_sha256"], "seed": 67,
              "random_cases": args.random, "comparisons": comparisons, "failures": failures,
              "binaries": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in args.binary}}
    (ROOT / "build/shaping-results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"{failures} failures / {comparisons} comparisons")
    raise SystemExit(bool(failures))


if __name__ == "__main__":
    main()
