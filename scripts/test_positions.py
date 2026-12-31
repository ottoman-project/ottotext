"""Compile positioning rules with OttoFont and with feaLib of fontTools, and compare the rules and the shaped text.
Also checks how such rules combine with the kerning and anchors of the font.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 --with uharfbuzz==0.53.0 --with ufo2ft==3.6.0 \\
    python scripts/test_positions.py --ottofont build/release/ottofont --shape build/release/ottoshape
"""
import argparse
import io
import json
import logging
import random
import subprocess
import tempfile
from pathlib import Path

import ufo2ft
import uharfbuzz as hb
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.feaLib.error import FeatureLibError
from fontTools.ttLib import TTFont
from ufo2ft.featureWriters import CursFeatureWriter, GdefFeatureWriter, KernFeatureWriter, MarkFeatureWriter

import test_features as subs
import test_marks as marks

NAMES = {**subs.LATIN, **{n: None for n in subs.EXTRA}}
MARKS = ["acutecomb", "gravecomb", "acutecomb.small"]
SYNTAX = """
languagesystem DFLT dflt;
languagesystem latn dflt;
languagesystem latn TRK;
languagesystem cyrl dflt;
@left = [A B C];
@right = [V W Y];
anchorDef 120 -20 contourpoint 5 LOW;
anchorDef 150 700 HIGH;
valueRecordDef <1 2 3 4> SHIFT;
valueRecordDef -17 TIGHT;
markClass [acutecomb gravecomb] <anchor 100 500> @TOP;
markClass acutecomb.small <anchor 90 450 contourpoint 3> @TOP;
markClass [x.01 x.02] <anchor 60 -5 <device 11 -1, 12 -1> <device NULL>> @BOTTOM;
lookup UP { pos a <0 50 0 0>; pos [b c] <0 60 0 0>; } UP;
lookup ACUTE { pos base a <anchor HIGH> mark @TOP <anchor LOW> mark @BOTTOM; pos base [b c] <anchor 1 2> mark @TOP; } ACUTE;
feature kern {
    pos A V -80; pos A W <NULL> ; pos A -10 Y -20; position [A] V -99;
    enum pos @left @right -30;
    pos @left @right -40;
    pos @left <1 0 -5 0> [T o] <0 0 6 0>;
    pos [A B C] [a e] <TIGHT>;
    subtable;
    pos [A B] @right <SHIFT>;
    pos [D E] [T o] <0 0 0 0>;
    pos X 12;
    pos [Y Z] <-3 4 -5 6 <device 11 -1> <device NULL> <device 12 1, 13 2> <device NULL>>;
    script latn;
        language TRK exclude_dflt;
        pos A V 5;
} kern;
feature vkrn { pos A V 7; pos B 8; enumerate pos [C D] E 9; valueRecordDef 11 TALL; pos F <TALL>; } vkrn;
feature mark { lookup ACUTE; pos ligature f_f_i <anchor 1 2> mark @TOP <anchor 3 4> mark @BOTTOM ligComponent <anchor NULL> ligComponent <anchor 5 6> mark @TOP; } mark;
feature mkmk { lookupflag UseMarkFilteringSet @TOP; pos mark [acutecomb gravecomb] <anchor 101 720> mark @TOP; } mkmk;
feature curs { lookupflag RightToLeft IgnoreMarks; pos cursive a <anchor 1 2> <anchor 300 4>; pos cursive [b c] <anchor NULL> <anchor LOW>; pos cursive d <anchor 5 6> <anchor NULL>; } curs;
feature dist {
    ignore pos a b' c, d' e;
    pos a [b c]' 10 d;
    pos a [b c]' d 20;
    pos [a b]' <0 9 0 0> c' d' 30 e;
    pos [a b]' 11 c' <0 0 0 0>;
    pos a' lookup UP b' lookup UP lookup ACUTE acutecomb;
    subtable;
    pos a [b c]' 10 e;
    pos e' f;
    lookupflag IgnoreMarks;
    pos f' 12 [acutecomb x.01];
} dist;
feature liga { sub f i by f_i; pos g 5; sub f f by f_f; } liga;
"""


def positions(font):
    """GPOS as plain data. Where several tables cover the same glyphs, the first one counts, as in a shaper."""
    if "GPOS" not in font: return None
    table, order = font["GPOS"].table, font.getGlyphOrder()
    gdef = font["GDEF"].table if "GDEF" in font else None
    sets = gdef.MarkGlyphSetsDef.Coverage if gdef and getattr(gdef, "MarkGlyphSetsDef", None) else []
    attach = gdef.MarkAttachClassDef.classDefs if gdef and gdef.MarkAttachClassDef else {}
    value = lambda v: tuple(getattr(v, n, 0) or 0 for n in ("XPlacement", "YPlacement", "XAdvance", "YAdvance")) if v else (0, 0, 0, 0)
    spot = lambda a: a and (a.XCoordinate, a.YCoordinate)
    lookups = []
    for l in table.LookupList.Lookup:
        kind, found = None, {}
        for s in l.SubTable:
            s = getattr(s, "ExtSubTable", s)
            kind = 8 if s.LookupType == 7 else s.LookupType
            if kind == 1:
                for i, g in enumerate(s.Coverage.glyphs): found.setdefault(g, value(s.Value if s.Format == 1 else s.Value[i]))
            elif kind == 2 and s.Format == 1:
                for g, set_ in zip(s.Coverage.glyphs, s.PairSet):
                    for p in set_.PairValueRecord:
                        if (g, None) not in found: found.setdefault((g, p.SecondGlyph), (value(p.Value1), value(p.Value2), bool(s.ValueFormat2)))
            elif kind == 2:
                columns = [s.ClassDef2.classDefs.get(g, 0) for g in order]
                for g in s.Coverage.glyphs:
                    if (g, None) in found: continue
                    # Nothing gets past the first table with classes that has the first glyph.
                    row = s.Class1Record[s.ClassDef1.classDefs.get(g, 0)].Class2Record
                    cells = [(value(c.Value1), value(c.Value2), bool(s.ValueFormat2)) for c in row]
                    found[g, None] = bool(s.ValueFormat2)
                    for h, c in zip(order, columns):
                        if c: found.setdefault((g, h), cells[c])
            elif kind == 3:
                for g, e in zip(s.Coverage.glyphs, s.EntryExitRecord):
                    if e.EntryAnchor or e.ExitAnchor: found.setdefault(g, (spot(e.EntryAnchor), spot(e.ExitAnchor)))
            elif kind in (4, 5, 6):
                stands, array = (s.Mark1Coverage, s.Mark1Array) if kind == 6 else (s.MarkCoverage, s.MarkArray)
                if kind == 5: places = [(g, len(a.ComponentRecord), i, c.LigatureAnchor) for g, a in zip(s.LigatureCoverage.glyphs, s.LigatureArray.LigatureAttach) for i, c in enumerate(a.ComponentRecord)]
                elif kind == 4: places = [(g, 1, 0, r.BaseAnchor) for g, r in zip(s.BaseCoverage.glyphs, s.BaseArray.BaseRecord)]
                else: places = [(g, 1, 0, r.Mark2Anchor) for g, r in zip(s.Mark2Coverage.glyphs, s.Mark2Array.Mark2Record)]
                for m, record in zip(stands.glyphs, array.MarkRecord):
                    for g, parts, i, anchors in places:
                        if anchors[record.Class]: found.setdefault((m, g, i), (parts, spot(record.MarkAnchor), spot(anchors[record.Class])))
            else:
                for g, rule in subs.context_rules(s, order, "Pos"): found.setdefault(g, []).append(rule)
        seen = sorted(sets[l.MarkFilteringSet].glyphs) if l.LookupFlag & 16 else None
        types = sorted(g for g, c in attach.items() if c == l.LookupFlag >> 8) if l.LookupFlag >> 8 else None
        # A rule whose anchors are all NULL does nothing, with or without a table.
        lookups.append((kind if found else None, l.LookupFlag & 0xFF, seen, types, found))
    return lookups, subs.feature_uses(table)


def random_file(seed):
    r = random.Random(seed)
    glyphs = [g for g in NAMES if g not in MARKS]
    mixed = r.sample(glyphs, len(glyphs))
    pools = [mixed[i:i + 6] for i in range(0, 48, 6)]
    number = lambda: r.choice((0, 5, -5, 10, -20, 37, -250, 1200))
    anchor = lambda none=0: "<anchor NULL>" if r.random() < none else f"<anchor {r.randint(-300, 900)} {r.randint(-400, 1000)}>"
    bracket = lambda l: f"[{' '.join(l)}]"
    out = [f"languagesystem {s};" for s in ["DFLT dflt", "latn dflt", "latn TRK", "latn DEU", "cyrl dflt"][:r.randint(0, 5)]]
    out += [f"markClass acutecomb {anchor()} @M0;", f"markClass [gravecomb] {anchor()} @M1;", f"markClass acutecomb.small {anchor()} @M{r.randint(0, 1)};", "valueRecordDef <3 0 -7 0> NAMED;"]
    lookups = []

    def value(null=0):
        x = r.random()
        if x < null: return "<NULL>"
        if x < .55: return str(number())
        if x < .62: return "<NAMED>"
        if x < .68: return "<0 0 0 0>"
        return f"<{number()} {number()} {number()} {number()}>"

    def some(one=False):
        if not one and r.random() < .6: return bracket(r.choice(pools))
        l = r.sample(glyphs, r.choice((1, 1, 2, 5)))
        return l[0] if len(l) == 1 and r.random() < .7 else bracket(l)

    def context():
        size = lambda: r.choice((0, 0, 1, 1, 2, 3))
        before, after = (" ".join(r.choice((some(), some(), r.choice(MARKS))) for _ in range(size())) for _ in range(2))
        whole = lambda middle: f"{before} {middle} {after};"
        what = r.random()
        if what < .15: return "ignore pos " + ", ".join(f"{before} {some()}' {after}" for _ in range(r.randint(1, 2))) + ";"
        if what < .45 and lookups:
            marked = [some() + "'" + "".join(f" lookup {r.choice(lookups)}" for _ in range(r.choice((0, 1, 1, 2)))) for _ in range(r.randint(1, 3))]
            if not any("lookup" in m for m in marked): marked[0] += f" lookup {lookups[0]}"
            return "pos " + whole(" ".join(marked))
        if what < .55: return f"pos {before} {some()}' {some()} {value()};"
        return "pos " + whole(" ".join(some() + "'" + (" " + value() if i == 0 or r.random() < .6 else "") for i in range(r.randint(1, 3))))

    def rule(used, kind, state):
        if kind == 1:
            old = [g for g in (r.choice(pools) if r.random() < .5 else r.sample([*glyphs, *MARKS], r.randint(1, 4))) if g not in used]
            used.update(old)
            return f"pos {bracket(old) if len(old) != 1 else old[0]} {value(.05)};" if old else ""
        if kind == 2:
            what = r.random()
            if what < .15 and state.get("classes"): state["classes"] = False; return "subtable;"
            form = lambda a, b: r.choice((f"{a} {b} {value()}", f"{a} {value(.1)} {b} {value(.1)}", f"{a} {value()} {b}"))
            if what < .5: return f"pos {form(r.choice(glyphs), r.choice(glyphs))};"
            if what < .65: return f"enum pos {form(some(), some())};"
            state["classes"] = True
            return f"pos {form(bracket(r.choice(pools)), bracket(r.choice(pools)))};" if r.random() < .8 else f"pos {form(some() if r.random() < .5 else bracket([r.choice(glyphs)]), bracket(r.choice(pools)))};"
        if kind == 3: return f"pos cursive {some()} {anchor(.2)} {anchor(.2)};"
        if kind in (4, 6):
            if r.random() < .08 and state.get(kind): return "subtable;"
            state[kind] = True
            on = some() if kind == 4 else r.choice(("acutecomb", "[gravecomb acutecomb.small]", bracket(MARKS)))
            return f"pos {'base' if kind == 4 else 'mark'} {on} " + " ".join(f"{anchor(.1)} mark @M{i}" for i in r.choice(((0,), (1,), (0, 1)))) + ";"
        if kind == 5:
            part = lambda: r.choice(("<anchor NULL>", *(" ".join(f"{anchor()} mark @M{i}" for i in l) for l in ((0,), (1,), (0, 1)))))
            return f"pos ligature {r.choice(('f_i', 'f_f_i', '[f_i f_f c_t]'))} {anchor()} mark @M0 " + " ".join(f"ligComponent {part()}" for _ in range(r.randint(0, 3))) + ";"
        if kind == 8: return context()
        old = r.choice([g for g in glyphs if g not in used] or ["a"])
        used.add(old)
        return f"sub {old} by {r.choice(glyphs)};"

    flag = lambda: r.choice(["lookupflag 0;", "lookupflag IgnoreMarks;", "lookupflag RightToLeft;", "lookupflag IgnoreLigatures IgnoreMarks;", "lookupflag UseMarkFilteringSet [acutecomb];", "lookupflag MarkAttachmentType [gravecomb];"])
    kinds = (1, 1, 2, 2, 2, 3, 4, 5, 6, 8, 8, 8)

    def block(name, indent):
        kind, used, state, lines = r.choice(kinds), set(), {}, []
        if r.random() < .4: lines.append(flag())
        for _ in range(r.randint(1, 6)): lines.append(rule(used, kind, state))
        if any(x.startswith(("pos", "enum", "ignore")) for x in lines): lookups.append(name)
        return f"{indent}lookup {name} {{\n" + "\n".join(f"{indent}  {x}" for x in lines) + f"\n{indent}}} {name};"

    for i in range(r.randint(0, 3)): out.append(block(f"L{i}", ""))
    for i, tag in enumerate(r.sample(["kern", "dist", "mark", "mkmk", "curs", "ss01", "liga", "vkrn"], r.randint(1, 5))):
        lines, used, state, last = [], set(), {}, None
        for j in range(r.randint(1, 10)):
            what = r.random()
            if what < .72:
                kind = r.choice((*kinds, 9)) if last is None or r.random() < .5 else last
                if kind != last: state = {}
                last = kind
                lines.append(rule(used, kind, state))
                continue
            last, state = None, {}
            if what < .8: lines.append(flag())
            elif what < .86 and lookups: lines.append(f"lookup {r.choice(lookups)};")
            elif what < .91: lines.append(block(f"N{i}_{j}", "  "))
            elif what < .96: lines.append(f"script {r.choice(('latn', 'cyrl', 'grek'))};")
            elif any(x.startswith("script") for x in lines): lines.append(f"language {r.choice(('TRK ', 'DEU ', 'SRB '))}{r.choice(('', 'exclude_dflt', 'include_dflt'))};")
        out.append(f"feature {tag} {{\n" + "\n".join(lines) + f"\n}} {tag};")
    return "\n".join(out) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    parser.add_argument("--shape", required=True, type=Path)
    args = parser.parse_args()
    binary, shape = args.ottofont.resolve(), args.shape.resolve()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)

        def run(script, font, fails=None):
            (folder / "s.txt").write_text(script)
            done = subprocess.run([binary, "script", "s.txt", font], cwd=folder, capture_output=True, text=True, timeout=60)
            if fails is None: assert done.returncode == 0, done.stderr
            else: assert done.returncode == 1 and fails in done.stderr, (fails, done.stderr)
            return done.stderr

        def otto(codes, script="Latn", kind="ttf"):
            out = json.loads(subprocess.run([shape, folder / f"made.{kind}", "".join(map(chr, codes)), "--script", script.lower(), "--direction", "rtl" if script == "Arab" else "ltr"],
                capture_output=True, text=True, check=True).stdout)
            return [(g["g"], g["ax"], g["dx"], g["dy"]) for g in out]

        subs.make(folder / "latin.ufo", NAMES, "")
        run("export latin.ttf\n", "latin.ufo")
        fea = folder / "latin.ufo/features.fea"

        def compare(source, kind="ttf"):
            fea.write_text(source)
            note = run(f"export made.{kind}\n", "latin.ufo")
            ours = TTFont(folder / f"made.{kind}", lazy=False)
            ours.save(io.BytesIO())
            theirs = TTFont(folder / "latin.ttf")
            addOpenTypeFeaturesFromString(theirs, source)
            data = io.BytesIO()
            theirs.save(data)
            theirs = TTFont(data, lazy=False)
            assert subs.rules(ours) == subs.rules(theirs), source
            one, two = positions(ours), positions(theirs)
            if one != two:
                left, right = one or ([], {}), two or ([], {})
                print("".join(f"{i:4} {l}\n" for i, l in enumerate(source.split("\n"), 1)))
                for i in range(max(len(left[0]), len(right[0]))):
                    a, b = (x[0][i] if i < len(x[0]) else None for x in (left, right))
                    if a == b: continue
                    if a and b and a[:4] == b[:4] and isinstance(a[4], dict):
                        wrong = [k for k in {**a[4], **b[4]} if a[4].get(k) != b[4].get(k)][:4]
                        print("lookup", i, a[:4], [(k, "ours", a[4].get(k), "feaLib", b[4].get(k)) for k in wrong])
                    else: print("lookup", i, "ours", str(a)[:600], "feaLib", str(b)[:600])
                for key in sorted(left[1].keys() | right[1].keys()):
                    if left[1].get(key) != right[1].get(key): print("feature", key, "ours", left[1].get(key), "feaLib", right[1].get(key))
                raise AssertionError("The rules differ")
            return ours, theirs, note

        for kind in ("ttf", "otf"):
            ours, _, note = compare(SYNTAX, kind)
            assert "without" not in note and "replace" not in note, note
        classes = ours["GDEF"].table.GlyphClassDef.classDefs
        assert classes["a"] == 1 and classes["f_f_i"] == 2 and classes["x.01"] == 3 and ours["OS/2"].usMaxContext == 4, ours["OS/2"].usMaxContext

        fea.write_text("markClass acutecomb <anchor 100 500> @T; lookup UP { pos a <0 50 0 0>; } UP;\n"
            "feature kern { pos A V -80; pos [A B] [V W] -40; } kern; feature mark { pos base [a b] <anchor 150 700> mark @T; } mark;\n"
            "feature dist { pos a' lookup UP acutecomb; pos b [acutecomb]' <7 -30 0 0>; } dist;")
        run("export made.ttf\n", "latin.ufo")
        shaper = marks.load((folder / "made.ttf").read_bytes())
        width = {n: 300 + i for i, n in enumerate(NAMES)}
        at = lambda codes: [g[1:] for g in marks.shaped(shaper, codes, "Latn")]
        assert at([65, 86]) == [(width["A"] - 80, 0, 0), (width["V"], 0, 0)] and at([65, 87])[0][0] == width["A"] - 40 and at([66, 86])[0][0] == width["B"] - 40
        assert at([97, 0x301]) == [(width["a"], 0, 50), (0, 50 - width["a"], 250)] and at([98, 0x301]) == [(width["b"], 0, 0), (0, 57 - width["b"], 170)]
        for codes in ([65, 86], [97, 0x301], [98, 0x301]): assert otto(codes) == marks.shaped(shaper, codes, "Latn")

        run("size 900 600\nsample AV\nsnapshot p1.png\n", "latin.ufo")
        fea.write_text("")
        run("size 900 600\nsample AV\nsnapshot p0.png\n", "latin.ufo")
        assert (folder / "p0.png").read_bytes() != (folder / "p1.png").read_bytes()

        for text, wanted in {
            "\nfeature kern { pos A V; } kern;": "features.fea:2: This rule needs a value",
            "feature kern { pos A; } kern;": "This rule needs a value",
            "feature kern { pos A V 1.5; } kern;": "A whole number between -32768 and 32767 was expected here: 1.5",
            "feature kern { pos A V 40000; } kern;": "A whole number",
            "feature kern { pos A V <1 2 3>; } kern;": "A whole number between -32768 and 32767 was expected here: >",
            "feature kern { pos A V <NONE>; } kern;": "There is no value with this name: NONE",
            "feature kern { pos A B C 5; } kern;": "Mark the glyphs that move with '",
            "feature kern { enum pos A 5; } kern;": "Only pairs can be listed with enum",
            "feature kern { enum pos A' B 5; } kern;": "Only pairs can be listed with enum",
            "feature kern { pos A 5 B' C; } kern;": "Values follow marked glyphs",
            "feature kern { pos A' B' C 5; } kern;": "Values follow marked glyphs",
            "feature kern { pos A' 5 B 5; } kern;": "Values follow marked glyphs",
            "feature kern { pos [] V 5; } kern;": "This rule has an empty glyph class",
            "feature kern { pos A 5; pos A 6; } kern;": "Another rule in this lookup already covers these glyphs",
            "lookup x { pos A 5; pos A V 6; } x;": "must have the same type and flags",
            "lookup x { sub a by b; } x; feature kern { pos a' lookup x b; } kern;": "This rule needs a lookup that moves glyphs: x",
            "lookup x { pos a 5; } x; feature calt { sub a' lookup x b; } calt;": "This rule needs a lookup that replaces glyphs: x",
            "lookup x { pos a 5; } x; feature kern { pos a' lookup x b' 5; } kern;": "A rule can name lookups or values, not both",
            "feature mark { pos base a <anchor 1 2> mark @T; } mark;": "There is no mark class with this name: T",
            "markClass a <anchor 1 2> @T; markClass a <anchor 1 2> @T;": "A glyph is in this mark class twice: T",
            "markClass a <anchor NULL> @T;": "A mark needs an anchor",
            "markClass a <anchor WHERE> @T;": "There is no anchor with this name: WHERE",
            "markClass x <anchor 1 2> @T; markClass x <anchor 1 2> @U; feature mark { pos base a <anchor 1 2> mark @T <anchor 1 2> mark @U; } mark;": "A mark is in two mark classes of one lookup",
            "feature mark { pos base a; } mark;": "This rule needs an anchor and a mark class",
            "feature curs { pos cursive a <anchor 1 2>; } curs;": "An anchor was expected here",
            "feature calt { ignore a' b; } calt;": "What to ignore must follow",
        }.items():
            fea.write_text(text)
            run("export bad.ttf\n", "latin.ufo", fails=wanted)
        fea.write_text("feature kern {\n pos A V (wght=400:10 wght=700:20);\n pos A W 5;\n} kern;")
        note = run("export made.ttf\n", "latin.ufo")
        assert "without 1 statement" in note and "line 2" in note and positions(TTFont(folder / "made.ttf"))[0][0][4] == {("A", "W"): ((0, 0, 5, 0), (0, 0, 0, 0), False)}, note

        base = {"a": [("top", (150, 520))], "beh": [("top", (200, 400))], "acute": [("_top", (90, 480)), ("top", (95, 650))], "grave": [("_top", (80, 481))], "fatha": [("_top", (50, 460))]}
        kerning = {("a", "V"): -50, ("beh", "alef"): -30}
        systems = "languagesystem DFLT dflt;\nlanguagesystem latn dflt;\nlanguagesystem latn TRK;\n"

        def both(rules, anchors=base, kern=kerning):
            marks.make(folder / "f.ufo", anchors, fea=rules, kerning=kern)
            note = run("export made.ttf\n", "f.ufo")
            return marks.load((folder / "made.ttf").read_bytes()), note

        shaper, note = both(systems + "feature kern { pos a V -7; } kern;")
        assert "features.fea has its own rules for kern, which replace the font’s kerning" in note, note
        for language in (None, "tr", "de"):
            assert marks.shaped(shaper, [97, 86], "Latn", language)[0][1] == 310 - 7
            assert marks.shaped(shaper, [97, 0x301], "Latn", language)[1][3] == 40, language
        assert marks.shaped(shaper, [0x628, 0x64E], "Arab")[0][3] == -60 and otto([0x628, 0x64E], "Arab") == marks.shaped(shaper, [0x628, 0x64E], "Arab")
        # Rules for all scripts also reach Arabic, which gets a list of its own for its kerning.
        shaper, note = both("feature dist { pos beh <0 33 0 0>; } dist;")
        assert "replace" not in note and marks.shaped(shaper, [0x628, 0x627], "Arab")[1][3] == 33
        shaper, note = both("feature dist { pos a [acute]' <0 -25 0 0>; } dist;")
        assert marks.shaped(shaper, [97, 0x301], "Latn")[1][3] == 40 - 25
        for rules, height in (("# Automatic Code\n pos base a <anchor 1 0> mark @T;", -480), ("pos base a <anchor 1 0> mark @T;\n # Automatic Code Start", 40), ("pos base a <anchor 1 0> mark @T;", -480)):
            shaper, note = both(f"markClass [acute] <anchor 90 480> @T;\nfeature mark {{\n {rules}\n}} mark;")
            assert marks.shaped(shaper, [97, 0x301], "Latn")[1][3] == height and ("anchors" in note) == ("Automatic" not in rules), (rules, note)
        marks.make(folder / "f.ufo", base, fea="feature kern { pos a V -7; } kern;", kerning=kerning)
        run("size 900 600\nsample aV\nsnapshot n1.png\nwidth a 400\nsnapshot n2.png\n", "f.ufo")

        # ufo2ft skips accents when kerning and assigns only kerning to scripts the file omits.
        logging.getLogger("ufo2ft").setLevel(logging.ERROR)
        combined = 0
        for seed in range(60):
            r = random.Random(seed)
            anchors = {g: [a for a in l if not a[0].startswith(("entry", "exit"))] for g, l in marks.random_anchors(r).items()}
            letters = list(marks.LETTERS)
            pairs = lambda: "".join(f"pos {a} {b} {r.randint(-90, 90)}; " for a, b in {(r.choice(letters), r.choice(letters)) for _ in range(6)})
            base_rules = "".join(f"pos base {g} <anchor {r.randint(0, 500)} {r.randint(0, 800)}> mark @OWN; " for g in r.sample(letters, 4))
            parts = [systems + "languagesystem arab dflt;\nlanguagesystem arab URD;\n", marks.FEA.split("feature", 1)[1].join(("feature", "")) if r.random() < .5 else "", "markClass [acute fatha] <anchor 50 60> @OWN;\n"]
            if r.random() < .5: parts.append(f"feature kern {{ {pairs()} }} kern;\n")
            if r.random() < .5: parts.append(f"feature mark {{\n{r.choice(('', '# Automatic Code' + chr(10)))}{base_rules}{r.choice(('', chr(10) + '# Automatic Code'))}\n}} mark;\n")
            if r.random() < .4: parts.append("feature dist { pos [a b beh] <3 0 11 0>; pos a [b f]' 21 c; } dist;\n")
            font = marks.make(folder / "f.ufo", anchors, fea="".join(parts), kerning={(r.choice(letters[:6]), r.choice(letters[:6])): r.randint(-90, 90) for _ in range(5)} if r.random() < .7 else None)
            run("export made.ttf\n", "f.ufo")
            mine = TTFont(folder / "made.ttf")
            theirs = ufo2ft.compileTTF(font, removeOverlaps=False, featureWriters=[KernFeatureWriter(ignoreMarks=False), MarkFeatureWriter, GdefFeatureWriter, CursFeatureWriter])
            theirs["GDEF"] = mine["GDEF"] if "GDEF" in mine else theirs["GDEF"]
            data = io.BytesIO()
            theirs.save(data)
            one, two = marks.load((folder / "made.ttf").read_bytes()), marks.load(data.getvalue())
            for i in range(15):
                codes, script = marks.line(r)
                got, wanted = marks.shaped(one, codes, script), marks.shaped(two, codes, script)
                assert got == wanted, (seed, "".join(parts), codes, script, got, wanted)
                if i < 2: assert otto(codes, script) == got, (seed, codes)
                combined += 1

        texts = skipped = 0
        for seed in range(300):
            source = random_file(seed)
            try: ours, theirs, _ = compare(source)
            except FeatureLibError as e:
                # Some tables that end up empty are too much for feaLib.
                assert "'NoneType' object" in str(e), (seed, source)
                skipped += 1
                continue
            if "GPOS" not in ours: continue
            theirs["GDEF"] = ours["GDEF"]
            out = io.BytesIO()
            theirs.save(out)
            shapers = [marks.load((folder / "made.ttf").read_bytes()), marks.load(out.getvalue())]
            r = random.Random(seed)
            codes = [*NAMES.values()]
            line = lambda n: [r.choice((0x301, 0x300)) if r.random() < .2 else r.choice([c for c in codes if c]) for _ in range(n)]
            for _ in range(10):
                text, script, language = line(40), r.choice(("Latn", "Cyrl", "Grek")), r.choice((None, "tr", "de", "sr"))
                on = {"ss01": True}
                one, two = (subs.shaped(s, text, script, language, on) for s in shapers)
                assert one == two, (seed, source, text)
                texts += 1
            text = line(30)
            assert otto(text) == marks.shaped(shapers[0], text, "Latn"), (seed, source, text)

        assert skipped < 15, skipped

        r = random.Random(5)
        for i in range(120):
            source = SYNTAX if i % 2 else random_file(i)
            at = r.randrange(len(source))
            fea.write_text(source[:at] + r.choice(["", ";", "}", "<", ">", "[", "@", "(", "'", "5", "pos"]) + source[at + r.choice((0, 1, 9, 10 ** 6)):])
            (folder / "s.txt").write_text("export x.ttf\n")
            done = subprocess.run([binary, "script", "s.txt", "latin.ufo"], cwd=folder, capture_output=True, timeout=30)
            assert done.returncode in (0, 1), fea.read_text()
    print(f"positions of {302 - skipped} feature files equal those of feaLib, and {texts} lines shape alike. {combined} lines with kerning and anchors too equal ufo2ft")


if __name__ == "__main__":
    main()
