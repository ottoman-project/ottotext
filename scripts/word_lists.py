"""Compile ICU's word lists into the graphs that find line breaks between words."""

import argparse
import gzip
import hashlib
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# icu4c/source/data/brkitr/dictionaries/*dict.txt from ICU 77.1, with the first code of each block.
LISTS = {
    "thai": (0xe00, "3166abde40c0f44ab91c28f5ce96d7d1472cb7882e1c0bda0a72f8f69dba4274"),
    "khmer": (0x1780, "87bee2d17cd5148aa36957eb05409eefc124de8ad519b81b789298ef3e60b5d9"),
    "burmese": (0x1000, "61d8abc3d9102b2f9bf0c9f44db0d7ab89b18172d8cd26832e4c83174bd8673b"),
    "lao": (0xe80, "3c876934a3fa81031d2333525eafaca6a7c9f842e3b98f18c38880420afb5d36"),
}


def words(name):
    block, digest = LISTS[name]
    raw = gzip.decompress((ROOT / f"data/words/{name}.txt.gz").read_bytes())
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"{name} word list digest")
    lines = (line.split("#")[0].strip() for line in raw.decode("utf-8-sig").splitlines())
    # A few words hold joiners or letters outside the block. Text is divided at those anyway.
    return sorted({line for line in lines if line and all(block <= ord(c) < block + 128 for c in line)})


def compile_graph(items, block):
    """Merge equal endings. Each edge is a u32: letter in bits 0-6, word end 7, last sibling 8, target edge 9-31."""
    tree = {}
    for word in items:
        node = tree
        for i, c in enumerate(word):
            entry = node.setdefault(ord(c) - block, [False, {}])
            if i == len(word) - 1:
                entry[0] = True
            node = entry[1]
    edges, shared = [], {}

    def place(node):
        """Return the index of a node's first edge. Zero means no continuation."""
        if not node:
            return 0
        key = tuple((c, end, place(child)) for c, (end, child) in sorted(node.items()))
        if key not in shared:
            shared[key] = len(edges) + 1
            for i, (c, end, target) in enumerate(key):
                edges.append(c | end << 7 | (i == len(key) - 1) << 8 | target << 9)
        return shared[key]

    root = place(tree)
    return struct.pack(f"<{len(edges) + 1}I", root, *edges)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name, (block, _) in LISTS.items():
        items = words(name)
        data = compile_graph(items, block)
        out = ROOT / f"src/assets/{name}_words.bin"
        if not args.check:
            out.write_bytes(data)
        elif out.read_bytes() != data:
            raise ValueError(f"{out} differs")
        print(f"{name}: {len(items)} words in {len(data)} bytes")


if __name__ == "__main__":
    main()
