"""Time one buffer creation, default shape and glyph read per measurement."""
from argparse import ArgumentParser
from contextlib import ExitStack
from ctypes.util import find_library
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from crosscheck import Library

ROOT = Path(__file__).resolve().parents[1]


def test(data, libraries):
    lines = (ROOT / "examples.txt").read_text().splitlines()
    lines[1:1] = ["BOOT;@F:BOOT", "BOOT;@FontComputer:BOOT"]
    print("Warm medians of nine runs, including buffer setup and reading glyph IDs.")
    with ExitStack() as stack:
        runners = [lib.load(data, stack) for lib in libraries]
        print(*(lib.version for lib in libraries), "in milliseconds")
        for line in lines:
            expected = runners[0](line)
            assert expected is not None
            medians = []
            for shape in runners:
                assert shape(line) == expected
                times = []
                for _ in range(9):
                    start = perf_counter_ns()
                    glyphs = shape(line)
                    times.append((perf_counter_ns() - start) / 1e6)
                    assert glyphs == expected
                medians.append(f"{median(times):7.3f}")
            print(*medians, line)


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--other", help="Second shared library (defaults to Pillow on Linux)")
    args = ap.parse_args()
    if not args.other:
        from PIL import _imagingft
        args.other = _imagingft.__file__
    libs = [Library(find_library("harfbuzz")), Library(args.other)]
    test((ROOT / "FontComputer.ttf").read_bytes(), libs)
