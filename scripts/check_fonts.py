"""Verify the complete, pinned desktop fixture set; optionally restore it from local source assets."""

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "tests/fonts"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--from-dir",
        type=Path,
        help="Directory containing the manifest's archive and loose source filenames",
    )
    args = parser.parse_args()
    entries = json.loads((ROOT / "desktop-manifest.json").read_text())
    for name, entry in entries.items():
        dest = ROOT / name
        if args.from_dir:
            source = args.from_dir / entry["source_file"]
            data = source.read_bytes()
            if "member" in entry:
                if digest(data) != entry["archive_sha256"]:
                    raise ValueError(f"archive checksum for {name}")
                with zipfile.ZipFile(source) as z:
                    data = z.read(entry["member"])
            if digest(data) != entry["sha256"]:
                raise ValueError(f"source checksum for {name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists() and dest.read_bytes() != data:
                raise ValueError(f"differing local asset {name}")
            dest.write_bytes(data)
        if digest(dest.read_bytes()) != entry["sha256"]:
            raise ValueError(f"fixture checksum for {name}")
    print(f"Verified {len(entries)} desktop font and license files")


if __name__ == "__main__":
    main()
