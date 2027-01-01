"""Probe demanding combinations separately from the ordinary input suite.

For each real selector, print whether a single unobserved call returned
the reference glyphs. Do not retry, append spaces or trim expressions.
"""
from argparse import ArgumentParser
from ctypes.util import find_library
from contextlib import ExitStack
from pathlib import Path

from crosscheck import Library

ROOT = Path(__file__).resolve().parents[1]


def documents():
    for op in "+*":
        for n in (6, 7, 8, 10):
            yield "", "PLOT " + op.join(["X"] * n)
    for expr in (
        "SIN(X*X)+COS(X*X)", "SIN(X)*COS(X)", "SIN(3X)*COS(4X)+SIN(2X)",
        "SIN(3X+2)/COS(2X-1)", "(X+1)*(X+2)*(X+3)", "SQRT(4-X*X)",
        "SIN(COS(SIN(COS(X))))", "X*X*X-3*X+1", "SIN(X)/X", "X^3-3X",
        "(X+1)^2+(X-1)^2", "EXP(-X*X)", "1/(1+X*X)", "ABS(SIN(3X))",
        "EXP(-X*X)*SIN(12X)", "SIN(X)+SIN(2X)+SIN(3X)+SIN(4X)",
    ):
        yield "", "PLOT " + expr
        yield "PLOT " + expr, "PLOT " + expr
    for n in (2, 3, 4, 5):
        expr = "+".join(["37/13"] * n) + "="
        yield expr, expr


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path, nargs="?", default=ROOT / "FontComputer.ttf")
    p.add_argument("--other", help="Second shared library (defaults to Pillow on Linux)")
    args = p.parse_args()
    if not args.other:
        from PIL import _imagingft
        args.other = _imagingft.__file__
    a, b = Library(find_library("harfbuzz")), Library(args.other)
    data = args.font.read_bytes()
    print("Comparing", b.version, "to", a.version, "on the same font")
    print("OK = matching glyphs. FAIL = unsuccessful buffer. DIFF = different glyphs.")
    print("F    FontComputer    outer | inner")
    with ExitStack() as stack:
        ref, test = a.load(data, stack), b.load(data, stack)
        successes = [0, 0]
        for n, (left, right) in enumerate(documents(), 1):
            results = []
            for i, selector in enumerate(("F", "FontComputer")):
                line = f"BOOT{left};@{selector}:BOOT{right}"
                expected = ref(line)
                assert expected is not None
                value = test(line)
                successes[i] += value == expected
                results.append("OK" if value == expected else "FAIL" if value is None else "DIFF")
            print(f"{results[0]:4} {results[1]:15} {left} | {right}")
        print(f"Matches for F {successes[0]}/{n}, FontComputer {successes[1]}/{n}")


if __name__ == "__main__":
    main()
