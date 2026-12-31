"""Check the interpreter's own dispatch on private probes and on normal text.

Only the program-counter sweep uses a private feature. The relocation test
uses the released feature and character map throughout, with a fresh buffer
for each independent shaping call.
"""

from pathlib import Path

from evidence import LINE
from prefix import checksums
from probe import DONE, ENTER, FRAME, PRIVATE, fixture
from readers import Startup, reset
from run import INNER, LEFT, assemble, calculator, screen_glyphs as glyphs
from shaper import Layout, SUM, sample, version, write
from interpreter import EXECUTE_RESULT, TAG
from machine import HOST, PC, PC_CAPACITY


def encoded(*ids):
    return "".join(chr(PRIVATE + glyph) for glyph in ids)


def dispatch_path(names, pc, tag, key):
    # Each triple holds the lookup ID, the current glyph, and SequenceIndex.
    return [
        (names["vm tick"], pc, 0),
        (names["vm start"], pc, 0),
        (names["vm tick"], tag, 0),
        (names["vm frame"], key, 1),
        (names["controller"], key, 2),
    ]


def sweep(data, names):
    """Compare the returned nine-glyph frame before the controller runs."""
    tick = names["vm tick"]
    native = fixture(data, [tick])
    guest = fixture(data, [names["vm execute"]])
    keys = range(PC, PC + PC_CAPACITY)
    direct = sample(native, [encoded(pc) for pc in keys])[0]
    frames = []

    def observe(message, ids):
        at = int(message.split()[-1])
        if ids[at + 1:at + 2] == (ENTER,):
            frames.append(ids[at:])

    observe.events = (f"recursing to lookup {tick} ".encode(),)
    for pc in keys:
        # The guest receives the lookup number and a single glyph on tape.
        # It must derive both the frame tag and the control key.
        frame = encoded(EXECUTE_RESULT, ENTER, pc, 0, tick, 0, 0, 0, 0, pc)
        frames.clear()
        sample(guest, [frame], observer=observe)
        tag, key = TAG + pc - PC, HOST + pc - PC
        calls = [(f[4], f[2], f[5]) for f in frames[:5]]
        assert calls == dispatch_path(names, pc, tag, key), (pc, calls)
        assert frames[2][9:] == frames[3][9:] == (tag, key)
        expected = (tag, ENTER, key, 0, names["controller"], 2, 0, 0, key)
        assert frames[4] == direct[encoded(pc)] == expected, (pc, frames[4])
        # The same interpreter can also return the frame without executing it.
        value = encoded(FRAME, ENTER, pc, 0, tick, 0, 0, 0, 0, pc)
        out = sample(guest, [value])[0][value]
        assert out[:2] == (FRAME, DONE) and out[4:] == expected, (pc, out)
    print("Private probes:", len(keys), "PCs. All nine glyphs of each dispatch frame matched.")
    print("This checks the dispatch path, not every control instruction.")


def relocate(data, program):
    """Move the PC decoder, edit one output word, then undo only the redirect."""
    names = program.first
    t = Layout(data)
    start = names["vm start"]
    header = t.header(start)
    body, = t.subtables(start, 2)
    assert t.word(header) == 2 and t.word(body) == 1
    coverage = body + t.word(body + 2)
    assert (t.word(coverage), t.word(coverage + 2)) == (2, 1)
    assert t.word(coverage + 4) <= PC <= t.word(coverage + 6)
    row = PC - t.word(coverage + 4) + t.word(coverage + 8)
    sequence = body + t.word(body + 6 + 2 * row)
    assert (t.word(sequence), t.word(sequence + 2), t.word(sequence + 4)) == (2, TAG, HOST)

    # The range Coverage follows the complete sequence array. Every
    # relative offset inside this lookup remains valid at its new address.
    block = data[header:coverage + 10]
    dest = t.list + 21000
    assert not any(data[dest:dest + len(block)])
    moved = bytearray(data)
    moved[dest:dest + len(block)] = block
    write(moved, t.entry(start), dest - t.list)
    assert Layout(moved).header(start) == dest
    changed = moved.copy()
    address = dest + sequence + 4 - header
    write(changed, address, HOST + 1)
    restored = changed.copy()
    write(restored, t.entry(start), header - t.list)
    assert Layout(restored).word(address) == HOST + 1
    assert restored[header:header + len(block)] == block

    # Two independent edits produce the same interrupted screen. The first
    # changes which word the reader inspects. The second leaves that read
    # alone and changes the glyph emitted by the relocated decoder.
    operand, _ = reset(data, program)
    alternate = bytearray(data)
    write(alternate, operand, t.word(operand) - 1)
    plotted = {HOST: sample(data, [LINE])[0][LINE],
               HOST + 1: sample(alternate, [LINE])[0][LINE]}
    assert plotted[HOST][:138] == plotted[HOST + 1][:138]
    assert plotted[HOST][138:] != plotted[HOST + 1][138:]

    expr = "3+4="
    left = calculator(LEFT, expr, "7")
    text = [glyphs.edit(2, c) for c in "BOOT" + expr]
    literal = [glyphs.EDITOR + 5, *text, glyphs.E_CARET + len(text)]
    outputs = {HOST: tuple(left + calculator(INNER, expr, "7")), HOST + 1: tuple(left + literal)}
    for label, trial, key in (("original", data, HOST), ("moved", moved, HOST),
                              ("edited", changed, HOST + 1), ("restored", restored, HOST)):
        if trial is not data:
            checksums(trial)
        trace = Startup(program)
        direct = []
        event = f"recursing to lookup {start} ".encode()

        def observe(message, ids):
            if message.startswith(event):
                direct.append(ids[int(message.split()[-1])])
            else:
                trace(message, ids)

        observe.events = (*trace.events, event)
        result = sample(trial, [SUM], observer=observe)[0][SUM]
        assert result == sample(trial, [SUM])[0][SUM] == outputs[key], label
        plot_trace = Startup(program)
        picture = sample(trial, [LINE], observer=plot_trace)[0][LINE]
        assert picture == sample(trial, [LINE])[0][LINE] == plotted[key], label
        steps = [(f[4], f[2], f[5]) for f in plot_trace.frames]
        first = steps.index((names["vm tick"], PC, 0))
        assert steps[first:first + 5] == dispatch_path(names, PC, TAG, key)
        assert Layout(trial).word(operand) == t.word(operand)
        # The native entry uses PC - 1. Only an interpreted call reads
        # the altered PC row, so a direct native dispatch cannot explain it.
        assert PC - 1 in direct and PC not in direct, direct
        assert trace.requests == [(PC - 1,), (EXECUTE_RESULT, HOST - 1)]
        calls = [(f[4], f[2], f[5]) for f in trace.frames]
        at = calls.index((names["vm tick"], PC, 0))
        assert calls[at:at + 5] == dispatch_path(names, PC, TAG, key)
        assert trace.frames[at + 4][:9] == (TAG, ENTER, key, 0, names["controller"], 2, 0, 0, key)
        print(SUM, label, "LookupList +", Layout(trial).header(start) - t.list,
              "PC", PC, "key", key, "outer 7, inner", "7" if key == HOST else "BOOT3+4=")

    print(LINE, "both interventions matched exactly, including all 138 outer glyph IDs.")


if __name__ == "__main__":
    print("HarfBuzz", version().decode())
    data = Path("FontComputer.ttf").read_bytes()
    program = assemble()
    image = program.image()
    base = Layout(data).list - 10
    assert data[base:base + len(image)] == image
    reset(data, program)
    sweep(data, program.first)
    relocate(data, program)
