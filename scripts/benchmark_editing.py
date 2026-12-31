"""Measure beginning, middle, and end edits on the Ottoman passage corpus."""
import argparse
import json
import statistics
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--reps", type=int, default=5)
    args = parser.parse_args()
    if args.reps < 1:
        parser.error("--reps must be positive")
    exe = args.binary or ROOT / "build/editing-bench"
    if not args.binary:
        subprocess.run([ROOT / "build/toolchain/bin/yugoc", "-O2", "-I", "ottotext=src",
                        "tools/bench/editing.yugo", "-o", exe], cwd=ROOT, check=True)
    corpus = json.loads((ROOT / "tests/ottoman/passages.json").read_text())
    source = "\n".join(" ".join(s["text"] for s in p["sentences"]) for p in corpus)
    font = ROOT / "tests/fonts/NotoNaskhArabic-Regular.ttf"
    trials = []
    for _ in range(args.reps):
        raw = subprocess.check_output([exe, font, source], text=True)
        trials.append([json.loads(row) for row in raw.splitlines()])
    for location, samples in zip(("beginning", "middle", "end"), zip(*trials)):
        row = dict(samples[0], location=location)
        for key in ("cold_ns", "incremental_ns"):
            row[key] = statistics.median(s[key] for s in samples)
        assert row["itemized_bytes"] < row["bytes"] and row["reused_lines"] > 0
        print(json.dumps(row))


if __name__ == "__main__":
    main()
