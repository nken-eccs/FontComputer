"""Interpret unmodified contextual lookups from the interpreter itself."""
from pathlib import Path

from dispatch import encoded
from probe import DONE, ENTER, FRAME, fixture
from run import assemble
from shaper import Layout, sample, version
from interpreter import BANK, MAX_INPUT, TAG
from machine import HOST, PC, PC_CAPACITY


def compare(data, names, label, pairs):
    """Run the same physical lookup natively and through the interpreter.

    The two temporary features only choose their entry point. The test
    does not add a lookup or copy a table into the guest's address space.
    """
    index = names[label]
    direct = fixture(data, [index])
    guest = fixture(data, [names["vm execute"]])
    probes = {}
    for xs, expected in pairs:
        line = encoded(FRAME, ENTER, xs[0], 0, index, 2, 0, 0, *xs)
        assert line not in probes and xs != expected
        probes[line] = (encoded(*xs), expected)
    native = sample(direct, [s for s, _ in probes.values()])[0]
    results = sample(guest, probes)[0]
    for line, (key, expected) in probes.items():
        out = results[line]
        assert out[:2] == (FRAME, DONE), (label, out)
        assert native[key] == out[4:] == expected, (label, native[key], out)
    print(label, index, len(probes), "non-identity cases matched, including the saved prefix.")


def via_stack(names):
    # The fourth tick rule calls the actual stack walker, which calls
    # tick at SequenceIndex 4. Both the one- and two-glyph request must
    # produce the same complete child frame after the four saved words.
    saved = (43200, 123, 1, 0)
    for i in range(PC_CAPACITY):
        tag, key = TAG + i, HOST + i
        frame = (tag, ENTER, key, 0, names["controller"], 2, 0, 0, key)
        yield (*saved, PC + i), (*saved, *frame)
        yield (*saved, tag, key), (*saved, *frame)


def positions():
    for i in range(2, MAX_INPUT):
        prefix = (TAG + 2, 10, 111, 0, 56)
        suffix = (2, 1, 0, 600, 605)
        yield (*prefix, i, *suffix), (*prefix, 4000 + i, *suffix)


def carries():
    for word in (32768, 32769, 41000, 61440, 65000, 65533):
        prefix = (0,) * 8
        yield (*prefix, BANK + 3, 0, word), (*prefix, BANK + 4, 0, word - 32768)


if __name__ == "__main__":
    print("HarfBuzz", version().decode())
    font = Path("FontComputer.ttf").read_bytes()
    program = assemble()
    raw = program.image()
    start = Layout(font).list - 10
    assert font[start:start + len(raw)] == raw
    compare(font, program.first, "vm tick", via_stack(program.first))
    compare(font, program.first, "vm offset record", positions())
    compare(font, program.first, "vm carry", carries())
