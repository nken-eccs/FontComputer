"""Ask the guest to interpret the page reader that holds its own Coverage."""
from pathlib import Path

from move import ROOT, w
from run import INNER, LEFT, assemble, calculator, screen_glyphs as glyphs
from shaper import Layout, SUM, sample, write
from interpreter import EXECUTE_RESULT, BANK, TAG
from machine import HOST, PC
from native import ADVANCE, PAGES


def reset(data, program):
    """Find the page and address operands of the ordinary entry point."""
    t = Layout(data)
    names = program.first
    entry, = t.subtables(names["vm reset"], 5)
    # Follow all seven reset records. The final two convert the boot
    # decision into a PC and ask the interpreter to decode its own tick.
    tick = names["vm tick"]
    assert data[entry:entry + 6] == w(3, 1, 7)
    assert data[entry + 8:entry + 36] == w(
        0, names["vm reset address"], 0, names["vm fetch 4"],
        0, names["vm discard page"], 0, names[f"vm plus {HOST - 2}"],
        0, ADVANCE, 0, names[f"vm plus {PC - HOST}"], 0, tick,
    )
    # Check the actual SequenceIndex and lookup IDs of both dispatches.
    decode, expand, *_ = t.subtables(tick, 5)
    assert data[decode:decode + 6] == w(3, 1, 2)
    assert data[decode + 8:decode + 16] == w(0, names["vm start"], 0, tick)
    assert data[expand:expand + 6] == w(3, 2, 1)
    assert data[expand + 10:expand + 14] == w(1, names["vm frame"])
    assert t.header(ADVANCE) == t.header(names["vm plus 1"])
    address, = t.subtables(names["vm reset address"], 2)
    pair = address + t.word(address + 6)
    assert t.word(pair) == 2 and t.word(pair + 2) == BANK + PAGES - 1
    return pair + 4, pair + 2


class Startup:
    """Trace the two native requests and the first interpreted calls."""

    def __init__(self, program):
        self.names = program.first
        self.events = (f"recursing to lookup {self.names['vm tick']} ".encode(),)
        self.requests = []
        self.frames = []

    def __call__(self, message, ids):
        # The same tag can appear in the caller and again on its tape.
        # Follow the glyph index HarfBuzz actually passed to this tick.
        at = int(message.split()[-1])
        if ids[at] == PC - 1 or ids[at:at + 2] == (EXECUTE_RESULT, HOST - 1):
            self.requests.append(ids[at:at + 2])
        if ids[at] in (EXECUTE_RESULT, TAG, TAG + 1) and ids[at + 1:at + 2] == (1,):
            self.frames.append(ids[at:at + 11])

    def check(self, bank, reader, address, value):
        """Assert the lookup, input, and SequenceIndex of each transition."""
        assert self.requests == [(PC - 1,), (EXECUTE_RESULT, HOST - 1)], self.requests
        names = self.names
        pc = value - 1
        key = HOST + pc
        calls = [(f[4], f[2], f[5]) for f in self.frames[:13]]
        assert calls == [
            (names["vm reset"], HOST, 2),
            (names["vm reset address"], HOST, 0),
            (names["vm fetch 4"], bank, 0),
            (reader, address, 1),
            (names["vm discard page"], bank, 0),
            (names[f"vm plus {HOST - 2}"], value, 0),
            (ADVANCE, HOST - 2 + value, 0),
            (names[f"vm plus {PC - HOST}"], key, 0),
            (names["vm tick"], PC + pc, 0),
            (names["vm start"], PC + pc, 0),
            (names["vm tick"], TAG + pc, 0),
            (names["vm frame"], key, 1),
            (ROOT, key, 2),
        ], calls
        # Decoding the PC leaves a two-glyph request. Its second glyph
        # expands into the live eight-word frame tail for the controller.
        assert self.frames[10][9:] == self.frames[11][9:] == (TAG + pc, key)
        assert self.frames[12][:9] == (TAG + pc, 1, key, 0, ROOT, 2, 0, 0, key)
        return calls


def verify(data, program):
    t = Layout(data)
    assert program.image() == data[t.list - 10:t.list + PAGES * 65536]
    trial = bytearray(data)
    address, pointer = reset(data, program)
    expr = "3+4="
    text = [glyphs.edit(2, c) for c in "BOOT" + expr]
    left = calculator(LEFT, expr, "7")
    literal = [glyphs.EDITOR + 5, *text, glyphs.E_CARET + len(text)]
    expected = {1: tuple(left + calculator(INNER, expr, "7")), 2: tuple(left + literal)}
    count = 0
    for page in range(PAGES):
        reader = program.first[f"memory {page}" if page else "memory"]
        body, = t.subtables(reader, 1)
        assert t.list + 26 <= t.header(reader) < body
        assert page == 0 or body + 6 == t.list + page * 65536
        cov = body + t.word(body + 2)
        assert data[cov:cov+4] == w(2, 1)
        assert body + 6 <= cov < body + 6 + 2 * t.word(body + 4)
        # The first two pages share a word pointer. For later pages a
        # class-based rule resolves the bank. Never inject a lookup ID.
        write(trial, pointer, 0 if page < 2 else BANK + page)
        for offset, value in enumerate((2, 1)):
            key = t.word(cov + 4) + (cov - body - 6) // 2 + offset
            write(trial, address, key + (2 if page == 1 else 0))
            result = sample(trial, [SUM])[0][SUM]
            assert result == expected[value], (page, reader, key, value, result[:30])
            count += 1
            if page in (0, 1, PAGES - 1):
                print("Reader", reader, "page", page, "address", key, "read", value,
                      "from its Coverage. Outer 7. Inner", "7." if value == 1 else "literal BOOT3+4=.")
    assert count == 2 * PAGES
    assert trial == data  # The last range count is the actual default.
    print(count, "guest reads of the page readers' own Coverage words matched.")


if __name__ == "__main__":
    verify(Path("FontComputer.ttf").read_bytes(), assemble())
