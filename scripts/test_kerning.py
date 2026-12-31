"""Export UFO kerning with OttoFont, and compare every pair in HarfBuzz and OttoText with the rules of the UFO format.

uv run --no-project --with ufoLib2==0.18.1 --with fonttools==4.60.1 --with uharfbuzz==0.57.0 \\
    python scripts/test_kerning.py --ottofont build/release/ottofont --shape build/release/ottoshape \\
    --otto build/release/otto
"""
import argparse
import json
import random
import subprocess
import tempfile
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont
from ufoLib2 import Font

SMALL = [*range(65, 91), *range(97, 123), *range(48, 58), *range(0x621, 0x63B), *range(0x660, 0x66A), *range(0x5D0, 0x5EB)]
LARGE = [*range(0x4E00, 0x4E00 + 2600)]


def make(path, codes, seed, group_count, pair_count):
    r = random.Random(seed)
    font = Font()
    font.info.unitsPerEm = 1000
    names = []
    for code in codes:
        g = font.newGlyph(f"g{code:X}")
        g.unicodes, g.width = [code], 600
        pen = g.getPen()
        pen.moveTo((50, 0)); pen.lineTo((550, 0)); pen.lineTo((550, 500)); pen.closePath()
        names.append(g.name)
    sides = []
    for side in (1, 2):
        shuffled = r.sample(names, len(names) * 3 // 4)
        for i in range(group_count): font.groups[f"public.kern{side}.k{i}"] = shuffled[i::group_count]
        sides.append(names + [f"public.kern{side}.k{i}" for i in range(group_count)] * (1 + len(names) // group_count))
    font.groups["public.kern1.empty"] = ["not.there"]
    font.groups["other"] = names[:3]
    for _ in range(pair_count):
        # Zero cancels the kerning of a group.
        font.kerning[(r.choice(sides[0]), r.choice(sides[1]))] = r.choice([0, r.randint(-200, 200), r.randint(-200, 200)])
    font.kerning[("not.there", names[0])] = 5
    font.kerning[("public.kern1.empty", names[0])] = 5
    font.save(path)
    return font


def rule(font):
    groups = [{}, {}]
    for name, members in font.groups.items():
        for side in (0, 1):
            if name.startswith(f"public.kern{side + 1}."): groups[side].update((m, name) for m in members)

    def value(a, b):
        x, y = groups[0].get(a), groups[1].get(b)
        for pair in ((a, b), (a, y), (x, b), (x, y)):
            if pair in font.kerning: return font.kerning[pair]
        return 0
    return value


def edit(run, folder):
    codes = [*range(65, 85), 0x62F, 0x645, 0x631]
    for seed in range(6):
        r = random.Random(seed)
        path = folder / f"edit{seed}.ufo"
        font = make(path, codes, seed, 4, 60 if seed else 0)
        if seed == 0:
            font.groups.clear()
            font.kerning.clear()
            for name in ("groups.plist", "kerning.plist"): (path / name).unlink(missing_ok=True)
        elif seed % 2:
            for name in ("groups.plist", "kerning.plist"):
                file = path / name
                body = "".join(line.strip() for line in file.read_text().splitlines()[2:])
                file.write_text('<?xml version="1.0" encoding="UTF-8"?>\n' + body.replace("<dict>", "<dict><!-- mine -->", 1))
        files = {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}
        lines, steps = [], 0
        for _ in range(60):
            name = f"g{r.choice(codes):X}"
            if r.random() < 0.3:
                side = r.choice((1, 2))
                group = r.choice(("", "k0", "k1", "new & <old>"))
                start = f"public.kern{side}."
                now = next((g for g, m in font.groups.items() if g.startswith(start) and name in m), None)
                if now == (start + group if group else None): continue
                for g, members in font.groups.items():
                    if g.startswith(start) and name in members: members.remove(name)
                if group: font.groups.setdefault(start + group, []).append(name)
                lines += [f"open {name}", f"{'first' if side == 1 else 'second'}-group {group}"]
            else:
                a, b = r.choice([(x, y) for x in codes for y in codes if (x > 255) == (y > 255)])
                one, two = f"g{a:X}", f"g{b:X}"
                x = next((g for g, m in font.groups.items() if g.startswith("public.kern1.") and one in m), one)
                y = next((g for g, m in font.groups.items() if g.startswith("public.kern2.") and two in m), two)
                old = next((k for k in ((one, two), (one, y), (x, two), (x, y)) if k in font.kerning), None)
                lines += [f"sample {chr(a)}{chr(b)}", "pair 0"]
                what = r.random()
                if what < 0.2:
                    font.kerning[(one, two)] = font.kerning[old] if old else 0
                    lines.append("menu Kern Only This Pair")
                elif what < 0.4:
                    if old: del font.kerning[old]
                    lines.append("menu Delete")
                else:
                    value = r.randint(-150, 150)
                    font.kerning[old or (x, y)] = value
                    lines.append(f"kern {value}")
        # Some edits are no-ops, so there may be more undo commands than changes.
        (folder / "u.txt").write_text("\n".join(lines + ["menu Undo"] * len(lines) + ["save"]) + "\n")
        run(folder, (folder / "u.txt").read_text(), path.name)
        assert files == {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}
        run(folder, "\n".join(lines) + f"\nexport before.ttf\nsave\n", path.name)
        after = Font.open(path)
        assert dict(after.kerning) == dict(font.kerning), (seed, set(after.kerning.items()) ^ set(font.kerning.items()))
        assert {k: sorted(v) for k, v in after.groups.items()} == {k: sorted(v) for k, v in font.groups.items()}, seed
        if seed % 2: assert all("<!-- mine -->" in (path / n).read_text() for n in ("groups.plist", "kerning.plist"))
        changed = {p.name for p in path.iterdir() if p.is_file() and files.get(p.name) != p.read_bytes()}
        assert changed <= {"groups.plist", "kerning.plist"}, changed
        run(folder, "export after.ttf\n", path.name)
        one, two = TTFont(folder / "before.ttf"), TTFont(folder / "after.ttf")
        value = rule(after)
        assert ("GPOS" in one) == ("GPOS" in two) == bool(any(value(f"g{a:X}", f"g{b:X}") is not None for a in codes for b in codes) and after.kerning)
        shapers = [hb.Font(hb.Face(hb.Blob.from_file_path(str(folder / f"{n}.ttf")))) for n in ("before", "after")]
        for a in codes[:20]:
            for b in codes[:20]:
                got = []
                for shaper in shapers:
                    buffer = hb.Buffer()
                    buffer.add_codepoints([a, b])
                    buffer.script, buffer.direction = "Latn", "ltr"
                    hb.shape(shaper, buffer)
                    got.append(buffer.glyph_positions[0].x_advance - 600)
                assert got == [value(f"g{a:X}", f"g{b:X}")] * 2, (seed, chr(a), chr(b), got)
    print("edited kerning agrees with the model")


def script_of(code):
    if 0x5D0 <= code < 0x5EB: return "Hebr", "rtl"
    if 0x660 <= code < 0x66A: return "Arab", "ltr"
    if 0x621 <= code < 0x63B: return "Arab", "rtl"
    return "Latn", "ltr"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    parser.add_argument("--shape", required=True, type=Path)
    parser.add_argument("--otto", required=True, type=Path)
    args = parser.parse_args()
    otto = args.otto.resolve()
    binary, shape = args.ottofont.resolve(), args.shape.resolve()

    def run(folder, script, *font):
        (folder / "s.txt").write_text(script)
        done = subprocess.run([binary, "script", "s.txt", *font], cwd=folder, capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, done.stderr
        return done.stdout

    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        for case, (codes, groups, pairs) in enumerate([(SMALL, 9, 900), (SMALL, 40, 3000), (LARGE, 300, 40000)]):
            font = make(folder / f"{case}.ufo", codes, case, groups, pairs)
            expected = rule(font)
            assert "without" not in run(folder, f"export {case}.ttf\nexport {case}.otf\n", f"{case}.ufo")
            r = random.Random(case)
            for kind in ("ttf", "otf"):
                path = folder / f"{case}.{kind}"
                loaded = TTFont(path, lazy=False)
                subtables = sum(l.SubTableCount for l in loaded["GPOS"].table.LookupList.Lookup)
                face = hb.Face(hb.Blob.from_file_path(str(path)))
                shaper = hb.Font(face)
                checked = moved = 0
                tests = [(a, b) for a in codes for b in codes] if case < 2 else [(r.choice(codes), r.choice(codes)) for _ in range(60000)]
                for a, b in tests:
                    script, direction = script_of(a)
                    if script_of(b) != (script, direction): continue
                    buffer = hb.Buffer()
                    buffer.add_codepoints([a, b])
                    buffer.script, buffer.direction = script, direction
                    hb.shape(shaper, buffer)
                    at = buffer.glyph_positions
                    # The result is in visual order, so the first letter of a right-to-left pair is the last glyph.
                    first, second = (at[1], at[0]) if direction == "rtl" else at
                    k = expected(f"g{a:X}", f"g{b:X}")
                    got = first.x_advance - 600, first.x_offset, second.x_advance - 600, second.x_offset
                    assert got == (k, k if direction == "rtl" else 0, 0, 0), (kind, hex(a), hex(b), k, got)
                    checked += 1
                    moved += k != 0
                assert moved > 100, moved
                for script, direction in {script_of(c) for c in codes}:
                    letters = [c for c in codes if script_of(c) == (script, direction)]
                    line = "".join(chr(r.choice(letters)) for _ in range(400))
                    if (script, direction) == ("Arab", "ltr"):
                        # Only a paragraph can hold numbers that run against the script.
                        line = line[:60]
                        out = json.loads(subprocess.run([otto, "layout", line, path, "--width", "8000"], capture_output=True, text=True, check=True).stdout)
                        assert len(out["lines"]) == 1
                        out = [g for piece in out["lines"][0]["runs"] for g in piece["glyphs"]]
                    else:
                        out = json.loads(subprocess.run([shape, path, line, "--script", script.lower(), "--direction", direction], capture_output=True, text=True, check=True).stdout)
                    buffer = hb.Buffer()
                    buffer.add_str(line)
                    buffer.script, buffer.direction = script, direction
                    hb.shape(shaper, buffer)
                    ours = [(g["g"], g["ax"], g["dx"]) for g in out]
                    theirs = [(i.codepoint, p.x_advance, p.x_offset) for i, p in zip(buffer.glyph_infos, buffer.glyph_positions)]
                    assert ours == theirs, (kind, script, ours[:4], theirs[:4])
                print(f"{path.name}: {checked} pairs agree, {moved} of them kerned, in {subtables} tables")

        edit(run, folder)
        font = Font.open(folder / "0.ufo")
        run(folder, "rename g41 Alfa\nexport renamed.ttf\nsave\nexport saved.ttf\n", "0.ufo")
        assert (folder / "renamed.ttf").read_bytes() == (folder / "saved.ttf").read_bytes()
        assert TTFont(folder / "renamed.ttf").getTableData("GPOS") == TTFont(folder / "0.ttf").getTableData("GPOS")
        pair = next((chr(a), chr(b)) for a in range(65, 91) for b in range(65, 91) if abs(rule(font)(f"g{a:X}", f"g{b:X}")) > 90)
        script = "size 700 600\nsample %s\nsnapshot %s.png\n"
        run(folder, script % ("".join(pair), "kerned"), "0.ufo")
        (folder / "0.ufo/kerning.plist").unlink()
        run(folder, script % ("".join(pair), "plain") + "export plain.ttf\n", "0.ufo")
        assert (folder / "kerned.png").read_bytes() != (folder / "plain.png").read_bytes()
        assert "GPOS" not in TTFont(folder / "plain.ttf")
        done = subprocess.run([shape, folder / "plain.ttf", "\u062f\u0645", "--script", "arab", "--direction", "rtl"], capture_output=True, text=True)
        assert done.returncode == 0 and len(json.loads(done.stdout)) == 2, done.stderr
    print("kerning passed")


if __name__ == "__main__":
    main()
