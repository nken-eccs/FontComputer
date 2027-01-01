"""Observe the two document heads and their expressions in one ordinary shape.

Trace unmodified text first, then redirect one call in a private font copy.
The expressions travel outside the guest's nine-glyph input. Check the
guest calls, their return values, and the subsequent application handoff.
"""

from argparse import ArgumentParser
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from glyphs import EDITOR, START, E_CARET, edit, letter
from prefix import checksums
from shaper import Layout, write
from run import LEFT, INNER as INNER_SCREEN, calculator, graph, quantize
from math import sin
from boot_trace import trace, Visit, FRAME, DOCUMENT
from shaper import sample, version

APPLICATION, ARRAY = 442, 605
SELECTED, PORT, LAUNCH, BOUNDARY = EDITOR + 2, START + 2, 3001, 24999
HEAD = tuple(map(letter, "BOOT"))
ACTIVE = (*HEAD[:3], LAUNCH)


def handoff(font, line, output):
    """Observe application entry and arithmetic access after boot."""
    events = []

    def visit(message, tape):
        words = message.split()
        lookup, cursor = int(words[3]), int(words[-1])
        if lookup == ARRAY:
            events.append(("array", tape[cursor + 2] - 1))
        else:
            events.append((lookup, cursor, tape))

    visit.events = tuple(f"recursing to lookup {i} ".encode()
                         for i in (APPLICATION, ARRAY))
    assert sample(font, [line], observer=visit)[0][line] == output
    return events


def nested(font, line, required_arrays=()):
    left, selection = line.split(";@")
    name, right = selection.split(":")
    assert left.startswith("BOOT") and name in ("F", "FontComputer")
    assert len(right) >= 4 and (len(left) > 4 or len(right) > 4)
    outer, inner = tuple(map(letter, left[4:])), tuple(map(letter, right[4:]))
    head = tuple(map(letter, right[:4]))
    tail = (*outer, BOUNDARY, *inner)
    start = (*HEAD, SELECTED, *head, *tail)
    first = (*ACTIVE, SELECTED, *head, *tail)
    selected = (*ACTIVE, PORT, *head, *tail)
    result = trace(font, line)
    expected = [
        Visit(DOCUMENT, 0, start),
        Visit(133, 3, start),
        Visit(365, 4, first),
        Visit(DOCUMENT, 4, selected),
    ]
    if head == HEAD:
        expected.append(Visit(133, 8, selected))
    assert result.entries == [(FRAME, DOCUMENT, 0), (FRAME, DOCUMENT, 1)]
    assert not result.calls[133] and not result.calls[365]
    assert result.visits == expected, (line, result.visits)
    later = handoff(font, line, result.output)
    if head == HEAD:
        restored = (*ACTIVE, *outer, PORT, *ACTIVE, *inner)
        assert later.pop(0) == (APPLICATION, 8 + len(outer), restored)
    assert all(kind == "array" for kind, *_ in later), line
    assert set(required_arrays) <= {index for _, index in later}, line
    path = " ".join(f"{v.lookup}@{v.position}" for v in expected)
    print(line, "| guest", path, "| subsequent array opens", len(later),
          "| output glyphs", len(result.output))


def controls(font):
    result = trace(font, "BOOT3+4=;@F:BOO")
    assert result.entries == [(FRAME, DOCUMENT, 3)]
    assert [(v.lookup, v.position) for v in result.visits] == [(20, 0), (133, 3)]
    assert not result.calls[APPLICATION] and not result.calls[365]
    print("Incomplete inner BOO after arithmetic used only the outer guest.")
    for line in ("BOOT;@F:BOO", "BOOTBOOT"):
        result = trace(font, line)
        assert not result.calls[DOCUMENT] and not result.calls[APPLICATION]
        assert not result.visits
        print(line, "| no document guest | native 133 calls", result.calls[133])


def verify(font):
    nested(font, "BOOT;@F:BOOT6*7=", [668, 957])
    nested(font, "BOOT3+4=;@F:BOOT")
    nested(font, "BOOT(37+13)*20-1=;@F:BOOT(37+14)*20-1=", [607, 623, 668, 957])
    nested(font, "BOOTPLOT SIN(X);@F:BOOT6*7=", [668, 957])
    nested(font, "BOOTPLOT SIN(X*X);@FontComputer:BOOTPLOT SIN(3X)", [1145])
    nested(font, "BOOT3+4=;@F:COOT6*7=")
    controls(font)
    line = "BOOTPLOT SIN(X*X);@FontComputer:BOOT(37+13)*20-1="
    nested(font, line, [607, 623, 668, 957])
    expected = graph(LEFT, "SIN(X*X)", lambda x: quantize(sin(quantize(x*x))))
    expected += calculator(INNER_SCREEN, "(37+13)*20-1=", "999", "50*20-1", "1000-1")
    assert sample(font, [line])[0][line] == tuple(expected)
    print("Verified every plotted segment and both intermediate lines of the preview.")

    # Keep the controller and all arithmetic intact. Redirect only the
    # live recursive call in the first document. The right-hand text
    # must now remain literal, even with a complete application present.
    t = Layout(font)
    parent = next(t.subtables(DOCUMENT, 5))
    call = parent + 6 + 2*t.word(parent + 2) + 2*4 + 2
    assert t.word(call) == DOCUMENT
    blocked = bytearray(font)
    write(blocked, call, 365)
    checksums(blocked)
    for left, right, split in (("BOOTPLOT SIN(X)", "BOOT6*7=", 138),
                               ("BOOT6*7=", "BOOTPLOT SIN(X)", 9)):
        line = left + ";@FontComputer:" + right
        original = sample(font, [line])[0][line]
        result = sample(bytes(blocked), [line])[0][line]
        literal = (EDITOR+5, *(edit(2,c) for c in right), E_CARET+len(right))
        assert result == original[:split] + literal and result != original
        print("Redirected inner call kept the entire outer drawing and literal", right)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("font", nargs="?", type=Path, default=ROOT / "FontComputer.ttf")
    print("HarfBuzz", version().decode())
    verify(parser.parse_args().font.read_bytes())
