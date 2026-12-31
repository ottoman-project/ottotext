"""Edit TrueType and OpenType fonts in place, and check what changed with fontTools, HarfBuzz and FreeType.

uv run --no-project --with fonttools==4.60.1 --with brotli==1.2.1 --with uharfbuzz==0.57.0 --with freetype-py==2.5.1 \\
    python scripts/test_font_writer.py --ottofont build/release/ottofont
"""
import argparse
import random
import subprocess
import sys
import tempfile
import traceback
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import freetype
import uharfbuzz as hb
from fontTools.pens.areaPen import AreaPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTCollection, TTFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "tests/fonts"
NASKH = FONTS / "NotoNaskhArabic-Regular.ttf"
NASTALIQ = FONTS / "nastaliq/NotoNastaliqUrdu-Regular.ttf"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"
HAN = FONTS / "source-han/SourceHanSansSC-Regular.otf"
VARIABLE = FONTS / "adlam/NotoSansAdlam[wght].ttf"
CFF2 = FONTS / "source-sans/SourceSans3VF-Upright.otf"
# Tables that may change with an outline or an advance.
OUTLINES = {"glyf", "loca", "CFF ", "head", "hhea", "hmtx", "maxp", "vmtx", "DSIG", "GlyphOrder"}


class Runner:
    def __init__(self, binary, folder):
        self.binary, self.folder = binary, folder

    def run(self, font, *lines, fails=None):
        script = Path(tempfile.mkstemp(dir=self.folder, suffix=".txt")[1])
        script.write_text("\n".join(lines) + "\n")
        result = subprocess.run([self.binary, "script", script, font], capture_output=True, text=True, timeout=120)
        if fails is None:
            assert result.returncode == 0, (font, lines[-1], result.returncode, result.stderr)
        else:
            assert result.returncode == 1 and fails in result.stderr, (font, lines, result.returncode, result.stderr)
        return result


def raw_tables(path):
    font = TTFont(path)
    return {tag: font.reader[tag] for tag in font.reader.keys()}


def shape(path, text):
    face = hb.Face(hb.Blob.from_file_path(str(path)))
    font = hb.Font(face)
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    hb.shape(font, buffer)
    return [(i.codepoint, i.cluster, p.x_advance, p.x_offset, p.y_offset) for i, p in zip(buffer.glyph_infos, buffer.glyph_positions)]


def outlines(path, step=1):
    face = freetype.Face(str(path))
    result = {}
    for glyph in range(0, face.num_glyphs, step):
        face.load_glyph(glyph, freetype.FT_LOAD_NO_SCALE)
        o = face.glyph.outline
        result[glyph] = (list(o.points), [t & 3 for t in o.tags], list(o.contours), face.glyph.advance.x)
    return result


def closed(outline):
    """Drop a last point that repeats the first, which FreeType may or may not report."""
    points, tags, ends, advance = outline
    out, start = [], 0
    for end in ends:
        contour = list(zip(points[start:end + 1], tags[start:end + 1]))
        while len(contour) > 1 and contour[-1] == contour[0] and contour[0][1] & 1:
            contour.pop()
        out.append(contour)
        start = end + 1
    return out, advance


def check_boxes(path):
    font = TTFont(path)
    if "glyf" not in font:
        return
    glyf = font["glyf"]
    for name in font.getGlyphOrder():
        g = glyf[name]
        if g.numberOfContours == 0:
            continue
        stored = (g.xMin, g.yMin, g.xMax, g.yMax)
        g.recalcBounds(glyf)
        # Scaled components may round to either side.
        assert all(abs(a - b) <= 1 for a, b in zip(stored, (g.xMin, g.yMin, g.xMax, g.yMax))), (path, name, stored)


def lone_point(font, name):
    points = font["glyf"][name].getCoordinates(font["glyf"])
    spots, flags = list(points[0]), points[2]
    for i, p in enumerate(spots):
        if flags[i] & 1 and all(max(abs(p[0] - q[0]), abs(p[1] - q[1])) > 8 for k, q in enumerate(spots) if k != i):
            return i, p
    raise LookupError(name)


def drawn_glyph(path, texts):
    font = TTFont(path)
    for text in texts:
        for item in shape(path, text):
            name = font.getGlyphName(item[0])
            if font["glyf"][name].numberOfContours > 0:
                try:
                    lone_point(font, name)
                    return name
                except LookupError:
                    pass
    raise AssertionError(path)


def edit_truetype(r, path, texts):
    name = drawn_glyph(path, texts)
    out = r.folder / f"{path.stem}-edit.ttf"
    same = r.folder / f"{path.stem}-same.ttf"
    r.run(path, f"save-as {same}")
    assert same.read_bytes() == path.read_bytes()
    before = TTFont(path)
    index, (x, y) = lone_point(before, name)
    undone = r.folder / f"{path.stem}-undone.ttf"
    r.run(path, f"open {name}", "size 4000 4000", "view 2 1000 2600", f"click {x} {y}", f"drag {x} {y} {x + 13} {y - 9}", f"save-as {out}", "undo", f"save-as {undone}")
    assert undone.read_bytes() == path.read_bytes()
    old, new = raw_tables(path), raw_tables(out)
    for tag in old:
        assert tag in new or tag in ("DSIG", "hdmx", "LTSH"), tag
        assert tag in OUTLINES or old[tag] == new[tag], (path.name, tag)
    after = TTFont(out)
    want = list(before["glyf"][name].coordinates)
    want[index] = (x + 13, y - 9)
    have = list(after["glyf"][name].coordinates)
    moved = [i for i, (a, b) in enumerate(zip(want, have)) if a != b]
    assert index not in moved and len(want) == len(have) and len(moved) <= 4, (moved, name)
    users = {name}
    changed = set()
    b, a = before["loca"], after["loca"]
    for i, glyph in enumerate(before.getGlyphOrder()):
        g = before["glyf"][glyph]
        if g.isComposite() and name in str(g.getComponentNames(before["glyf"])):
            users.add(glyph)
        if old["glyf"][b[i]:b[i + 1]].rstrip(b"\0") != new["glyf"][a[i]:a[i + 1]].rstrip(b"\0"):
            changed.add(glyph)
    assert name in changed and changed <= users, (path.name, sorted(changed - users)[:5])
    check_boxes(out)
    for text in texts:
        assert shape(path, text) == shape(out, text), text
    return f"{path.stem}: one glyph edited, {len(before.getGlyphOrder()) - len(changed)} others unchanged"


def edit_all(r, path, step=1):
    out = r.folder / f"{path.stem}-all{path.suffix}"
    r.run(path, "shift-all 7 -5", f"save-as {out}")
    before, after = outlines(path, step), outlines(out, step)
    assert before.keys() == after.keys()
    font = TTFont(path)
    composite = set()
    if "glyf" in font:
        composite = {i for i, n in enumerate(font.getGlyphOrder()) if font["glyf"][n].isComposite()}
    for glyph, outline in before.items():
        if glyph in composite:
            continue
        (want, advance), (have, now) = closed(outline), closed(after[glyph])
        want = [[((p[0] + 7, p[1] - 5), t) for p, t in c] for c in want]
        assert advance == now and want == have, (path.name, glyph, str(want)[:200], str(have)[:200])
    check_boxes(out)
    return f"{path.stem}: {len(before)} glyphs written again and compared"


def add_and_rename(r, path):
    out = r.folder / f"{path.stem}-names{path.suffix}"
    again = r.folder / f"{path.stem}-names2{path.suffix}"
    before = TTFont(path)
    order = before.getGlyphOrder()
    old_name = before.getBestCmap()[0x65]
    r.run(path, f"rename {old_name} renamed.e", "add fresh 444", "open fresh", "size 1400 1200", "view 1 200 600", "menu Rectangle", "drag 10 0 210 300",
          "unicode E000 1F600", f"save-as {out}")
    r.run(out, "add second 555", f"save-as {again}")
    for made, names in ((out, ["fresh"]), (again, ["fresh", "second"])):
        font = TTFont(made)
        cmap = font.getBestCmap()
        assert font.getGlyphOrder() == [("renamed.e" if n == old_name else n) for n in order] + names, made
        assert cmap[0xE000] == cmap[0x1F600] == "fresh" and cmap[0x65] == "renamed.e"
        assert {k: v for k, v in cmap.items() if k not in (0xE000, 0x1F600, 0x65)} == {k: v for k, v in before.getBestCmap().items() if k != 0x65}
        assert font["hmtx"]["fresh"] == (444, 10)
        pen = AreaPen()
        font.getGlyphSet()["fresh"].draw(pen)
        assert abs(pen.value) == 60000
        for table in before["cmap"].tables:
            if table.format == 14:
                kept = [t for t in font["cmap"].tables if t.format == 14]
                fix = lambda d: {k: [(c, "renamed.e" if g == old_name else g) for c, g in v] for k, v in d.items()}
                assert len(kept) == 1 and fix(kept[0].uvsDict) == fix(table.uvsDict)
        for text in ("Hello fresh effect", "naïve"):
            assert shape(path, text) == shape(made, text)
    return f"{path.stem}{path.suffix}: names, characters and new glyphs"


def edit_han(r):
    out = r.folder / "han-edit.otf"
    same = r.folder / "han-same.otf"
    r.run(HAN, f"save-as {same}", "search 永", f"save-as {out}")
    assert same.read_bytes() == HAN.read_bytes() == out.read_bytes()
    r.run(HAN, "menu New Glyph", f"save-as {r.folder}/none/x.otf", fails="none")
    return "SourceHanSansSC: unchanged without edits"


def convert(r):
    ufo = r.folder / "sans.ufo"
    r.run(SANS, f"save-as {ufo}", f"export {r.folder / 'sans.otf'}", f"export {r.folder / 'sans.ttf'}")
    before = TTFont(SANS)
    glyphs = before.getGlyphSet()
    for name in ("sans.otf", "sans.ttf"):
        font = TTFont(r.folder / name)
        assert set(font.getGlyphOrder()) == set(before.getGlyphOrder())
        assert font.getBestCmap() == before.getBestCmap()
        made = font.getGlyphSet()
        for glyph in before.getGlyphOrder():
            a, b = AreaPen(glyphs), AreaPen(made)
            glyphs[glyph].draw(a)
            made[glyph].draw(b)
            # Contours run the other way in CFF fonts.
            area = -b.value if name.endswith("otf") else b.value
            p, q = BoundsPen(glyphs), BoundsPen(made)
            glyphs[glyph].draw(p)
            made[glyph].draw(q)
            assert (p.bounds is None) == (q.bounds is None), glyph
            if p.bounds:
                size = 2 * (p.bounds[2] - p.bounds[0] + p.bounds[3] - p.bounds[1])
                assert abs(a.value - area) <= size and all(abs(m - n) <= 1 for m, n in zip(p.bounds, q.bounds)), (name, glyph, a.value, area)
            assert glyphs[glyph].width == made[glyph].width
        freetype.Face(str(r.folder / name)).load_glyph(5)
    lines = [edit_all(r, r.folder / "sans.otf"), add_and_rename(r, r.folder / "sans.otf")]
    ufo2 = r.folder / "again.ufo"
    r.run(r.folder / "sans.otf", f"save-as {ufo2}", f"export {r.folder / 'again.otf'}")
    a, b = outlines(r.folder / "sans.otf"), outlines(r.folder / "again.otf")
    assert all(closed(a[i]) == closed(b[i]) for i in a)
    return "SourceSans3: TrueType to UFO to OpenType and back\n" + "\n".join(lines)


def containers(r):
    font = TTFont(NASKH)
    for flavor in ("woff", "woff2"):
        packed = r.folder / f"packed.{flavor}"
        font.flavor = flavor
        font.save(packed)
        r.run(packed, "width beh-ar 700" if "beh-ar" in font.getGlyphOrder() else "width .notdef 700", "save", fails="Use Save As")
        out = r.folder / f"from-{flavor}.ttf"
        r.run(packed, f"save-as {out}")
        assert TTFont(out).getGlyphOrder() == font.getGlyphOrder()
        assert shape(out, "بسم الله") == shape(NASKH, "بسم الله")
    collection = TTCollection()
    collection.fonts = [TTFont(NASKH), TTFont(SANS)]
    pack = r.folder / "pack.ttc"
    collection.save(pack)
    out = r.folder / "second.ttf"
    r.run(f"{pack}:1", f"save-as {out}")
    assert TTFont(out).getGlyphOrder() == TTFont(SANS).getGlyphOrder()
    r.run(f"{pack}:7", "undo", fails="pack.ttc")
    return "WOFF, WOFF2 and collections open, and save as new fonts"


def read_only(r):
    for path in (VARIABLE, CFF2):
        name = TTFont(path).getGlyphOrder()[5]
        out = r.folder / f"variable{path.suffix}"
        r.run(path, f"width {name} 7", f"save-as {out}", fails="only be viewed")
        ufo = r.folder / f"{path.stem[:12]}{path.suffix[1:]}.ufo"
        r.run(path, f"save-as {ufo}", f"width {name} 7", "save")
        assert (ufo / "glyphs/contents.plist").exists()
    copy = r.folder / "conflict.ttf"
    copy.write_bytes(NASKH.read_bytes())
    r.run(copy, "width .notdef 7", f"append-line-to {copy}", "save", fails="Another program")
    r.run(copy, "width .notdef 7", f"append-line-to {copy}", "overwrite")
    assert TTFont(copy)["hmtx"][".notdef"][0] == 7
    r.run(copy, "ascender 5", "save", fails="cannot be changed")
    r.run(copy, "delete .notdef", "save", fails="cannot be deleted")
    return "Variable fonts are read only, and conflicts are found"


def damaged(r):
    bases = [NASKH.read_bytes(), (r.folder / "sans.otf").read_bytes()]

    def one(i):
        data = bytearray(bases[i % 2])
        tables = TTFont(BytesIO(bases[i % 2])).reader.tables
        kind = ["glyf", "loca", "cmap", "post", "maxp", "hmtx"][i // 2 % 6] if i % 2 == 0 else ["CFF ", "CFF ", "cmap", "hhea", "CFF ", "head"][i // 2 % 6]
        table = tables[kind]
        rolls = random.Random(i)
        for _ in range(rolls.randint(1, 6)):
            data[table.offset + rolls.randrange(min(table.length, 4000 if rolls.random() < .5 else table.length))] = rolls.randrange(256)
        if rolls.random() < .1:
            data = data[:rolls.randrange(len(data))]
        path = r.folder / f"bad{i}.otf"
        path.write_bytes(data)
        script = r.folder / f"bad{i}.txt"
        script.write_text(f"shift-all 1 1\nsample ABC اب\nsave-as {r.folder / f'bad{i}-out.otf'}\n")
        code = subprocess.run([r.binary, "script", script, path], capture_output=True, timeout=60)
        path.unlink()
        assert code.returncode in (0, 1), (i, kind, code.returncode, code.stderr[-600:])
        return code.returncode

    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(one, range(240)))
    return f"240 damaged fonts: {codes.count(1)} refused, {codes.count(0)} saved, no crashes"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ottofont", required=True, type=Path)
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        r = Runner(options.ottofont.resolve(), Path(folder))
        jobs = [
            lambda: edit_truetype(r, NASKH, ["السلام عليكم", "كتاب"]),
            lambda: edit_truetype(r, NASTALIQ, ["پاکستان زندہ باد", "نستعلیق"]),
            lambda: edit_truetype(r, SANS, ["Difficult AVATAR"]),
            lambda: edit_all(r, NASKH), lambda: edit_all(r, NASTALIQ), lambda: edit_all(r, SANS), lambda: edit_all(r, HAN, 5),
            lambda: edit_han(r), lambda: add_and_rename(r, SANS), lambda: containers(r), lambda: read_only(r), lambda: convert(r)]
        failed = False
        with ThreadPoolExecutor(4) as pool:
            for job in [pool.submit(j) for j in jobs]:
                try:
                    print(job.result(), flush=True)
                except Exception:
                    failed = True
                    print("FAILED", traceback.format_exc()[-1100:], flush=True)
        if (r.folder / "sans.otf").exists():
            print(damaged(r))
    sys.exit(failed)


if __name__ == "__main__":
    main()
