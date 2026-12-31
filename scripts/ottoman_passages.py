"""Check original-script Ottoman passages against HarfBuzz and optionally time warm shaping."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess

from benchmark import build_benchmarks
from test_shaping import HARFBUZZ, KEYS, ROOT

CORPUS = ROOT / "tests/ottoman/passages.json"
FONTS = {
    "Naskh": ROOT / "tests/fonts/NotoNaskhArabic-Regular.ttf",
    "Nastaliq": ROOT / "tests/fonts/nastaliq/NotoNastaliqUrdu-Regular.ttf",
}
# Keep all fixture passages on a single line, well beyond the longest advance at 24 px.
UNWRAPPED_WIDTH_PX = 100_000
ORACLE_VERSION = "13.2.1"


def visual_runs(data):
    """Fixture-specific reference: Arabic paragraphs with isolated ASCII decimal spans."""
    runs = []
    last = 0
    for m in re.finditer(rb"[0-9]+", data):
        if last < m.start():
            runs.append((last, m.start(), 1))
        runs.append((m.start(), m.end(), 2))
        last = m.end()
    if last < len(data):
        runs.append((last, len(data), 1))
    return list(reversed(runs))


def passage_text(passage):
    return " ".join(s["text"] for s in passage["sentences"])


def check(otto, hb, passage, font):
    source = passage_text(passage)
    data = source.encode()
    layout = json.loads(
        subprocess.check_output(
            [
                otto,
                "layout",
                source,
                font,
                "--lang",
                "ota",
                "--size",
                "24",
                "--width",
                str(UNWRAPPED_WIDTH_PX),
            ]
        )
    )
    spans = visual_runs(data)
    lines = layout["lines"]
    if len(lines) != 1 or (lines[0]["start"], lines[0]["end"]) != (0, len(data)):
        raise ValueError("incorrect paragraph range or unexpected line wrap")
    runs = lines[0]["runs"]
    if [(r["start"], r["end"], r["level"]) for r in runs] != spans:
        raise ValueError("incorrect visual run order, UTF-8 range or bidi level")

    missing = Counter()
    glyphs = advance = 0
    for r, (start, end, level) in zip(runs, spans):
        direction = "rtl" if level % 2 else "ltr"
        expected = json.loads(
            subprocess.check_output(
                [
                    hb,
                    "--shapers=ot",
                    "--script=arab",
                    "--language=ota",
                    "--direction=" + direction,
                    "--utf8-clusters",
                    "--cluster-level=0",
                    "--no-glyph-names",
                    "--output-format=json",
                    font,
                    "--",
                    data[start:end].decode(),
                ]
            )
        )
        for g in expected:
            g["cl"] += start
        # HarfBuzz returns cluster starts. Derive ends in logical byte order.
        starts = sorted({g["cl"] for g in expected})
        ends = dict(zip(starts, starts[1:] + [end]))
        actual = r["glyphs"]
        if len(actual) != len(expected):
            raise ValueError(
                f"bytes {start}..{end}: expected {len(expected)} glyphs, got {len(actual)}"
            )
        for i, (got, want) in enumerate(zip(actual, expected)):
            want["end"] = ends[want["cl"]]
            want["missing"] = want["g"] == 0
            fields = {k: got[k] for k in (*KEYS, "end", "missing")}
            if fields != want:
                raise ValueError(
                    f"bytes {start}..{end}, glyph {i}: expected {want}, got {fields}"
                )
            if want["missing"]:
                missing[data[want["cl"] : want["end"]].decode()] += 1
            advance += want["ax"]
        glyphs += len(expected)
    return (
        source,
        spans,
        dict(bytes=len(data), glyphs=glyphs, advance=advance, missing=dict(missing)),
    )


def bench_args(font, source, spans, reps):
    args = [font, source, "arab", "ota", str(reps)]
    for start, end, level in spans:
        args.extend([str(start), str(end), "rtl" if level % 2 else "ltr"])
    return args


def measure(executables, args, checked, samples, reps):
    times = {name: [] for name in executables}
    cpu_times = {name: [] for name in executables}
    engines = list(executables.items())
    expected = (checked["glyphs"] + checked["advance"]) * reps
    for i in range(samples):
        start = i % len(engines)
        for name, exe in engines[start:] + engines[:start]:
            result = json.loads(subprocess.check_output([exe, *args]))
            if (result["glyphs"], result["checksum"]) != (checked["glyphs"], expected):
                raise ValueError(f"{name} benchmark disagrees with the layout oracle")
            times[name].append(result["warm_ns"] / reps)
            cpu_times[name].append(result["cpu_ns"] / reps)
    cpu = {name: statistics.median(values) for name, values in cpu_times.items()}
    medians = {name: statistics.median(values) for name, values in times.items()}
    return dict(
        wall_samples_ns=times,
        median_wall_ns=medians,
        cpu_samples_ns=cpu_times,
        median_cpu_ns=cpu,
        cpu_throughput_ratio=cpu["harfbuzz"] / cpu["ottotext"],
    )


def profile(exe, font, source, spans, median_ns, destination):
    # Size the loop to outlive sampler startup and two seconds of stack collection.
    work_seconds = 12
    ns_per_second = 1_000_000_000
    reps = max(1, int(work_seconds * ns_per_second / median_ns))
    with subprocess.Popen(
        [exe, *bench_args(font, source, spans, reps)], stdout=subprocess.DEVNULL
    ) as child:
        try:
            subprocess.run(
                ["sample", str(child.pid), "2", "1", "-file", destination], check=True
            )
        finally:
            if child.poll() is None:
                child.terminate()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--otto", type=Path, default=ROOT / "build/release/otto")
    ap.add_argument("--harfbuzz", type=Path, default=HARFBUZZ)
    ap.add_argument("--benchmark", action="store_true")
    ap.add_argument(
        "--baseline-bench",
        type=Path,
        help="also time an earlier ottobench executable in the same sample rotation",
    )
    ap.add_argument("--samples", type=int, default=7)
    ap.add_argument(
        "--reps", type=int, default=30, help="complete warm passages per sample"
    )
    ap.add_argument(
        "--output", type=Path, help="write comparison and optional timing data as JSON"
    )
    ap.add_argument(
        "--profile-dir",
        type=Path,
        help="sample the lowest CPU throughput ratio per font (macOS)",
    )
    args = ap.parse_args()
    if min(args.reps, args.samples) < 1:
        ap.error("--samples and --reps must be positive")
    if args.baseline_bench and not args.benchmark:
        ap.error("--baseline-bench requires --benchmark")
    if args.profile_dir and (not args.benchmark or platform.system() != "Darwin"):
        ap.error("--profile-dir requires --benchmark and macOS sample")
    version = (
        subprocess.check_output([args.harfbuzz, "--version"], text=True)
        .splitlines()[0]
        .split()[-1]
    )
    if version != ORACLE_VERSION:
        ap.error(f"expected hb-shape {ORACLE_VERSION}, got {version}")
    if args.benchmark:
        lib_version = subprocess.check_output(
            [os.environ.get("PKG_CONFIG", "pkg-config"), "--modversion", "harfbuzz"],
            text=True,
        ).strip()
        if lib_version != version:
            ap.error(f"benchmark library {lib_version} differs from hb-shape {version}")
        if (
            args.baseline_bench
            and args.baseline_bench.resolve() == ROOT / "build/ottobench"
        ):
            ap.error("copy the baseline to a separate path before rebuilding ottobench")
        otto_bench, hb_bench = build_benchmarks()
        binaries = {"ottotext": otto_bench, "harfbuzz": hb_bench}
        if args.baseline_bench:
            binaries["baseline"] = args.baseline_bench.resolve()
    rows = []
    passages = json.loads(CORPUS.read_text())
    for name, font in FONTS.items():
        for passage in passages:
            label = f"{name} {passage['id']}"
            try:
                source, spans, checked = check(args.otto, args.harfbuzz, passage, font)
                row = dict(font=name, passage=passage["id"], runs=len(spans), **checked)
                if args.benchmark:
                    command = bench_args(font, source, spans, args.reps)
                    row.update(
                        measure(binaries, command, checked, args.samples, args.reps)
                    )
            except (ValueError, subprocess.CalledProcessError) as exc:
                raise SystemExit(f"{label}: {exc}") from exc
            timing = (
                f", {row['cpu_throughput_ratio']:.1%} of HarfBuzz CPU throughput"
                if args.benchmark
                else ""
            )
            print(
                f"{label}: {row['glyphs']} glyphs matched, {sum(row['missing'].values())} missing{timing}",
                flush=True,
            )
            rows.append(row)
    if args.output:

        def digest(path):
            return hashlib.sha256(path.read_bytes()).hexdigest()

        report = dict(
            harfbuzz=version,
            machine=platform.platform(),
            corpus_sha256=digest(CORPUS),
            fonts={name: digest(path) for name, path in FONTS.items()},
            results=rows,
        )
        if args.benchmark:
            report.update(
                samples=args.samples,
                reps=args.reps,
                compiler_sha256=digest(ROOT / "build/toolchain/bin/yugoc"),
                executables={name: digest(path) for name, path in binaries.items()},
            )
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")

    if args.profile_dir:
        args.profile_dir.mkdir(parents=True, exist_ok=True)
        for name, font in FONTS.items():
            row = min(
                (r for r in rows if r["font"] == name),
                key=lambda r: r["cpu_throughput_ratio"],
            )
            passage = next(p for p in passages if p["id"] == row["passage"])
            source = passage_text(passage)
            profile(
                binaries["ottotext"],
                font,
                source,
                visual_runs(source.encode()),
                row["median_wall_ns"]["ottotext"],
                args.profile_dir / f"{name}-{row['passage']}.sample.txt",
            )


if __name__ == "__main__":
    main()
