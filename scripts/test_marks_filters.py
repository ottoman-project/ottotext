"""Color glyphs and filter them in OttoFont, and check the files.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 python scripts/test_marks_filters.py --ottofont build/release/ottofont
"""
import argparse
import subprocess
import tempfile
from pathlib import Path

from ufoLib2 import Font
from ufoLib2.objects import Component

COLORS = {"Red": (1, .23, .19, 1), "Orange": (1, .58, 0, 1), "Yellow": (1, .8, 0, 1), "Green": (.2, .78, .35, 1),
          "Blue": (0, .48, 1, 1), "Purple": (.69, .32, .87, 1), "Gray": (.56, .56, .58, 1)}
KEY = "public.markColor"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    binary = parser.parse_args().ottofont.resolve()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        path = folder / "f.ufo"

        def run(*lines):
            (folder / "s.txt").write_text("\n".join(lines) + "\n")
            done = subprocess.run([binary, "script", "s.txt", "f.ufo"], cwd=folder, capture_output=True, text=True, timeout=60)
            assert done.returncode == 0, (lines, done.stderr)

        def color(g):
            value = g.lib.get(KEY)
            return tuple(float(v) for v in value.split(",")) if value else None

        codes = {"A": 0x41, "alpha": 0x3B1, "be-cy": 0x431, "alef-hb": 0x5D0, "beh-ar": 0x628, "one": 0x31, "Aacute": 0xC1}
        f = Font()
        f.info.familyName, f.info.styleName = "Marks", "Regular"
        for n in [*codes, "A.sc", "beh-ar.init", "beh-ar.init.low", "lonely", "lonely.alt"]:
            g = f.newGlyph(n)
            g.width = 500
            if n in codes: g.unicodes = [codes[n]]
            if n not in ("lonely", "one"):
                pen = g.getPen()
                pen.moveTo((0, 0)); pen.lineTo((100, 0)); pen.lineTo((50, 100)); pen.closePath()
        f["Aacute"].clearContours()
        f["Aacute"].components.append(Component("A"))
        f["A"].lib["com.example.note"] = {"deep": [1, "a & b"]}
        f["alpha"].lib[KEY] = "0.1,0.2,0.3,0.4"
        f["alpha"].note = "A note"
        f["one"].lib[KEY] = "0.1,0.2,0.3,0.4"
        f["one"].lib["z"] = "kept"
        f.save(path)
        files = lambda: {p.name: p.read_bytes() for p in path.rglob("*") if p.is_file()}
        first = files()

        for name, value in COLORS.items():
            for g in ("A", "alpha", "lonely"): run(f"open {g}", f"menu {name}", "save")
            now = Font.open(path)
            assert [color(now[g]) for g in ("A", "alpha", "lonely")] == [value] * 3, name
        assert now["A"].lib["com.example.note"] == {"deep": [1, "a & b"]} and now["alpha"].note == "A note"
        for g in ("A", "lonely"): run(f"open {g}", "menu No Color", "save")
        now = files()
        # An edited file is laid out anew, so compare what it holds.
        assert {n for n in now if now[n] != first[n]} <= {"alpha.glif", "A_.glif", "lonely.glif"}
        now = Font.open(path)
        assert now["A"] == f["A"] and now["lonely"] == f["lonely"]
        run("open one", "menu No Color", "save")
        assert dict(Font.open(path)["one"].lib) == {"z": "kept"}
        run("open one", "menu Red", "undo", "save")
        assert dict(Font.open(path)["one"].lib) == {"z": "kept"}
        for lib in ("<lib/>", "<lib></lib>", "<lib><dict/></lib>", "<lib>\n<dict>\n</dict>\n</lib>", "<lib><dict><key>q</key><string>w</string></dict></lib>",
                    f"<lib><dict><key>{KEY}</key><string>0,0,0,1</string><key>q</key><string>w</string></dict></lib>"):
            glif = path / "glyphs" / "lonely.glif"
            glif.write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<glyph name="lonely" format="2">\n  <advance width="500"/>\n  {lib}\n  <note>n</note>\n</glyph>\n')
            other = {"q": "w"} if ">q<" in lib else {}
            run("open lonely", "menu Blue", "save")
            g = Font.open(path)["lonely"]
            assert color(g) == COLORS["Blue"] and g.note == "n" and {k: v for k, v in g.lib.items() if k != KEY} == other, lib
            run("open lonely", "menu No Color", "save")
            g = Font.open(path)["lonely"]
            assert dict(g.lib) == other and g.note == "n", lib

        wanted = {
            "Latin": {"A", "Aacute", "A.sc"}, "Greek": {"alpha"}, "Cyrillic": {"be-cy"}, "Hebrew": {"alef-hb"},
            "Arabic": {"beh-ar", "beh-ar.init", "beh-ar.init.low"}, "With Components": {"Aacute"},
            "Without Unicode": {"A.sc", "beh-ar.init", "beh-ar.init.low", "lonely", "lonely.alt"}, "Empty Glyphs": {"lonely", "one"},
            "All Glyphs": set(f.keys())}
        for filter, names in wanted.items():
            run("menu Select All", "menu No Color", f"menu {filter}", "menu Select All", "menu Green", "save")
            assert {g.name for g in Font.open(path) if color(g)} == names, filter
        run("menu Select All", "menu No Color", "menu Hebrew", "menu Select All", "menu Red", "menu Greek", "menu Select All", "menu Red",
            "menu Same Color", "menu Select All", "menu Purple", "menu Without Color", "search A.sc", "menu Select All", "menu Blue", "save")
        assert {g.name: color(g) for g in Font.open(path) if color(g)} == {"alef-hb": COLORS["Purple"], "alpha": COLORS["Purple"], "A.sc": COLORS["Blue"]}
        run("menu Select All", "menu Greek", "menu Yellow", "menu Select Nothing", "menu Select Nothing", "menu Cyrillic", "save")
        found = {g.name: color(g) for g in Font.open(path) if color(g)}
        assert {n for n in found if found[n] == COLORS["Yellow"]} == {"alpha"}, found
    print("Seven colors and eleven filters work, and other private data stays")


if __name__ == "__main__":
    main()
