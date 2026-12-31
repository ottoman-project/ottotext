"""Compare Metal and CPU inspector frames of highlighted text and text effects, allowing one rounding step per layer.

With --cpu, for systems without Metal, only check that every sample draws something of its own.
"""

import argparse
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from compare_gpu import image

FONTS = Path(__file__).resolve().parents[1] / "tests/fonts"
SANS = FONTS / "source-sans/SourceSans3-Regular.ttf"
NASKH = FONTS / "NotoNaskhArabic-Regular.ttf"
SAMPLES = {
    "plain": ["--color", "c03020"],
    "gradient": ["--gradient", "ffe060,ff4060"],
    "clear gradient": ["--gradient", "2040c0ff,ff800080,2040c000", "--gradient-angle", "30"],
    "turned": ["--gradient", "ff2020,2020ff", "--rotate", "12", "--box", "20d06080", "--box-radius", "14"],
    "glow": ["--color", "ffffff", "--glow", "20", "--glow-color", "00a0ffc0", "--outline", "2"],
    "lines": ["--color", "ffffff", "--box", "102040a0", "--box-fit", "lines", "--shadow", "4,5,6"],
    "highlight": ["--color", "2040c0", "--highlight", "ff8000", "--progress", "1.5"],
    "clear highlight": ["--color", "2040c080", "--highlight", "ff8000", "--progress", "1.5"],
    "gradient highlight": ["--gradient", "00a040,2020ff", "--highlight", "ff8000", "--progress", "1.4"],
    "reveal": ["--highlight-mode", "reveal", "--progress", "1.5", "--gradient", "00a040,2020ff", "--outline", "3"],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect", type=Path, required=True)
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:

        def frames(name):
            made = []
            for backend in ("cpu", "auto" if args.cpu else "metal"):
                path = Path(temp) / f"{name}.{backend}.png"
                subprocess.run([args.inspect, SANS, NASKH, "--text", "Office waffles السلام", *SAMPLES[name],
                                "--backend", backend, "--snapshot", path], check=True)
                made.append(image(path))
            return made

        with ThreadPoolExecutor(3) as pool:
            results = dict(zip(SAMPLES, pool.map(frames, SAMPLES)))
        for name, (cpu, gpu) in results.items():
            assert cpu[:2] == gpu[:2] and any(cpu[2][3::4]), name
            peak = 0
            for i in range(0, len(cpu[2]), 4):
                p, q = cpu[2][i:i + 4], gpu[2][i:i + 4]
                if p == q:
                    continue
                # PNG color is straight, so compare what shows on a page.
                peak = max(peak, abs(p[3] - q[3]), *(abs(p[c] * p[3] - q[c] * q[3]) / 255 for c in range(3)))
            print(f"{name:20}peak difference {peak:.1f}/255")
            assert peak <= (0 if args.cpu else 3), name
        assert len({frame[0][2] for frame in results.values()}) == len(SAMPLES)
        if args.cpu:
            result = subprocess.run([args.inspect, SANS, "--backend", "metal", "--snapshot", Path(temp) / "none.png"], capture_output=True)
            assert result.returncode == 1 and b"Metal" in result.stderr and not (Path(temp) / "none.png").exists()
        result = subprocess.run([args.inspect, SANS, "--glow", "4"], capture_output=True)
        assert result.returncode == 2 and b"--snapshot" in result.stderr


if __name__ == "__main__":
    main()
