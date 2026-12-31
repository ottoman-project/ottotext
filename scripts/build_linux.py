"""Cross-compile and link static ARM64 Linux test programs."""

import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runtime",
        type=Path,
        required=True,
        help="Matching arm64-linux/freestanding/libyugo_runtime.a",
    )
    args = parser.parse_args()
    out = ROOT / "build/linux"
    out.mkdir(parents=True, exist_ok=True)
    for mode in ("O0", "O2"):
        for name, source in (
            ("otto", "otto/src/main"),
            ("shape", "shape/src/main"),
            ("conformance", "conformance/main"),
            ("editing", "bench/editing"),
        ):
            dest = out / f"{name}-{mode}"
            subprocess.run(
                [
                    ROOT / "build/toolchain/bin/yugoc",
                    "-" + mode,
                    "--target=arm64-linux",
                    "-I",
                    f"ottotext={ROOT}/src",
                    "-I",
                    f"system_fonts={ROOT}/native/system_fonts/src",
                    "-c",
                    ROOT / f"tools/{source}.yugo",
                    "-o",
                    dest.with_suffix(".o"),
                ],
                check=True,
            )
            subprocess.run(
                ["ld.lld", "-static", "-o", dest, dest.with_suffix(".o"), args.runtime],
                check=True,
            )


if __name__ == "__main__":
    main()
