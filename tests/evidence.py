"""Verify the paper's glyph sequences and control experiments.

Run from the project root with python tests/evidence.py. The tests use
the current FontComputer.ttf and mutate private in-memory copies only.
"""

from hashlib import sha256
from pathlib import Path
import sys

from move import ROOT
from readers import reset
from run import INNER, LEFT, assemble, calculator, screen_glyphs as glyphs
from shaper import Layout, MIX, PLOT, sample, version, write
from native import ADVANCE

from arithmetic import SUM
from interpreter import TAG, BANK
from machine import HOST


LINE = "BOOTPLOT SIN(X);@F:BOOT3+4="


def shape(font, text, observer=None):
    return sample(font, [text], observer=observer)[0][text]


def strokes(ids):
    return [g for g in ids if glyphs.MINI <= g < glyphs.MINI + glyphs.HEIGHT_COUNT**2]


def check_screens(font):
    """Check the menu, the nested calculator, and the two plotted curves."""
    ids = shape(font, LINE)
    outer = ids[:138]
    assert len(LINE) == 27 and len(ids) == 146 and len(strokes(outer)) == 127
    assert shape(font, LINE[:18]) == (*outer, glyphs.MENU + 3)
    assert ids[138:] == tuple(calculator(INNER, "3+4=", "7"))
    literal = tuple(glyphs.edit(0, ch) for ch in "BOOT3+4=")
    assert shape(font, LINE.replace("@F:", "")) == (
        *outer, glyphs.EDITOR + 3, *literal, glyphs.E_CARET + 8
    )
    print("Figure 1. The 27 characters give 146 glyphs, including 127 strokes and a 7.")

    a, b = [shape(font, PLOT.replace("3X", coefficient)) for coefficient in ("3X", "5X")]
    assert len(a) == len(b) == 279
    assert a.index(glyphs.ACTIVE + 5) == b.index(glyphs.ACTIVE + 5) == 140
    assert a[:140] == b[:140]
    x, y = strokes(a[140:]), strokes(b[140:])
    assert len(x) == len(y) == 127 and all(i != j for i, j in zip(x, y))
    print("Figure 2. All 140 outer IDs match. All 127 inner stroke IDs differ.")

    mixed = shape(font, MIX)
    assert len(MIX) == 27 and len(mixed) == 147 and mixed[:138] == outer
    assert mixed[138:] == tuple(calculator(INNER, "6*7=", "42"))
    assert mixed[-3:-1] == (19996, 20006)
    print("The README example yields 147 glyphs, including 19996 and 20006 for 42.")
    return ids


def check_addition(font, program):
    """Edit a single entry in the digit addition table, keeping operand order."""
    table = Layout(font)
    # Each row has ten sums followed by ten differences.
    (sums,) = table.subtables(program.first["zip/program predicate"], 1)
    assert table.word(sums) == 2 and table.word(sums + 4) == 434
    forward = sums + 6 + 2 * (20 * 3 + 4)
    reverse = sums + 6 + 2 * (20 * 4 + 3)
    assert table.word(forward) == table.word(reverse) == SUM + 7
    edited = bytearray(font)
    write(edited, forward, SUM + 8)
    for data, digit in ((font, 7), (edited, 8)):
        for pair, value in (("3+4", digit), ("4+3", 7)):
            expr = f"({pair})*2="
            expected = tuple(
                g for screen in (LEFT, INNER)
                for g in calculator(screen, expr, str(2 * value), f"{value}*2")
            )
            assert shape(data, f"BOOT{expr};@F:BOOT{expr}") == expected
    print(f"Changing 3+4 at {forward:#x} changes 7*2 to 8*2 and 14 to 16 in both windows.")
    print("Both windows still return 14 for (4+3)*2=.")


def check_reader(font, program, baseline):
    """Make the inner computer use a reader to read its own Coverage."""
    trial = bytearray(font)
    address, pointer = reset(font, program)
    reader = program.first["memory 127"]
    assert Layout(font).word(pointer) == BANK + 127

    # Locate the same range in the regular font and in the experimental
    # copy. The six-byte header precedes the array of replacements.
    table = Layout(trial)
    (body,) = table.subtables(reader, 1)
    assert (body,) == tuple(Layout(font).subtables(reader, 1))
    array = body + 6
    coverage = body + table.word(body + 2)
    assert reader == 1442 and array == table.list + 127 * 65536
    assert font[body : coverage + 10] == trial[body : coverage + 10]
    assert table.word(coverage) == 2 and table.word(coverage + 2) == 1
    first = table.word(coverage + 4)
    key = first + (coverage - array) // 2
    assert (first, key) == (0, 32756)
    print(f"Lookup {reader}. The array starts at LookupList + {array - table.list}.")
    print(f"Coverage begins at LookupList + {coverage - table.list}.")

    # At each interpreter tick the frame holds the lookup number and
    # the input glyph. The next call's input is the reader's output.
    calls = []
    tag = TAG

    def observe(message, ids):
        if tag in ids:
            i = ids.index(tag)
            if ids[i + 1] == 1 and int(message.split()[-1]) == i:
                calls.append((ids[i + 4], ids[i + 2]))

    tick = program.first["vm tick"]
    observe.events = (f"recursing to lookup {tick} ".encode(),)
    letters = tuple(glyphs.edit(2, ch) for ch in "BOOT3+4=")
    literal = (*baseline[:138], glyphs.EDITOR + 5, *letters, glyphs.E_CARET + 8)
    for offset, expected in enumerate((literal, baseline)):
        calls.clear()
        write(trial, address, key + offset)
        result = shape(trial, LINE, observe)
        assert result == shape(trial, LINE) == expected
        value = table.word(coverage + 2 * offset)
        assert (trial == font) == (offset == 1)
        assert calls[:8] == [
            (program.first["vm reset"], HOST),
            (program.first["vm reset address"], HOST),
            (program.first["vm fetch 4"], BANK + 127),
            (reader, key + offset),
            (program.first["vm discard page"], BANK + 127),
            (program.first[f"vm plus {HOST - 2}"], value),
            (ADVANCE, HOST - 2 + value),
            (ROOT, HOST - 1 + value),
        ], calls
        print(f"Address {key + offset} returned {value}. Output has {len(result)} glyphs.")
        print("Observed calls as (lookup, input)", calls)
    print("All 138 outer glyph IDs match. The inner window shows BOOT3+4= or 7.")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Enable assertions by running Python without -O.")
    data = Path("FontComputer.ttf").read_bytes()
    print("HarfBuzz", version().decode(), "with FontComputer.ttf", sha256(data).hexdigest())
    program = assemble()
    start = Layout(data).list - 10
    image = program.image()
    assert data[start : start + len(image)] == image
    original = check_screens(data)
    check_addition(data, program)
    check_reader(data, program, original)
