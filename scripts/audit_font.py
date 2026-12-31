#!/usr/bin/env python3
"""Record the pinned font's layout inventory without external font libraries."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parent.parent


def inventory():
    raw = (ROOT / "tests/fonts/NotoNaskhArabic-Regular.ttf").read_bytes()
    result = {"sha256": hashlib.sha256(raw).hexdigest(), "tables": {}, "layout": {}}
    count = struct.unpack_from(">H", raw, 4)[0]
    for i in range(count):
        tag, _, offset, length = struct.unpack_from(">4sIII", raw, 12 + i * 16)
        name = tag.decode()
        result["tables"][name] = {"offset": offset, "length": length}
        if name not in ("GSUB", "GPOS"): continue
        data = raw[offset:offset + length]
        def word(p): return struct.unpack_from(">H", data, p)[0]
        def records(p):
            return [(data[p + 2 + j * 6:p + 6 + j * 6].decode(), p + word(p + 6 + j * 6)) for j in range(word(p))]
        def language(p): return {"required": word(p + 2), "features": [word(p + 6 + j * 2) for j in range(word(p + 4))]}
        table = {"scripts": {}, "features": [], "lookups": []}
        for script, p in records(word(4)):
            languages = {"default": language(p + word(p))} if word(p) else {}
            for lang, relative in records(p + 2):
                # Script language offsets are relative to Script, not its count.
                languages[lang] = language(relative - 2)
            table["scripts"][script] = languages
        for feature, p in records(word(6)):
            table["features"].append({"tag": feature, "lookups": [word(p + 4 + j * 2) for j in range(word(p + 2))]})
        base = word(8)
        for j in range(word(base)):
            p = base + word(base + 2 + j * 2)
            table["lookups"].append({"type": word(p), "flags": word(p + 2), "formats": [word(p + word(p + 6 + k * 2)) for k in range(word(p + 4))]})
        result["layout"][name] = table
    return json.dumps(result, indent=2, ensure_ascii=False) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = ROOT / "tests/fonts/noto-layout.json"
    content = inventory()
    if args.check:
        if path.read_text() != content: raise ValueError("font inventory needs regeneration")
    else: path.write_text(content)
    print("Verified Noto Naskh Arabic layout inventory")


if __name__ == "__main__": main()
