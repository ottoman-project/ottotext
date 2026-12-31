"""Edit kerning, groups, font information and feature code as text in OttoFont, and check the files.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 python scripts/test_panels.py --ottofont build/release/ottofont
"""
import argparse
import random
import subprocess
import tempfile
from pathlib import Path

from ufoLib2 import Font


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    args = parser.parse_args()
    binary = args.ottofont.resolve()
    r = random.Random(4)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)

        def run(*lines, wrong=None):
            (folder / "s.txt").write_text("\n".join(lines) + "\n")
            done = subprocess.run([binary, "script", "s.txt", "f.ufo"], cwd=folder, capture_output=True, text=True, timeout=60)
            if wrong is None: assert done.returncode == 0, (lines, done.stderr)
            else: assert done.returncode != 0 and wrong in done.stderr, (wrong, done.stderr)

        def put(value): (folder / "in.txt").write_text(value)
        def shown(which):
            run(f"panel-to {which} out.txt")
            return (folder / "out.txt").read_text()

        names = [f"g{i}" for i in range(30)] + ["with space", "@odd"]
        f = Font()
        f.info.familyName, f.info.styleName, f.info.unitsPerEm = "Čudna <Family>", "Book", 1000
        for i, n in enumerate(names): f.newGlyph(n).unicodes = [0x61 + i]
        f.groups.update({"public.kern1.O": ["g1", "g2"], "public.kern1.a b": ["with space"], "public.kern1.c": ["g3", "@odd"], "public.kern2.O": ["g1", "g5"], "other": ["g9"]})
        for a in ["g1", "g7", "@odd", "with space", "public.kern1.O", "public.kern1.a b"]:
            for b in ["g4", "g5", "@odd", "with space", "public.kern2.O"]:
                if r.random() < .7: f.kerning[a, b] = r.choice([r.randint(-90, 90), 12.5])
        f.save(folder / "f.ufo")
        files = lambda: {p.relative_to(folder): p.read_bytes() for p in (folder / "f.ufo").rglob("*") if p.is_file()}

        before = files()
        for which in ("kerning", "groups", "info", "features"):
            text = shown(which)
            put(text)
            run(f"panel-from {which} in.txt", "save")
        assert files() == before

        side = lambda n, start: "@" + n[len(start):] if n.startswith(start) else n
        kerning = {}
        for a in ["g1", "g8", "@odd", "public.kern1.O", "public.kern1.a b"]:
            for b in ["g2", "g5", "@odd", "public.kern2.O"]:
                if r.random() < .8: kerning[a, b] = r.choice([-20, 35, 0, 7.25])
        put("# A note\n\n" + "\n".join(f"{side(a, 'public.kern1.')}{chr(9)}{side(b, 'public.kern2.')} {chr(9)} {v}" for (a, b), v in kerning.items()))
        run("panel-from kerning in.txt", "save")
        assert dict(Font.open(folder / "f.ufo").kerning) == kerning
        put("g1 g2 -5\n@O   @O\t8\n".replace("\t", " "))
        run("panel-from kerning in.txt", "undo", "redo", "save")
        assert dict(Font.open(folder / "f.ufo").kerning) == {("g1", "g2"): -5, ("public.kern1.O", "public.kern2.O"): 8}
        for text, wrong in (("g1 g2", "Line:1"), ("\ng1 none 4", "Line:2"), ("g1 g2 x", "not a number"), ("g1 g2 1\ng1 g2 2", "comes twice"), ("@P g2 1", "no such group"), ("g1 @a 1", "second glyphs")):
            put(text)
            run("panel-from kerning in.txt", wrong=wrong)

        put("second New: g7 g8\nfirst O: g2 g4\nsecond O: g5\nfirst Z: g1\n")
        run("panel-from groups in.txt", "save")
        g = Font.open(folder / "f.ufo")
        assert dict(g.groups) == {"public.kern1.O": ["g2", "g4"], "public.kern1.Z": ["g1"], "public.kern2.New": ["g7", "g8"], "public.kern2.O": ["g5"], "other": ["g9"]}, dict(g.groups)
        assert dict(g.kerning) == {("g1", "g2"): -5, ("public.kern1.O", "public.kern2.O"): 8}
        for text, wrong in (("first O g1", "written as"), ("third O: g1", "written as"), ("first O: g1\nsecond O: g5\nfirst P: g1", "Line:3"), ("first O: zz", "no such glyph"), ("first O: g1", "still has kerning")):
            put(text)
            run("panel-from groups in.txt", wrong=wrong)

        put("Family name: Nova & Co\nx-height: 512\nDescender: -210.5\n")
        run("panel-from info in.txt", "save")
        i = Font.open(folder / "f.ufo").info
        assert (i.familyName, i.styleName, i.xHeight, i.descender, i.unitsPerEm) == ("Nova & Co", "Book", 512, -210.5, 1000)
        for text, wrong in (("Weight: 4", "no such value"), ("Units per em: 3", "16 to 16384"), ("Ascender: tall", "not a number"), ("Family name:", "empty")):
            put(text)
            run("panel-from info in.txt", wrong=wrong)

        # Feature code is saved even with a mistake, which is named.
        rules = "feature liga { sub g1 g2 by g3; } liga;\n"
        put(rules)
        run("panel-from features in.txt")
        assert (folder / "f.ufo/features.fea").read_text() == rules and shown("features") == rules
        put("feature liga { sub g1 nothing by g3; } liga;\n")
        run("panel-from features in.txt", wrong="nothing")
        assert "nothing" in (folder / "f.ufo/features.fea").read_text()
        run("panel-from features missing.txt", wrong="could not be read")
    print("Kerning, groups, font information and feature code change as their texts do")


if __name__ == "__main__":
    main()
