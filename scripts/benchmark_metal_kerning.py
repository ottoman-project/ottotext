"""Compare warm Metal pair positioning with the reusable shaper and the identical CPU lookup."""

import argparse
import hashlib
import json
import math
import platform
import statistics
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
COMPILER = BUILD / "toolchain/bin/yugoc"
FONT = ROOT / "tests/fonts/source-sans/SourceSans3-Regular.ttf"
BACKENDS = ("worker", "specialized_cpu", "metal")


def summarize(output, samples):
    cases = defaultdict(list)
    for line in output.splitlines():
        length, runs, worker, cpu, metal = map(int, line.split())
        cases[length, runs].append([worker, cpu, metal])

    rows = []
    for (length, runs), timings in cases.items():
        if len(timings) != samples:
            raise ValueError(f"Expected {samples} samples for {length} bytes × {runs} runs")
        summary = {}
        for backend, column in zip(BACKENDS, zip(*timings)):
            summary[backend] = {
                "median_us": statistics.median(column) / 1000,
                "p95_us": sorted(column)[math.ceil(0.95 * samples) - 1] / 1000,
            }
        rows.append(dict(run_bytes=length, runs=runs, timings_ns=timings, summary=summary))
    if not rows:
        raise ValueError("Benchmark returned no timings")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=60, help="Measured batches per case per trial")
    parser.add_argument("--trials", type=int, default=2, help="Independent process launches")
    parser.add_argument("--output", type=Path, default=BUILD / "metal-kerning.json")
    args = parser.parse_args()
    if not 1 <= args.samples <= 10000:
        parser.error("--samples must be between 1 and 10000")
    if args.trials < 1:
        parser.error("--trials must be positive")
    with tempfile.TemporaryDirectory(dir=BUILD, prefix="metal-kerning-") as temp:
        binary = Path(temp) / "benchmark"
        clock = Path(temp) / "clock.o"
        subprocess.run(["cc", "-O2", "-c", ROOT / "tools/bench/cpu_clock.c", "-o", clock], check=True)
        subprocess.run(
            [COMPILER, "-O2", "--gpu-target=metal3.1", "--gpu-library=source",
             "--validation-cache=off", "-I", "ottotext=src", "tools/bench/metal_kerning.yugo",
             "--link-object", clock, "-o", binary],
            cwd=ROOT, check=True,
        )
        output = "".join(
            subprocess.check_output([binary, FONT, str(args.samples)], text=True)
            for _ in range(args.trials)
        )
    rows = summarize(output, args.samples * args.trials)
    chip = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
    with COMPILER.open("rb") as file:
        compiler_hash = hashlib.file_digest(file, "sha256").hexdigest()
    report = dict(
        chip=chip, macos=platform.mac_ver()[0], compiler_sha256=compiler_hash,
        font=str(FONT.relative_to(ROOT)), trials=args.trials, samples_per_trial=args.samples,
        warmup_batches_per_backend_per_trial=6, timing_columns=list(BACKENDS), results=rows,
    )
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print("Median microseconds per batch (wall clock, CPU-readable output)")
    print("bytes   runs       worker   lookup CPU        Metal")
    for row in rows:
        times = [row["summary"][name]["median_us"] for name in BACKENDS]
        print(f"{row['run_bytes']:5}  {row['runs']:5}  " + "  ".join(f"{n:11.3f}" for n in times))


if __name__ == "__main__":
    main()
