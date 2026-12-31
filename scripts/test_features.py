"""Compile feature files with OttoFont and with feaLib of fontTools, and compare the rules and the shaped text.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 --with uharfbuzz==0.57.0 \\
    python scripts/test_features.py --ottofont build/release/ottofont --shape build/release/ottoshape
"""
import argparse
import io
import json
import random
import subprocess
import tempfile
from pathlib import Path

import uharfbuzz as hb
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.ttLib import TTFont
from ufoLib2 import Font

LATIN = {**{chr(c): c for c in [*range(65, 91), *range(97, 123)]}, "zero": 48, "one": 49, "two": 50, "acutecomb": 0x301, "gravecomb": 0x300}
ARABIC = {"alef-ar": 0x627, "beh-ar": 0x628, "meem-ar": 0x645, "lam-ar": 0x644, "dal-ar": 0x62F, "fatha-ar": 0x64E, "shadda-ar": 0x651}
FORMS = ["beh-ar.init", "beh-ar.medi", "beh-ar.fina", "meem-ar.init", "meem-ar.medi", "meem-ar.fina", "lam-ar.init", "lam-ar.medi", "lam-ar.fina",
         "alef-ar.fina", "dal-ar.fina", "lam_alef-ar", "lam_alef-ar.fina", "shadda_fatha-ar"]
EXTRA = ["f_i", "f_f", "f_f_i", "A.sc", "B.sc", "C.sc", "D.sc", "a.alt", "a.alt2", "a.alt3", "one.alt", "x.01", "x.02", "x.03", "x.11", "c_t", "acutecomb.small"]

ARABIC_FEA = """
languagesystem DFLT dflt;
languagesystem arab dflt;
languagesystem arab URD;
@medial = [beh-ar.medi meem-ar.medi lam-ar.medi];
feature init { sub [beh-ar meem-ar lam-ar] by [beh-ar.init meem-ar.init lam-ar.init]; } init;
feature medi { sub [beh-ar meem-ar lam-ar] by @medial; } medi;
feature fina {
    sub beh-ar by beh-ar.fina; sub meem-ar by meem-ar.fina;
    sub lam-ar by lam-ar.fina; sub alef-ar by alef-ar.fina;
    sub dal-ar by dal-ar.fina;
} fina;
feature rlig {
    lookupflag IgnoreMarks;
    sub lam-ar.init alef-ar.fina by lam_alef-ar;
    sub lam-ar.medi alef-ar.fina by lam_alef-ar.fina;
} rlig;
feature ccmp { sub shadda-ar fatha-ar by shadda_fatha-ar; } ccmp;
"""
SYNTAX = """
# A comment with { braces ; and "quotes
languagesystem DFLT dflt;
languagesystem latn dflt;
languagesystem latn TRK ;
languagesystem cyrl dflt;
@caps = [A-D];
@small = [A.sc-D.sc];
@both = [@caps a - c \\d x.01-x.03 one];
@copy = @both;
markClass [acutecomb gravecomb] <anchor 100 500> @TOP;
anchorDef 120 -20 contourpoint 5 HIGH;
lookup SMALL useExtension { sub @caps by @small; } SMALL;
lookup unused { sub X by Y; } unused;
feature c2sc { lookup SMALL; } c2sc;
feature smcp { lookup SMALL; sub [a b] by [A.sc B.sc]; sub c by C.sc; } smcp;
feature liga {
    sub f f i by f_f_i;
    sub f i by f_i;
    substitute f f by f_f;
    script latn;
        sub c t by c_t;
        language TRK exclude_dflt;
        sub f f by f_f;
    script cyrl;
        language SRB;
        sub a by a.alt;
        language MKD exclude_dflt required;
        sub a by a.alt2;
} liga;
feature salt { sub a from [a.alt a.alt2 a.alt3]; sub one from [one.alt]; } salt;
feature ccmp {
    sub f_f_i by f f i; sub [f_i f_f] by f [i f]; sub zero by NULL;
    sub x.11 by x.01;
} ccmp;
feature ss01 {
    featureNames { name "Other; forms }"; name 3 1 0x411 "x"; };
    lookupflag 2; sub @copy by one.alt;
    lookupflag IgnoreMarks IgnoreLigatures; sub A by B;
    lookupflag UseMarkFilteringSet [acutecomb]; sub B C by D;
    lookupflag UseMarkFilteringSet @TOP; sub B B by D;
    lookupflag MarkAttachmentType [acutecomb] RightToLeft; sub B D by A;
    lookupflag MarkAttachmentType [gravecomb]; sub C D by A;
    lookupflag 0;
    @inner = [y z];
    lookup nested { sub @inner by [z y]; } nested;
    sub q by r;
    lookup unused;
} ss01;
feature mixed { sub m by n; sub n by o p; sub o p by q; sub r by s; } mixed;
""".replace("feature mixed", "feature mixd").replace("} mixed", "} mixd")


def make(path, names, fea):
    font = Font()
    font.info.unitsPerEm = 1000
    font.info.familyName, font.info.styleName = "Rules", "Regular"
    for i, (name, code) in enumerate(names.items()):
        g = font.newGlyph(name)
        g.width = 300 + i
        g.unicodes = [code] if code else []
        pen = g.getPen()
        pen.moveTo((50, 0)); pen.lineTo((250, 0)); pen.lineTo((250, 400 + i)); pen.closePath()
    font.features.text = fea
    font.save(path)


def context_rules(s, order, table="Sub"):
    sets = lambda list_: tuple(frozenset(c.glyphs) for c in list_)
    actions = lambda r: tuple((x.SequenceIndex, x.LookupListIndex) for x in getattr(r, "SubstLookupRecord" if table == "Sub" else "PosLookupRecord"))
    back = s.LookupType != (5 if table == "Sub" else 7)
    get = lambda x, name: getattr(x, ("Chain" if back else "") + table + name)
    if s.LookupType == 8 and table == "Sub":
        for g, to in zip(s.Coverage.glyphs, s.Substitute): yield g, (sets(s.BacktrackCoverage), sets(s.LookAheadCoverage), to)
    elif s.Format == 3:
        input_ = sets(s.InputCoverage if back else s.Coverage)
        for g in input_[0]: yield g, (sets(s.BacktrackCoverage) if back else (), input_[1:], sets(s.LookAheadCoverage) if back else (), actions(s))
    elif s.Format == 1:
        one = lambda names: tuple(frozenset([n]) for n in names)
        for g, set_ in zip(s.Coverage.glyphs, get(s, "RuleSet")):
            for r in get(set_, "Rule"): yield g, (one(r.Backtrack) if back else (), one(r.Input), one(r.LookAhead) if back else (), actions(r))
    else:
        def kinds(table):
            all_ = {}
            for g in order: all_.setdefault(table.classDefs.get(g, 0) if table else 0, set()).add(g)
            return {k: frozenset(v) for k, v in all_.items()}
        before, inside, after = (kinds(s.BacktrackClassDef), kinds(s.InputClassDef), kinds(s.LookAheadClassDef)) if back else ({}, kinds(s.ClassDef), {})
        numbers = (s.InputClassDef if back else s.ClassDef).classDefs
        groups = get(s, "ClassSet")
        for g in s.Coverage.glyphs:
            n = numbers.get(g, 0)
            if n >= len(groups) or not groups[n]: continue
            for r in get(groups[n], "ClassRule"):
                yield g, (tuple(before[c] for c in r.Backtrack) if back else (), tuple(inside[c] for c in (r.Input if back else r.Class)), tuple(after[c] for c in r.LookAhead) if back else (), actions(r))


def feature_uses(table):
    uses = {}
    records = table.FeatureList.FeatureRecord
    assert [r.FeatureTag for r in records] == sorted(r.FeatureTag for r in records)
    assert [r.ScriptTag for r in table.ScriptList.ScriptRecord] == sorted(r.ScriptTag for r in table.ScriptList.ScriptRecord)
    for script in table.ScriptList.ScriptRecord:
        systems = [(r.LangSysTag, r.LangSys) for r in script.Script.LangSysRecord]
        assert systems == sorted(systems, key=lambda x: x[0])
        if script.Script.DefaultLangSys: systems.append(("dflt", script.Script.DefaultLangSys))
        for language, system in systems:
            for index in system.FeatureIndex: uses[script.ScriptTag, language, records[index].FeatureTag] = sorted(records[index].Feature.LookupListIndex), False
            if system.ReqFeatureIndex != 0xFFFF:
                r = records[system.ReqFeatureIndex]
                uses[script.ScriptTag, language, r.FeatureTag] = sorted(r.Feature.LookupListIndex), True
    return uses


def rules(font):
    if "GSUB" not in font: return None
    table = font["GSUB"].table
    sets = font["GDEF"].table.MarkGlyphSetsDef.Coverage if "GDEF" in font and getattr(font["GDEF"].table, "MarkGlyphSetsDef", None) else []
    lookups = []
    attach = {}
    if "GDEF" in font and font["GDEF"].table.MarkAttachClassDef: attach = font["GDEF"].table.MarkAttachClassDef.classDefs
    for l in table.LookupList.Lookup:
        kind, found = None, {}
        for s in l.SubTable:
            if s.LookupType == 7: s = s.ExtSubTable
            kind = s.LookupType
            if kind in (5, 6, 8):
                # Of these, any number may start with the same glyph, and the first that fits wins.
                kind = 6 if kind == 5 else kind
                for g, rule in context_rules(s, font.getGlyphOrder()): found.setdefault(g, []).append(rule)
                continue
            if kind in (1, 2): new = s.mapping
            elif kind == 3: new = s.alternates
            else: new = {(first, *lig.Component): lig.LigGlyph for first, ligs in s.ligatures.items() for lig in ligs}
            # Longer ligatures must come before shorter ones with the same start.
            if kind == 4:
                for ligs in s.ligatures.values(): assert [len(x.Component) for x in ligs] == sorted((len(x.Component) for x in ligs), reverse=True)
            assert not found.keys() & new.keys()
            found.update({k: list(v) if isinstance(v, (list, tuple)) else v for k, v in new.items()})
        marks = sorted(sets[l.MarkFilteringSet].glyphs) if l.LookupFlag & 16 else None
        seen = sorted(g for g, c in attach.items() if c == l.LookupFlag >> 8) if l.LookupFlag >> 8 else None
        lookups.append((kind, l.LookupFlag & 0xFF, marks, seen, found))
    return lookups, feature_uses(table)


def shaped(shaper, codes, script, language=None, features=None):
    buffer = hb.Buffer()
    buffer.add_codepoints(codes)
    buffer.script = script
    buffer.direction = "rtl" if script == "Arab" else "ltr"
    if language: buffer.language = language
    hb.shape(shaper, buffer, features or {})
    return [(i.codepoint, i.cluster, p.x_advance, p.x_offset, p.y_offset) for i, p in zip(buffer.glyph_infos, buffer.glyph_positions)]


def random_features(seed):
    r = random.Random(seed)
    glyphs = [*LATIN, *EXTRA]
    systems = ["DFLT dflt", "latn dflt", "latn TRK", "latn DEU", "cyrl dflt"][:r.randint(0, 5)]
    out = [f"languagesystem {s};" for s in systems]
    lookups = []

    def some():
        list_ = r.choice(pools) if r.random() < .6 else r.sample(glyphs, r.choice((1, 1, 2, 5)))
        return list_[0] if len(list_) == 1 else f"[{' '.join(list_)}]"

    def context(kind):
        size = lambda: r.choice((0, 0, 1, 1, 2, 3))
        before, after = (" ".join(some() for _ in range(size())) for _ in range(2))
        whole = lambda middle: f"{before} {middle} {after}"
        if kind == 6:
            old = r.sample(glyphs, r.randint(1, 4))
            new = r.sample(glyphs, r.choice((1, len(old))))
            return f"rsub {whole(chr(91) + ' '.join(old) + chr(93) + chr(39))} by [{' '.join(new)}];"
        what = r.random()
        if what < .15: return "ignore sub " + ", ".join(whole(" ".join(some() + "'" for _ in range(r.randint(1, 2)))) for _ in range(r.randint(1, 2))) + ";"
        if what < .4 and lookups:
            marked = [some() + "'" + "".join(f" lookup {r.choice(lookups)}" for _ in range(r.choice((0, 1, 1, 2)))) for _ in range(r.randint(1, 3))]
            if not any("lookup" in m for m in marked): marked[0] += f" lookup {lookups[0]}"
            return f"sub {whole(' '.join(marked))};"
        if what < .7:
            old = r.sample(glyphs, r.randint(1, 4))
            new = r.sample(glyphs, r.choice((1, len(old))))
            return f"sub {whole('[' + ' '.join(old) + ']' + chr(39))} by [{' '.join(new)}];"
        if what < .8: return f"sub {whole(r.choice(glyphs) + chr(39))} by {' '.join(r.choice(glyphs) for _ in range(r.randint(2, 3)))};"
        if what < .85: return f"sub {whole(r.choice(glyphs) + chr(39))} by NULL;"
        # Without neighbors this is an ordinary rule, in feaLib too.
        if what < .9 and (before or after): return f"sub {whole(r.choice(glyphs) + chr(39))} from [{' '.join(r.sample(glyphs, 2))}];"
        return f"sub {whole(' '.join(some() + chr(39) for _ in range(r.randint(2, 3))))} by {r.choice(glyphs)};"

    mixed = r.sample(glyphs, len(glyphs))
    pools = [mixed[i:i + 6] for i in range(0, 48, 6)]

    def rule(used, kind):
        if kind >= 5: return context(kind)
        pick = lambda: r.choice(glyphs)
        for _ in range(20):
            if kind == 1:
                size = r.randint(1, 4)
                old, new = r.sample(glyphs, size), r.sample(glyphs, size)
                keys = {(g,) for g in old}
                line = f"sub [{' '.join(old)}] by [{' '.join(new)}];" if size > 1 else f"sub {old[0]} by {new[0]};"
            elif kind == 2:
                g = pick()
                keys, line = {(g,)}, f"sub {g} by {' '.join(pick() for _ in range(r.randint(2, 4)))};"
            elif kind == 3:
                g = pick()
                keys, line = {(g,)}, f"sub {g} from [{' '.join(r.sample(glyphs, r.randint(1, 4)))}];"
            else:
                parts = [r.sample(glyphs, r.choice((1, 1, 2, 3))) for _ in range(r.randint(2, 4))]
                keys = {()}
                for p in parts: keys = {(*k, g) for k in keys for g in p}
                line = "sub " + " ".join(f"[{' '.join(p)}]" if len(p) > 1 else p[0] for p in parts) + f" by {pick()};"
            if not keys & used:
                used |= keys
                return line
        return ""

    def flag():
        return r.choice(["lookupflag 0;", "lookupflag IgnoreMarks;", "lookupflag IgnoreLigatures IgnoreMarks;", "lookupflag UseMarkFilteringSet [acutecomb];", "lookupflag UseMarkFilteringSet [gravecomb acutecomb];"])

    def block(name, indent):
        kind, used, lines = r.choice((1, 2, 3, 4, 5, 5, 6)), set(), []
        if r.random() < .5: lines.append(flag())
        for _ in range(r.randint(1, 5)): lines.append(rule(used, kind if r.random() < .8 or kind in (3, 5, 6) else 1))
        lookups.append(name)
        return f"{indent}lookup {name} {{\n" + "\n".join(f"{indent}  {x}" for x in lines) + f"\n{indent}}} {name};"

    for i in range(r.randint(0, 3)): out.append(block(f"L{i}", ""))
    for i, tag in enumerate(r.sample(["liga", "smcp", "ss01", "ss02", "calt", "locl", "ccmp"], r.randint(1, 5))):
        lines, used = [], set()
        for j in range(r.randint(1, 9)):
            what = r.random()
            if what < .6: lines.append(rule(used, r.choice((1, 1, 2, 3, 4, 5, 5, 5, 6))))
            elif what < .7: lines.append(flag())
            elif what < .8 and lookups: lines.append(f"lookup {r.choice(lookups)};")
            elif what < .87: lines.append(block(f"N{i}_{j}", "  "))
            elif what < .94:
                lines.append(f"script {r.choice(('latn', 'cyrl', 'grek'))};")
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

        def run(script, font=None, fails=None):
            (folder / "s.txt").write_text(script)
            done = subprocess.run([binary, "script", "s.txt", *([font] if font else [])], cwd=folder, capture_output=True, text=True, timeout=60)
            if fails is None: assert done.returncode == 0, done.stderr
            else: assert done.returncode == 1 and fails in done.stderr, (fails, done.stderr)
            return done.stderr

        names = {**LATIN, **{n: None for n in EXTRA}}
        arabic = {**ARABIC, **{n: None for n in FORMS}}
        for n, set_ in (("latin", names), ("arabic", arabic)):
            make(folder / f"{n}.ufo", set_, "")
            run(f"export {n}.ttf\n", f"{n}.ufo")
            assert "GSUB" not in TTFont(folder / f"{n}.ttf")

        def compare(base, fea, kind="ttf"):
            (folder / f"{base}.ufo/features.fea").write_text(fea)
            note = run(f"export made.{kind}\n", f"{base}.ufo")
            ours = TTFont(folder / f"made.{kind}", lazy=False)
            ours.save(io.BytesIO())
            theirs = TTFont(folder / f"{base}.ttf")
            addOpenTypeFeaturesFromString(theirs, fea)
            data = io.BytesIO()
            theirs.save(data)
            theirs = TTFont(data, lazy=False)
            one, two = rules(ours), rules(theirs)
            if one != two:
                left, right = one or ([], {}), two or ([], {})
                print("".join(f"{i:4} {l}\n" for i, l in enumerate(fea.split("\n"), 1)))
                for i in range(max(len(left[0]), len(right[0]))):
                    a, b = (x[0][i] if i < len(x[0]) else None for x in (left, right))
                    if a != b: print("lookup", i, "ours", a, "feaLib", b)
                for key in sorted(left[1].keys() | right[1].keys()):
                    if left[1].get(key) != right[1].get(key): print("feature", key, "ours", left[1].get(key), "feaLib", right[1].get(key))
                raise AssertionError("The rules differ")
            return ours, theirs, data.getvalue(), note

        ours, _, _, note = compare("latin", SYNTAX)
        assert "1 statement of features.fea" in note, note
        compare("latin", SYNTAX, "otf")
        shaper = hb.Font(hb.Face(hb.Blob.from_file_path(str(folder / "made.otf"))))
        glyph = lambda codes, script="Latn", language=None, **features: [TTFont(folder / "made.otf").getGlyphName(g[0]) for g in shaped(shaper, [ord(c) for c in codes], script, language, features)]
        assert glyph("ffi", ccmp=False) == ["f_f_i"] and glyph("ct", language="tr") == ["c", "t"] and glyph("ct") == ["c_t"]
        assert glyph("a", "Cyrl", "mk") == ["a.alt2"] and glyph("a", salt=2) == ["a.alt2"] and glyph("A0B") == ["A", "B"]

        for kind in ("ttf", "otf"):
            ours, theirs, _, note = compare("arabic", ARABIC_FEA, kind)
            assert "without" not in note
            assert ours["GDEF"].table.GlyphClassDef.classDefs["fatha-ar"] == 3 and ours["GDEF"].table.GlyphClassDef.classDefs["shadda_fatha-ar"] == 2
            path = folder / f"made.{kind}"
            shaper = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
            order = ours.getGlyphOrder()
            word = [ARABIC[n] for n in ("beh-ar", "fatha-ar", "lam-ar", "fatha-ar", "alef-ar", "dal-ar")]
            assert [order[g[0]] for g in shaped(shaper, word, "Arab")][::-1] == ["beh-ar.init", "fatha-ar", "lam_alef-ar.fina", "fatha-ar", "dal-ar"]
            r = random.Random(1)
            for _ in range(60):
                line = [r.choice(list(ARABIC.values())) for _ in range(r.randint(1, 30))]
                out = json.loads(subprocess.run([shape, path, "".join(map(chr, line)), "--script", "arab", "--direction", "rtl"], capture_output=True, text=True, check=True).stdout)
                # Marks stand over their letters by shape, since the font has no positions for them.
                ours = [(g["g"], g["ax"], g["dx"], g["dy"]) for g in out]
                assert ours == [(g[0], *g[2:]) for g in shaped(shaper, line, "Arab")], (line, ours, shaped(shaper, line, "Arab"))

        lines = "size 900 600\nsample \u0628\u0645\u062f\nsnapshot {}.png\n"
        run(lines.format("joined"), "arabic.ufo")
        (folder / "arabic.ufo/features.fea").write_text(ARABIC_FEA.replace("sub dal-ar by", "sub dall by"))
        run(lines.format("broken"), "arabic.ufo")
        (folder / "arabic.ufo/features.fea").unlink()
        run(lines.format("plain"), "arabic.ufo")
        pictures = {n: (folder / f"{n}.png").read_bytes() for n in ("joined", "broken", "plain")}
        assert len(set(pictures.values())) == 3

        font = Font.open(folder / "latin.ufo")
        font.features.text = "feature liga { sub f i by f_i; } liga;"
        compare("latin", font.features.text)
        inferred = TTFont(folder / "made.ttf")["GDEF"].table.GlyphClassDef.classDefs
        assert inferred["acutecomb"] == inferred["acutecomb.small"] == 3 and inferred["f_i"] == 2 and inferred["a.alt"] == 1
        font.lib["public.openTypeCategories"] = {"a": "mark", "f_i": "base"}
        font.save(folder / "own.ufo")
        run("export own.ttf\n", "own.ufo")
        assert TTFont(folder / "own.ttf")["GDEF"].table.GlyphClassDef.classDefs == {"a": 3, "f_i": 1}

        (folder / "shared").mkdir()
        (folder / "shared/b.fea").write_text("sub f i by f_i;\n")
        (folder / "shared/a.fea").write_text("feature liga {\ninclude(shared/b.fea);\n} liga;")
        fea = folder / "latin.ufo/features.fea"
        fea.write_text("include(shared/a.fea)\n")
        run("export inc.ttf\n", "latin.ufo")
        assert rules(TTFont(folder / "inc.ttf"))[0] == [(4, 0, None, None, {("f", "i"): "f_i"})]
        fea.write_text("feature liga { sub f i by f_i; } liga;")
        run("append-line-to latin.ufo/features.fea\nexport inc.ttf\nsave\n", "latin.ufo")
        assert fea.read_text().endswith("liga;\n")

        (folder / "one.fea").write_text("include(part.fea);")
        for n, new in (("p1", "f_i"), ("p2", "A.sc")): (folder / f"{n}.fea").write_text(f"feature liga {{ sub f i by {new}; }} liga;")
        fea.write_text("")
        (folder / "part.fea").write_text("")
        run("size 900 600\nsample fi\nsnapshot r0.png\ncopy-file one.fea latin.ufo/features.fea\ncopy-file p1.fea part.fea\nreload\nsnapshot r1.png\n"
            "export r1.ttf\ncopy-file p2.fea part.fea\nreload\nsnapshot r2.png\nexport r2.ttf\ncopy-file p1.fea part.fea\nexport r3.ttf\n", "latin.ufo")
        assert [rules(TTFont(folder / f"r{i}.ttf"))[0][0][4]["f", "i"] for i in (1, 2, 3)] == ["f_i", "A.sc", "f_i"]
        assert len({(folder / f"r{i}.png").read_bytes() for i in range(3)}) == 3

        # Rules are kept between redraws, but not once a glyph has another name.
        fea.write_text("feature liga { sub f i by f_i; } liga;")
        run("size 900 600\nsample fi\nopen b\nsnapshot k0.png\nwidth a 700\nsnapshot k1.png\nrename f_i fi_new\nsnapshot k2.png\nrename fi_new f_i\nsnapshot k3.png\n", "latin.ufo")
        kept = [(folder / f"k{i}.png").read_bytes() for i in range(4)]
        assert kept[0] == kept[1] == kept[3] != kept[2]

        for text, wanted in {
            "\n\nfeature liga { sub f nope by f_i; } liga;": "features.fea:3: The font has no glyph with this name: nope",
            "feature liga {\n sub @x by a;\n} liga;": "features.fea:2: There is no glyph class with this name: x",
            "feature liga { sub f by a;": "features.fea:1: A closing brace is missing",
            "feature liga { sub f by a; } salt;": "features.fea:1: The name after the closing brace",
            "feature liga { sub f by a; sub f by b; } liga;": "Another rule in this lookup already covers these glyphs",
            "feature liga { sub [a b] by [c d e]; } liga;": "The classes in this rule differ in size",
            "feature liga { sub a b by c d; } liga;": "Several glyphs can only become a single one",
            "feature liga { sub a by b } liga;": "features.fea:1: ",
            "feature liga { lookup none; } liga;": "There is no lookup with this name: none",
            "lookup x { sub a by b; sub a b by c; sub a by b c; } x;": "must have the same type and flags",
            "feature liga { sub [a-9] by c; } liga;": "features.fea:1: ",
            "feature liga { sub [D-A] by c; } liga;": "The ends of a range",
            "include(missing.fea);": "features.fea:1: The included file could not be read: missing.fea",
            "include(latin.ufo/features.fea);": "Too many files include each other",
            "feature liga { sub \\12 by a; } liga;": "Glyphs must be given by name",
            "feature calt { sub a' b c' by a; } calt;": "The marked glyphs of a rule must stand together",
            "feature calt { sub a lookup x b'; } calt;": "Only a glyph marked with ' can use a lookup",
            "feature calt { sub a' lookup x b; } calt;": "There is no lookup with this name: x",
            "lookup x { sub a' lookup x b; } x;": "There is no lookup with this name: x",
            "lookup y { sub a by b; } y; feature calt { sub a' lookup y b by c; } calt;": "A rule can name lookups or a replacement, not both",
            "feature calt { sub a' b; } calt;": "A substitution needs",
            "feature calt { ignore sub a b; } calt;": "Mark the glyphs to ignore",
            "feature calt { rsub a' b' by c; } calt;": "A rule from the end replaces one glyph by another",
            "feature calt { sub " + "a " * 65 + "b' by c; } calt;": "no more than 64 glyphs",
            "wrong things;": "features.fea:1: This statement is not known: wrong",
            'table name { nameid 9 "open': "no closing quote",
        }.items():
            fea.write_text(text)
            run("export bad.ttf\n", "latin.ufo", fails=wanted)

        fea.write_text("feature calt {\n sub c by d;\n ignore pos a b';\n} calt;\nfeature kern { pos A B -20; enum pos [A B] C 3; } kern;\ntable OS/2 { Panose 1 2; } OS/2;\n")
        note = run("export some.ttf\n", "latin.ufo")
        assert "Exported without 1 statement of features.fea" in note and "line 6" in note, note
        assert rules(TTFont(folder / "some.ttf"))[0] == [(1, 0, None, None, {"c": "d"})]

        texts = 0
        for seed in range(250):
            source = random_features(seed)
            ours, theirs, data, _ = compare("latin", source)
            if "GSUB" not in ours: continue
            # The same definitions for both, since feaLib infers fewer of them.
            theirs["GDEF"] = ours["GDEF"]
            out = io.BytesIO()
            theirs.save(out)
            shapers = [hb.Font(hb.Face(hb.Blob((folder / "made.ttf").read_bytes()))), hb.Font(hb.Face(hb.Blob(out.getvalue())))]
            r = random.Random(seed)
            for _ in range(12):
                line = [r.choice(list(LATIN.values())) for _ in range(40)]
                script, language = r.choice(("Latn", "Cyrl", "Grek")), r.choice((None, "tr", "de", "sr"))
                on = {f: True for f in ("smcp", "ss01", "ss02") if r.random() < .5}
                one, two = (shaped(s, line, script, language, on) for s in shapers)
                assert one == two, (source, line)
                texts += 1
            line = [r.choice(list(LATIN.values())) for _ in range(40)]
            out = json.loads(subprocess.run([shape, folder / "made.ttf", "".join(map(chr, line)), "--script", "latn"], capture_output=True, text=True, check=True).stdout)
            assert [g["g"] for g in out] == [g[0] for g in shaped(shapers[0], line, "Latn")], (seed, source, line)
        r = random.Random(5)
        for i in range(120):
            source = SYNTAX if i % 2 else random_features(i)
            at = r.randrange(len(source))
            fea.write_text(source[:at] + r.choice(["", ";", "}", "{", "[", "@", "\\", '"', "\u0416", "sub"]) + source[at + r.choice((0, 1, 9, 10 ** 6)):])
            (folder / "s.txt").write_text("export x.ttf\n")
            assert subprocess.run([binary, "script", "s.txt", "latin.ufo"], cwd=folder, capture_output=True, timeout=30).returncode in (0, 1), fea.read_text()
    print(f"rules of 252 feature files equal those of feaLib, and {texts} lines shape alike")


if __name__ == "__main__":
    main()
