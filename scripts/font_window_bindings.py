"""Write native/font_window/src/font_window.yugo from native/ottofont.h. Run this after changing the header.

The result is kept in the repository, so that building OttoFont needs no Clang 22. With --check, only compare.
"""
import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULT = ROOT / "native/font_window/src/font_window.yugo"


def generate(bindgen, clang):
    with tempfile.TemporaryDirectory() as temp:
        subprocess.run([bindgen, "--header", ROOT / "native/ottofont.h", "--allow", "OF*", "--allow", "of_*",
                        "--clang", clang, "--out-dir", temp], check=True, stdout=subprocess.DEVNULL)
        made, = Path(temp).rglob("bindings.yugo")
        return made.read_text()


def portable(text):
    # Fixed-width types let macOS and Linux share bindings once host paths and target metadata are removed.
    text = re.sub(r"^(// |@c_target\().*\n", "", text, flags=re.M)
    return "// Made from native/ottofont.h by scripts/font_window_bindings.py. Do not edit.\n" + re.sub(r"\n{2,}", "\n", text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bindgen", type=Path, default=ROOT / "build/toolchain/bin/yugo-bindgen")
    parser.add_argument("--clang", default="clang", help="Clang 22")
    parser.add_argument("--made", type=Path, help="bindings that yugoc build has made, instead of making them here")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    text = portable(args.made.read_text() if args.made else generate(args.bindgen, args.clang))
    if not args.check: RESULT.write_text(text)
    elif RESULT.read_text() != text: sys.exit("The header has changed. Run scripts/font_window_bindings.py.")


if __name__ == "__main__":
    main()
