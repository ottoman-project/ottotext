"""Execute all library tests directly, including embedded synthetic fixtures."""

import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("O0", "O2", "interpreter"), default="O2")
    parser.add_argument(
        "--compiler", type=Path, default=ROOT / "build/toolchain/bin/yugoc"
    )
    parser.add_argument("--part", default="1/1", metavar="K/N", help="run only one of N parts of the tests")
    parser.add_argument("--package", choices=("ottotext", "ottofont"), default="ottotext")
    args = parser.parse_args()
    part, parts = map(int, args.part.split("/"))
    if not 1 <= part <= parts:
        parser.error("--part must be from 1/N to N/N")
    interpreted = args.mode == "interpreter"
    command = [args.compiler, "--test", "--interpret" if interpreted else "-" + args.mode, "--validation-cache=off", "-j2"]
    if args.package == "ottofont":
        command += ["-I", "ottotext=src"]
        sources = [*sorted((ROOT / "ottofont/src").glob("*.yugo")), *([] if interpreted else sorted((ROOT / "ottofont/native_tests").glob("*.test.yugo")))]
    else:
        sources = [*sorted((ROOT / "src").glob("*.yugo")), *([] if interpreted else sorted((ROOT / "tests").glob("*.test.yugo")))]
    chosen = []
    if parts > 1:
        listing = subprocess.run([*command, "--list", *sources], cwd=ROOT, check=True, capture_output=True, text=True).stdout
        names = [word for line in listing.splitlines() for word in line.split() if word.startswith("Main.")]
        # Neighbors in a file cost about the same, so deal them out in turn.
        names = names[part - 1::parts]
        assert names, listing
        chosen = ["--exact", *(option for name in names for option in ("--filter", name))]
    # The edit differential test shapes and rasterizes twelve successive snapshots.
    limits = ["--leaks=fail", "--test-steps", "200000000"] if interpreted else []
    subprocess.run([*command, *limits, *chosen, *sources], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
