"""Time layout and first-time glyph drawing apart from each other, in processor time.

With --baseline, a source folder of an older version, both builds take turns and the saving is shown.
The stage "cached" lays out the same text again with a paragraph cache.
"""
import argparse
import json
import statistics
import subprocess
import tempfile
from pathlib import Path

from benchmark import CASES, ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="src folder of an older version, without its tests")
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--stages", default="layout,justify,display")
    args = parser.parse_args()
    passages = json.loads((ROOT / "tests/ottoman/passages.json").read_text())
    cases = [(name, font, phrase * 12) for name, font, _, _, phrase in CASES]
    cases.append(("short label", "source-sans/SourceSans3-Regular.ttf", "AVATAR office"))
    cases.append(("passages", "NotoNaskhArabic-Regular.ttf", "\n".join(" ".join(s["text"] for s in p["sentences"]) for p in passages)))
    with tempfile.TemporaryDirectory() as temp:
        clock = Path(temp) / "clock.o"
        subprocess.run(["cc", "-O2", "-c", ROOT / "tools/bench/cpu_clock.c", "-o", clock], check=True)
        builds = []
        for source in ([args.baseline.resolve()] if args.baseline else []) + [ROOT / "src"]:
            builds.append(Path(temp) / f"stages{len(builds)}")
            subprocess.run([ROOT / "build/toolchain/bin/yugoc", "-O2", "-I", f"ottotext={source}", "tools/bench/stages.yugo",
                            "--link-object", clock, "-o", builds[-1]], cwd=ROOT, check=True)

        def run(build, font, text, stage, count):
            return int(subprocess.check_output([build, ROOT / "tests/fonts" / font, text, stage, str(count)], text=True).split()[0]) / 1000

        for stage in args.stages.split(","):
            for name, font, text in cases:
                count = max(2, min(4000, int(40000 / run(builds[-1], font, text, stage, 2))))
                times = [[] for _ in builds]
                for k in range(args.samples):
                    for i in range(len(builds))[::1 if k % 2 else -1]: times[i].append(run(builds[i], font, text, stage, count))
                medians = [statistics.median(t) for t in times]
                saving = f"  {100 * (1 - medians[1] / medians[0]):+.1f}% time saved" if len(medians) > 1 else ""
                print(f"{stage:8} {name:12}" + "".join(f"{m:10.1f} µs" for m in medians) + saving, flush=True)


if __name__ == "__main__":
    main()
