"""Convert Glyphs files with OttoFont, and compare the UFO and Designspace files with those of glyphsLib.

uv run --no-project --with glyphsLib==6.17.2 --with fonttools==4.69.1 python scripts/test_glyphs_import.py --ottofont build/release/ottofont
"""
import argparse
import logging
import random
import shutil
import subprocess
import tempfile
from pathlib import Path

import glyphsLib
from fontTools.designspaceLib import DesignSpaceDocument
from glyphsLib.classes import (GSAnchor, GSAxis, GSClass, GSComponent, GSCustomParameter, GSFeature, GSFeaturePrefix, GSFont, GSFontMaster, GSGlyph,
                               GSInstance, GSLayer, GSNode, GSPath)
from glyphsLib.types import Point
from ufoLib2 import Font

logging.disable(logging.CRITICAL)


def random_path(r):
    path, nodes = GSPath(), []
    kind = r.choice(["line", "curve", "curve", "qcurve"])
    for _ in range(r.randint(2, 5)):
        spot = lambda: (r.randint(-200, 900), r.choice([r.randint(-200, 900), r.randint(-400, 900) / 2]))
        ends = r.choice(["line", kind])
        for _ in range({"line": 0, "curve": 2, "qcurve": r.randint(1, 3)}[ends]): nodes.append(GSNode(spot(), "offcurve"))
        nodes.append(GSNode(spot(), ends, smooth=r.random() < .3))
    path.closed = r.random() < .85
    if not path.closed:
        while nodes[0].type == "offcurve": nodes.pop(0)
        nodes[0].type = "line"
        nodes[0].smooth = False
    path.nodes = nodes
    return path


def random_font(r, version):
    font = GSFont()
    font.format_version = version
    font.familyName = r.choice(["Test Sans", "Déjà “Vu”", "A/B"])
    font.upm = r.choice([1000, 2048])
    font.versionMajor, font.versionMinor = 1, 5
    count = r.choice([1, 2, 2, 3, 4])
    names = ["Light", "Regular", "Bold", "Condensed Bold"][:count] if count != 2 else r.choice([["Light", "Bold"], ["Regular", "Bold"]])
    axes = [GSAxis(name="Weight", tag="wght")] + ([GSAxis(name="Width", tag="wdth")] if count == 4 else [])
    if version == 3 or r.random() < .5: font.axes = axes
    places = {"Light": (20, 100), "Regular": (80, 100), "Bold": (170, 100), "Condensed Bold": (170, 60)}
    located = r.random() < .4
    masters = []
    for name in names:
        m = GSFontMaster()
        m.font = font
        m.name = name
        m.axes = list(places[name][:max(1, len(axes))]) if version == 3 else list(places[name])
        m.ascender, m.descender, m.xHeight, m.capHeight = r.randint(700, 900), -r.randint(150, 300), r.randint(400, 550), r.randint(600, 720)
        if located:
            user = {"Light": 300, "Regular": 400, "Bold": 700, "Condensed Bold": 700}[name]
            where = [{"Axis": "Weight", "Location": user}] + ([{"Axis": "Width", "Location": 75 if "Cond" in name else 100}] if len(axes) > 1 else [])
            m.customParameters["Axis Location"] = where
        masters.append(m)
    font.masters = masters
    if count == 4 and r.random() < .5: font.customParameters["Variable Font Origin"] = font.masters[0].id
    if count > 1:
        for style, value, weight in (("Light", 20, "Light"), ("Regular", 80, "Regular"), ("Medium", 110, "Medium"), ("Bold", 170, "Bold")):
            if r.random() < .3: continue
            i = GSInstance()
            i.name = style
            i.axes = [value, 100] if len(axes) > 1 or version == 2 else [value]
            i.weight = weight if version == 2 else {"Light": "Light", "Regular": "Regular", "Medium": "Medium", "Bold": "Bold"}[weight]
            if r.random() < .15: i.exports = False
            font.instances.append(i)
    glyphs = ["A", "B", "o.alt", "acutecomb", "ae-ar", "Aacute", "space", "_part"]
    for n in glyphs:
        g = GSGlyph(n)
        font.glyphs.append(g)
        codes = {"A": ["0041"], "B": ["0042", "0412"], "acutecomb": ["0301"], "ae-ar": ["06D5"], "Aacute": ["00C1"], "space": ["0020"]}.get(n)
        if codes: g.unicodes = codes
        if n == "_part": g.export = False
        if r.random() < .6: g.leftKerningGroup = r.choice(["A", "O", "x y"])
        if r.random() < .6: g.rightKerningGroup = r.choice(["A", "O", "H"])
        seed = r.random()
        for m in font.masters:
            q = random.Random(seed)
            layer = GSLayer()
            layer.layerId = layer.associatedMasterId = m.id
            layer.width = r.choice([r.randint(0, 900), 512.5])
            if n == "Aacute":
                for base in ("A", "acutecomb"):
                    c = GSComponent(base)
                    c.position = Point(r.randint(-50, 300), r.randint(-50, 300))
                    if r.random() < .3: c.scale = (r.choice([-1, 1.5, .8]), r.choice([1, .8]))
                    if r.random() < .3: c.rotation = r.choice([90, 180, 33])
                    layer.shapes.append(c)
            elif n != "space":
                for _ in range(q.randint(1, 3)): layer.shapes.append(random_path(q))
            for a in ("top", "_top", "bottom"):
                if q.random() < .4: layer.anchors.append(GSAnchor(a, Point(r.randint(0, 500), r.randint(-200, 800))))
            g.layers.append(layer)
        if r.random() < .3:
            extra = GSLayer()
            extra.name = "Try"
            extra.associatedMasterId = font.masters[0].id
            extra.width = 77
            g.layers.append(extra)
    for m in font.masters:
        for _ in range(r.randint(0, 8)):
            a = r.choice(glyphs + ["@MMK_L_A", "@MMK_L_O", "@MMK_L_H"])
            b = r.choice(glyphs + ["@MMK_R_A", "@MMK_R_O", "@MMK_R_x y"])
            font.setKerningForPair(m.id, a, b, r.choice([-40, 15, -7.5]))
    if r.random() < .7:
        font.classes.append(GSClass("Upper", "A B"))
        font.featurePrefixes.append(GSFeaturePrefix("Languagesystems", "languagesystem DFLT dflt;\nlanguagesystem latn dflt;"))
        font.features.append(GSFeature("ss01", 'sub A by B;\n# "quoted" \\ é'))
        off = GSFeature("ss02", "sub B by A;")
        off.disabled = True
        font.features.append(off)
    return font


def outline(glyph):
    return [[(p.x, p.y, p.type, p.smooth) for p in c] for c in glyph]


def close(a, b, slack=1e-6): return len(a) == len(b) and all(abs(x - y) <= slack for x, y in zip(a, b))


def compare(ours, theirs, label):
    a, b = DesignSpaceDocument.fromfile(ours), theirs
    # glyphsLib keeps axes that nothing varies along, and masters that share a place.
    moving = [x for x in b.axes if len({s.location[x.name] for s in b.sources}) > 1]
    assert [(x.name, x.tag) for x in a.axes] == [(x.name, x.tag) for x in moving], label
    for x, y in zip(a.axes, moving):
        assert close((x.minimum, x.default, x.maximum), (y.minimum, y.default, y.maximum), 1e-4), (label, x, y)
        for user in (y.minimum, y.default, y.maximum, (y.minimum + y.default) / 2, (y.maximum * 2 + y.default) / 3): assert abs(x.map_forward(user) - y.map_forward(user)) < 1e-3, (label, x.map, y.map)
    place = lambda s, axes: tuple(round(s.location[x.name], 4) for x in axes)
    left = {place(s, a.axes): Font.open(Path(ours).parent / s.filename) for s in a.sources}
    right = {place(s, moving): s.font for s in b.sources}
    assert left.keys() == right.keys(), (label, left.keys(), right.keys())
    styles = {(s.styleName, place(s, a.axes)) for s in a.instances}
    inside = {(s.styleName, place(s, moving)) for s in b.instances if all(x.map_forward(x.minimum) - 1e-6 <= s.location[x.name] <= x.map_forward(x.maximum) + 1e-6 for x in moving)}
    assert styles == inside, (label, styles, inside)
    for k in left: compare_ufo(left[k], right[k], f"{label} {k}")


def compare_ufo(u, v, label):
    for key in ("familyName", "styleName", "unitsPerEm", "ascender", "descender", "xHeight", "capHeight"):
        assert getattr(u.info, key) == getattr(v.info, key), (label, key, getattr(u.info, key), getattr(v.info, key))
    assert set(u.keys()) == set(v.keys()), label
    assert u.glyphOrder == v.glyphOrder, (label, u.glyphOrder, v.glyphOrder)
    for g in v:
        h, at = u[g.name], f"{label} {g.name}"
        assert abs(h.width - g.width) < 1e-6 and h.unicodes == g.unicodes, (at, h.width, g.width, h.unicodes, g.unicodes)
        assert outline(h) == outline(g), (at, outline(h), outline(g))
        assert [c.baseGlyph for c in h.components] == [c.baseGlyph for c in g.components], at
        assert all(close(c.transformation, d.transformation) for c, d in zip(h.components, g.components)), (at, h.components, g.components)
        assert [(p.name, p.x, p.y) for p in h.anchors] == [(p.name, p.x, p.y) for p in g.anchors], at
    groups = lambda f: {k: list(m) for k, m in f.groups.items() if k.startswith("public.kern") and m}
    assert groups(u) == groups(v), (label, groups(u), groups(v))
    # Pairs with groups that no glyph is in have no effect.
    known = {k: x for k, x in v.kerning.items() if all(not s.startswith("public.kern") or v.groups.get(s) for s in k)}
    assert dict(u.kerning) == known, (label, dict(u.kerning), known)
    if "_part" in u: assert u.lib.get("public.skipExportGlyphs") == ["_part"], (label, dict(u.lib))


def package(font_path, folder):
    import openstep_plist
    data = openstep_plist.loads(font_path.read_text(), use_numbers=False)
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "glyphs").mkdir(parents=True)
    glyphs = data.pop("glyphs")
    (folder / "fontinfo.plist").write_text(openstep_plist.dumps(data))
    (folder / "order.plist").write_text(openstep_plist.dumps([g["glyphname"] for g in glyphs]))
    for i, g in enumerate(glyphs): (folder / "glyphs" / f"g{(i * 5) % 97}.glyph").write_text(openstep_plist.dumps(g))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--count", type=int, default=60)
    args = parser.parse_args()
    binary = args.ottofont.resolve()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        (folder / "s.txt").write_text("save\n")

        def convert(name, wrong=None, lines="save\n"):
            (folder / "s.txt").write_text(lines)
            for old in folder.glob("* UFO*"): shutil.rmtree(old)
            done = subprocess.run([binary, "script", "s.txt", name], cwd=folder, capture_output=True, text=True, timeout=60)
            if wrong is None: assert done.returncode == 0, (name, done.stderr)
            else:
                assert done.returncode != 0 and wrong in done.stderr, (wrong, done.stderr)
                assert not list(folder.glob("* UFO*")), wrong
                return None
            made = folder / f"{name} UFO"
            spaces = list(made.glob("*.designspace"))
            return spaces[0] if spaces else next(made.glob("*.ufo"))

        families = 0
        for i in range(args.count):
            r = random.Random(args.seed * 1000 + i)
            version = r.choice([2, 3])
            font = random_font(r, version)
            path = folder / "f.glyphs"
            font.save(path)
            before = path.read_bytes()
            theirs = glyphsLib.to_designspace(GSFont(path), minimal=True, propagate_anchors=False)
            name = "f.glyphs"
            if version == 3 and r.random() < .3: package(path, folder / "f.glyphspackage"); name = "f.glyphspackage"
            ours = convert(name)
            label = f"seed {args.seed * 1000 + i} version {version}"
            if ours.suffix == ".designspace": families += 1; compare(ours, theirs, label)
            else: assert len(theirs.sources) == 1, label; compare_ufo(Font.open(ours), theirs.sources[0].font, label)
            assert path.read_bytes() == before
            text = (ours if ours.suffix == ".ufo" else next(ours.parent.glob("*.ufo"))) / "features.fea"
            assert text.exists() == bool(font.features), label
            if font.features: assert 'sub A by B;\n# "quoted" \\ é' in text.read_text() and "ss02" not in text.read_text() and "@Upper = [ A B" in text.read_text(), text.read_text()

        (folder / "h.glyphs").write_text(HAND)
        made = convert("h.glyphs")
        f = Font.open(made)
        assert outline(f["a"]) == [[(0, 0, "line", False), (100, 0, "line", True), (110, 0, None, False), (150, 40, None, False), (150, 90, "curve", True)]], outline(f["a"])
        assert f["a"].unicodes == [97, 0x1F600] and f.info.italicAngle == -12 and f.info.copyright == 'It’s "ours"' and f.info.xHeight == 0
        assert len(f.layers["public.background"]["a"]) == 1
        assert [(g.x, g.y, g.angle) for g in f["a"].guidelines] == [(5, 6, 315)]
        assert dict(f.kerning) == {("public.kern1.alef", "public.kern2.beh"): -30} and f.groups["public.kern1.alef"] == ["alef-ar"] and f.groups["public.kern2.beh"] == ["beh-ar"], (dict(f.kerning), dict(f.groups))
        mark = made / "features.fea"
        mark.write_text("# mine")
        done = subprocess.run([binary, "script", "s.txt", "h.glyphs"], cwd=folder, capture_output=True, text=True, timeout=60)
        assert done.returncode == 0 and mark.read_text() == "# mine" and (folder / "h.glyphs UFO 2").is_dir()

        source = HAND.splitlines(keepends=True)
        for text, wrong in (("", "ends too early"), ("{", "ends too early"), ("{a = 1;} x", "after the end"), ("{a = (1,2;", "ends too early"), ("{a 1;}", "f.glyphs:1"), ("{a = 1;}", "not a Glyphs file"), ("(" * 5000, "too deeply"),
                            (HAND.replace(".formatVersion = 3;", ".formatVersion = 9;"), "not supported"), ("".join(source[:-9]), "too early"), (HAND.replace('glyphname = "beh-ar"', "glyphname = a"), "same name")):
            (folder / "f.glyphs").write_text(text)
            convert("f.glyphs", wrong=wrong)
        done = subprocess.run([binary, "info", "h.glyphs"], cwd=folder, capture_output=True, text=True, timeout=60)
        assert done.returncode != 0 and not (folder / "h.glyphs UFO 3").exists() and len(list(folder.glob("h.glyphs UFO*"))) == 0 or done.returncode != 0
        r = random.Random(args.seed)
        for i in range(60):
            cut = bytearray(HAND.encode())
            for _ in range(r.randint(1, 4)):
                at = r.randrange(len(cut))
                if r.random() < .5: cut[at] = r.choice(b'(){};=,"\\ 9az\xff')
                else: del cut[at:at + r.randint(1, 30)]
            (folder / "f.glyphs").write_bytes(cut)
            done = subprocess.run([binary, "script", "s.txt", "f.glyphs"], cwd=folder, capture_output=True, timeout=60)
            assert done.returncode in (0, 1), (i, done.returncode, done.stderr[-300:])
    print(f"{args.count} Glyphs files, {families} with several masters, convert as in glyphsLib")


HAND = r'''// !$*UTF8*$!
{
.appVersion = "3260";
.formatVersion = 3;
axes = ({name = Weight;tag = wght;});
familyName = "Hand";
fontMaster = (
{
axesValues = (100);
id = m01;
metricValues = ({pos = 12;},{over = 16;pos = 800;},{},{pos = -200;});
name = Regular;
}
);
glyphs = (
{
glyphname = a;
unicode = (97,128512);
layers = (
{
anchors = ({name = top;pos = (50,90);});
background = {shapes = ({closed = 1;nodes = ((0,0,l),(9,0,l),(9,9,l));});};
guides = ({angle = -45;pos = (5,6);});
layerId = m01;
shapes = (
{
closed = 1;
nodes = (
(100,0,ls),
(110,0,o),
(150,40,o),
(150,90,cs),
(0,0,l)
);
}
);
width = 200;
},
{
associatedMasterId = m01;
attr = {coordinates = (50);};
layerId = "X-1";
name = "{50}";
width = 180;
}
);
},
{
glyphname = "alef-ar";
kernLeft = alef;
layers = ({layerId = m01;width = 300;});
unicode = 1575;
},
{
glyphname = "beh-ar";
kernRight = beh;
layers = ({layerId = m01;width = 400;});
unicode = 1576;
}
);
kerningRTL = {
m01 = {
"@MMK_R_alef" = {
"@MMK_L_beh" = -30;
};
};
};
metrics = ({type = "italic angle";},{type = ascender;},{type = "x-height";},{type = descender;});
properties = ({key = copyrights;values = ({language = dflt;value = "It\U2019s \"ours\"";});});
unitsPerEm = 1000;
versionMajor = 1;
versionMinor = 0;
}
'''

if __name__ == "__main__":
    main()
