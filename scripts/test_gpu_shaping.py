"""Exercise opt-in shaping through the public tools, including CPU fallback."""

import argparse
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "tests/fonts"


def run(*args):
    return subprocess.run(args, capture_output=True, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shape", type=Path, required=True)
    parser.add_argument("--otto", type=Path, required=True)
    parser.add_argument("--batch", type=Path, required=True, help="built from tests/shape_batch.yugo")
    parser.add_argument("--require-gpu", action="store_true")
    parser.add_argument("--inspector", type=Path)
    args = parser.parse_args()
    shape = args.shape
    otto = args.otto
    latin = FONTS / "source-sans/SourceSans3-Regular.ttf"
    arabic = FONTS / "nastaliq/NotoNastaliqUrdu-Regular.ttf"
    hindi = FONTS / "devanagari/NotoSansDevanagari-Regular.ttf"
    batch = [args.batch, latin]
    if args.require_gpu:
        batch.append("--require-gpu")
    subprocess.run(batch, check=True)
    for font, string, script, eligible in [
        (latin, "AVTo 012 AVATAR", "latn", True),
        (FONTS / "source-sans/SourceSans3-It.ttf", "012", "latn", True),
        (latin, "office", "latn", False),
        (latin, "e\u0301", "latn", False),
        (arabic, "عثمانلی", "arab", False),
        (hindi, "हिन्दी", "deva", False),
    ]:
        cmd = [shape, font, string, "--script", script]
        baseline = run(*cmd)
        prefer = run(*cmd, "--gpu-shaping")
        if prefer.stdout != baseline.stdout:
            raise ValueError(f"Shaping mismatch for {string!r}")
        backend = re.search(rb"^Shaping backend \.([a-z0-9_]+)$", prefer.stderr, re.MULTILINE)
        if not backend or (not eligible and backend[1] != b"cpu") or (
            eligible and args.require_gpu and backend[1] == b"cpu"
        ):
            raise ValueError(f"Unexpected backend for {string!r}: {prefer.stderr!r}")
        if args.require_gpu and eligible:
            print(f"{string!r} used {backend[1].decode()}")
    mixed = "AVTo 012 عثمانلی AVTo"
    options = [mixed, latin, arabic, "--width", "160"]
    baseline = run(otto, "layout", *options)
    prefer = run(otto, "layout", *options, "--gpu-shaping")
    if baseline.stdout != prefer.stdout:
        raise ValueError("Mixed-direction wrapped layout differs")
    usage = re.search(rb"used for (\d+) of (\d+) visual runs", prefer.stderr)
    if not usage or (args.require_gpu and not 0 < int(usage[1]) < int(usage[2])):
        raise ValueError(f"Unexpected mixed-layout backends: {prefer.stderr!r}")
    with tempfile.TemporaryDirectory() as temp:
        commands = [[otto, "render", *options, "--output"]]
        if args.inspector:
            commands.append([args.inspector, latin, arabic, "--text", mixed, "--backend", "cpu", "--snapshot"])
        for cmd in commands:
            first = Path(temp) / "cpu.png"
            second = Path(temp) / "opt-in.png"
            run(*cmd, first)
            run(*cmd, second, "--gpu-shaping")
            if first.read_bytes() != second.read_bytes():
                raise ValueError(f"PNG differs with opt-in shaping in {cmd[0]}")
    print("Shaping, wrapped layout and PNG outputs matched")


if __name__ == "__main__":
    main()
