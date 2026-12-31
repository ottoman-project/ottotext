"""Exercise subtitle layout and compositing through the public PNG renderer."""

import argparse
import subprocess
import tempfile
from pathlib import Path

from compare_gpu import image

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "tests/fonts/source-sans/SourceSans3-Regular.ttf"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp) / "overlay.png"
        command = [args.otto, "render", "A\nA longer line", FONT, "--size", "30",
                   "--width", "360", "--height", "140", "--output", output]

        def render(*options):
            subprocess.run([*command, *options], check=True)
            w, h, data = image(output)
            assert (w, h) == (360, 140)
            return {(i % w, i // w): tuple(data[4 * i:4 * i + 4])
                    for i in range(w * h) if data[4 * i + 3]}

        base = ["--anchor", "bottom-center", "--align", "center", "--margin", "12"]
        plain = render(*base, "--color", "ffff0080")
        assert max(a for r, g, b, a in plain.values()) == 128
        assert max(y for x, y in plain) == 127
        rows = sorted({y for x, y in plain})
        gap = max(zip(rows, rows[1:]), key=lambda ab: ab[1] - ab[0])
        assert gap[1] - gap[0] > 1
        for top in [True, False]:
            xs = [x for x, y in plain if (y <= gap[0]) == top]
            assert abs(min(xs) + max(xs) - 359) <= 4
        styled = render(*base, "--color", "fFffFF", "--bold", "--italic", "--underline",
                        "--strikethrough", "--outline", "2.5", "--outline-color", "ff0000",
                        "--shadow-color", "0000ff80", "--shadow", "-3,4,3")
        assert max(y for x, y in styled) <= 127
        assert (255, 255, 255, 255) in styled.values()
        assert (255, 0, 0, 255) in styled.values()
        assert any(b > 0 and r == g == 0 and 0 < a < 128 for r, g, b, a in styled.values())
        assert len(render(*base, "--blur", "3")) > len(plain)
        rotated = render("--anchor", "center", "--rotate", "90")
        assert min(y for x, y in rotated) == 0 and max(y for x, y in rotated) == 139
        assert max(x for x, y in rotated) - min(x for x, y in rotated) < 80

        for option, value in [("--color", "badhex"), ("--shadow", "0,2,3,4"),
                              ("--align", "near"), ("--margin", "1"), ("--anchor", "low"),
                              ("--outline", "-1"), ("--blur", "65")]:
            result = subprocess.run([*command, option, value], capture_output=True)
            assert result.returncode == 2, (option, result)


if __name__ == "__main__":
    main()
