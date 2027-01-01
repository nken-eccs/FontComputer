"""Test live GSUB edits with two unmodified libraries and no trace hooks."""
from argparse import ArgumentParser
from contextlib import ExitStack
from ctypes.util import find_library
from hashlib import sha256
from pathlib import Path
from struct import pack_into

from crosscheck import Library
from boot_trace import EXPECT, HOME, EDITOR, E_CARET, edit, letter
from legacy_triple import verify as verify_triple
from plot_offsets import verify as verify_plots
from prefix import checksums
from shared_calculator import output, word_address
from shared_plot import isolate_paths, documents, cell, addresses, plot, VALUE
from shaper import Layout, write

ROOT = Path(__file__).resolve().parents[1]


def relocated(data):
    """Move the inner boot context and its extension wrapper independently."""
    t = Layout(data)
    base = t.header(20)
    src = base + t.word(base + 8)
    _, old, _, _ = t.subtables(20, 5)
    wrapper = t.list + 15286
    body = t.list + 2 * 65536 + 38000
    assert not any(data[wrapper:wrapper + 8]) and not any(data[body:body + 26])
    assert src + t.long(src + 4) == old and t.word(old + 6) == 20
    b = bytearray(data)
    b[body:body + 26] = data[old:old + 26]
    # Four guards sit outside the moved body. Keep the selector at +20.
    for slot in (8, 10, 12, 14):
        write(b, body + slot, old + t.word(old + slot) - body)
    b[wrapper:wrapper + 8] = data[src:src + 8]
    pack_into(">I", b, wrapper + 4, body - wrapper)
    write(b, base + 8, wrapper - base)
    # Leave a distinguishable old context that would now require OOOT.
    write(b, old + 8, t.word(old + 10))
    checksums(b)
    return bytes(b), body


def verify(data, lib):
    print("HarfBuzz", lib.version)

    def sample(font, lines):
        with ExitStack() as stack:
            run = lib.load(font, stack)
            outputs = {}
            for line in lines:
                assert line.isascii() and line.isprintable()
                glyphs = run(line)
                assert glyphs is not None, (lib.version, line)
                outputs[line] = glyphs
            return outputs, {}

    def shape(font, line):
        return sample(font, [line])[0][line]

    def change(font, offset, value):
        b = bytearray(font)
        write(b, offset, value)
        checksums(b)
        return bytes(b)

    lines = (ROOT / "examples.txt").read_text().splitlines()
    outputs = sample(data, [*lines, *EXPECT])[0]
    assert all(outputs[text] == result for text, result in EXPECT.items())
    for line in lines:
        print(" ", line, len(outputs[line]), "glyphs")
    t = Layout(data)
    parent, _, _, four = t.subtables(20, 5)
    pair = "BOOT;@F:BOOT"
    literal = (HOME+2, EDITOR+5, *(edit(2, c) for c in "BOOT"), E_CARET+4)
    assert (t.word(parent + 24), t.word(parent + 26)) == (4, 20)
    for slot, value in ((24, 3), (26, 365)):
        assert shape(change(data, parent + slot, value), pair) == literal
    renamed = change(data, four + t.word(four + 6) + 4, letter("R"))
    assert shape(renamed, "ROOT;@F:ROOT") == outputs[pair]
    assert shape(renamed, pair) == tuple(map(letter, pair))
    print("Changing the call disabled inner boot. Changing Coverage renamed both commands.")
    moved, body = relocated(data)
    assert shape(moved, pair) == outputs[pair]
    assert shape(change(moved, body + 8, Layout(moved).word(body + 10)), pair) == literal
    print("The inner frame followed both the moved extension wrapper and its moved body.")

    product = "BOOT6*7=;@F:BOOT6*7="
    assert shape(data, product) == output("6*7", "42", "6*7", "42")
    slot = word_address(t, 668, 56763)
    other = change(data, slot, t.word(word_address(t, 668, 56863)))
    assert shape(other, product) == output("6*7", "48", "6*7", "48")
    assert shape(other, product.replace("6*7", "7*6")) == output("7*6", "42", "7*6", "42")
    print("One product entry changed 6*7 in both windows. 7*6 remained 42.")

    for op in ("SIN", "*"):
        line = documents(op)[-1]
        addr = cell(t, *addresses(op)[64])
        assert t.word(addr) == VALUE + plot.enc(0)
        before = shape(data, line)
        after = shape(change(data, addr, VALUE + plot.enc(1)), line)
        diffs = [i for i, (x, y) in enumerate(zip(before, after, strict=True)) if x != y]
        ends = (len(before) // 2, len(before))
        assert diffs == [end - 129 + j for end in ends for j in (63, 64)]
        print("Changing one", op, "sample changed just the two adjoining segments in each plot.")
    isolate_paths(data, t, run=sample)
    verify_plots(data, run=sample)
    verify_triple(data, run=sample)
    return outputs


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("font", type=Path, nargs="?", default=ROOT / "FontComputer.ttf")
    ap.add_argument("--other", help="Second shared library (defaults to Pillow on Linux)")
    args = ap.parse_args()
    if not args.other:
        from PIL import _imagingft
        args.other = _imagingft.__file__
    base, other = Library(find_library("harfbuzz")), Library(args.other)
    assert base.version != other.version
    data = args.font.read_bytes()
    print("Font SHA-256", sha256(data).hexdigest())
    first = verify(data, base)
    second = verify(data, other)
    assert first == second
    print("All glyphs of all examples match between the two libraries.")
