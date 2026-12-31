"""Reroute one Offset16 in the guest only. Compare every output glyph."""
from pathlib import Path

from extend import NEW_ACTION, NEW_PC, insert
from move import BASE, ROOT, w
from run import INNER, LEFT, assemble, calculator, screen_glyphs as glyphs
from machine import PC
from native import ADVANCE as POINTER
from shaper import Layout, SUM, sample, write


def prepare(data, program):
    out, _ = insert(data)
    t = Layout(out)
    # Restore the original entry point for the outer computer.
    sub, = t.subtables(BASE, 2)
    write(out, sub + t.word(sub + 6) + 4, 5501)
    trailer, = t.subtables(program.first["trailer"], 2)
    row = ord("=") - 32 + 3
    pos = trailer + t.word(trailer + 6 + 2 * row) + 6
    assert t.word(pos) == PC - 1
    write(out, pos, PC + NEW_PC)

    # PC 35 runs the same two records as PC 0, but only on the guest.
    root, = t.subtables(ROOT, 5)
    rule_set = root + t.word(root + 6 + 2 * NEW_PC)
    cov = root + t.word(root + 2)
    assert cov == rule_set + 12
    out[cov+4:cov+14] = out[cov:cov+10]
    write(out, root + 2, cov + 4 - root)
    out[rule_set:rule_set+16] = w(1, 4, 1, 2, 0, POINTER, 0, NEW_ACTION)
    action = t.header(NEW_ACTION) + 8
    # Use the two PC 0 outputs but match the incremented PC 35 keys.
    out[action:action+30] = w(1, 22, 2, 10, 16, 2, 5600, 5501,
                             2, 5601, 5502, 1, 2, 5296, 5297)
    return out


def main():
    data = Path("FontComputer.ttf").read_bytes()
    t = Layout(data)
    program = assemble()
    assert program.image() == data[t.list-10:t.list-10+10+128*65536]
    base = prepare(data, program)
    expr = "3+4="
    left = calculator(LEFT, expr, "7")
    text = [glyphs.edit(2, c) for c in "BOOT" + expr]
    literal = [glyphs.EDITOR + 5, *text, glyphs.E_CARET + len(text)]
    entry = t.entry(POINTER)
    images = []
    for delta, expected in [(1, calculator(INNER, expr, "7")), (2, literal)]:
        source = program.first[f"vm plus {delta}"]
        target, = t.subtables(source, 1)
        assert t.word(target + 4) == delta
        if delta == 1:
            # On entry the decoder increments the directory index.
            # On a retry it advances the subtable cursor instead.
            tables = tuple(t.subtables(program.first["vm subtable"], 5))
            for table, slot in zip(tables[1:], (4, 7), strict=True):
                n, k = t.word(table + 2), t.word(table + 4)
                start = table + 6 + 2 * n
                records = [data[p:p+4] for p in range(start, start + 4*k, 4)]
                assert w(slot, source) in records
        trial = bytearray(base)
        write(trial, entry, t.word(t.entry(source)))
        images.append(trial)
        frames = []

        def observe(message, ids):
            if message.startswith(b"end lookup ") and 44035 in ids:
                i = ids.index(44035)
                if ids[i+1] == 12:
                    frames.append(ids[i:i+6])

        result = sample(trial, [SUM], observer=observe)[0][SUM]
        assert result == sample(trial, [SUM])[0][SUM] == tuple(left + expected)
        assert frames == [(44035, 12, 5295 + delta, 0, 5599 + delta, 5500 + delta)]
        print(f"Entry {POINTER} shares lookup {source} at +{target - t.list}.",
              frames, "Outer 7. Inner", "7." if delta == 1 else "literal BOOT3+4=.")
    a, b = images
    assert a != b and a[:entry] == b[:entry] and a[entry+2:] == b[entry+2:]
    print(f"Exactly one Offset16 changed, at file offset {entry:#x}.")


if __name__ == "__main__":
    main()

