"""Verify the paper's glyph sequences and control experiments.

Run from the project root with python tests/evidence.py. The tests use
the current FontComputer.ttf and mutate private in-memory copies only.
"""

from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path("tests").resolve()))
from move import WINDOW
from run import INNER, LEFT, calculator, screen_glyphs as glyphs
from shaper import Layout, MIX, PLOT, sample, version, write
from split import NEW_ACTION, NEW_PC, prepare
from trace import experiment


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


def check_addition(font):
    """Edit a single entry in the digit addition table, keeping operand order."""
    table = Layout(font)
    sums, = table.subtables(608, 1)
    assert table.word(sums) == 2 and table.word(sums + 4) == 434
    forward = sums + 6 + 2 * (20 * 3 + 4)
    reverse = sums + 6 + 2 * (20 * 4 + 3)
    assert table.word(forward) == table.word(reverse) == 9777
    edited = bytearray(font)
    write(edited, forward, 9778)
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


def read_commands(font, offset, expected):
    """Observe address glyphs and decoded commands without modifying shaping."""
    directory = []
    packets = []

    def observe(message, ids):
        if not message.startswith(b"end lookup "):
            return
        if 44000 + NEW_PC in ids:
            directory.append(ids[ids.index(44000 + NEW_PC) + 1])
        if 8652 in ids:
            i = ids.index(8652) + 1
            packets.append(ids[i:i+3])

    assert shape(font, LINE, observe) == shape(font, LINE) == expected
    assert directory == [43028, WINDOW, NEW_ACTION, 43039, offset]
    address = 38000 + (offset - WINDOW + 8 + 8) // 2
    assert packets[0] == (address, address + 1, address + 2)
    assert len(packets) % 2 == 0 and all(packet[0] == 2 for packet in packets[1::2])
    commands = [packet[1:] for packet in packets[1::2]]
    print(f"Offset {offset} gives address {address}, first command {commands[0]}, "
          f"and {len(commands)} reads of {len(set(commands))} distinct commands.")
    return commands


def check_inner_boot(font, baseline):
    """Switch one real LookupList offset after preparing a separate inner entry."""
    a, alternate = prepare(font)
    table = Layout(a)
    entry = table.entry(NEW_ACTION)
    original = table.word(entry)
    assert (original, alternate) == (17440, 17380)
    b = a.copy()
    write(b, entry, alternate)
    assert a[:entry] == b[:entry] and a[entry + 2:] == b[entry + 2:]
    print(f"Figure 5. Both copies enter at inner PC {NEW_PC}. "
          f"Only LookupList[{NEW_ACTION}] at {entry:#x} differs.")

    letters = tuple(glyphs.edit(2, ch) for ch in "BOOT3+4=")
    literal = (*baseline[:138], glyphs.EDITOR + 5, *letters, glyphs.E_CARET + 8)
    before = read_commands(a, original, baseline)
    after = read_commands(b, alternate, literal)
    assert (len(before), len(set(before))) == (80, 28)
    assert before[:2] == [(5600, 5501), (5601, 5502)]
    assert after == before[1:]
    write(b, entry, original)
    assert a == b and shape(b, LINE) == baseline
    print("The outer 138 IDs match. Restoring the offset restores all 146 IDs.")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Enable assertions by running Python without -O.")
    data = Path("FontComputer.ttf").read_bytes()
    print("HarfBuzz", version().decode(), "with FontComputer.ttf", sha256(data).hexdigest())
    original = check_screens(data)
    check_addition(data)
    print("Figures 3 and 4. Observe the shared instruction and its relocation.")
    experiment(data)
    check_inner_boot(data, original)
