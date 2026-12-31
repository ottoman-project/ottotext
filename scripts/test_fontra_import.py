"""Convert Fontra folders with OttoFont, and compare the UFO files with what the folders say.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 python scripts/test_fontra_import.py --ottofont build/release/ottofont
"""
import argparse
import csv
import hashlib
import json
import random
import shutil
import subprocess
import tempfile
from pathlib import Path

from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.misc.transform import DecomposedTransform
from ufoLib2 import Font

NAMES = ["A", "B", "Aacute", "acutecomb", "a.alt", "space", "beh-ar"]
CODES = {"A": [0x41, 0x391], "B": [0x42], "Aacute": [0xC1], "acutecomb": [0x301], "space": [0x20], "beh-ar": [0x628]}


def random_contour(r):
    spot = lambda: (r.randint(-300, 900), r.choice([r.randint(-300, 900), r.randint(-600, 1800) / 2]))
    closed = r.random() < .8
    pieces = []
    for i in range(r.randint(2, 5)):
        kind = r.choice(["line", "curve", "qcurve"]) if closed or i else "move"
        off = {"line": 0, "move": 0, "curve": 2, "qcurve": r.randint(1, 3)}[kind]
        pieces.append((kind, [spot() for _ in range(off)], spot(), r.random() < .3))
    theirs, ours = [], []
    for kind, off, on, smooth in pieces:
        for x, y in off:
            theirs.append({"x": x, "y": y, "type": "cubic" if kind == "curve" else "quad"})
            ours.append((x, y, None, False))
        theirs.append({"x": on[0], "y": on[1]} | ({"smooth": True} if smooth else {}))
        ours.append((*on, kind, smooth))
    if closed:
        k = r.randrange(len(theirs))
        theirs, ours = theirs[k:] + theirs[:k], ours[k:] + ours[:k]
    return {"points": theirs} | ({"isClosed": True} if closed else {}), ours


def turned(points):
    if points[0][2] == "move": return [tuple(points)]
    return min([tuple(points[k:] + points[:k])] for k in range(len(points)) if points[k][2])


def write(folder, r):
    """A random font, with what the UFO files should have: {place: {"glyphs", "kerning", "groups", "style"}}."""
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "glyphs").mkdir(parents=True)
    axes = r.choice([[], ["Weight"], ["Weight", "Width"]])
    made = []
    if "Weight" in axes: made.append({"name": "Weight", "label": "Weight", "tag": "wght", "minValue": 100, "defaultValue": 400, "maxValue": 900} | ({"mapping": [[100, 20], [400, 80], [900, 200]]} if r.random() < .6 else {}))
    if "Width" in axes: made.append({"name": "Width", "label": "Width", "tag": "wdth", "minValue": 50, "defaultValue": 100, "maxValue": 100})
    design = lambda a, v: dict(a["mapping"])[v] if a.get("mapping") else v
    places = [{}]
    if "Weight" in axes: places += [{"Weight": design(made[0], 100)}, {"Weight": design(made[0], 900)}]
    if "Width" in axes: places += [{"Width": 50}, {"Weight": design(made[0], 900), "Width": 50}]
    r.shuffle(places)
    full = lambda p: tuple(float(p.get(a["name"], design(a, a["defaultValue"]))) for a in made)
    ids = [f"s{i}" for i in range(len(places))]
    sources = {i: {"name": f"Style {i}", "location": p, "italicAngle": 0, "lineMetricsHorizontalLayout": {"ascender": {"value": r.randint(700, 900), "zone": 16}, "descender": {"value": -r.randint(100, 300)}}} for i, p in zip(ids, places)}
    sources["sparse"] = {"name": "Between", "isSparse": True, "location": {"Weight": 100} if axes else {}}
    data = {"unitsPerEm": 1000, "fontInfo": {"familyName": "Fontra Test", "copyright": "Someone; and \"others\""}, "axes": {"axes": made}, "sources": sources}
    (folder / "font-data.json").write_text(json.dumps(data, indent=0))
    want = {full(p): {"style": sources[i]["name"], "glyphs": {}, "kerning": {}, "ascender": sources[i]["lineMetricsHorizontalLayout"]["ascender"]["value"]} for i, p in zip(ids, places)}
    with open(folder / "glyph-info.csv", "w", newline="") as f:
        out = csv.writer(f, delimiter=";", lineterminator="\n")
        out.writerow(["glyph name", "code points"])
        for n in NAMES: out.writerow([n, ",".join(f"U+{c:04X}" for c in CODES.get(n, []))])
    for number, n in enumerate(NAMES + ["left.over"]):
        layers, entries = {}, []
        for i, p in zip(ids, places):
            seed = r.random()
            width = r.choice([r.randint(0, 900), 333.5])
            glyph, expected = {"xAdvance": width}, {"width": width, "contours": [], "components": [], "anchors": []}
            if n == "Aacute":
                glyph["components"] = []
                for base in ("A", "acutecomb"):
                    t = {k: r.choice(v) for k, v in {"translateX": [30, -12.5], "translateY": [200], "rotation": [90, 33], "scaleX": [-1, .5], "scaleY": [2], "skewX": [20], "skewY": [-10], "tCenterX": [100], "tCenterY": [50]}.items() if r.random() < .4}
                    glyph["components"].append({"name": base} | ({"transformation": t} if t else {}))
                    expected["components"].append((base, tuple(DecomposedTransform(**t).toTransform())))
            elif n != "space":
                pairs = [random_contour(random.Random(seed + k)) for k in range(2)]
                glyph["path"] = {"contours": [a for a, _ in pairs]}
                expected["contours"] = [turned(b) for _, b in pairs]
            if r.random() < .5:
                glyph["anchors"] = [{"name": "top", "x": 10, "y": 20.5}]
                expected["anchors"] = [("top", 10, 20.5)]
            layers[i] = {"glyph": glyph}
            entries.append({"name": "", "layerName": i} | ({"locationBase": i} if r.random() < .5 else {"location": p}))
            if n in NAMES: want[full(p)]["glyphs"][n] = expected
        layers["off"] = {"glyph": {"xAdvance": 1}}
        entries.insert(0, {"name": "off", "layerName": "off", "inactive": True})
        (folder / "glyphs" / f"{n}^{number}.json").write_text(json.dumps({"name": n, "sources": entries, "layers": layers}, indent=0))
    groups1, groups2 = {"A": ["A", "Aacute"], "b;x": ["B"]}, {"A": ["A", "Aacute"], "beh": ["beh-ar"]}
    rows = ["TYPE", "vkrn", "", "VALUES", "side1;side2;" + ";".join(ids), "A;B" + ";-999" * len(ids), "", "TYPE", "kern", "", "GROUPS1", "A;A;Aacute", '"b;x";B', "", "GROUPS2", "A;A;Aacute", "beh;beh-ar", "", "VALUES", "side1;side2;" + ";".join(ids)]
    for a, b in (("A", "B"), ("@A", "@beh"), ("@b;x", "A"), ("B", "@A")):
        values = [r.choice([None, r.randint(-90, 50), -12.5]) for _ in ids]
        first, second = a.replace("@", "public.kern1."), b.replace("@", "public.kern2.")
        rows.append((f'"{a}"' if ";" in a else a) + f";{b};" + ";".join("" if v is None else str(v) for v in values))
        for v, p in zip(values, places):
            if v is not None: want[full(p)]["kerning"][first, second] = v
    if r.random() < .8: (folder / "kerning.csv").write_text("\n".join(rows) + "\n")
    else:
        for w in want.values(): w["kerning"] = {}
    (folder / "features.txt").write_text("feature ss01 { sub A by B; } ss01;\n")
    return made, want, full({})


def fingerprint(folder): return {p.relative_to(folder): hashlib.sha256(p.read_bytes()).digest() for p in folder.rglob("*") if p.is_file()}


def check_font(font, want, label):
    assert font.info.styleName == want["style"] and font.info.familyName == "Fontra Test" and font.info.ascender == want["ascender"], label
    assert font.info.copyright == 'Someone; and "others"', label
    assert font.glyphOrder == NAMES and set(font.keys()) == set(NAMES), (label, font.glyphOrder)
    assert font.features.text == "feature ss01 { sub A by B; } ss01;\n", label
    for n, g in want["glyphs"].items():
        h, at = font[n], f"{label} {n}"
        assert h.width == g["width"] and h.unicodes == CODES.get(n, []), at
        assert [turned([(p.x, p.y, p.type, p.smooth) for p in c]) for c in h] == g["contours"], (at, g["contours"], [[(p.x, p.y, p.type, p.smooth) for p in c] for c in h])
        assert [c.baseGlyph for c in h.components] == [b for b, _ in g["components"]], at
        for c, (_, t) in zip(h.components, g["components"]): assert all(abs(x - y) < 1e-6 for x, y in zip(c.transformation, t)), (at, c.transformation, t)
        assert [(a.name, a.x, a.y) for a in h.anchors] == g["anchors"], at
    kerning = {tuple(s.replace("b;x", "b;x") for s in k): v for k, v in font.kerning.items()}
    assert kerning == want["kerning"], (label, kerning, want["kerning"])
    if kerning: assert font.groups["public.kern1.A"] == ["A", "Aacute"] and font.groups["public.kern2.beh"] == ["beh-ar"], (label, dict(font.groups))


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
        source = folder / "f.fontra"

        def convert(wrong=None):
            for old in folder.glob("* UFO*"): shutil.rmtree(old)
            done = subprocess.run([binary, "script", "s.txt", "f.fontra"], cwd=folder, capture_output=True, text=True, timeout=60)
            if wrong is not None:
                assert done.returncode == 1 and wrong in done.stderr and not list(folder.glob("* UFO*")), (wrong, done.returncode, done.stderr)
                return None
            assert done.returncode == 0, done.stderr
            return folder / "f.fontra UFO"

        for i in range(args.count):
            axes, want, main_place = write(source, random.Random(args.seed * 1000 + i))
            before = fingerprint(source)
            made = convert()
            label = f"seed {args.seed * 1000 + i}"
            assert fingerprint(source) == before, label
            if len(want) == 1: check_font(Font.open(next(made.glob("*.ufo"))), want[()], label); continue
            space = DesignSpaceDocument.fromfile(next(made.glob("*.designspace")))
            assert [(a.name, a.tag, a.minimum, a.default, a.maximum) for a in space.axes] == [(a["name"], a["tag"], a["minValue"], a["defaultValue"], a["maxValue"]) for a in axes], label
            assert [[list(p) for p in a.map] for a in space.axes] == [a.get("mapping", []) for a in axes], label
            found = {tuple(s.location[a.name] for a in space.axes): s for s in space.sources}
            assert found.keys() == want.keys(), (label, found.keys(), want.keys())
            assert tuple(space.findDefault().location[a.name] for a in space.axes) == main_place, label
            for place, s in found.items(): check_font(Font.open(made / s.filename), want[place], f"{label} {place}")

        def damaged(change, wrong):
            write(source, random.Random(5))
            change()
            convert(wrong)
        damaged(lambda: (source / "font-data.json").unlink(), "font-data.json")
        damaged(lambda: (source / "glyph-info.csv").unlink(), "glyph-info.csv")
        damaged(lambda: (source / "font-data.json").write_text('{"axes": '), "font-data.json")
        damaged(lambda: next((source / "glyphs").glob("A^*")).write_text("[1, 2"), "A^0.json")
        damaged(lambda: shutil.copy(source / "glyphs" / "A^0.json", source / "glyphs" / "again.json"), "same glyph")
        damaged(lambda: (source / "glyph-info.csv").write_bytes(b"a;b\n\xff;U+41\n"), "UTF-8")
        r = random.Random(args.seed)
        for i in range(60):
            write(source, r)
            path = r.choice([source / "font-data.json", source / "glyph-info.csv", source / "kerning.csv", source / "glyphs" / "A^0.json", source / "glyphs" / "Aacute^2.json"])
            data = bytearray(path.read_bytes() if path.exists() else b"VALUES\n")
            for _ in range(r.randint(1, 4)):
                at = r.randrange(len(data))
                if r.random() < .5: data[at] = r.choice(b'[]{}:,;"\\ 9e-\xff')
                else: del data[at:at + r.randint(1, 30)]
            path.write_bytes(data)
            done = subprocess.run([binary, "script", "s.txt", "f.fontra"], cwd=folder, capture_output=True, timeout=60)
            assert done.returncode in (0, 1), (i, done.returncode, done.stderr[-300:])
    print(f"{args.count} Fontra folders convert as written")


if __name__ == "__main__":
    main()
