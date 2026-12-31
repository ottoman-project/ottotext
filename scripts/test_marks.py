"""Export fonts with anchors from OttoFont, and compare how marks attach and letters join with ufo2ft, HarfBuzz and OttoText.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 --with uharfbuzz==0.53.0 --with ufo2ft==3.6.0 \\
    python scripts/test_marks.py --ottofont build/release/ottofont --shape build/release/ottoshape

HarfBuzz 15.0 (uharfbuzz 0.57.0) keeps the height of a replaced attachment when two rules attach one mark.
HarfBuzz 9.0 to 12.1 do not, so this uses 12.1.
"""
import argparse
import io
import json
import random
import subprocess
import tempfile
from pathlib import Path

import uharfbuzz as hb
import ufo2ft
from fontTools.ttLib import TTFont
from ufoLib2 import Font
from ufoLib2.objects import Anchor

LETTERS = {"a": 97, "b": 98, "c": 99, "f": 102, "i": 105, "V": 86, "beh": 0x628, "lam": 0x644, "alef": 0x627}
MARKS = {"grave": 0x300, "acute": 0x301, "dotbelow": 0x323, "cedilla": 0x327, "fatha": 0x64E, "kasra": 0x650, "shadda": 0x651}
OTHERS = ["f_i", "f_f_i", "lam_alef", "acute.small"]
FEA = """languagesystem DFLT dflt;
languagesystem arab dflt;
feature liga { lookupflag IgnoreMarks; sub f f i by f_f_i; sub f i by f_i; } liga;
feature rlig { lookupflag IgnoreMarks; sub lam alef by lam_alef; } rlig;
"""


def make(path, anchors, fea=FEA, categories=None, kerning=None, extra=(), widths=None, groups=None):
    font = Font()
    font.info.unitsPerEm, font.info.familyName, font.info.styleName = 1000, "Marks", "Regular"
    font.info.ascender, font.info.descender, font.info.xHeight, font.info.capHeight = 800, -200, 500, 700
    font.features.text = fea
    for i, name in enumerate([".notdef", *LETTERS, *MARKS, *OTHERS, *extra]):
        g = font.newGlyph(name)
        code = {**LETTERS, **MARKS}.get(name)
        g.unicodes = [code] if code else []
        g.width = (widths or {}).get(name, 300 + 10 * (i % 100))
        pen = g.getPen()
        pen.moveTo((20, 0)); pen.lineTo((200, 0)); pen.lineTo((200, 300 + i % 100)); pen.closePath()
        for a, (x, y) in anchors.get(name, []): g.anchors.append(Anchor(name=a, x=x, y=y))
    font.glyphOrder = [g.name for g in font]
    if categories: font.lib["public.openTypeCategories"] = categories
    if kerning: font.kerning.update(kerning)
    if groups: font.groups.update(groups)
    font.save(path, overwrite=True)
    return font


def shaped(shaper, codes, script, language=None):
    buffer = hb.Buffer()
    buffer.add_codepoints(codes)
    buffer.script, buffer.direction = script, "rtl" if script == "Arab" else "ltr"
    hb.shape(shaper, buffer, {})
    return [(i.codepoint, p.x_advance, p.x_offset, p.y_offset) for i, p in zip(buffer.glyph_infos, buffer.glyph_positions)]


def load(data): return hb.Font(hb.Face(hb.Blob(data)))


def line(r):
    out, script = [], r.choice(("Latn", "Arab"))
    letters = ["beh", "lam", "alef"] if script == "Arab" else ["a", "b", "c", "f", "f", "i", "V"]
    marks = ["fatha", "kasra", "shadda"] if script == "Arab" else ["grave", "acute", "dotbelow", "cedilla"]
    for _ in range(r.randint(1, 12)):
        out.append(LETTERS[r.choice(letters)])
        for _ in range(r.choice((0, 0, 1, 1, 2, 3))): out.append(MARKS[r.choice(marks)])
    return out, script


def random_anchors(r):
    spot = lambda: (r.randint(-300, 900), r.randint(-400, 1000))
    names = r.sample(["top", "bottom", "ogonek", "Top.alt", "center", "a1"], r.randint(1, 4))
    out = {}
    for g in LETTERS: out[g] = [(n, spot()) for n in names if r.random() < .7]
    for g in [*MARKS, "acute.small"]:
        mine = r.sample(names, min(len(names), r.choice((1, 1, 1, 2))))
        out[g] = [("_" + n, spot()) for n in mine] + [(n, spot()) for n in names if r.random() < .4]
    for g, parts in (("f_i", 2), ("f_f_i", 3), ("lam_alef", 2)):
        out[g] = [(f"{n}_{p}", spot()) for n in names for p in range(1, parts + 1) if r.random() < .8]
    for end in r.sample(["", ".alt", ".low", ".RTL", ".LTR"], r.choice((0, 1, 1, 2, 3))):
        for g in [*LETTERS, "f_i", "f_f_i", "lam_alef"]:
            for side in ("entry", "exit"):
                if r.random() < .8: out[g].append((side + end, spot()))
    for g in out: r.shuffle(out[g])
    return out


def random_kerning(r):
    names = [*LETTERS, *MARKS, *OTHERS]
    arabic = ["beh", "lam", "alef", "fatha", "kasra", "shadda", "lam_alef"]
    groups, kerning = {}, {}
    # ufo2ft leaves out pairs of a Latin and an Arabic glyph, along with the rest of their groups.
    for script, own in (("arab", arabic), ("latn", [n for n in names if n not in arabic])):
        sides = []
        for side in (1, 2):
            mixed = r.sample(own, len(own))
            count = r.randint(1, 3)
            for i in range(count): groups[f"public.kern{side}.{script}{i}"] = mixed[i::count + 1]
            sides.append(own + [f"public.kern{side}.{script}{i}" for i in range(count)] * 4)
        for _ in range(r.choice((2, 10, 40))): kerning[r.choice(sides[0]), r.choice(sides[1])] = r.choice((0, r.randint(-200, 200), r.randint(-200, 200)))
    widths = {m: 0 for m in [*MARKS, "acute.small"] if r.random() < r.choice((.5, 1))}
    categories = {n: "mark" if n in MARKS or n == "acute.small" else "ligature" if n in OTHERS else "base" for n in names}
    return dict(kerning=kerning, groups=groups, widths=widths, categories=categories)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    parser.add_argument("--shape", required=True, type=Path)
    args = parser.parse_args()
    binary, shape = args.ottofont.resolve(), args.shape.resolve()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)

        def run(script, font):
            (folder / "s.txt").write_text(script)
            done = subprocess.run([binary, "script", "s.txt", font], cwd=folder, capture_output=True, text=True, timeout=60)
            assert done.returncode == 0, done.stderr

        def export(kind="ttf"):
            run(f"export made.{kind}\n", "f.ufo")
            data = (folder / f"made.{kind}").read_bytes()
            TTFont(io.BytesIO(data), lazy=False).save(io.BytesIO())
            return data

        def otto(codes, script, kind="ttf"):
            out = json.loads(subprocess.run([shape, folder / f"made.{kind}", "".join(map(chr, codes)), "--script", script.lower(), "--direction", "rtl" if script == "Arab" else "ltr"],
                capture_output=True, text=True, check=True).stdout)
            return [(g["g"], g["ax"], g["dx"], g["dy"]) for g in out]

        base = {"a": [("top", (150, 520)), ("bottom", (140, -10))], "f_i": [("top_1", (100, 700)), ("top_2", (250, 690))], "beh": [("top", (200, 400))],
                "acute": [("_top", (90, 480)), ("top", (95, 650))], "grave": [("_top", (80, 481))], "dotbelow": [("_bottom", (70, -5))], "shadda": [("_top", (60, 470)), ("top", (61, 600))], "fatha": [("_top", (50, 460))]}

        # Values by hand: the mark's anchor lands on the letter's, seen from after the letter.
        make(folder / "f.ufo", base)
        for kind in ("ttf", "otf"):
            data = export(kind)
            names = TTFont(io.BytesIO(data)).getGlyphOrder()
            assert names[1] == "a"
            text = [97, 0x301, 0x323, 0x300]
            got = shaped(load(data), text, "Latn")
            assert [names[g[0]] for g in got] == ["a", "dotbelow", "acute", "grave"] or [names[g[0]] for g in got] == ["a", "acute", "dotbelow", "grave"], got
            at = {names[g[0]]: g for g in got}
            width = at["a"][1]
            assert at["acute"][1:] == (0, 150 - 90 - width, 520 - 480) and at["dotbelow"][1:] == (0, 140 - 70 - width, -10 + 5)
            assert at["grave"][1:] == (0, 150 - 90 + 95 - 80 - width, 520 - 480 + 650 - 481)
            assert otto(text, "Latn", kind) == got
            font = TTFont(io.BytesIO(data))
            kinds = font["GDEF"].table.GlyphClassDef.classDefs
            assert kinds["acute"] == 3 and kinds["f_i"] == 2 and kinds["a"] == 1 and font["OS/2"].usMaxContext == 3

        # A name on one side only makes no rules and no marks.
        make(folder / "f.ufo", {"a": [("top", (1, 2))], "b": [("_other", (1, 2))], "c": [("_1", (0, 0)), ("1", (0, 0))]}, fea="")
        font = TTFont(io.BytesIO(export()))
        assert "GPOS" not in font and "GDEF" not in font

        make(folder / "f.ufo", base, fea="", kerning={("a", "V"): -50, ("beh", "alef"): -30})
        shaper = load(export())
        assert shaped(shaper, [97, 86], "Latn")[0][1] == 310 - 50
        for codes, script in (([97, 0x301, 86], "Latn"), ([0x628, 0x651, 0x64E, 0x627], "Arab"), ([0x628, 0x627], "Arab")):
            got = shaped(shaper, codes, script)
            assert otto(codes, script) == got
            assert len(codes) == 2 or any(g[3] for g in got), got

        # The font's own list of marks counts more than the anchors.
        make(folder / "f.ufo", base, categories={"a": "base", "acute": "mark", "grave": "base"})
        kinds = TTFont(io.BytesIO(export()))["GDEF"].table.GlyphClassDef.classDefs
        assert kinds == {"a": 1, "acute": 3, "grave": 1}

        make(folder / "f.ufo", {"a": [("top", (150, 520))]}, fea="")
        run("size 900 700\nsample a\u0301\nopen acute\nsnapshot m0.png\nmenu Add Anchor\nx 90\ny 480\nsnapshot m1.png\n"
            "export m1.ttf\ny 300\nexport m2.ttf\nundo\nexport m3.ttf\nundo\nundo\nundo\nexport m4.ttf\nsnapshot m4.png\n", "f.ufo")
        accent = [shaped(load((folder / f"m{i}.ttf").read_bytes()), [97, 0x301], "Latn")[1][3] for i in (1, 2, 3, 4)]
        assert accent[0] == accent[2] == 40 and accent[1] == 220 and "GPOS" not in TTFont(folder / "m4.ttf"), accent
        assert (folder / "m0.png").read_bytes() == (folder / "m4.png").read_bytes() != (folder / "m1.png").read_bytes()

        joins = {"beh": [("entry", (350, 60)), ("exit", (0, 10)), ("top", (200, 400))], "lam": [("entry", (360, 70)), ("exit", (5, 0))], "alef": [("entry", (330, 0))],
                 "fatha": [("_top", (50, 460))], "a": [("entry", (0, 0)), ("exit", (300, 30))], "b": [("entry", (10, 0)), ("exit", (310, 20))]}
        make(folder / "f.ufo", joins, fea="")
        plain = load(export())
        got = shaped(plain, [0x628, 0x64E, 0x644, 0x627], "Arab")
        assert [g[3] for g in got] == [0, 0 - 0, 60 + 400 - 460, 60], got
        assert [g[3] for g in shaped(plain, [97, 98, 98], "Latn")] == [0, 30, 50]
        for codes, script in (([0x628, 0x64E, 0x644, 0x627], "Arab"), ([97, 98, 98], "Latn")): assert otto(codes, script) == shaped(plain, codes, script)
        make(folder / "f.ufo", joins, fea="", kerning={("beh", "lam"): -30, ("lam", "alef"): -40, ("a", "b"): -50, ("b", "b"): -60})
        kerned = load(export())
        for codes, script, by in (([0x628, 0x644, 0x627], "Arab", -70), ([97, 98, 98], "Latn", -110)):
            one, two = shaped(plain, codes, script), shaped(kerned, codes, script)
            assert sum(g[1] for g in two) == sum(g[1] for g in one) + by and otto(codes, script) == two, (one, two)
        # Accents without a width do not keep letters from being kerned. Others do. An accent can be kerned itself,
        # but shaping sets the width of marks to zero in the end, so only the letter before it moves.
        pairs = {("a", "V"): -50, ("beh", "alef"): -30, ("b", "grave"): -20, ("grave", "V"): -7}
        zero = {"acute": 0, "grave": 0, "shadda": 0, "f": 0}
        make(folder / "f.ufo", {}, fea="", kerning=pairs, widths=zero)
        data = export()
        font, shaper = TTFont(io.BytesIO(data)), load(data)
        order, width = font.getGlyphOrder(), {n: w for n, (w, _) in font["hmtx"].metrics.items()}
        assert font["GDEF"].table.GlyphClassDef.classDefs["acute"] == 3 and font["GDEF"].table.GlyphClassDef.classDefs["f"] == 1
        for codes, script, moves in (([97, 86], "Latn", {"a": -50}), ([97, 0x301, 86], "Latn", {"a": -50}), ([97, 0x301, 0x301, 86], "Latn", {"a": -50}), ([97, 0x327, 86], "Latn", {}),
                ([97, 0x300, 86], "Latn", {"a": -50}), ([98, 0x300, 97], "Latn", {"b": -20}), ([97, 102, 86], "Latn", {}), ([0x628, 0x651, 0x627], "Arab", {"beh": -30})):
            got = shaped(shaper, codes, script)
            assert otto(codes, script) == got, (codes, otto(codes, script), got)
            assert {order[g]: ax - (0 if order[g] in MARKS else width[order[g]]) for g, ax, _, _ in got if ax != (0 if order[g] in MARKS else width[order[g]])} == moves, (codes, got)
        make(folder / "f.ufo", {}, fea="", kerning=pairs)
        assert "GDEF" not in TTFont(io.BytesIO(export()))
        make(folder / "f.ufo", {}, fea="", widths=zero)
        run("sample a\u0301V\npair 0\nkern -60\nsample \u0628\u0651\u0627\npair 0\nkern -40\nsave\n", "f.ufo")
        assert dict(Font.open(folder / "f.ufo").kerning) == {("a", "V"): -60, ("beh", "alef"): -40}, Font.open(folder / "f.ufo").kerning
        # A vowel sign that takes room is a letter here, or shaping would take its width away.
        font = make(folder / "f.ufo", {}, fea="", kerning=pairs, widths=zero, extra=["aa"])
        font["aa"].unicodes = [0x93E]
        font.save(folder / "f.ufo", overwrite=True)
        assert TTFont(io.BytesIO(export()))["GDEF"].table.GlyphClassDef.classDefs["aa"] == 1

        make(folder / "f.ufo", {"a": [("entry", (1, 2))], "b": [("exit.alt", (1, 2)), ("entrymark", (3, 4))]}, fea="")
        assert "GPOS" not in TTFont(io.BytesIO(export()))

        texts = 0
        for seed in range(80):
            r = random.Random(seed)
            font = make(folder / "f.ufo", random_anchors(r))
            data = export()
            reference = io.BytesIO()
            ufo2ft.compileTTF(font, removeOverlaps=False, useProductionNames=False).save(reference)
            one, two = load(data), load(reference.getvalue())
            assert TTFont(io.BytesIO(data)).getGlyphOrder() == TTFont(io.BytesIO(reference.getvalue())).getGlyphOrder()
            for i in range(25):
                codes, script = line(r)
                got, wanted = shaped(one, codes, script), shaped(two, codes, script)
                assert got == wanted, (seed, script, [hex(c) for c in codes], got, wanted)
                if i < 4: assert otto(codes, script) == got, (seed, script, codes, otto(codes, script), got)
                texts += 1

        # ufo2ft omits Latin marks unless the file lists the script.
        kerned = across = 0
        for seed in range(80):
            r = random.Random(1000 + seed)
            anchors = random_anchors(r) if seed % 2 else {}
            # Points that no mark fits count as parts of a ligature here, but not in ufo2ft.
            paired = {n[1:] for m in [*MARKS, "acute.small"] for n, _ in anchors.get(m, []) if n[0] == "_"}
            for g in OTHERS[:3]: anchors[g] = [(n, at) for n, at in anchors.get(g, []) if n[-2:-1] != "_" or n[:-2] in paired]
            font = make(folder / "f.ufo", anchors, fea=FEA.replace("feature", "languagesystem latn dflt;\nfeature", 1), **random_kerning(r))
            data = export()
            reference = io.BytesIO()
            ufo2ft.compileTTF(font, removeOverlaps=False, useProductionNames=False).save(reference)
            one, two = load(data), load(reference.getvalue())
            for i in range(25):
                codes, script = line(r)
                got, wanted = shaped(one, codes, script), shaped(two, codes, script)
                assert got == wanted, (seed, script, [hex(c) for c in codes], got, wanted)
                if i < 4: assert otto(codes, script) == got, (seed, script, codes, otto(codes, script), got)
                kerned += 1
            made = TTFont(io.BytesIO(data))
            flags = [l.LookupFlag for l in made["GPOS"].table.LookupList.Lookup if getattr(l.SubTable[0], "ExtSubTable", l.SubTable[0]).LookupType == 2] if "GPOS" in made else []
            across += any(f & 0x18 for f in flags)
        assert across > 60, across

        r = random.Random(9)
        many = [f"L{i}" for i in range(9500)] + [f"M{i}" for i in range(4500)]
        big = {n: [("top" if n[0] == "L" else "_top", (r.randint(0, 900), r.randint(0, 900)))] for n in many}
        font = make(folder / "f.ufo", big, fea="", extra=many)
        for i, n in enumerate(many): font[n].unicodes = [0xF0000 + i]
        font.save(folder / "f.ufo", overwrite=True)
        shaper = load(export())
        for _ in range(3000):
            a, b = r.randrange(9500), r.randrange(4500)
            (_, width, _, _), (_, zero, dx, dy) = shaped(shaper, [0xF0000 + a, 0xF0000 + 9500 + b], "Latn")
            (_, (x, y)), (_, (mx, my)) = big[f"L{a}"][0], big[f"M{b}"][0]
            assert (zero, dx, dy) == (0, x - mx - width, y - my)
        many = [f"J{i}" for i in range(9000)]
        big = {n: [("entry", (r.randint(0, 900), r.randint(0, 900))), ("exit", (r.randint(0, 900), r.randint(0, 900)))] for n in many}
        font = make(folder / "f.ufo", big, fea="", extra=many)
        for i, n in enumerate(many): font[n].unicodes = [0xF0000 + i]
        font.save(folder / "f.ufo", overwrite=True)
        shaper = load(export())
        for _ in range(3000):
            a, b = r.randrange(9000), r.randrange(9000)
            one, two = shaped(shaper, [0xF0000 + a, 0xF0000 + b], "Latn")
            (_, (ex, ey)), ((_, (nx, ny)), _) = big[f"J{a}"][1], big[f"J{b}"]
            assert one[1] == ex and two[2:] == (-nx, ey - ny), (one, two)
    print(f"{kerned} lines with kerning across marks equal ufo2ft")
    print(f"{texts} lines with marks equal ufo2ft in HarfBuzz, and OttoText agrees")


if __name__ == "__main__":
    main()
