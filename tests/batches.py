"""Trace the same interpreter reading actual arithmetic and drawing data.

The fixtures relocate a live subtable and edit the new bytes only.
Every comparison starts with an independent HarfBuzz shaping call.
"""
from collections import Counter
from pathlib import Path
from struct import pack_into

from prefix import checksums
from run import assemble
from shaper import Layout, SUM, PLOT, sample, version, write
from interpreter import BANK, TAG
from machine import BUS
from arithmetic import SUM as DIGIT_SUM
from glyphs import MINI, HEIGHT_COUNT


def move_table(data, source, operand, page):
    """Place the source body in free storage. Redirect one extension only."""
    t = Layout(data)
    sub, = t.subtables(source, 1)
    cov = sub + t.word(sub + 2)
    assert t.word(sub) == 2 and t.word(cov) == 2 and t.word(cov + 2) == 1
    size = cov + 10 - sub
    body = t.list + page * 65536 + 28400
    assert size + 28400 < 65512
    assert not any(data[body:body + size])
    h = t.header(operand)
    ext = h + t.word(h + 6)
    assert t.word(h) == 7 and t.word(ext + 2) == 1
    assert body > ext
    trial = bytearray(data)
    trial[body:body + size] = data[sub:sub + size]
    pack_into(">I", trial, ext + 4, body - ext)
    checksums(trial)
    return trial, body


def trace(data, line, program, target, groups, count):
    """Check every gathered address against the live target's actual bytes."""
    t = Layout(data)
    sub, = t.subtables(target, 1)
    cov = sub + t.word(sub + 2)
    lo = t.word(cov + 4)
    hi = t.word(cov + 6)
    assert t.word(cov + 8) == 0
    page, start = divmod(sub + 6 - t.list, 65536)
    names = program.first
    tick = names["vm tick"]
    lengths = {names[f"vm gather {n}"]: n for n in (1, 21)}
    banks = {names["vm adjacent"], names["vm batch load"]}
    addresses, calls = [], Counter()
    pending = None

    def visit(message, tape):
        nonlocal pending
        parts = message.split()
        lookup, at = int(parts[3]), int(parts[-1])
        if lookup == tick and tape[at:at+2] == (TAG, 1) and tape[at+4] == target:
            assert tape[at+2] == BUS + 3 and tape[at+5] == 3
            calls[target] += 1
        if lookup in lengths:
            n = lengths[lookup]
            assert tape[at + 3] == BANK + page
            assert tape[at + 9] == BUS + 3 - lo
            assert tape[at + 10] == start // 2 - 3
            xs = tape[at + 15:at + 15 + n]
            assert len(xs) == n and all(lo <= x <= hi for x in xs)
            pending = tuple(start // 2 + x - lo for x in xs)
        if lookup in banks and pending is not None:
            assert tape[at] == BANK + page
            assert tape[at + 1:at + 1 + len(pending)] == pending
            addresses.extend(pending)
            pending = None

    watch = {tick, *lengths, *banks}
    visit.events = tuple(f"recursing to lookup {i} ".encode() for i in watch)
    shaped = sample(data, [line], observer=visit)[0][line]
    assert sample(data, [line])[0][line] == shaped
    assert calls[target] == groups and pending is None
    assert len(addresses) == count, len(addresses)
    print(f"Lookup {target}, page {page}, first index {BUS + 3 - lo}, "
          f"{groups} decodes and {len(addresses)} verified addresses.")
    return shaped


def verify(data, program):
    first = program.first
    # Both arrays use the same sum data, but one starts three words earlier.
    load = first["zip/load predicate"]
    arithmetic = first["zip/program predicate"]
    normal = trace(data, SUM, program, load, 2, 42)
    copy, body = move_table(data, arithmetic, load, 127)
    assert trace(copy, SUM, program, load, 2, 42) == normal
    cell = body + 6 + 2 * (20 * 3 + 4)
    assert Layout(copy).word(cell) == DIGIT_SUM + 7
    write(copy, cell, DIGIT_SUM + 8)
    checksums(copy)
    changed = trace(copy, SUM, program, load, 2, 42)
    expected = tuple(x + 1 if x in (19939, 20011) else x for x in normal)
    assert normal != expected and changed == expected
    reverse = SUM.replace("3+4", "4+3")
    assert sample(copy, [reverse])[0] == sample(data, [reverse])[0]
    print("Relocated the addition array. Both 3+4 results became 8. Both 4+3 results stayed 7.")

    strokes = first["segments/cell 1"]
    picture = trace(data, PLOT, program, strokes, 14, 254)
    copy, body = move_table(data, strokes, strokes, 127)
    assert trace(copy, PLOT, program, strokes, 14, 254) == picture
    # Rotate every stroke ID in the moved array. Check all 254 output
    # strokes and verify every other ID, including the two expressions.
    size = HEIGHT_COUNT ** 2
    def rotate(g):
        return MINI + (g - MINI + 1) % size if MINI <= g < MINI + size else g
    for i in range(size):
        field = body + 12 + 2 * i
        write(copy, field, rotate(MINI + i))
    checksums(copy)
    changed = trace(copy, PLOT, program, strokes, 14, 254)
    assert changed == tuple(map(rotate, picture))
    assert sum(x != y for x, y in zip(changed, picture)) == 254
    print("Changed exactly 254 stroke IDs and preserved the rest of both screens.")


if __name__ == "__main__":
    print("HarfBuzz", version().decode())
    font = Path("FontComputer.ttf").read_bytes()
    program = assemble()
    start = Layout(font).list - 10
    raw = program.image()
    assert raw == font[start:start + len(raw)]
    verify(font, program)
