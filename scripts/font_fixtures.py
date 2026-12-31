#!/usr/bin/env python3
"""Small independent OpenType fixtures; no font editor or shaping dependency."""
import argparse
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parent.parent


def u16(*values): return struct.pack(">" + "H" * len(values), *values)
def u32(*values): return struct.pack(">" + "I" * len(values), *values)
def cov(*glyphs): return u16(1, len(glyphs), *glyphs)
def anchor(x, y): return u16(1, x & 65535, y & 65535)


def lookup(kind, subtable, flags=0, filtering_set=0, *, more=()):
    subtables = (subtable, *more)
    mark_set = u16(filtering_set) if flags & 16 else b""
    offset = 6 + 2 * len(subtables) + len(mark_set)
    offsets = []
    for table in subtables:
        offsets.append(offset)
        offset += len(table)
    return u16(kind, flags, len(subtables), *offsets) + mark_set + b"".join(subtables)


def multiple_subtable(glyph, *replacement):
    sequence = u16(len(replacement), *replacement)
    return u16(1, 8 + len(sequence), 1, 8) + sequence + cov(glyph)


def layout(features, lookups, required=None):
    features = sorted(features.items())
    required_index = 65535 if required is None else [tag for tag, _ in features].index(required)
    scripts = u16(1) + b"arab" + u16(8, 4, 0, 0, required_index, len(features), *range(len(features)))
    records, payload = b"", b""
    for tag, indices in features:
        records += tag.encode() + u16(2 + 6 * len(features) + len(payload))
        payload += u16(0, len(indices), *indices)
    feature_list = u16(len(features)) + records + payload
    offsets, payload = [], b""
    for item in lookups:
        offsets.append(2 + 2 * len(lookups) + len(payload))
        payload += item
    lookup_list = u16(len(lookups), *offsets) + payload
    return u32(0x10000) + u16(10, 10 + len(scripts), 10 + len(scripts) + len(feature_list)) + scripts + feature_list + lookup_list


def sfnt(gsub, gpos=None, mapping=None, cmap_version=12, mark_attachment=b"", extra_tables=None):
    head = bytearray(54)
    struct.pack_into(">IIIIHH", head, 0, 0x10000, 0x10000, 0, 0x5F0F3CF5, 0, 1000)
    hhea = bytearray(36)
    struct.pack_into(">Ihhh", hhea, 0, 0x10000, 800, -200, 0)
    struct.pack_into(">H", hhea, 34, 8)
    if mapping is None: mapping = [(32, 7), (0x0628, 1), (0x062A, 2), (0x064E, 3), (0x0651, 4), (0x200C, 7), (0x200D, 7)]
    if cmap_version == 12:
        cmap = u16(12, 0) + u32(16 + 12 * len(mapping), 0, len(mapping))
        for code, glyph in mapping: cmap += u32(code, code, glyph)
    else:
        mapping = mapping + [(65535, 0)]
        count = len(mapping)
        power = 2 ** (count.bit_length() - 1)
        cmap = u16(4, 16 + count * 8, 0, count * 2, power * 2, power.bit_length() - 1, count * 2 - power * 2)
        cmap += u16(*(code for code, _ in mapping)) + u16(0) + u16(*(code for code, _ in mapping))
        cmap += u16(*((glyph - code) & 65535 for code, glyph in mapping)) + bytes(count * 2)
    # GDEF 1.2 has a 14-byte header. The filtering set includes glyph 3.
    glyph_classes = u16(1, 1, 7, 1, 1, 3, 3, 2, 1, 1)
    mark_sets = u16(1, 1) + u32(8) + cov(3)
    sets_offset = 14 + len(glyph_classes)
    attach_offset = sets_offset + len(mark_sets) if mark_attachment else 0
    tables = {
        "head": bytes(head), "hhea": bytes(hhea), "maxp": u32(0x10000) + u16(8) + bytes(26),
        "hmtx": b"".join(u16(width, 0) for width in [600, 600, 500, 0, 0, 900, 700, 250]),
        "cmap": u16(0, 1, 3, 10 if cmap_version == 12 else 1) + u32(12) + cmap,
        "glyf": bytes(4), "loca": bytes(18), "GSUB": gsub,
        # ClassDef: base, base, mark, mark, ligature, base, base.
        "GDEF": u32(0x10002) + u16(14, 0, 0, attach_offset, sets_offset) + glyph_classes + mark_sets + mark_attachment
    }
    # A real but nonmatching positioning lookup disables HarfBuzz's heuristic
    # mark fallback, isolating GSUB behavior in substitution-only fixtures.
    if gpos is None: gpos = layout({"mark": [0]}, [lookup(4, mark_table(4, mark=6))])
    tables["GPOS"] = gpos
    if extra_tables:
        tables.update(extra_tables)
    # None drops a default table.
    tables = {tag: data for tag, data in tables.items() if data is not None}
    tags = sorted(tables)
    power = 2 ** (len(tags).bit_length() - 1)
    output = bytearray(u32(0x10000) + u16(len(tags), power * 16, power.bit_length() - 1, len(tags) * 16 - power * 16))
    offset = 12 + len(tags) * 16
    payload = b""
    for tag in tags:
        data = tables[tag]
        padded = data + bytes((-len(data)) % 4)
        checksum = sum(struct.unpack(">" + "I" * (len(padded) // 4), padded)) & 0xFFFFFFFF
        output.extend(tag.encode() + u32(checksum, offset, len(data)))
        payload += padded
        offset += len(padded)
    output.extend(payload)
    head_pos = 12 + tags.index("head") * 16
    head_offset = struct.unpack_from(">I", output, head_pos + 8)[0]
    checksum = sum(struct.unpack(">" + "I" * (len(output) // 4), output)) & 0xFFFFFFFF
    struct.pack_into(">I", output, head_offset + 8, (0xB1B0AFBA - checksum) & 0xFFFFFFFF)
    return bytes(output)


def single(source=1, target=6): return u16(2, 8, 1, target) + cov(source)
def ligature(following=(2,), replacement=5):
    rule_set = u16(1, 4, replacement, 1 + len(following), *following)
    return u16(1, 8 + len(rule_set), 1, 8) + rule_set + cov(1)


def encode_rule_set(rules):
    offsets = []
    offset = 2 + 2 * len(rules)
    for rule in rules:
        offsets.append(offset)
        offset += len(rule)
    return u16(len(rules), *offsets) + b"".join(rules)


def competing_chain_rules(by_class):
    # Try several rules at glyph 1. Short inputs put lookahead at different
    # origins. The penultimate rule runs out of glyphs after the shared prefix.
    tail = [1, 2, 2, 2, 1]
    patterns = [
        ([2, 2], [], []), ([2], [], [1]), ([2], [2], [2]),
        ([2], [2], tail + [1]), ([2], [2], tail),
    ]
    classes = [{1: 1, 2: 2}, {1: 0, 2: 1}, {1: 2, 2: 1}]
    rules = []
    for index, (back, rest, ahead) in enumerate(patterns):
        if by_class:
            back, rest, ahead = [[mapping[g] for g in seq] for mapping, seq in
                                 zip(classes, (back, rest, ahead))]
        # Only the last rule acts, targeting its final input. Earlier matches
        # at unrelated positions stop the lookup without editing those glyphs.
        record = (1, len(rest), 1) if index == len(patterns) - 1 else (0,)
        rules.append(u16(len(back), *back, 1 + len(rest), *rest,
                         len(ahead), *ahead, *record))
    rule_set = encode_rule_set(rules)
    coverage = cov(1)
    if not by_class:
        return u16(1, 8, 1, 8 + len(coverage)) + coverage + rule_set
    # One class set for input class zero. Each format 1 ClassDef starts at glyph 1.
    header_size = 14
    offset = header_size + len(coverage)
    tables, offsets = [], []
    for mapping in classes:
        table = u16(1, 1, len(mapping), *mapping.values())
        tables.append(table)
        offsets.append(offset)
        offset += len(table)
    return u16(2, header_size, *offsets, 1, offset) + coverage + b"".join(tables) + rule_set


def indexed_class_context(section):
    # Give each section a different ClassDef for glyphs 1 and 2. Only input
    # class zero has a rule set. Glyph 2 is the neighbor for the winning rule.
    chained = section != "sequence"
    mappings = [(8, 7), (0, 1), (4, 9)] if chained else [(0, 1)]
    miss, hit = {"sequence": (0, 1), "input": (0, 1), "back": (8, 7),
                 "ahead": (4, 9), "mixed": (8, 7)}[section]
    rules = []
    for ordinal in range(32):
        # Rule 3 shares the winner's first class, then fails on the second.
        # Rule 25 also matches and must lose to the earlier rule 19.
        classes = [hit, hit] if ordinal == 3 else [hit] if ordinal in (19, 25) else [miss]
        record = (1, 0, 1) if ordinal == 19 else (1, 0, 2) if ordinal == 25 else (0,)
        if not chained:
            rules.append(u16(1 + len(classes), record[0], *classes, *record[1:]))
            continue
        back = classes if section in ("back", "mixed") else []
        rest = classes if section == "input" else []
        ahead = classes if section == "ahead" else []
        if section == "mixed" and ordinal == 1:
            # An unconditional rule must win even at the buffer boundary.
            back, record = [], (1, 0, 2)
        rules.append(u16(len(back), *back, 1 + len(rest), *rest, len(ahead), *ahead, *record))
    header_size = 8 + 2 * len(mappings)
    coverage = cov(1)
    offset = header_size + len(coverage)
    offsets, tables = [], []
    for values in mappings:
        offsets.append(offset)
        table = u16(1, 1, len(values), *values)
        tables.append(table)
        offset += len(table)
    return u16(2, header_size, *offsets, 1, offset) + coverage + b"".join(tables) + encode_rule_set(rules)


def first_glyph_lookup(positioning=False, chained=False, mixed=False):
    # A later matching subtable has a different action. Earlier candidates
    # share the first glyph but fail on their second input or on a neighbor.
    primary, second = (2, 7) if positioning else (1, 2)
    rules = []
    for i in range(32):
        first = cov(6)
        following = cov(second)
        if i in (3, 4):
            first, following = cov(primary), cov(5)
        elif i in (19, 26):
            # Coverage format 2 includes both ends of the glyph range.
            first = u16(2, 1, 1, 2, 0)
        child = 2 if i == 26 else 1
        if chained:
            # One backtrack, two input, one lookahead offset, then one record.
            back, ahead = cov(2), cov(1)
            b = 22
            f, n = b + len(back), b + len(back) + len(first)
            table = u16(3, 1, b, 2, f, n, 1, n + len(following), 1, 0, child)
            rules.append(u16(1, 8 if positioning else 6) + u32(8) + table + back + first + following + ahead)
        else:
            # Three header words, two input offsets and one lookup record.
            rules.append(u16(3, 2, 1, 14, 14 + len(first), 0, child) + first + following)
    if mixed:
        # A format 1 subtable at the end can still win on an isolated glyph 1.
        rules.append(u16(1, 8, 1, 14) + cov(1) + u16(1, 4, 1, 1, 0, 2))
    kind = (9 if positioning else 7) if chained else (7 if positioning else 5)
    return lookup(kind, rules[0], flags=8, more=rules[1:])


def mark_table(kind, mark=3, base=1, component_anchors=((250, 500), (650, 600))):
    # One class; MarkArray and Base/Mark2Array anchors use their own origins.
    marks = u16(1, 0, 6) + anchor(50, 100)
    if kind == 5:
        points = [anchor(x, y) for x, y in component_anchors]
        # One Offset16 per component, relative to the LigatureAttach table.
        first = 2 + 2 * len(points)
        offsets = [first + i * len(points[0]) for i in range(len(points))]
        bases = u16(1, 4, len(points), *offsets) + b"".join(points)
    else:
        bases = u16(1, 4) + anchor(300, 600)
    return u16(1, 12, 18, 1, 24, 24 + len(marks)) + cov(mark) + cov(base) + marks + bases


def fixtures():
    result = {}
    def add(name, gsub, text, gpos=None, **kwargs): result[name] = (sfnt(gsub, gpos, **kwargs), text)
    empty = layout({}, [])
    add("single", layout({"ccmp": [0]}, [lookup(1, single())]), "ب")
    multiple = multiple_subtable(1, 1, 2)
    add("multiple", layout({"ccmp": [0]}, [lookup(2, multiple)]), "ب")
    wide = multiple_subtable(1, 2, 6, 1, 2)
    add("multiple_wide", layout({"ccmp": [0]}, [lookup(2, wide)]), "بتتتتبَب")
    # An empty replacement removes the glyph, and a neighbor takes over its text.
    delete = multiple_subtable(1)
    for name, text in (("first", "بتت"), ("middle", "تبت"), ("last", "تتب"), ("many", "ببتببَتبب" * 16)):
        add("delete_" + name, layout({"ccmp": [0]}, [lookup(2, delete)]), text)
    add("delete_in_context", layout({"ccmp": [0]}, [
        lookup(5, u16(3, 3, 2, 20, 26, 26, 0, 1, 1, 2) + cov(1) + cov(2)), lookup(2, delete), lookup(1, single(2, 6)),
    ]), "بتتبتتت")
    # The first matching subtable wins even when its output is covered again.
    # Filter marks, interleave single replacements, then expand the new glyph 6.
    def extended_multiple(glyph, *replacement):
        return u16(1, 2) + u32(8) + multiple_subtable(glyph, *replacement)
    mixed_lengths = lookup(7, extended_multiple(1, 1, 6), flags=8, more=(
        extended_multiple(1, 2), extended_multiple(2, 7), extended_multiple(3, 6, 6),
    ))
    next_stage = lookup(2, multiple_subtable(6, 2, 1))
    # Repeat the pattern so both lookups exceed the streaming crossover.
    add("multiple_stream", layout({"ccmp": [0], "liga": [1]}, [mixed_lengths, next_stage]), "تَبَتبت" * 16)
    add("ligature", layout({"rlig": [0]}, [lookup(4, ligature(), 8)]), "بَتَ")
    context = u16(3, 2, 1, 14, 20, 0, 1) + cov(1) + cov(2)
    add("context", layout({"ccmp": [0]}, [lookup(5, context), lookup(1, single())]), "بتب")
    chain = u16(3, 1, 20, 1, 26, 1, 32, 1, 0, 1) + cov(2) + cov(1) + cov(2)
    add("chain", layout({"ccmp": [0]}, [lookup(6, chain), lookup(1, single())]), "تبت")
    # The mark-filtering set includes fatha and skips shadda. Only the second
    # copy has an eligible backtrack and invokes the final rule's nested lookup.
    chain_text = "تَبّتبتتتبّ تّبّتبتتتبّ"
    add("competing_glyph_rules", layout({"ccmp": [0]}, [
        lookup(6, competing_chain_rules(False), flags=16), lookup(2, multiple_subtable(2, 6, 6)),
    ]), chain_text)
    shift = u16(1, 8, 1, 37) + cov(2)  # SinglePos with an x placement of 37 font units.
    add("competing_class_rules", empty, chain_text, layout({"kern": [0]}, [
        lookup(8, competing_chain_rules(True), flags=16), lookup(1, shift),
    ]))
    # Fatha is skipped in neighbor searches and spaces exercise class zero.
    # Repeat the input to cross the single-use indexing threshold.
    class_text = "بَت ب تَب ب " * 24
    for section in ("sequence", "back", "input", "mixed"):
        kind = 5 if section == "sequence" else 6
        add("indexed_class_" + section, layout({"ccmp": [0]}, [
            lookup(7, u16(1, kind) + u32(8) + indexed_class_context(section), flags=8),
            lookup(1, single(1, 6)), lookup(1, single(1, 7)),
        ]), class_text)
    # Two input classes alias the same three-rule set. Both matching rules
    # target the second input, with different substitutions or placements.
    coverage, classes = cov(1, 2), u16(1, 1, 2, 0, 1)
    rules = encode_rule_set([u16(2, 1, 1, 1, 1), u16(2, 1, 0, 1, 2), u16(1, 0)])
    header_bytes = 12  # format 2 with two class-set offsets
    shared = header_bytes + len(coverage) + len(classes)
    alias = u16(2, header_bytes, header_bytes + len(coverage), 2, shared, shared) + coverage + classes + rules
    alias_text = "بَت تَب بب تت " * 32
    add("shared_class_substitution", layout({"ccmp": [0]}, [
        lookup(5, alias, flags=8), lookup(1, single(2, 6)), lookup(1, single(1, 7)),
    ]), alias_text)
    add("shared_class_positioning", empty, alias_text, layout({"kern": [0]}, [
        lookup(7, alias, flags=8), lookup(1, shift), lookup(1, u16(1, 8, 1, 79) + cov(1)),
    ]))
    # A glyph subtable and a class subtable point to the same eight rules.
    # Value 2 means glyph 2 in the first, and glyph 1 in the second.
    patterns = [(6,), (2, 2), (6,), (6,), (2,), (2,), (1,), (6,)]
    children = [2, 2, 2, 2, 1, 2, 2, 2]
    shared_rules = encode_rule_set([u16(1 + len(rest), 1, *rest, 0, child)
                                    for rest, child in zip(patterns, children)])
    glyph_header, class_header = 8, 10
    glyph_size = glyph_header + len(cov(1))
    mapping = u16(1, 1, 2, 2, 0)
    class_set = class_header + len(cov(2)) + len(mapping)
    glyph_table = u16(1, glyph_header, 1, glyph_size + class_set) + cov(1)
    class_table = u16(2, class_header, class_header + len(cov(2)), 1, class_set)
    primary = lookup(5, glyph_table, flags=8, more=(class_table + cov(2) + mapping + shared_rules,))
    def replace_both(glyph): return u16(2, 10, 2, glyph, glyph) + cov(1, 2)
    add("shared_glyph_and_class_rules", layout({"ccmp": [0]}, [
        primary, lookup(1, replace_both(6)), lookup(1, replace_both(7)),
    ]), alias_text)
    # A nested ExtensionPos reaches a format 1 chained lookup. Its first
    # lookahead can skip marks. Two candidates share that glyph and differ
    # on the next one, with distinct x placements identifying the winner.
    ahead_rules = encode_rule_set([u16(0, 1, len(ahead), *ahead, 1, 0, child)
                                   for ahead, child in zip(patterns, children)])
    ahead_table = u16(1, glyph_header, 1, glyph_size) + cov(1) + ahead_rules
    add("nested_glyph_lookahead", empty, "بَتت بَت بب ب " * 16, layout({"kern": [0]}, [
        lookup(7, u16(3, 1, 1, 12, 0, 3) + cov(1)),
        lookup(1, u16(1, 8, 1, 37) + cov(1)), lookup(1, u16(1, 8, 1, 79) + cov(1)),
        lookup(9, u16(1, 8) + u32(8) + ahead_table, flags=8),
    ]))
    # Only the parent is active. The indexed lookahead is reached through a
    # nested contextual positioning record and must select the first adjustment.
    parent = u16(3, 1, 1, 12, 0, 3) + cov(1)
    add("indexed_class_ahead", empty, class_text, layout({"kern": [0]}, [
        lookup(7, parent), lookup(1, u16(1, 8, 1, 37) + cov(1)),
        lookup(1, u16(1, 8, 1, 79) + cov(1)), lookup(8, indexed_class_context("ahead"), flags=8),
    ]))
    add("extension", layout({"ccmp": [0]}, [lookup(7, u16(1, 1) + u32(8) + single())]), "ب")
    add("ignore_marks", layout({"ccmp": [0]}, [lookup(1, single(3, 4), 8)]), "بَ")
    add("mark_filter", layout({"ccmp": [0]}, [lookup(1, single(4, 3), 16)]), "بَّ")
    # The first lookup blocks at fatha (class 1), the second at shadda
    # (class 255). Different replacements expose both decisions in the layout.
    marked_pairs = "بَت بّت بت بَّت " * 8
    attach_sequence = u16(1, 3, 2, 1, 255)
    attach_ranges = u16(2, 2, 3, 3, 1, 4, 4, 255)
    by_attachment = layout({"rlig": [0, 1]}, [
        lookup(4, ligature(), flags=1 << 8),
        lookup(4, ligature(replacement=6), flags=255 << 8),
    ])
    add("mark_attachment_sequence", by_attachment, marked_pairs, mark_attachment=attach_sequence)
    add("mark_attachment_absent", by_attachment, marked_pairs)
    # The positioning context shifts its second input when the intervening
    # mark is skipped. In the second font the filtering set takes precedence
    # over the attachment type, reversing which mark blocks the match.
    for name, flags in (("range", 255 << 8), ("filter_set", (255 << 8) | 16),
                        ("ignore_marks", (255 << 8) | 16 | 8)):
        pair = u16(3, 2, 1, 14, 20, 1, 1) + cov(1) + cov(2)
        add("mark_attachment_" + name, empty, marked_pairs,
            layout({"kern": [0]}, [lookup(7, pair, flags=flags), lookup(1, shift)]),
            mark_attachment=attach_ranges)
    add("mark_base", empty, "بَ", layout({"mark": [0]}, [lookup(4, mark_table(4))]))
    add("mark_ligature", layout({"rlig": [0]}, [lookup(4, ligature(), 8)]), "بَتَ", layout({"mark": [0]}, [lookup(5, mark_table(5, base=5))]))
    four_letters = lookup(4, ligature((2, 2, 1)), flags=8)
    four_anchors = ((100, 300), (250, 400), (450, 500), (700, 600))
    add("four_component_ligature", layout({"rlig": [0]}, [four_letters]), "ت بَتَتَبَ بتتب",
        layout({"mark": [0]}, [lookup(5, mark_table(5, base=5, component_anchors=four_anchors))]))
    def extended_ligature(following, replacement):
        return u16(1, 4) + u32(8) + ligature(following, replacement)
    extended = lookup(7, extended_ligature((2, 2, 1), 5), flags=8, more=(
        extended_ligature((2,), 6), extended_ligature((), 1),
    ))
    add("stream_ligature_extension", layout({"rlig": [0, 1]}, [extended, lookup(1, single(6, 2))]),
        "بَتَتَبَ بت ب " * 16,
        layout({"mark": [0]}, [lookup(5, mark_table(5, base=5, component_anchors=four_anchors))]))
    # Expansion makes three glyphs share a cluster. The next lookup's second
    # ligature must extend that cluster back into the already compacted prefix.
    shared = lookup(2, multiple_subtable(1, 1, 2, 1))
    add("stream_ligature_clusters", layout({"ccmp": [0], "rlig": [1]}, [shared, lookup(4, ligature(), flags=16)]),
        "بّت بَت " * 16)
    add("mark_mark", empty, "بَّ", layout({"mark": [0], "mkmk": [1]}, [lookup(4, mark_table(4, mark=4)), lookup(6, mark_table(6, mark=3, base=4))]))
    cursive = u16(1, 14, 2, 22, 28, 34, 40) + cov(1, 2) + anchor(600, 0) + anchor(20, 50) + anchor(450, 100) + anchor(0, 0)
    add("cursive", empty, "بت", layout({"curs": [0]}, [lookup(3, cursive, 1)]))
    add("required", layout({"test": [0]}, [lookup(1, single())], required="test"), "ب")
    add("cmap4", layout({"ccmp": [0]}, [lookup(1, single())]), "بت", cmap_version=4)
    add("normalization_fallback", empty, "أ", mapping=[(32, 7), (0x0627, 1), (0x0654, 3)])
    add("mirroring", empty, "(ب)", mapping=[(32, 7), (40, 2), (41, 6), (0x0628, 1)])
    add("rtlm", layout({"rtlm": [0]}, [lookup(1, single(2, 6))]), "(ب", mapping=[(32, 7), (40, 2), (0x0628, 1)])
    add("gpos_extension", empty, "بَ", layout({"mark": [0]}, [lookup(9, u16(1, 4) + u32(8) + mark_table(4))]))
    context_multiple = u16(3, 2, 2, 18, 24, 0, 1, 1, 2) + cov(1) + cov(2)
    add("context_expansion", layout({"ccmp": [0]}, [lookup(5, context_multiple), lookup(2, multiple), lookup(1, single(2, 6))]), "بت")
    add("context_expansion_later_record", layout({"ccmp": [0]}, [
        lookup(5, context_multiple, flags=8), lookup(2, multiple), lookup(1, single(2, 6)),
    ]), "بَتبت " * 16)

    def pair_context(first, second, target, nested):
        # Format 3 header, two coverage offsets and one lookup record take 14 bytes.
        return u16(3, 2, 1, 14, 20, target, nested) + cov(first) + cov(second)

    def extended_context(*args):
        return u16(1, 5) + u32(8) + pair_context(*args)

    # Target either end of a match across a filtered mark. Two rules match
    # [2, 2]. The first consumes both inputs even though its nested lookup misses.
    pairs = lookup(7, extended_context(1, 2, 1, 1), flags=8, more=(
        extended_context(2, 1, 0, 2), extended_context(2, 2, 1, 3),
        extended_context(2, 2, 1, 1),
    ))
    add("stream_context_expansion", layout({"ccmp": [0], "liga": [4]}, [
        pairs, lookup(7, extended_multiple(2, 2, 6, 2)),
        lookup(2, multiple_subtable(2, 1, 1)), lookup(2, multiple),
        lookup(1, single(6, 7)),
    ]), "بَت تب تت بتَ " * 16)
    # The parent explicitly targets a mark. The child's IgnoreMarks flag
    # applies when seeking further inputs. Both nested expansions must run.
    marks = lookup(5, pair_context(1, 3, 1, 1), more=(
        pair_context(2, 3, 1, 2), pair_context(1, 2, 0, 3),
    ))
    add("stream_context_mark_target", layout({"ccmp": [0]}, [
        marks, lookup(2, multiple_subtable(3, 6, 6), flags=8),
        lookup(2, multiple_subtable(3, 3, 6)), lookup(2, multiple_subtable(1, 7)),
    ]), "بَ تَ بت " * 16)
    # Both tables place their indexed lookup at the same relative offset. Each
    # uses its own first-glyph coverage and preserves subtable priority.
    dispatch_text = "تبَتب بت تت ب ت ب " * 32
    sub_actions = [lookup(1, single(1, 6)), lookup(1, single(1, 7))]
    pos_actions = [lookup(1, u16(1, 8, 1, delta) + cov(2)) for delta in (29, 71)]
    add("first_glyph_two_tables", layout({"ccmp": [0]}, [first_glyph_lookup(), *sub_actions]),
        dispatch_text, layout({"kern": [0]}, [first_glyph_lookup(positioning=True), *pos_actions]))
    # Only the parent is active. Its record reaches the chained extension
    # lookup, which may scan across fatha to find the second input.
    parent = u16(3, 1, 1, 12, 0, 3) + cov(1)
    add("first_glyph_nested_extension", layout({"ccmp": [0]}, [
        lookup(5, parent), *sub_actions, first_glyph_lookup(chained=True),
    ]), dispatch_text)
    position_parent = u16(3, 1, 1, 12, 0, 3) + cov(2)
    add("first_glyph_nested_position", empty, dispatch_text, layout({"kern": [0]}, [
        lookup(7, position_parent), *pos_actions, first_glyph_lookup(positioning=True, chained=True),
    ]))
    add("first_glyph_mixed_formats", layout({"ccmp": [0]}, [
        first_glyph_lookup(mixed=True), *sub_actions,
    ]), dispatch_text)
    context_contract = u16(3, 3, 2, 20, 26, 32, 0, 1, 1, 2) + cov(1) + cov(2) + cov(1)
    add("context_contraction", layout({"ccmp": [0]}, [lookup(5, context_contract), lookup(4, ligature()), lookup(1, single())]), "بتب")
    # The first record consumes four inputs. Sequence index 1 in the second
    # record then names the fifth original glyph, beyond the intervening marks.
    nested_four = u16(3, 5, 2, 24, 30, 30, 24, 30, 0, 1, 1, 2) + cov(1) + cov(2)
    add("context_four_component_ligature", layout({"ccmp": [0]}, [
        lookup(5, nested_four, flags=8), four_letters, lookup(1, single(2, 6)),
    ]), "بَتتَبَت")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "build/fixtures", metavar="FOLDER")
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    cases = []
    inline = "// Generated by scripts/font_fixtures.py.\n"
    for name, (font, text) in fixtures().items():
        (output / (name + ".ttf")).write_bytes(font)
        cases.append({"name": name, "text": text})
        if name == "single":
            inline += "func synthetic_font_data() -> StaticBytes { return b\"" + "".join("\\x%02x" % x for x in font) + "\" }\n"
    (output / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=2) + "\n")
    path = ROOT / "src/synthetic_data.test.yugo"
    if args.check:
        if path.read_text() != inline: raise ValueError("synthetic font fixture needs regeneration")
    else: path.write_text(inline)
    print(f"Generated {len(cases)} synthetic fonts")


if __name__ == "__main__": main()
