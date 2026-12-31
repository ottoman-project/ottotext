"""Change the layers of random UFO fonts with OttoFont, and compare them with a simple model through ufoLib2.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 python scripts/test_layers.py --ottofont build/release/ottofont
"""
import argparse
import copy
import plistlib
import random
import shutil
import subprocess
import tempfile
from pathlib import Path

from ufoLib2 import Font
from ufoLib2.objects import Component


def draw(g, r, codes=()):
    g.width = r.randint(100, 900)
    g.unicodes = list(codes)
    pen = g.getPen()
    for _ in range(r.randint(1, 2)):
        x, y = r.randint(0, 400), r.randint(0, 400)
        pen.moveTo((x, y)); pen.lineTo((x + 90, y)); pen.lineTo((x + 40, y + 70)); pen.closePath()


def seen(g): return (g.width, tuple(tuple((p.x, p.y, p.segmentType) for p in c) for c in g))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--count", type=int, default=60)
    args = parser.parse_args()
    binary = args.ottofont.resolve()
    steps = 0
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)

        def run(lines, path, wrong=None):
            (temp / "s.txt").write_text("\n".join(lines) + "\n")
            done = subprocess.run([binary, "script", "s.txt", path.name], cwd=temp, capture_output=True, text=True, timeout=60)
            if wrong is None: assert done.returncode == 0, (lines, done.stderr)
            else: assert done.returncode != 0 and wrong in done.stderr, done.stderr

        def check(path, model, orphans, main_name, note):
            f = Font.open(path, validate=True)
            assert f.layers.defaultLayer.name == main_name, note
            for layer in f.layers:
                want = {n: g[layer.name] for n, g in model.items() if layer.name in g}
                want = {**{n: v for n, v in orphans.get(layer.name, {}).items() if n not in want}, **want}
                assert {g.name: seen(g) for g in layer} == want, (note, layer.name)
            names = {l for g in model.values() for l in g}
            assert names <= set(f.layers.keys()), (note, names)
            folders = [folder for _, folder in plistlib.loads((path / "layercontents.plist").read_bytes())]
            assert len({n.lower() for n in folders}) == len(folders), note
            for folder in folders:
                listed = plistlib.loads((path / folder / "contents.plist").read_bytes())
                assert len(set(listed.values())) == len(listed) and all((path / folder / n).exists() for n in listed.values()), note

        for seed in range(args.seed, args.seed + args.count):
            r = random.Random(seed)
            path = temp / f"{seed}.ufo"
            f = Font()
            f.info.familyName, f.info.styleName = "Layers", "Regular"
            main_name = r.choice(["public.default", "fore"])
            if main_name != "public.default": f.renameLayer("public.default", main_name)
            names = [f"g{i}" for i in range(5)] + ["A", "a"]
            for i, n in enumerate(names): draw(f.newGlyph(n), r, [0x61 + i])
            layers = r.sample(["public.background", "Sketch", "sketch", "Older one", "é/x"], r.randint(0, 3))
            orphans = {}
            for l in layers:
                layer = f.newLayer(l)
                for n in names:
                    if r.random() < .5: draw(layer.newGlyph(n), r)
                for n in ("orphan", "other"):
                    if r.random() < .6: draw(layer.newGlyph(n), r); orphans.setdefault(l, {})[n] = seen(layer[n])
            f.save(path)
            model = {n: {l.name: seen(l[n]) for l in f.layers if n in l} for n in names}
            before = {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()}
            run(["save"], path)
            assert before == {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()}, seed

            for _ in range(3):
                lines, past, future, layer = [], [], [], "public.background"
                for _ in range(r.randint(3, 14)):
                    steps += 1
                    what = r.choice(["copy", "copy", "swap", "clear", "rename", "delete", "width", "layer", "undo", "redo", "save"])
                    old = copy.deepcopy(model)
                    n = r.choice(sorted(model)) if model else None
                    if what == "layer":
                        layer = r.choice(["public.background", "Sketch", "sketch", "Older one", "é/x", "CON"])
                        lines.append(f"layer {layer}")
                    elif what == "undo" and past: future.append(model); model = past.pop(); lines.append("undo")
                    elif what == "redo" and future: past.append(model); model = future.pop(); lines.append("redo")
                    elif what == "save":
                        lines.append("save")
                        for l, held in orphans.items():
                            for name in [x for x in held if l in model.get(x, {})]: del held[name]
                    elif n and what in ("copy", "swap", "clear", "rename", "delete", "width"):
                        g = model[n]
                        if what == "copy": lines += [f"open {n}", "menu Copy to Layer"]; g[layer] = g[main_name]
                        elif what == "swap":
                            lines += [f"open {n}", "menu Swap with Layer"]
                            if layer in g: g[layer], g[main_name] = g[main_name], g[layer]
                        elif what == "clear": lines += [f"open {n}", "menu Clear Layer"]; g.pop(layer, None)
                        elif what == "width": lines += [f"width {n} 77"]; g[main_name] = (77, g[main_name][1])
                        elif what == "delete": lines.append(f"delete {n}"); del model[n]
                        else:
                            new = r.choice([x for x in ("orphan", "other", "New", "new", "g0", "A") if x not in model] or [n])
                            lines.append(f"rename {n} {new}")
                            model[new] = model.pop(n)
                        if model != old: past.append(old); future = []
                run([*lines, "save"], path)
                for l, held in orphans.items():
                    for name in [x for x in held if l in model.get(x, {})]: del held[name]
                check(path, model, orphans, main_name, (seed, lines))
                # A glyph that now has the name of a lone drawing takes it over when the font opens again.
                for l, held in orphans.items():
                    for name in [x for x in held if x in model]: model[name][l] = held.pop(name)
            shutil.rmtree(path)

        path = temp / "f.ufo"
        f = Font()
        r = random.Random(1)
        for n in ("A", "Aacute"): draw(f.newGlyph(n), r)
        back = f.newLayer("public.background")
        back.newGlyph("Aacute").components.append(Component("A"))
        back["Aacute"].lib["k"] = "v"
        f.save(path)
        run(["rename A Alfa", "layer sketch", "open Aacute", "menu Copy to Layer", "save", "save-as copy.ufo"], path)
        for name in ("f.ufo", "copy.ufo"):
            g = Font.open(temp / name).layers["public.background"]["Aacute"]
            assert g.components[0].baseGlyph == "Alfa" and g.lib["k"] == "v"
            assert "Aacute" in Font.open(temp / name).layers["sketch"]
        run(["open Aacute", "menu Copy to Layer", "save"], path)
        assert Font.open(path).layers["public.background"]["Aacute"].lib["k"] == "v"
        run(["layer public.default"], path, wrong="made of")
        run(["open Aacute", "menu Clear Layer", "append-line-to f.ufo/glyphs.public.background/A_acute.glif", "save"], path, wrong="Another program changed")
        file = path / "glyphs.public.background" / "A_acute.glif"
        file.write_text("<glyph")
        run(["width Alfa 5", "save"], path)
        assert file.read_text() == "<glyph"
        run(["open Alfa", "menu Copy to Layer", "save"], path, wrong="Use another name")
        path = temp / "bare.ufo"
        g = Font()
        draw(g.newGlyph("A"), r)
        g.save(path)
        (path / "layercontents.plist").unlink()
        run(["open A", "menu Copy to Layer", "save"], path)
        assert plistlib.loads((path / "layercontents.plist").read_bytes()) == [["public.default", "glyphs"], ["public.background", "glyphs.public.background"]]
    print(f"{args.count} fonts keep their layers through {steps} steps")


if __name__ == "__main__":
    main()
