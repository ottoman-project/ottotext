#!/usr/bin/env python3
"""Bounded rejection and mutation checks against both native build profiles."""
import argparse
import json
import random
import struct
import subprocess
from font_fixtures import ROOT, fixtures, layout, lookup, sfnt, single, multiple_subtable, ligature, u16, cov


def table_offset(data, tag):
    for i in range(struct.unpack_from(">H", data, 4)[0]):
        p = 12 + i * 16
        if data[p:p + 4] == tag.encode(): return struct.unpack_from(">I", data, p + 8)[0]
    raise ValueError(tag)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", action="append", required=True)
    args = parser.parse_args()
    valid = fixtures()["single"][0]
    cases = []
    def add(name, data, text="ب", kind="invalid_font"): cases.append((name, data, text, kind))
    for count in (0, 1, 3, 11, 80, len(valid) - 1): add(f"truncated_{count}", valid[:count])
    bad = bytearray(valid); struct.pack_into(">I", bad, 20, 0xFFFFFFFF); add("table_offset", bad)
    bad = bytearray(valid); bad[28:32] = bad[12:16]; add("duplicate_table", bad)
    bad = bytearray(valid); struct.pack_into(">H", bad, table_offset(bad, "head") + 18, 0); add("units", bad)
    bad = bytearray(valid); struct.pack_into(">H", bad, table_offset(bad, "hhea") + 34, 65535); add("metrics", bad)
    bad = bytearray(valid); bad[:4] = b"ttcf"; add("collection", bad, kind="unsupported_font")
    bad = bytearray(valid)
    for i in range(struct.unpack_from(">H", bad, 4)[0]):
        p = 12 + i * 16
        if bad[p:p + 4] == b"glyf": bad[p:p + 4] = b"fvar"
    add("missing_outlines", bad, kind="unsupported_font")
    add("active_alternate", sfnt(layout({"ccmp": [0]}, [lookup(3, u16(1))])), kind="invalid_font")
    add("active_alternate_empty", sfnt(layout({"ccmp": [0]}, [lookup(3, u16(1))])), text="", kind="invalid_font")
    add("required_alternate", sfnt(layout({"test": [0]}, [lookup(3, u16(1))], required="test")), kind="invalid_font")
    context = u16(3, 1, 1, 10, 0, 0) + cov(1)
    add("lookup_cycle", sfnt(layout({"ccmp": [0]}, [lookup(5, context)])), kind="limit")
    add("bad_lookup_record", sfnt(layout({"ccmp": [0]}, [lookup(5, u16(3, 1, 1, 12, 0, 999) + cov(1))])))
    add("bad_glyph", sfnt(layout({"ccmp": [0]}, [lookup(1, single(target=65535))])))
    add("multiple_bad_output", sfnt(layout({"ccmp": [0]}, [lookup(2, multiple_subtable(1, 1, 2, 65535))])), "ب" * 128)
    # Three new slots per input incur 3 * n * (n + 1) / 2 units of expansion
    # work. At n = 3000 the existing ten-million-operation limit must still fire.
    add("multiple_work_limit", fixtures()["multiple_wide"][0], "ب" * 3000, "limit")
    # Glyph 3 matches the middle range. Only glyph 4 should reach the reversed range, even with caching.
    bad_range = u16(2, 3, 0, 0, 1, 3, 3, 1, 6, 5, 1)
    def attachment_font(flags):
        return sfnt(layout({"rlig": [0]}, [lookup(4, ligature(), flags)]), mark_attachment=bad_range)
    typed = attachment_font(1 << 8)
    add("attachment_valid_range", typed, "بَت", "ok")
    add("attachment_bad_range", typed, "بّت", "invalid_font")
    add("attachment_unused", typed, "بت", "ok")
    add("attachment_filter_precedence", attachment_font((1 << 8) | 16), "بّت", "ok")
    add("bad_gpos", sfnt(layout({}, []), layout({"kern": [0]}, [lookup(2, u16(1))])))
    for name, source in (("latin", "بA"), ("digits", "ب١"), ("bidi_override", "ب\u202e"), ("paragraph", "ب\nت")):
        add(name, valid, source, "unsupported_run")
    add("input_limit", valid, "ب" * 32769, "limit")
    add("combining_limit", valid, "ب" + "َ" * 256, "limit")
    # Mutations need not all be rejected: unreferenced bytes may be changed.
    # A crash, timeout, diagnostic without ShapeError, or invalid JSON is a bug.
    rng = random.Random(67)
    for i in range(64):
        bad = bytearray(valid)
        for _ in range(rng.randint(1, 4)): bad[rng.randrange(len(bad))] = rng.randrange(256)
        add(f"mutation_{i}", bad, kind=None)
    output = ROOT / "build/malformed"
    output.mkdir(parents=True, exist_ok=True)
    for name, data, _, _ in cases: (output / (name + ".ttf")).write_bytes(data)
    for binary in args.binary:
        for name, _, text, kind in cases:
            result = subprocess.run([binary, str(output / (name + ".ttf")), text], capture_output=True, timeout=10)
            error = result.stderr.decode(errors="replace")
            if result.returncode == 0:
                if kind not in (None, "ok"): raise AssertionError(f"{binary} accepted {name}")
                assert isinstance(json.loads(result.stdout), list)
            elif kind == "ok" or result.returncode != 1 or "ShapeError" not in error or (kind and kind not in error):
                raise AssertionError(f"{binary} {name}: exit {result.returncode}: {error}")
        print(f"{binary}: {len(cases)} rejection/mutation checks passed", flush=True)


if __name__ == "__main__": main()
