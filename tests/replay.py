"""Compare complete glyph sequences to a recorded reference in one library.

The reference is a list of digests of big-endian uint16 glyph IDs. It is
used only for testing and is never loaded by the builder or by the TTF.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from ctypes.util import find_library
from hashlib import sha256
from pathlib import Path
from struct import pack

from crosscheck import Library, corpus, supplementary, operator_cases

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "tests" / "reference.txt"


def cases():
    docs = (ROOT / "examples.txt").read_text().splitlines()
    prefixes = {line[:i]: "typing" for line in docs for i in range(1, len(line) + 1)}
    return sorted(corpus() | supplementary() | operator_cases() | prefixes)


def digest(output):
    return sha256(pack(f">{len(output)}H", *output)).hexdigest()


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path, nargs="?", default=ROOT / "FontComputer.ttf")
    libraries = p.add_mutually_exclusive_group()
    libraries.add_argument("--library", help="A HarfBuzz shared library")
    libraries.add_argument("--pillow", action="store_true", help="Use Pillow's shared library on Linux")
    p.add_argument("--record", type=Path, help="Create a new reference file from the supplied font")
    args = p.parse_args()
    if args.pillow:
        from PIL import _imagingft
        args.library = _imagingft.__file__
    lib = Library(args.library or find_library("harfbuzz"))
    data = args.font.read_bytes()
    lines = cases()
    print("HarfBuzz", lib.version, "font SHA-256", sha256(data).hexdigest())
    if args.record:
        recorded = []
    else:
        want = {s[65:]: s[:64] for s in REFERENCE.read_text().splitlines()}
        assert sorted(want) == lines
    failed = 0
    with ExitStack() as stack:
        shape = lib.load(data, stack)
        for line in lines:
            assert line.isascii() and line.isprintable()
            result = shape(line)
            if result is None:
                print("buffer failure", repr(line))
                failed += 1
                continue
            if args.record:
                recorded.append(f"{digest(result)} {line}\n")
            elif digest(result) != want[line]:
                print("different glyphs", repr(line))
                failed += 1
    print("Unique inputs", len(lines), "successful", len(lines)-failed, "failures", failed)
    if failed:
        raise SystemExit(1)
    if args.record:
        with args.record.open("x", encoding="ascii") as file:
            file.writelines(recorded)


if __name__ == "__main__":
    main()
