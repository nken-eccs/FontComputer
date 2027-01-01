"""Observe the live short frames and the records fetched by the boot reader.

This trace uses detailed child messages from HarfBuzz 10.2.0. For builds
without these messages, run dual.py to check mutations without observers.
"""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from glyphs import letter, HOME, EDITOR, E_CARET, edit
from document import DOCUMENT
from line_reader import FRAME
from prefix import checksums
from shaper import Layout, sample, version, write

INVOKE = 1008
EXECUTE = 1010
EXPECT = {
    "BOOT": (100, 101, 101, 3001),
    "BOOT;@F:BOOT": (5002, 5004),
    "BOOT;@FontComputer:BOOT": (5002, 5004),
}


@dataclass(frozen=True)
class Visit:
    lookup: int
    position: int
    glyphs: tuple


@dataclass
class Trace:
    events = (b"start table GSUB", b"end table GSUB", b"start lookup ",
              b"recursing to lookup ")
    active: bool = False
    inputs: list = field(default_factory=list)
    output: tuple = ()
    passes: Counter = field(default_factory=Counter)
    calls: Counter = field(default_factory=Counter)
    entries: list = field(default_factory=list)
    visits: list = field(default_factory=list)
    headers: list = field(default_factory=list)
    errors: list = field(default_factory=list)

    def __call__(self, message, tape):
        try:
            self.observe(message, tape)
        except Exception as exc:
            self.errors.append((message, str(exc)))

    def observe(self, message, tape):
        if message.startswith(b"start table GSUB"):
            self.inputs.append(tape)
            self.active = True
        elif message.startswith(b"end table GSUB"):
            self.active = False
            self.output = tape
        elif self.active and message.startswith(b"start lookup "):
            self.passes[int(message.split()[2])] += 1
        elif self.active and message.startswith(b"recursing to lookup "):
            parts = message.split()
            op, cursor = int(parts[3]), int(parts[-1])
            self.calls[op] += 1
            if op == DOCUMENT:
                self.entries.append(tape[cursor:cursor + 3])
                if cursor == 0:
                    self.visits.append(Visit(DOCUMENT, 0, tape[3:]))
            if op == EXECUTE:
                ptr, fmt, width, count = tape[cursor:cursor + 4]
                flags = tape[cursor + 4:cursor + 4 + width]
                self.headers.append((ptr, fmt, width, count, flags))
            if op == INVOKE:
                # The inner request starts at the selector in the parent.
                # Its local coordinates therefore begin at document slot 4.
                start = cursor - 5
                assert tape[start:start + 2] == (FRAME, DOCUMENT)
                target, slot, fmt, width, count = tape[cursor:cursor + 5]
                assert fmt == 3
                first = cursor + 2 + 3 + width
                slot -= 3 + width
                if start:
                    slot += 4
                    text = tape[start - 4:start] + tape[first:]
                else:
                    text = tape[first:]
                self.visits.append(Visit(target, slot, text))


def trace(font, text):
    assert text.isascii()
    normal = sample(font, [text])[0][text]
    observed = Trace()
    traced = sample(font, [text], observer=observed)[0][text]
    assert not observed.errors, observed.errors[:2]
    assert observed.inputs == [tuple(map(letter, text))], observed.inputs
    assert not observed.active and observed.output == traced == normal
    return observed


def aliases(font, targets):
    """Also reject calls through a second header sharing a target body."""
    t = Layout(font)
    def subtable_pairs(i):
        h = t.header(i)
        kind = t.word(h)
        for j in range(t.word(h + 4)):
            p = h + t.word(h + 6 + 2 * j)
            if kind == 7:
                yield t.word(p + 2), p + t.long(p + 4)
            else:
                yield kind, p

    bodies = {pair for target in targets for pair in subtable_pairs(target)}
    return {i for i in range(t.word(t.list))
            if not bodies.isdisjoint(subtable_pairs(i))}


def verify(font, text, expected):
    result = trace(font, text)
    t = Layout(font)
    nested = ";" in text
    assert result.output == expected
    want = [(FRAME, DOCUMENT, 0 if nested else 3)]
    if nested:
        want.append((FRAME, DOCUMENT, 1))
    assert result.entries == want
    assert not result.passes[DOCUMENT]
    assert not result.calls[107] and not result.calls[111]
    for index in aliases(font, [133, 365]):
        assert not result.calls[index] and not result.passes[index], index
    path = [(v.lookup, v.position) for v in result.visits]
    targets = [(DOCUMENT, 0), (133, 3)]
    if nested:
        targets += [(365, 4), (DOCUMENT, 4), (133, 8)]
        assert result.visits[2].glyphs[4] == 5082
        assert result.visits[3].glyphs[4] == 8702
    assert path == targets, path
    bodies = list(t.subtables(DOCUMENT, 5))
    for header, entry in zip(result.headers, want, strict=True):
        b = bodies[entry[2]]
        w = t.word(b + 2)
        assert header == ((b - t.list) % 65536 // 2, 3, w, t.word(b + 4), (0,) * w)
    print(text, "output", result.output, "child calls", result.calls.total(),
          "clock fetches", result.calls[111], "direct 133 and 365 calls", 0)
    print("  Decoded table addresses, formats, widths, counts and comparison flags",
          result.headers)
    for v in result.visits:
        print("  guest", v.lookup, "position", v.position, "on", v.glyphs)


def interventions(font):
    """Change one live field at a time in an in-memory copy after linking."""
    layout = Layout(font)
    parent, leaf, enter, four = layout.subtables(DOCUMENT, 5)
    assert four == tuple(layout.subtables(132, 5))[-1]
    call = parent + 6 + 2 * layout.word(parent + 2) + 2 * 4
    assert (layout.word(call), layout.word(call + 2)) == (4, DOCUMENT)
    # All three document heads and the native Four subtable use the same
    # Coverage objects. Both O positions share a single object as well.
    def targets(at, first=0):
        return tuple(at + layout.word(at + 6 + 2*(j+first)) for j in range(4))

    guards = targets(four)
    assert guards == targets(parent) == targets(leaf, 1) and guards[1] == guards[2]
    assert [layout.word(p + 4) for p in guards] == list(map(letter, "BOOT"))
    # Lookup 133 also exposes every one of these Coverage words as a
    # replacement. Its T row is the shared launch result.
    reader, = layout.subtables(133, 1)
    start, stop = reader + 6, reader + 6 + 2 * layout.word(reader + 4)
    assert all(start <= offset and offset + 6 <= stop for offset in guards)
    launch = start + 2 * letter("T")
    assert layout.word(launch) == 3001
    print("Shared BOOT Coverage addresses relative to LookupList:",
          [p - layout.list for p in guards])

    def change(address, value):
        trial = bytearray(font)
        write(trial, address, value)
        checksums(trial)
        return bytes(trial)

    def literal(text, face=2):
        return (HOME+2, EDITOR+3+face, *(edit(face, c) for c in text), E_CARET+4)

    # All page-discard rows may share storage, but every row must be empty.
    # Several of those offsets used to overlap a newly allocated feature.
    discard, = layout.subtables(2078, 2)
    count = layout.word(discard + 4)
    assert count == 142
    offsets = [layout.word(discard + 6 + i * 2) for i in range(count)]
    assert all(layout.word(discard + off) == 0 for off in offsets)
    print("Checked all", count, "discard-page Sequence counts.")

    text = "BOOT;@F:BOOT"
    # Preserve the parent but redirect its one recursive call.
    blocked = trace(change(call + 2, 365), text)
    assert blocked.output == literal("BOOT")
    assert [v.lookup for v in blocked.visits] == [DOCUMENT, 133, 365, 365]
    # The cursor moves from the font token to the preceding launch token.
    shifted = trace(change(call, 3), text)
    assert shifted.output == literal("BOOT")
    assert shifted.visits[-1].lookup == DOCUMENT and shifted.visits[-1].position == 3
    print("Changing LookupListIndex or SequenceIndex left the inner BOOT as text.")

    # Changing one physical word renames the command at both levels.
    renamed = change(guards[0] + 4, letter("R"))
    assert trace(renamed, "BOOT").output == tuple(map(letter, "BOOT"))
    assert trace(renamed, "ROOT").output == (*map(letter, "ROO"), 3001)
    assert trace(renamed, text).output == tuple(map(letter, text))
    assert trace(renamed, "ROOT;@F:BOOT").output == literal("BOOT")
    for original in ("BOOT;@F:BOOT", "BOOT3+4=;@F:BOOT3+4=",
                     "BOOTPLOT SIN(X);@FontComputer:BOOT6*7=",
                     "BOOTPLOT SIN(X);@FontComputer:BOOTPLOT COS(X)"):
        expected = sample(font, [original])[0][original]
        trial = trace(renamed, original.replace("BOOT", "ROOT"))
        assert trial.output == expected
        assert [v.lookup for v in trial.visits] == [DOCUMENT, 133, 365, DOCUMENT, 133]
        assert not trial.calls[133] and not trial.calls[365]
    print("One B to R edit changed both commands, including arithmetic and PLOT lines.")

    # Keep both guest calls and suppress the common result instead.
    disabled = change(launch, letter("T"))
    assert trace(disabled, "BOOT").output == tuple(map(letter, "BOOT"))
    both = trace(disabled, text)
    assert [v.lookup for v in both.visits] == [DOCUMENT, 133, 365, DOCUMENT, 133]
    assert both.output == (*map(letter, "BOOT"), 8702, *map(letter, "BOOT"))
    print("Changing the shared launch result left both T glyphs unmodified.")

    select, = layout.subtables(365, 1)
    previous = layout.word(select + 6)
    assert previous == 8702
    other = trace(change(select + 6, previous - 1), text)
    assert other.output == literal("BOOT", 1)
    assert [v.lookup for v in other.visits].count(133) == 1
    assert other.visits[-1].glyphs[4] == previous - 1
    print("Changing the selector output suppressed the second guest read of lookup 133.")

    for word in ("BOOX", "PLOT", "3+4=", "boot", "COOT"):
        for name in ("F", "FontComputer"):
            line = f"BOOT;@{name}:{word}"
            assert sample(font, [line])[0][line] == literal(word), line
    print("All 10 four-letter literal tests passed.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path, nargs="?", default=ROOT / "FontComputer.ttf")
    font = parser.parse_args().font.read_bytes()
    print("HarfBuzz", version().decode())
    for text, expected in EXPECT.items():
        verify(font, text, expected)
    interventions(font)
