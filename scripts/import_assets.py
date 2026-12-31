#!/usr/bin/env python3
"""Import the approved, checksummed font and Unicode archives, without networking."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent.parent
FONT_HASH = "6c050ab9bd087d69b733c505a7576e60c528c2f33cd7b91005a5bd7da4514032"
UCD_HASH = "2066d1909b2ea93916ce092da1c0ee4808ea3ef8407c94b4f14f5b7eb263d28e"
FONT = "NotoNaskhArabic/unhinted/ttf/NotoNaskhArabic-Regular.ttf"


def archive(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("archive checksum mismatch: " + str(path))
    return zipfile.ZipFile(path)


def save(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() != content:
        raise ValueError("refusing to overwrite differing asset: " + str(path))
    path.write_bytes(content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font-archive", type=Path, required=True)
    parser.add_argument("--ucd-archive", type=Path, required=True)
    args = parser.parse_args()
    fonts = archive(args.font_archive, FONT_HASH)
    font = fonts.read(FONT)
    save(ROOT / "tests/fonts/NotoNaskhArabic-Regular.ttf", font)
    save(ROOT / "tests/fonts/OFL.txt", fonts.read("OFL.txt"))
    save(ROOT / "tests/fonts/manifest.json", (json.dumps({
        "version": "2.021", "archive_sha256": FONT_HASH, "archive_member": FONT,
        "source": "https://github.com/notofonts/arabic/releases/tag/NotoNaskhArabic-v2.021",
        "font_sha256": hashlib.sha256(font).hexdigest()
    }, indent=2) + "\n").encode())
    ucd = archive(args.ucd_archive, UCD_HASH)
    manifest = {"version": "17.0.0", "archive_sha256": UCD_HASH,
                "source": "https://www.unicode.org/Public/17.0.0/ucd/UCD.zip", "files": {}}
    for name in ("ReadMe.txt", "UnicodeData.txt", "ArabicShaping.txt",
                 "extracted/DerivedJoiningType.txt", "Scripts.txt", "DerivedCoreProperties.txt", "BidiMirroring.txt",
                 "IndicSyllabicCategory.txt", "IndicPositionalCategory.txt"):
        raw = ucd.read(name)
        output = name.replace("/", "_") + ".gz"
        save(ROOT / "data/unicode" / output, gzip.compress(raw, mtime=0))
        manifest["files"][output] = {"source": name, "sha256": hashlib.sha256(raw).hexdigest()}
    (ROOT / "data/unicode/manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("Verified and imported Noto Naskh Arabic 2.021 and Unicode 17.0.0")


if __name__ == "__main__":
    main()
