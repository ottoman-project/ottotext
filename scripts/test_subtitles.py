"""Render SRT and WebVTT files, and check the images and times against the plain renderer."""

import argparse
import json
import subprocess
import tempfile
import xml.etree.ElementTree as xml
from fractions import Fraction
from pathlib import Path
from urllib.parse import unquote, urlparse

from compare_gpu import image

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "tests/fonts/source-sans/SourceSans3-Regular.ttf"
SIZE = ["--width", "640", "--height", "360", "--size", "30"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    otto = parser.parse_args().otto
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        count = 0

        def run(source, *options, status=0):
            nonlocal count
            count += 1
            path, out = temp / f"{count}.txt", temp / f"out{count}"
            path.write_bytes(source if isinstance(source, bytes) else source.encode())
            done = subprocess.run([otto, "subtitles", path, FONT, *SIZE, "--output", out, *options],
                                  capture_output=True, text=True, timeout=30)
            assert done.returncode == status, done
            if status:
                return done.stderr
            made = json.loads((out / "captions.json").read_text())
            assert (made["width"], made["height"]) == (640, 360)
            for c in made["captions"]:
                w, h, c["data"] = image(out / c["file"])
                assert (w, h) == (c["width"], c["height"])
                assert c["x"] >= 0 and c["y"] >= 0 and c["x"] + w <= 640 and c["y"] + h <= 360
            return made["captions"]

        def pixels(c):
            w = c["width"]
            return {(c["x"] + i % w, c["y"] + i // w): tuple(c["data"][4 * i:4 * i + 4])
                    for i in range(w * c["height"]) if c["data"][4 * i + 3]}

        def plain(words, *options):
            path = temp / "plain.png"
            subprocess.run([otto, "render", words, FONT, *SIZE, "--anchor", "bottom-center", "--align", "center",
                            "--margin", "18", "--output", path, *options], check=True)
            w, h, data = image(path)
            return {(i % w, i // w): tuple(data[4 * i:4 * i + 4]) for i in range(w * h) if data[4 * i + 3]}

        def moved(points):
            x, y = min(p[0] for p in points), min(p[1] for p in points)
            return {(a - x, b - y): v for (a, b), v in points.items()}

        def srt(*cues):
            return "\n\n".join(f"{i + 1}\n00:00:{a:06.3f} --> 00:00:{b:06.3f}\n{t}".replace(".", ",", 2)
                               for i, (a, b, t) in enumerate(cues)) + "\n"

        look = ["--color", "ffee80", "--outline", "2.5", "--shadow", "3,3,2", "--box", "20406090", "--gradient", "ff0000,0000ff"]
        one = run(srt((1, 2, "Hello there")), *look)
        assert [(c["start"], c["end"]) for c in one] == [(1000, 2000)]
        assert moved(pixels(one[0])) == moved(plain("Hello there", *look))
        assert moved(pixels(run(srt((1, 2, "<b>Hello</b>")))[0])) == moved(plain("Hello", "--bold"))
        c = one[0]
        assert abs(2 * c["x"] + c["width"] - 640) <= 6 and 320 < c["y"] + c["height"] <= 360

        a, both, b = run(srt((1, 3, "First"), (2, 4, "Second")))
        assert (both["start"], both["end"]) == (2000, 3000)
        pa, pb, pboth = pixels(a), pixels(b), pixels(both)
        assert not pa.keys() & pb.keys() and pboth == {**pa, **pb}
        assert b["y"] + b["height"] < a["y"] + a["height"]

        low, high = run(srt((1, 2, "nnn"), (3, 4, "ngn")))
        assert low["y"] == high["y"]

        anchors = ["bottom-left", "bottom-center", "bottom-right", "middle-left", "center", "middle-right",
                   "top-left", "top-center", "top-right"]
        places = []
        for i, name in enumerate(anchors):
            tagged, option = run(srt((1, 2, "{\\an%d}Go" % (i + 1)))), run(srt((1, 2, "Go")), "--anchor", name)
            assert pixels(tagged[0]) == pixels(option[0]), name
            places.append((option[0]["x"], option[0]["y"]))
        assert len(set(places)) == 9
        for i in range(3):
            assert places[i][1] > places[i + 3][1] > places[i + 6][1]
            assert places[3 * i][0] < places[3 * i + 1][0] < places[3 * i + 2][0]

        timed = "WEBVTT\n\n00:01.000 --> 00:04.000\none <00:02.000>two <00:03.000>three\n"
        assert len(run(timed)) == 1
        steps = run(timed, "--color", "ffffff", "--highlight", "ff0000")
        assert [(c["start"], c["end"]) for c in steps] == [(1000, 2000), (2000, 3000), (3000, 4000)]
        assert len({frozenset(pixels(c)) for c in steps}) == 1
        reds = [sum(v[1] == 0 for v in pixels(c).values()) for c in steps]
        assert 0 < reds[0] < reds[1] < reds[2] == len(pixels(steps[2]))
        shown = [len(pixels(c)) for c in run(timed, "--highlight-mode", "reveal")]
        assert shown[0] < shown[1] < shown[2]

        head = "WEBVTT\n\n00:01.000 --> 00:02.000 "
        top = run(head + "line:0 position:25% align:left\nHi\n")[0]
        assert abs(top["x"] - 160) <= 4 and top["y"] < 40
        side = run(head + "vertical:rl line:0\nHi there\n")[0]
        assert side["height"] > side["width"] and side["x"] > 560
        narrow = run(head + "size:20%\nOne two three four\n")[0]
        assert narrow["width"] <= 128 and narrow["height"] > 50

        def seconds(value):
            assert value.endswith("s")
            return Fraction(value[:-1])

        cues = srt((1, 3, "First"), (2, 4, "Second"), (5, 5.004, "Blink"), (6.5, 8, "Last"))
        cropped = run(cues, "--color", "ffffff80", "--box", "20406090")
        for name, rate in [("25", Fraction(25)), ("29.97", Fraction(30000, 1001)), ("23.976", Fraction(24000, 1001))]:
            spot = temp / 'odd & "é" 100%'
            path = temp / "cues.srt"
            path.write_text(cues)
            subprocess.run([otto, "subtitles", path, FONT, *SIZE, "--output", spot, "--timeline", name,
                            "--color", "ffffff80", "--box", "20406090"], check=True, capture_output=True, timeout=30)
            made = json.loads((spot / "captions.json").read_text())["captions"]
            tree = xml.parse(spot / "captions.fcpxml").getroot()
            formats = {f.get("id"): f for f in tree.iter("format")}
            sequence = tree.find("library/event/project/sequence")
            assert 1 / seconds(formats[sequence.get("format")].get("frameDuration")) == rate
            assets = {a.get("id"): a for a in tree.iter("asset")}
            gap, = sequence.find("spine")
            clips = list(gap)
            wanted = [c for c in cropped if c["end"] - c["start"] > 10]
            assert len(clips) == len(assets) == len(made) == len(wanted) == 4
            last = 0
            for clip, entry, crop in zip(clips, made, wanted):
                start, length = seconds(clip.get("offset")), seconds(clip.get("duration"))
                assert (start * rate).denominator == (length * rate).denominator == 1 and length > 0 and start >= last
                last = start + length
                assert abs(start - Fraction(crop["start"], 1000)) <= 1 / rate / 2
                assert abs(last - Fraction(crop["end"], 1000)) <= 1 / rate / 2
                url = urlparse(assets[clip.get("ref")].get("src"))
                file = Path(unquote(url.path))
                assert url.scheme == "file" and file.samefile(spot / entry["file"])
                assert not any(c.isdigit() for c in file.name)
                w, h, data = image(file)
                assert (w, h, entry["x"], entry["y"]) == (640, 360, 0, 0)
                assert pixels({"x": 0, "y": 0, "width": w, "height": h, "data": data}) == pixels(crop)
            assert seconds(gap.get("duration")) == seconds(sequence.get("duration")) == last
        run(cues, "--timeline", "26", status=2)

        assert "UTF-8" in run(b"1\n00:00:01,000 --> 00:00:02,000\ncaf\xe9\n", status=1)
        assert "no SRT or WebVTT" in run("hello\n", status=1)
        run(srt((1, 2, "x")), "--rotate", "20", status=2)
        run(srt((1, 2, "x")), "--margin", "180", status=2)
        run(srt((1, 2, "x")), "--progress", "1", "--highlight", "ff0000", status=2)


if __name__ == "__main__":
    main()
