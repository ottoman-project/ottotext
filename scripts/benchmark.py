"""Compare warm in-process shaping with the system HarfBuzz OT backend on the same UTF-8 runs."""

import argparse
import json
import os
import platform
import shlex
import shutil
import statistics
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    (
        "latin",
        "source-sans/SourceSans3-Regular.ttf",
        "latn",
        "und",
        "AVATAR office affine İstanbul ",
    ),
    (
        "cyrillic",
        "source-sans/SourceSans3-It.ttf",
        "cyrl",
        "sr",
        "Србија људи Ђорђе бгдпт ",
    ),
    ("naskh", "NotoNaskhArabic-Regular.ttf", "arab", "ota", "عثمانلی پچژگڭ "),
    (
        "hindi",
        "devanagari/NotoSansDevanagari-Regular.ttf",
        "deva",
        "hi",
        "हिन्दी में आपका स्वागत है। ",
    ),
    (
        "nastaliq",
        "nastaliq/NotoNastaliqUrdu-Regular.ttf",
        "arab",
        "ota",
        "عثمانلی پچژگڭ ",
    ),
    (
        "chinese",
        "source-han/SourceHanSansSC-Regular.otf",
        "hani",
        "zh-Hans",
        "骨直令返，北京。",
    ),
]


def build_benchmarks():
    build = ROOT / "build"
    yugo, oracle = build / "ottobench", build / "hbbench"
    # Link to fresh inodes. On macOS an in-place rebuild of a previously executed
    # Mach-O can be killed at launch even when its on-disk signature verifies.
    with tempfile.TemporaryDirectory(dir=build, prefix="shaping-bench-") as temp:
        staging = Path(temp)
        cpu_clock = staging / "bench-cpu-clock.o"
        subprocess.run(
            ["cc", "-O2", "-c", ROOT / "tools/bench/cpu_clock.c", "-o", cpu_clock],
            check=True,
        )
        subprocess.run(
            [
                build / "toolchain/bin/yugoc",
                "-O2",
                "-I",
                "ottotext=src",
                "tools/bench/main.yugo",
                "--link-object",
                cpu_clock,
                "-o",
                staging / yugo.name,
            ],
            cwd=ROOT,
            check=True,
        )
        flags = shlex.split(
            subprocess.check_output(
                [
                    os.environ.get("PKG_CONFIG", "pkg-config"),
                    "--cflags",
                    "--libs",
                    "harfbuzz",
                ],
                text=True,
            )
        )
        subprocess.run(
            [
                "cc",
                "-O2",
                ROOT / "tools/bench/reference.c",
                cpu_clock,
                *flags,
                "-o",
                staging / oracle.name,
            ],
            check=True,
        )
        symbols = staging / (yugo.name + ".dSYM")
        if symbols.is_dir():
            shutil.copytree(symbols, build / symbols.name, dirs_exist_ok=True)
        (staging / yugo.name).replace(yugo)
        (staging / oracle.name).replace(oracle)
    return yugo, oracle


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--samples", type=int, default=5)
    ap.add_argument("--output", type=Path, default=ROOT / "build/performance.json")
    ap.add_argument(
        "--check-targets",
        action="store_true",
        help="Exit nonzero if any workload misses its throughput target",
    )
    args = ap.parse_args()
    if args.samples < 1:
        ap.error("--samples must be positive")
    yugo, oracle = build_benchmarks()
    rows = []
    for name, font, script, lang, base in CASES:
        for length, copies, reps in (("short", 1, 400), ("long", 12, 50)):
            source = base * copies
            samples = {"yugo": [], "harfbuzz": []}
            command = [ROOT / "tests/fonts" / font, source, script, lang, str(reps)]
            for i in range(args.samples):
                for key, exe in [("yugo", yugo), ("harfbuzz", oracle)][
                    :: 1 if i % 2 == 0 else -1
                ]:
                    samples[key].append(
                        json.loads(subprocess.check_output([exe, *command]))
                    )
            if len({(s["glyphs"], s["checksum"]) for runs in samples.values() for s in runs}) != 1:
                raise ValueError(f"shaping mismatch for {name}")

            def median(key, field):
                return statistics.median(s[field] for s in samples[key])

            ratio = median("harfbuzz", "warm_ns") / median("yugo", "warm_ns")
            stats = {
                k: {
                    "ns_per_run": median(k, "warm_ns") / reps,
                    "cpu_ns_per_run": median(k, "cpu_ns") / reps,
                    "cold_ns": median(k, "cold_ns"),
                }
                for k in samples
            }
            row = dict(
                name=name,
                length=length,
                input_bytes=len(source.encode()),
                glyphs=samples["yugo"][0]["glyphs"],
                reps=reps,
                throughput_ratio=ratio,
                target=0.8 if script in ("latn", "cyrl") else 0.5,
                **stats,
            )
            print(name, length, f"{100 * ratio:.2f}% of HarfBuzz", flush=True)
            rows.append(row)
    report = dict(
        machine=platform.platform(),
        harfbuzz=subprocess.check_output(
            [os.environ.get("PKG_CONFIG", "pkg-config"), "--modversion", "harfbuzz"],
            text=True,
        ).strip(),
        samples=args.samples,
        results=rows,
    )
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    if args.check_targets and any(
        row["throughput_ratio"] < row["target"] for row in rows
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
