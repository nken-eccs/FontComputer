"""Prove the link from an ordinary nested BOOT to a live interpreter lookup."""

from pathlib import Path
from argparse import ArgumentParser

from move import ROOT, w
from shaper import CASES, SUM, Layout, sample, write


def record(data, text=SUM):
    frames = []

    def observe(message, glyphs):
        if message.startswith(b"end lookup ") and 44000 in glyphs:
            i = glyphs.index(44000)
            if glyphs[i + 1] == 12:
                frames.append(glyphs[i:i + 6])

    result = sample(data, [text], observer=observe)[0][text]
    assert len(frames) == 1
    return frames[0], result


def verify(data, pages=128):
    t = Layout(data)
    controller, = t.subtables(ROOT, 5)
    rules = controller + t.word(controller + 6)
    first = rules + t.word(rules + 2)
    assert t.word(first + 2) == 2
    source = first + 6
    ident = t.word(source)
    table, = t.subtables(ident, 1)
    assert t.word(t.header(ident)) == 7
    assert data[table:table+16] == w(1, 6, 1, 2, 1, 0, 65533, 0)
    normal, output = record(data)
    print("Normal BOOT calls", ident, "at LookupList +", table - t.list, normal)
    assert normal == (44000, 12, 5261, 0, 5600, 5501)
    assert 19939 in output and 20011 in output

    # Point a spare directory row at a new ExtensionSubst. Its target
    # lies in the last page, far beyond a 16-bit offset. No new decoder.
    alias = 12
    header = t.list + 22000
    dest = t.list + (pages - 1) * 65536 + 42080
    assert t.header(alias) == t.list + 32716
    assert data[header:header+16] == data[dest:dest+16] == bytes(16)
    offset = dest - (header + 8)
    moved = bytearray(data)
    write(moved, t.entry(alias), header - t.list)
    moved[header:header+16] = w(7, 0, 1, 8, 1, 1, offset >> 16, offset & 65535)
    moved[dest:dest+16] = data[table:table+16]
    write(moved, source, alias)
    assert record(moved) == (normal, output)
    assert sample(data, CASES)[0] == sample(moved, CASES)[0]
    print("Moved to", dest - t.list, "via entry", alias, "and matched all", len(CASES))

    # Change only the signed delta at the new location. The shared
    # increment inside the interpreter still has to work for all reads.
    write(moved, dest + 4, 2)
    edited, literal = record(moved)
    print("Edited one destination word from +1 to +2", edited)
    assert edited == (44000, 12, 5262, 0, 5601, 5502)
    assert literal != output and 19939 not in literal and 20011 not in literal
    write(moved, source, ident)
    assert record(moved) == (normal, output)
    print("Restoring the record alone restored both answers.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, default=Path("FontComputer.ttf"))
    parser.add_argument("--pages", type=int, default=128)
    args = parser.parse_args()
    verify(args.font.read_bytes(), args.pages)

