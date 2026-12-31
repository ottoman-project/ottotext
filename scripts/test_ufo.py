"""Open, edit and save UFO fonts with OttoFont, and read the results with ufoLib2."""

import argparse
import json
import plistlib
import shutil
import subprocess
import tempfile
from pathlib import Path

HEAD = '<?xml version="1.0" encoding="UTF-8"?>\n'
PLIST = HEAD + '<plist version="1.0">\n'
READER = """
import json, sys, ufoLib2
font = ufoLib2.Font.open(sys.argv[1], validate=True)
print(json.dumps({"order": font.glyphOrder, "names": sorted(font.keys()), "widths": {g.name: g.width for g in font},
    "codes": {g.name: g.unicodes for g in font}, "bases": {g.name: [c.baseGlyph for c in g.components] for g in font},
    "points": {g.name: [[p.x, p.y, p.segmentType, p.smooth] for c in g for p in c] for g in font},
    "anchors": {g.name: [[a.x, a.y, a.name] for a in g.anchors] for g in font},
    "libs": {g.name: dict(g.lib) for g in font}, "notes": {g.name: g.note for g in font},
    "groups": font.groups, "kerning": [[*k, v] for k, v in sorted(font.kerning.items())],
    "ascender": font.info.ascender, "units": font.info.unitsPerEm, "layers": font.layers.layerOrder}))
"""


def glif(name, body):
    return f'{HEAD}<glyph name="{name}" format="2">\n{body}</glyph>\n'


def make_font(root):
    files = {
        "metainfo.plist": PLIST + "<dict><key>creator</key><string>test</string><key>formatVersion</key><integer>3</integer></dict></plist>\n",
        "layercontents.plist": PLIST + "<array><array><string>fore</string><string>glyphs</string></array><array><string>sketch</string><string>glyphs.sketch</string></array></array></plist>\n",
        "fontinfo.plist": PLIST + "<dict>\n\t<key>familyName</key><string>\u0106evapi &amp; Co</string>\n\t<!-- keep me -->\n\t<key>unitsPerEm</key>\n\t<integer>1000</integer>\n\t<key>openTypeOS2WeightClass</key><integer>400</integer>\n</dict></plist>\n",
        "lib.plist": PLIST + "<dict><key>public.glyphOrder</key><array><string>.notdef</string><string>ghost</string><string>B</string><string>A</string></array>\n<key>public.postscriptNames</key><dict><key>A</key><string>A.ps</string></dict><key>com.other</key><data>AAEC</data></dict></plist>\n",
        "groups.plist": PLIST + "<dict><key>public.kern1.A</key><array><string>A</string><string>Aacute</string></array></dict></plist>\n",
        "kerning.plist": PLIST + "<dict><key>B</key><dict><key>A</key><integer>-20</integer></dict><key>A</key><dict><key>B</key><real>-7.5</real></dict></dict></plist>\n",
        "features.fea": "feature liga { sub A B by A; } liga;\n",
        "data/com.other/deep/file.bin": "\0\1",
        "glyphs.sketch/contents.plist": PLIST + "<dict><key>A</key><string>A_.glif</string></dict></plist>\n",
        "glyphs.sketch/A_.glif": glif("A", ""),
        "glyphs/contents.plist": PLIST + "<dict>\n\t<key>.notdef</key>\n\t<string>_notdef.glif</string>\n\t<key>A</key>\n\t<string>A_.glif</string>\n\t<key>Aacute</key>\n\t<string>A_acute.glif</string>\n\t<key>B</key>\n\t<string>B_.glif</string>\n</dict></plist>\n",
        "glyphs/_notdef.glif": glif(".notdef", ' <advance width="500"/>\n'),
        "glyphs/A_.glif": glif("A", """\t<advance width="600.5"/><unicode hex="0041"/>
  <note>two
lines &lt;here&gt;</note>
  <anchor x="300" y="700" name="top"/>
  <outline>
    <contour><point x="0" y="0" type="curve" smooth="yes"/><point x="10" y="0" type="line"/><point x="20" y="10"/><point x="30" y="-.5"/></contour>
    <contour><point x="1" y="1"/><point x="2" y="2" type="qcurve"/><point x="3" y="1" type="line" name="p"/></contour>
    <contour><point x="1" y="1" type="move"/><point x="2" y="2" type="line"/></contour>
  </outline>
  <lib><dict><key>com.other.key</key><array><integer>1</integer><string>x</string></array></dict></lib>
"""),
        "glyphs/A_acute.glif": glif("Aacute", '  <advance width="600"/><unicode hex="00C1"/><outline><component base="A" xOffset="5"/></outline>\n'),
        "glyphs/B_.glif": glif("B", '  <advance width="550"/><unicode hex="0042"/>\n'),
    }
    for name, value in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)


def contents(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ottofont", type=Path, required=True)
    parser.add_argument("--uv", default="uv")
    args = parser.parse_args()
    program = args.ottofont.resolve()
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)

        def script(text, font=None, fails=None):
            path = temp / "script.txt"
            path.write_text(text)
            result = subprocess.run([program, "script", path, *([font] if font else [])], capture_output=True, text=True, cwd=temp)
            if fails:
                assert result.returncode == 1 and fails in result.stderr, (text, result)
            else:
                assert result.returncode == 0, (text, result.stderr)

        def read(path):
            result = subprocess.run([args.uv, "run", "--no-project", "--with", "ufoLib2==0.18.1", "--with", "fonttools==4.60.1", "python", "-c", READER, path],
                                    capture_output=True, text=True)
            assert result.returncode == 0, result.stderr
            return json.loads(result.stdout)

        font = temp / "test.ufo"
        make_font(font)
        original = contents(font)
        before = read(font)
        script("save\nwidth A 700\nundo\nsave\n", font)
        assert contents(font) == original

        script("width A 700\nsave\n", font)
        now = contents(font)
        assert [n for n in now if now[n] != original.get(n)] == ["glyphs/A_.glif"] and now.keys() == original.keys()
        after = read(font)
        assert after["widths"]["A"] == 700
        for key in before:
            assert key == "widths" or after[key] == before[key], key
        first = now
        script("width A 600.5\nsave\n", font)
        assert read(font) == before

        script("rename A Alfa&B\nsave\n", font)
        now = contents(font)
        assert {n for n in now if now[n] != first[n]} == {"glyphs/A_.glif", "glyphs/A_acute.glif", "glyphs/contents.plist", "glyphs.sketch/A_.glif", "glyphs.sketch/contents.plist", "groups.plist", "kerning.plist", "lib.plist"}, sorted(n for n in now if now[n] != first[n])
        assert plistlib.loads(now["glyphs.sketch/contents.plist"]) == {"Alfa&B": "A_.glif"} and b'name="Alfa&amp;B"' in now["glyphs.sketch/A_.glif"]
        renamed = read(font)
        assert renamed["bases"]["Aacute"] == ["Alfa&B"] and renamed["groups"] == {"public.kern1.A": ["Alfa&B", "Aacute"]}
        assert renamed["kerning"] == [["Alfa&B", "B", -7.5], ["B", "Alfa&B", -20]]
        library = plistlib.loads(now["lib.plist"])
        assert library["public.glyphOrder"] == [".notdef", "ghost", "B", "Alfa&B"]
        assert library["public.postscriptNames"] == {"Alfa&B": "A.ps"} and library["com.other"] == b"\0\1\2"

        script("delete B\nadd b 400\nadd Con 1\nadd con 2\nascender 810.5\nsave\nundo\nundo\nundo\nundo\nundo\nsave\nredo\nredo\nredo\nredo\nredo\nsave\n", font)
        final = read(font)
        assert set(final["names"]) == {".notdef", "Alfa&B", "Aacute", "b", "Con", "con"} and final["ascender"] == 810.5
        files = plistlib.loads((font / "glyphs/contents.plist").read_bytes())
        assert "B" not in files and not (font / "glyphs/B_.glif").exists()
        assert files["con"] == "_con.glif" and files["Con"] == "C_on.glif", files
        assert {p.name for p in (font / "glyphs").iterdir()} == {"contents.plist", *files.values()}
        assert plistlib.loads((font / "lib.plist").read_bytes())["public.glyphOrder"][-1] == "ghost"
        info = (font / "fontinfo.plist").read_text()
        assert "<!-- keep me -->" in info and "\t<key>openTypeOS2WeightClass</key><integer>400</integer>" in info

        old = contents(font)
        script("width b 401\nsave-as copy.ufo\nwidth b 402\nsave\n", font)
        assert contents(font) == old and read(temp / "copy.ufo")["widths"]["b"] == 402
        assert (temp / "copy.ufo/data/com.other/deep/file.bin").read_bytes() == b"\0\1"
        script("save-as copy.ufo\n", font, fails="already exists")

        shutil.rmtree(temp / "copy.ufo")
        shutil.copytree(font, temp / "copy.ufo")
        path = temp / "copy.ufo/glyphs/b.glif"
        for changed in ("glyphs/b.glif", "glyphs/contents.plist"):
            edit = "delete b\n" if "contents" in changed else "width b 9\n"
            script(f"{edit}append-line-to copy.ufo/{changed}\nsave\n", temp / "copy.ufo", fails="Another program changed")
            assert path.exists() and b'width="400"' in path.read_bytes()
        script("width b 9\nappend-line-to copy.ufo/lib.plist\nsave\n", temp / "copy.ufo")
        script("add c 1\nappend-line-to copy.ufo/glyphs/c.glif\nsave\n", temp / "copy.ufo", fails="Another program changed")
        script("width b 10\nappend-line-to copy.ufo/glyphs/b.glif\noverwrite\nwidth b 11\nsave\n", temp / "copy.ufo")
        assert b'width="11"' in path.read_bytes()

        script("new fresh.ufo\nadd space 250\nadd A 600\nsave\nwidth A 610\nsave\n")
        fresh = read(temp / "fresh.ufo")
        assert fresh["order"] == ["space", "A"] and fresh["widths"] == {"space": 250, "A": 610} and fresh["units"] == 1000

        def broken(name, change, message):
            bad = temp / "bad.ufo"
            shutil.rmtree(bad, ignore_errors=True)
            make_font(bad)
            target = bad / name
            if change is None:
                target.unlink()
            else:
                target.write_bytes(change(target.read_bytes()))
            result = subprocess.run([program, "info", bad], capture_output=True, text=True)
            assert result.returncode == 1 and message in result.stderr, (name, message, result)

        broken("metainfo.plist", None, "not a UFO")
        broken("metainfo.plist", lambda b: b.replace(b">3<", b">2<"), "older UFO")
        broken("glyphs/A_.glif", None, "glyphs/A_.glif: This was not found")
        broken("glyphs/A_.glif", lambda b: b.replace(b'x="20"', b'x="nan"'), "glyphs/A_.glif:")
        broken("glyphs/A_.glif", lambda b: b.replace(b'type="line"', b'type="move"', 1), "Only the first point")
        broken("glyphs/A_.glif", lambda b: b.replace(b"0041", b"D8000000"), "code point")
        broken("glyphs/contents.plist", lambda b: b.replace(b"B_.glif", b"../lib.plist"), "cannot be used")
        broken("lib.plist", lambda b: b[:-20], "lib.plist:")
        source = (temp / "bad.ufo/glyphs/A_.glif").read_bytes()
        for end in range(0, len(source), 7):
            broken("glyphs/A_.glif", lambda b: b[:end], "glyphs/A_.glif")
    print("UFO files: all checks passed")


if __name__ == "__main__":
    main()
