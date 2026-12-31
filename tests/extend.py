"""Add a real branch to PC 35 to a finished font without rebuilding GSUB."""

from pathlib import Path

from move import BASE, COUNT, ROOT, WINDOW, SIZE, w
from shaper import Layout, SUM, CASES, sample, write

NEW_PC = 35
NEW_ACTION = 55


def insert(data):
    t = Layout(data)
    out = bytearray(data)
    # Keep all original 28 rules. Extend their context to include row 35.
    # Rows 28..34 use null offsets. The new row has a real output lookup.
    first = t.list + WINDOW
    table = first + 1300
    size = NEW_PC + 1
    out[table:table+6] = w(1, 6 + 2*size + 12*(COUNT+1) + 4, size)
    p = table + 6 + 2 * size
    old, = t.subtables(ROOT, 5)
    first_set = old + t.word(old + 6)
    increment = t.word(first_set + t.word(first_set + 2) + 6)
    for i in [*range(COUNT), NEW_PC]:
        write(out, table + 6 + 2*i, p - table)
        target = BASE + i if i < COUNT else NEW_ACTION
        block = w(1, 4, 1, 1, 0, target)
        if i == 0:
            block = w(1, 4, 1, 2, 0, increment, 0, target)
        out[p:p+len(block)] = block
        p += len(block)
    out[p:p+10] = w(2, 1, 5260, 5260 + NEW_PC, 0)
    write(out, t.header(ROOT) + 6, table - t.header(ROOT))
    head = first + 1900
    assert p + 10 <= head and head + 28 <= first + SIZE
    write(out, t.entry(NEW_ACTION), head - t.list)
    out[head:head+8] = w(2, 0, 1, 8)
    # PC 35 selects the same second stage as PC 1 and normally returns to 2.
    out[head+8:head+28] = w(1, 14, 1, 8, 2, 5601, 5502, 1, 1, 5260+NEW_PC)
    start, = t.subtables(BASE, 2)
    jump = start + t.word(start + 6) + 4
    assert t.word(jump) == 5501
    write(out, jump, 5500 + NEW_PC)
    return out, head + 20


def run(data):
    extended, continuation = insert(data)
    expected = sample(data, CASES)[0]
    result = sample(extended, CASES)[0]
    assert expected == result, [s for s in CASES if result[s] != expected[s]]
    register = 44000 + NEW_PC
    observed = []

    def trace(message, ids):
        if message.startswith(b"end lookup ") and register in ids:
            k = ids.index(register)
            if ids[k+1] == 12:
                observed.append(ids[k:k+6])

    observed_output = sample(extended, [SUM], observer=trace)[0][SUM]
    assert observed_output == expected[SUM]
    print("PC 35, successive register values", observed)
    assert observed == [(44035, 12, 5295, 0, 5601, 5502)]
    print("PC 0 -> 35 -> 2. All 34 inputs match the unmodified program.")
    write(extended, continuation, 5511)
    changed = sample(extended, [SUM])[0][SUM]
    print("Change only PC 35 continuation to 11. Output glyphs", changed[:50])
    assert changed != expected[SUM]
    assert 19939 not in changed and 20011 not in changed


if __name__ == "__main__":
    run(Path("FontComputer.ttf").read_bytes())
