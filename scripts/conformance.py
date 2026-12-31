"""Run the Unicode 17 line and bidi conformance vectors in process."""

import argparse
import gzip
import struct
import subprocess
from pathlib import Path
from zipfile import ZipFile
from layout_data import DATA, ROOT, UCD_HASH
import hashlib

FILES = [
    "auxiliary/LineBreakTest.txt",
    "BidiCharacterTest.txt",
    "BidiTest.txt",
    "auxiliary/GraphemeBreakTest.txt",
]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--archive", type=Path)
    ap.add_argument("--binary", type=Path, required=True)
    args = ap.parse_args()
    if args.archive:
        if hashlib.sha256(args.archive.read_bytes()).hexdigest() != UCD_HASH:
            raise ValueError("UCD digest")
        with ZipFile(args.archive) as z:
            for f in FILES:
                (DATA / (f.replace("/", "_") + ".gz")).write_bytes(
                    gzip.compress(z.read(f), mtime=0)
                )
    samples = {
        "L": "a",
        "R": "א",
        "AL": "ب",
        "EN": "1",
        "ES": "+",
        "ET": "$",
        "AN": "١",
        "CS": ",",
        "B": "\n",
        "S": "\t",
        "WS": " ",
        "ON": "!",
        "BN": "\xad",
        "NSM": "\u0300",
    }
    samples.update(
        {
            k: chr(c)
            for k, c in zip("LRE RLE PDF LRO RLO".split(), range(0x202A, 0x202F))
        }
    )
    samples.update(
        {k: chr(c) for k, c in zip("LRI RLI FSI PDI".split(), range(0x2066, 0x206A))}
    )
    result = 0
    for f in FILES:
        output = ROOT / "build" / (Path(f).stem + ".bin")
        index = output.with_suffix(".lines")
        with output.open("wb") as out, index.open("w") as ids:
            for line_id, line in enumerate(
                gzip.decompress((DATA / (f.replace("/", "_") + ".gz")).read_bytes())
                .decode()
                .splitlines(),
                1,
            ):
                line = line.split("#")[0].strip()
                if not line:
                    continue
                if f == "BidiTest.txt":
                    if line.startswith("@Levels:"):
                        values = [-1 if x == "x" else int(x) for x in line[8:].split()]
                        continue
                    if line.startswith("@Reorder:"):
                        order = [int(x) for x in line[9:].split()]
                        continue
                    if line.startswith("@"):
                        continue
                    v, mask = line.split(";")
                    raw = "".join(samples[k] for k in v.split()).encode()
                    modes = [
                        k for bit, k in ((1, 3), (2, 1), (4, 2)) if int(mask) & bit
                    ]
                elif f.startswith("Bidi"):
                    v, d, _, lev, ordered = line.split(";")
                    order = [int(x) for x in ordered.split()]
                    raw = "".join(chr(int(x, 16)) for x in v.split()).encode()
                    values = [-1 if x == "x" else int(x) for x in lev.split()]
                    modes = [int(d) + 1]
                else:
                    raw = b""
                    values = []
                    modes = [7 if "Grapheme" in f else 0]
                    for token in line.split():
                        if token == "÷":
                            values.append(len(raw))
                        elif token != "×":
                            raw += chr(int(token, 16)).encode()
                vectors = [(kind, values) for kind in modes]
                if f.startswith("Bidi"):
                    vectors += [(kind + 3, order) for kind in modes]
                for kind, expected in vectors:
                    out.write(
                        struct.pack(">BHH", kind, len(raw), len(expected))
                        + raw
                        + struct.pack(
                            ">" + "H" * len(expected), *(v & 65535 for v in expected)
                        )
                    )
                    ids.write(str(line_id) + "\n")
        p = subprocess.run(
            [args.binary.resolve(), output], capture_output=True, text=True
        )
        print(f, p.stdout.strip(), p.stderr.strip(), flush=True)
        result |= p.returncode
    return result


if __name__ == "__main__":
    raise SystemExit(main())
