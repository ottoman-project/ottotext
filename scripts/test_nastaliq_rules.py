"""Write the substitutions of a real font as a feature file and its attachments as anchors, compile both with OttoFont,
and compare the shaped text. With --positions, the attachments and the rules that move glyphs are in the feature file too.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 --with uharfbuzz==0.53.0 \\
    python scripts/test_nastaliq_rules.py --ottofont build/release/ottofont --shape build/release/ottoshape
"""
import argparse
import io
import json
import random
import subprocess
import tempfile
import time
import unicodedata
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont
from ufoLib2 import Font
from ufoLib2.objects import Anchor

FONT = Path(__file__).resolve().parents[1] / "tests/fonts/nastaliq/NotoNastaliqUrdu-Regular.ttf"
WORDS = "اردو نستعلیق پاکستان کراچی لاہور یہ ایک خوبصورت رسم الخط ہے جس میں حروف ترچھے لکھے جاتے ہیں تمام انسان آزاد اور حقوق و عزت کے اعتبار سے برابر پیدا ہوئے محبت شخصیت بیٹھیے سمجھنا چاہیے مُحَمَّد لِلّٰہ اللہ قسطنطنیہ گھر ٹھنڈا پہنچ ضلع بلوچستان".split()


def name(i): return f"g{i}"


def feature_file(font, tag="GSUB"):
    """The GSUB or GPOS table as rules. Every lookup gets a name, and those that others use come first."""
    order = {g: name(i) for i, g in enumerate(font.getGlyphOrder())}
    one = lambda glyphs: (lambda l: l[0] if len(l) == 1 else f"[{' '.join(l)}]")([order[g] for g in glyphs])
    table = font[tag].table
    moves = tag == "GPOS"
    verb, part, letter = ("pos", "Pos", "P") if moves else ("sub", "Sub", "L")
    anchor = lambda a: f"<anchor {a.XCoordinate} {a.YCoordinate}>" if a else "<anchor NULL>"
    definitions = []
    gdef = font["GDEF"].table
    everything = font.getGlyphOrder()
    bodies, needs = {}, {}
    for index, l in enumerate(table.LookupList.Lookup):
        flag = l.LookupFlag
        words = [w for bit, w in ((1, "RightToLeft"), (2, "IgnoreBaseGlyphs"), (4, "IgnoreLigatures"), (8, "IgnoreMarks")) if flag & bit]
        if flag & 16: words.append(f"UseMarkFilteringSet {'[' + ' '.join(order[g] for g in gdef.MarkGlyphSetsDef.Coverage[l.MarkFilteringSet].glyphs) + ']'}")
        if flag >> 8: words.append("MarkAttachmentType [" + " ".join(order[g] for g, c in gdef.MarkAttachClassDef.classDefs.items() if c == flag >> 8) + "]")
        lines, used = [f"lookupflag {' '.join(words) or 0};"], set()

        def rule(back, middle, ahead, records):
            at = {}
            for r in records: at.setdefault(r.SequenceIndex, []).append(r.LookupListIndex)
            for list_ in at.values(): used.update(list_)
            inner = " ".join(one(m) + "'" + "".join(f" lookup {letter}{x}" for x in at.get(i, ())) for i, m in enumerate(middle))
            lines.append(f"{verb if at else 'ignore ' + verb} {' '.join(map(one, back))} {inner} {' '.join(map(one, ahead))};")

        # The first table that covers a glyph and has a rule for it wins, which is also how rules in a row work.
        taken = set()
        for s in l.SubTable:
            s = getattr(s, "ExtSubTable", s)
            kind = s.LookupType
            if moves and kind < 7:
                assert len(l.SubTable) == 1
                if kind == 1:
                    for i, g in enumerate(s.Coverage.glyphs):
                        v = s.Value if s.Format == 1 else s.Value[i]
                        lines.append(f"pos {order[g]} <{' '.join(str(getattr(v, n, 0) or 0) for n in ('XPlacement', 'YPlacement', 'XAdvance', 'YAdvance'))}>;")
                elif kind == 3: lines += [f"pos cursive {order[g]} {anchor(e.EntryAnchor)} {anchor(e.ExitAnchor)};" for g, e in zip(s.Coverage.glyphs, s.EntryExitRecord)]
                else:
                    marks, array = (s.Mark1Coverage, s.Mark1Array) if kind == 6 else (s.MarkCoverage, s.MarkArray)
                    definitions += [f"markClass {order[g]} {anchor(m.MarkAnchor)} @M{index}_{m.Class};" for g, m in zip(marks.glyphs, array.MarkRecord)]
                    known = {m.Class for m in array.MarkRecord}
                    places = lambda list_: " ".join(f"{anchor(a)} mark @M{index}_{c}" for c, a in enumerate(list_) if a and c in known)
                    if kind == 5: rows = [("ligature", g, " ligComponent ".join(places(c.LigatureAnchor) or "<anchor NULL>" for c in a.ComponentRecord)) for g, a in zip(s.LigatureCoverage.glyphs, s.LigatureArray.LigatureAttach)]
                    elif kind == 4: rows = [("base", g, places(b.BaseAnchor)) for g, b in zip(s.BaseCoverage.glyphs, s.BaseArray.BaseRecord)]
                    else: rows = [("mark", g, places(b.Mark2Anchor)) for g, b in zip(s.Mark2Coverage.glyphs, s.Mark2Array.Mark2Record)]
                    lines += [f"pos {what} {order[g]} {text};" for what, g, text in rows if "mark @" in text]
            elif kind == 1: lines += [f"sub {order[a]} by {order[b]};" for a, b in s.mapping.items() if (a,) not in taken]; taken |= {(a,) for a in s.mapping}
            elif kind == 2: lines += [f"sub {order[a]} by {' '.join(order[g] for g in b) or 'NULL'};" for a, b in s.mapping.items() if (a,) not in taken]; taken |= {(a,) for a in s.mapping}
            elif kind == 3: lines += [f"sub {order[a]} from [{' '.join(order[g] for g in b)}];" for a, b in s.alternates.items() if (a,) not in taken]; taken |= {(a,) for a in s.alternates}
            elif kind == 4:
                for a, ligatures in s.ligatures.items():
                    for x in ligatures:
                        key = (a, *x.Component)
                        if key not in taken: taken.add(key); lines.append(f"sub {' '.join(order[g] for g in key)} by {order[x.LigGlyph]};")
            elif kind in ((7, 8) if moves else (5, 6)):
                chain = kind in (6, 8)
                get = lambda x, end: getattr(x, ("Chain" if chain else "") + part + end)
                if s.Format == 3:
                    rule([c.glyphs for c in reversed(s.BacktrackCoverage)] if chain else [], [c.glyphs for c in (s.InputCoverage if chain else s.Coverage)], [c.glyphs for c in s.LookAheadCoverage] if chain else [], getattr(s, "PosLookupRecord" if moves else "SubstLookupRecord"))
                elif s.Format == 1:
                    for g, group in zip(s.Coverage.glyphs, get(s, "RuleSet")):
                        for r in get(group, "Rule"):
                            rule([[b] for b in reversed(r.Backtrack)] if chain else [], [[g], *[[x] for x in r.Input]], [[x] for x in r.LookAhead] if chain else [], getattr(r, "PosLookupRecord" if moves else "SubstLookupRecord"))
                else:
                    members = lambda d, n: [g for g in everything if d.classDefs.get(g, 0) == n]
                    inside = s.InputClassDef if chain else s.ClassDef
                    for n, group in enumerate(get(s, "ClassSet")):
                        for r in (get(group, "ClassRule") if group else ()):
                            first = [g for g in s.Coverage.glyphs if inside.classDefs.get(g, 0) == n]
                            if first: rule([members(s.BacktrackClassDef, b) for b in reversed(r.Backtrack)] if chain else [], [first, *[members(inside, x) for x in (r.Input if chain else r.Class)]],
                                [members(s.LookAheadClassDef, x) for x in r.LookAhead] if chain else [], getattr(r, "PosLookupRecord" if moves else "SubstLookupRecord"))
            elif kind == 8:
                lines.append(f"rsub {' '.join(one(c.glyphs) for c in reversed(s.BacktrackCoverage))} {'[' + ' '.join(order[g] for g in s.Coverage.glyphs) + ']'}' {' '.join(one(c.glyphs) for c in s.LookAheadCoverage)} by [{' '.join(order[g] for g in s.Substitute)}];")
            else: raise ValueError(kind)
        bodies[index], needs[index] = lines, used
    sequence, state = [], {}

    def visit(i):
        assert state.get(i) != 1, "lookups use each other in a circle"
        if state.get(i) == 2: return
        state[i] = 1
        for n in sorted(needs[i]): visit(n)
        state[i] = 2
        sequence.append(i)

    for i in bodies: visit(i)
    # Features run their lookups by number, so those must keep their order.
    features = {}
    for script in table.ScriptList.ScriptRecord:
        for language, system in [("dflt", script.Script.DefaultLangSys), *[(x.LangSysTag, x.LangSys) for x in script.Script.LangSysRecord]]:
            if not system: continue
            for i in system.FeatureIndex:
                record = table.FeatureList.FeatureRecord[i]
                features.setdefault(record.FeatureTag, {})[script.ScriptTag, language] = record.Feature.LookupListIndex
    direct = {i for f in features.values() for l in f.values() for i in l}
    assert [i for i in sequence if i in direct] == sorted(direct), "the order of lookups cannot be kept"
    out = definitions + [f"lookup {letter}{i} {{\n" + "\n".join(bodies[i]) + f"\n}} {letter}{i};" for i in sequence]
    for tag, uses in features.items():
        if tag == "aalt": continue
        out.append(f"feature {tag} {{")
        for (script, language), indexes in sorted(uses.items(), key=lambda x: (x[0][0] != "DFLT", x[0][0], x[0][1] != "dflt")):
            out.append(f"script {script};" if language == "dflt" else f"script {script};\nlanguage {language} exclude_dflt;")
            out += [f"lookup {letter}{i};" for i in indexes]
        out.append(f"}} {tag};")
    count = len(definitions) + sum(len(b) - 1 for b in bodies.values())
    if moves: return "\n".join(out) + "\n", count
    kinds = [[], [], [], []]
    for g, c in gdef.GlyphClassDef.classDefs.items(): kinds[c - 1].append(order[g])
    out.append("table GDEF { GlyphClassDef " + ", ".join(f"[{' '.join(k)}]" if k else "" for k in kinds) + "; } GDEF;")
    return "\n".join(out) + "\n", count


def anchors(font):
    out = {}
    add = lambda g, name, a: a and out.setdefault(g, []).append((name, a.XCoordinate, a.YCoordinate))
    for i, l in enumerate(font["GPOS"].table.LookupList.Lookup):
        for n, s in enumerate(l.SubTable):
            s = getattr(s, "ExtSubTable", s)
            label = lambda c: f"m{i}{chr(97 + n)}{chr(97 + c)}"
            if s.LookupType == 3:
                for g, e in zip(s.Coverage.glyphs, s.EntryExitRecord): add(g, "entry", e.EntryAnchor); add(g, "exit", e.ExitAnchor)
            elif s.LookupType in (4, 5, 6):
                marks, array = (s.Mark1Coverage, s.Mark1Array) if s.LookupType == 6 else (s.MarkCoverage, s.MarkArray)
                for g, m in zip(marks.glyphs, array.MarkRecord): add(g, "_" + label(m.Class), m.MarkAnchor)
                if s.LookupType == 4:
                    for g, b in zip(s.BaseCoverage.glyphs, s.BaseArray.BaseRecord):
                        for c, a in enumerate(b.BaseAnchor): add(g, label(c), a)
                elif s.LookupType == 6:
                    for g, b in zip(s.Mark2Coverage.glyphs, s.Mark2Array.Mark2Record):
                        for c, a in enumerate(b.Mark2Anchor): add(g, label(c), a)
                else:
                    for g, b in zip(s.LigatureCoverage.glyphs, s.LigatureArray.LigatureAttach):
                        for part, record in enumerate(b.ComponentRecord, 1):
                            for c, a in enumerate(record.LigatureAnchor): add(g, f"{label(c)}_{part}", a)
    return out


def make(real, path, outlines=False, positions=False):
    fea, count = feature_file(real)
    if positions:
        more, number = feature_file(real, "GPOS")
        fea, count = fea + more, count + number
    font = Font()
    font.info.unitsPerEm, font.info.familyName, font.info.styleName = real["head"].unitsPerEm, "Rules", "Regular"
    font.info.ascender, font.info.descender = real["hhea"].ascent, real["hhea"].descent
    codes = {}
    for code, g in real.getBestCmap().items(): codes.setdefault(g, []).append(code)
    names = [name(i) if i else ".notdef" for i in range(len(real.getGlyphOrder()))]
    points = {} if positions else anchors(real)
    glyphs = real.getGlyphSet()
    for n, g in zip(names, real.getGlyphOrder()):
        made = font.newGlyph(n)
        made.width, made.unicodes = real["hmtx"][g][0], codes.get(g, [])
        for label, x, y in points.get(g, []): made.anchors.append(Anchor(name=label, x=x, y=y))
        if outlines:
            pen = DecomposingRecordingPen(glyphs)
            glyphs[g].draw(pen)
            pen.replay(made.getPen())
    font.glyphOrder = names
    font.features.text = fea.replace("g0 ", ".notdef ")
    font.save(path, overwrite=True)
    return names, count, len(points)


def shaped(font, text, language="ur"):
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.script, buffer.direction = "Arab", "rtl"
    if language: buffer.language = language
    hb.shape(font, buffer, {})
    return [(i.codepoint, i.cluster, p.x_advance, p.x_offset, p.y_offset) for i, p in zip(buffer.glyph_infos, buffer.glyph_positions)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    parser.add_argument("--shape", required=True, type=Path)
    parser.add_argument("--positions", action="store_true", help="write GPOS as rules instead of anchors")
    args = parser.parse_args()
    binary, shape = args.ottofont.resolve(), args.shape.resolve()
    real = TTFont(FONT)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        names, count, joined = make(real, folder / "n.ufo", positions=args.positions)
        (folder / "s.txt").write_text("export n.ttf\n")
        start = time.monotonic()
        done = subprocess.run([binary, "script", "s.txt", "n.ufo"], cwd=folder, capture_output=True, text=True, timeout=120)
        took = time.monotonic() - start
        assert done.returncode == 0 and "without" not in done.stderr, done.stderr
        ours = TTFont(folder / "n.ttf")
        assert ours.getGlyphOrder() == names
        size, before = len(ours.reader["GSUB"]), len(real.reader["GSUB"])
        if not args.positions:
            # Rules that move glyphs in context cannot be written as anchors.
            lookups = real["GPOS"].table.LookupList.Lookup
            for f in real["GPOS"].table.FeatureList.FeatureRecord:
                f.Feature.LookupListIndex = [i for i in f.Feature.LookupListIndex if 3 <= getattr(lookups[i].SubTable[0], "ExtSubTable", lookups[i].SubTable[0]).LookupType <= 6]
                f.Feature.LookupCount = len(f.Feature.LookupListIndex)
        plain = io.BytesIO()
        real.save(plain)
        one = hb.Font(hb.Face(hb.Blob((folder / "n.ttf").read_bytes())))
        two = hb.Font(hb.Face(hb.Blob(plain.getvalue())))
        r = random.Random(3)
        letters = [chr(c) for c in range(0x620, 0x6D4) if c in real.getBestCmap() and unicodedata.category(chr(c)) in ("Lo", "Mn")]
        texts = [*WORDS, " ".join(WORDS)]
        texts += ["".join(r.choice(letters) for _ in range(r.randint(2, 14))) for _ in range(3000)]
        texts += ["".join(r.choice(r.choice(WORDS)) for _ in range(r.randint(3, 12))) for _ in range(3000)]
        changed = 0
        for t in texts:
            for language in ("ur", "ar"):
                got, wanted = shaped(one, t, language), shaped(two, t, language)
                assert got == wanted, (t, [hex(ord(c)) for c in t], got, wanted)
            changed += any(g not in {real.getGlyphID(real.getBestCmap().get(ord(c), ".notdef")) for c in t} for g, *_ in got)
        sloped = sum(len({g[4] for g in shaped(one, t)}) > 1 for t in WORDS)
        assert changed > 5000 and sloped > 35, (changed, sloped)
        for t in texts[:len(WORDS) + 60]:
            out = json.loads(subprocess.run([shape, folder / "n.ttf", t, "--script", "arab", "--direction", "rtl"], capture_output=True, text=True, check=True).stdout)
            assert [(g["g"], g["ax"], g["dx"], g["dy"]) for g in out] == [(g[0], *g[2:]) for g in shaped(one, t, None)], t
    print(f"{count} rules compiled in {took:.2f} s to {size} bytes, from {before}. {2 * len(texts)} texts take the same shapes and places, " + ("with every rule of the font" if args.positions else f"with anchors on {joined} glyphs"))


if __name__ == "__main__":
    main()
