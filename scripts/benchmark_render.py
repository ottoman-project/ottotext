"""Time layout, mask generation, cache hits and CPU paint separately for the pinned script samples."""

import argparse
import json
import subprocess
from pathlib import Path
from benchmark import CASES, ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "build/render-performance.json"
    )
    args = parser.parse_args()
    exe = ROOT / "build/ottorenderbench"
    subprocess.run(
        [
            ROOT / "build/toolchain/bin/yugoc",
            "-O2",
            "-I",
            "ottotext=src",
            "tools/bench/render.yugo",
            "-o",
            exe,
        ],
        cwd=ROOT,
        check=True,
    )
    rows = []
    for name, font, _, _, phrase in CASES:
        data = json.loads(
            subprocess.check_output([exe, ROOT / "tests/fonts" / font, phrase * 12])
        )
        rows.append(dict(name=name, **data))
    args.output.write_text(json.dumps(rows, indent=2) + "\n")
    for row in rows:
        print(row)


if __name__ == "__main__":
    main()
