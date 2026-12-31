"""Point only the inner document at an extra instruction, then reroute it."""
from pathlib import Path

from extend import NEW_ACTION, NEW_PC, insert
from move import BASE, WINDOW, w
from run import INNER, LEFT, calculator, screen_glyphs as glyphs
from shaper import Layout, SUM, sample, write


def prepare(data):
    out, _ = insert(data)
    t = Layout(out)
    # The host still enters the original PC 0, which goes to the original PC 1.
    sub, = t.subtables(BASE, 2)
    write(out, sub + t.word(sub + 6) + 4, 5501)
    # Only the inner document with a final '=' starts at PC 35.
    trailer, = t.subtables(366, 2)
    row = ord("=") - 32 + 3
    pos = trailer + t.word(trailer + 6 + 2 * row) + 6
    assert t.word(pos) == 5350
    write(out, pos, 5350 + NEW_PC)
    # Place two valid instructions for the same input in distinct locations.
    literal = t.header(NEW_ACTION)
    normal = t.list + WINDOW + 1760
    assert not any(out[normal:normal + 28])
    out[normal:normal + 28] = out[literal:literal + 28]
    out[normal+18:normal+22] = w(5600, 5501)
    write(out, t.entry(NEW_ACTION), normal - t.list)
    return out, literal - t.list


def observe(raw, value, instruction, result):
    t = Layout(raw)
    offset = t.word(t.entry(NEW_ACTION))
    observed = []

    def record(message, ids):
        if message.startswith(b"end lookup "):
            if 44000 + NEW_PC in ids:
                observed.append(ids[ids.index(44000 + NEW_PC) + 1])
            elif 8652 in ids:
                k = ids.index(8652)
                if len(observed) in (5, 6):
                    observed.append(ids[k+1:k+4])

    output = sample(raw, [SUM], observer=record)[0][SUM]
    assert sample(raw, [SUM])[0][SUM] == output == result, output
    base = 38000 + (offset - WINDOW) // 2 + 8
    assert observed == [43028, WINDOW, NEW_ACTION, 43039, offset,
                        (base, base + 1, base + 2), instruction], observed
    print(f"LookupList[{NEW_ACTION}] = {offset}. Outer 7. Inner {value}.")
    print("PC 35 trace through the instruction", observed)


def main():
    data = Path("FontComputer.ttf").read_bytes()
    a, alternate = prepare(data)
    expr = "3+4="
    left = calculator(LEFT, expr, "7")
    observe(a, "7", (2, 5600, 5501), tuple(left + calculator(INNER, expr, "7")))
    b = a.copy()
    pos = Layout(b).entry(NEW_ACTION)
    write(b, pos, alternate)
    assert a[:pos] == b[:pos] and a[pos+2:] == b[pos+2:] and a != b
    text = [glyphs.edit(2, c) for c in "BOOT" + expr]
    observe(b, "literal BOOT3+4=", (2, 5601, 5502),
            (*left, glyphs.EDITOR + 5, *text, glyphs.E_CARET + len(text)))
    print(f"The two images differ only in the Offset16 at file offset {pos:#x}.")


if __name__ == "__main__":
    main()
