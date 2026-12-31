"""Exercise hardware Metal, compare mixed-script and variable-font frames and measure cached Full HD redraw."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from compare_gpu import image

ROOT = Path(__file__).resolve().parents[1]



def snapshots(binary, directory, options):
    frames = []
    for backend in ("cpu", "metal"):
        path = directory / (backend + ".png")
        subprocess.run([binary, *options, "--backend", backend, "--snapshot", path], check=True)
        frames.append(image(path))
    (w, h, cpu), (gw, gh, gpu) = frames
    if (w, h) != (gw, gh) or not any(cpu[3::4]):
        raise ValueError("empty or mismatched frames")
    peak = max(abs(a - b) for a, b in zip(cpu, gpu))
    if peak > 1:
        raise ValueError(f"Metal pixel delta {peak}")
    return frames[0], peak


def ink(frame):
    width, height, rgba = frame
    rows = [rgba[i * width * 4 : (i + 1) * width * 4] for i in range(height)]
    visible = [i for i, row in enumerate(rows) if any(row[3::4])]
    if not visible:
        raise ValueError("frame has no visible glyphs")
    rows = rows[visible[0]:visible[-1] + 1]
    columns = {x for row in rows for x, alpha in enumerate(row[3::4]) if alpha}
    start, end = 4 * min(columns), 4 * (max(columns) + 1)
    return [row[start:end] for row in rows]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", type=Path, required=True)
    ap.add_argument("--output", type=Path, default=ROOT / "build/metal-results.json")
    ap.add_argument("--otto", type=Path, help="also compare variable-font snapshots with the CLI")
    args = ap.parse_args()
    fonts = [
        ROOT / "tests/fonts" / x
        for x in (
            "source-sans/SourceSans3-It.ttf",
            "nastaliq/NotoNastaliqUrdu-Regular.ttf",
            "source-han/SourceHanSansTC-Regular.otf",
        )
    ]
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        frame, peak = snapshots(args.binary, directory, [*fonts, "--text", "Текст — عثمانلی پچژگڭ — 繁體中文。"])
        w, h, _ = frame
        justified = "بسم الله سلام عليكم " * 4
        naskh = ROOT / "tests/fonts/NotoNaskhArabic-Regular.ttf"
        frame, justified_delta = snapshots(args.binary, directory, [naskh, "--justify", "arabic", "--text", justified])
        if args.otto:
            path = directory / "justified.png"
            subprocess.run([args.otto, "render", justified, naskh, "--justify", "arabic", "--size", "72",
                            "--width", str(w - 24), "--output", path], check=True)
            if ink(frame) != ink(image(path)):
                raise ValueError("justified inspector and CLI ink differ")
        vertical_deltas = {}
        for mode in ["vertical-rl", "vertical-lr"]:
            sample = "東京（AV）かな한글。بَت"
            options = [*fonts, "--lang", "ja", "--writing-mode", mode]
            frame, vertical_deltas[mode] = snapshots(args.binary, directory, [*options, "--text", sample])
            if args.otto:
                path = directory / "vertical.png"
                subprocess.run([args.otto, "render", sample, *options, "--size", "72",
                                "--height", str(h - 24), "--output", path], check=True)
                if ink(frame) != ink(image(path)):
                    raise ValueError(f"{mode} inspector and CLI ink differ")
        variable_deltas = {}
        for name, font, axes, features, sample in [
            ("CFF2", "source-sans/SourceSans3VF-Upright.otf", "wght=675", "smcp[0:3]=1", "abc AV 1⁄2"),
            ("TrueType", "devanagari/NotoSansDevanagari[wdth,wght].ttf", "wdth=82,wght=670", "kern=0", "कि क्षि"),
        ]:
            options = ["--variations", axes, ROOT / "tests/fonts" / font, "--features", features]
            frame, variable_deltas[name] = snapshots(args.binary, directory, [*options, "--text", sample])
            if args.otto:
                path = directory / "cli.png"
                subprocess.run([args.otto, "render", sample, *options, "--size", "72",
                                "--width", str(w - 24), "--output", path], check=True)
                if ink(frame) != ink(image(path)):
                    raise ValueError(f"{name} inspector and CLI ink differ")
    count = 2000
    corpus = ("ABCDEFGHIJKLMNOPQRSTUVWXYZ" * ((count + 25) // 26))[:count]
    timed = json.loads(
        subprocess.check_output(
            [
                args.binary,
                fonts[0],
                "--backend",
                "metal",
                "--text",
                corpus,
                "--benchmark",
            ]
        )
    )
    if timed["quads"] != count:
        raise ValueError("unexpected cached glyph count")
    report = dict(peak_rgba_delta=peak, justified_rgba_delta=justified_delta, vertical_rgba_deltas=vertical_deltas, variable_rgba_deltas=variable_deltas, snapshot_width=w, snapshot_height=h, **timed)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
