"""Compare ordinary, unobserved shaping on the system and a second HarfBuzz.

The reference font is always shaped by the system library. The candidate
uses the exact same inputs, once in each library, with default features.
The optional report shows the first divergent glyph for each failed case.
"""
from argparse import ArgumentParser
from collections import Counter
from contextlib import ExitStack
import ctypes as ct
from ctypes.util import find_library
from hashlib import sha256
from pathlib import Path

from compare import corpus, supplementary

ROOT = Path(__file__).resolve().parents[1]


class Library:
    """Keep each library's function pointers and font objects separate."""

    def __init__(self, filename):
        lib = ct.CDLL(filename)
        p, u, i, s = ct.c_void_p, ct.c_uint, ct.c_int, ct.c_char_p

        def bind(name, result, *args):
            fn = getattr(lib, "hb_" + name)
            fn.argtypes, fn.restype = args, result
            return fn

        self.version = bind("version_string", s)().decode()
        self.blob = bind("blob_create", p, s, u, i, p, p)
        self.face = bind("face_create", p, p, u)
        self.font = bind("font_create", p, p)
        self.set_funcs = bind("ot_font_set_funcs", None, p)
        self.buffer = bind("buffer_create", p)
        self.add = bind("buffer_add_utf8", None, p, s, i, u, i)
        self.guess = bind("buffer_guess_segment_properties", None, p)
        self.shape = bind("shape", None, p, p, p, u)
        self.success = bind("buffer_allocation_successful", i, p)
        self.infos = bind("buffer_get_glyph_infos", ct.POINTER(u * 5), p, ct.POINTER(u))
        self.release = {
            name: bind(name + "_destroy", None, p)
            for name in ("blob", "face", "font", "buffer")
        }

    def load(self, data, stack):
        blob = self.blob(data, len(data), 0, None, None)
        face = self.face(blob, 0)
        font = self.font(face)
        stack.callback(self.release["font"], font)
        self.set_funcs(font)
        self.release["face"](face)
        self.release["blob"](blob)

        def run(line):
            buf = self.buffer()
            try:
                data = line.encode("ascii")
                self.add(buf, data, len(data), 0, len(data))
                self.guess(buf)
                self.shape(font, buf, None, 0)
                if not self.success(buf):
                    return None
                n = ct.c_uint()
                ptr = self.infos(buf, ct.byref(n))
                return tuple(ptr[j][0] for j in range(n.value))
            finally:
                self.release["buffer"](buf)

        return run


def status(expected, actual):
    if actual is None:
        return "failed"
    return "same" if actual == expected else "changed"


def diff(expected, actual):
    if actual is None:
        return "hb_buffer_allocation_successful returned false"
    if actual == expected:
        return "same"
    i = next((j for j, pair in enumerate(zip(expected, actual)) if pair[0] != pair[1]),
             min(len(expected), len(actual)))
    return f"glyph {i} {expected[i:i+3]} -> {actual[i:i+3]} (length {len(expected)} -> {len(actual)})"


def operator_cases():
    """Exercise transport compression without changing the evaluator."""
    ops = ("+", "-", "*", "/", "^", "**")
    forms = (
        "X{0}X", "x{0}x", "X {0} X", "(X{0}X)", "X{0}X+2", "X{0}X{0}X",
        "3X{0}X", "SIN(X{0}X)", "EXP(X{0}X)", "X{0}X+EXP(X)", "X{0}X**2",
        "X{0}X/2", "LOG(X{0}X)", "X{0}X{0}", "X{0}X{0}X{0}X",
    )
    prefixes = ("BOOTPLOT ", "BOOT;@F:BOOTPLOT ", "BOOT3+4=;@FontComputer:BOOTPLOT ")
    cases = {prefix + form.format(op): "operator"
             for op in ops for form in forms for prefix in prefixes}
    for left in ops:
        for right in ops:
            cases[f"BOOTPLOT X{left}X;@FontComputer:BOOTPLOT X{right}X"] = "operator pair"
    return cases


def compare(args):
    if args.other is None:
        # Pillow wheels on Linux may bundle a second independently built
        # HarfBuzz. Use its public API directly, without PIL layout or drawing.
        from PIL import _imagingft
        args.other = _imagingft.__file__
    old, new = Library(args.system), Library(args.other)
    print("System HarfBuzz", old.version, "other HarfBuzz", new.version)
    if old.version == new.version:
        raise SystemExit("Choose a second library built from a different version.")
    cases = corpus() | supplementary()
    if args.examples:
        cases = {x: "example" for x in (ROOT / "examples.txt").read_text().splitlines()}
    elif args.operators:
        cases = operator_cases()
    if args.group:
        cases = {k: v for k, v in cases.items() if v in args.group}
    if not cases:
        raise SystemExit("No cases selected.")
    candidate = args.candidate.read_bytes()
    baseline = args.reference.read_bytes()
    print("Reference SHA-256", sha256(baseline).hexdigest())
    print("Candidate SHA-256", sha256(candidate).hexdigest())
    stats = [Counter(), Counter()]
    failures = 0
    with ExitStack() as stack:
        reference = old.load(baseline, stack)
        runs = old.load(candidate, stack), new.load(candidate, stack)
        for line, group in cases.items():
            expected = reference(line)
            if expected is None:
                raise RuntimeError(f"Reference failed on {line!r}")
            values = [run(line) for run in runs]
            for counts, actual in zip(stats, values):
                counts[status(expected, actual)] += 1
            if any(actual != expected for actual in values):
                failures += 1
                if args.details:
                    print(group, repr(line), *(diff(expected, value) for value in values))
    print("Inputs", len(cases), "matching in both", len(cases) - failures)
    for lib, counts in zip((old, new), stats):
        print(lib.version, *(f"{key} {counts[key]}" for key in ("same", "changed", "failed")))
    return int(bool(failures))


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("reference", type=Path, help="Previous TTF known to work on the system library")
    ap.add_argument("candidate", type=Path, nargs="?", default=ROOT / "FontComputer.ttf")
    ap.add_argument("--system", default=find_library("harfbuzz"), help="Reference shared library")
    ap.add_argument("--other", help="Second HarfBuzz shared library (defaults to Pillow on Linux)")
    ap.add_argument("--details", action="store_true", help="Report divergent glyphs and failures")
    suite = ap.add_mutually_exclusive_group()
    suite.add_argument("--operators", action="store_true", help="Exercise packed plot operators")
    suite.add_argument("--examples", action="store_true", help="Use only the documented example lines")
    ap.add_argument("--group", action="append", help="Select a named subset of the corpus")
    raise SystemExit(compare(ap.parse_args()))
