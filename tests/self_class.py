"""Trace the real class-based dispatcher used by a nested BOOT."""

from pathlib import Path

from move import w
from readers import Startup, reset
from run import INNER, LEFT, assemble, calculator, screen_glyphs as glyphs
from shaper import Layout, SUM, sample, write

from interpreter import BANK
from native import PAGES


def verify(data, program):
    t = Layout(data)
    names = program.first
    address, bank = reset(data, program)
    # Keep the test bank separate from the last reader used at reset.
    assert t.word(bank) == BANK + PAGES - 1
    data = bytearray(data)
    write(data, bank, BANK + PAGES - 3)
    t = Layout(data)
    key = t.word(bank)
    page = key - BANK
    assert page == PAGES - 3

    # Follow the actual reset call to ContextSubst format 2. Its class
    # definition maps the bank glyph to an index in the ClassSet array.
    dispatch = names["vm fetch 4"]
    table = next(sub for sub in t.subtables(dispatch, 5) if t.word(sub) == 2)
    classes = table + t.word(table + 4)
    assert t.word(classes) == 1
    index = key - t.word(classes + 2)
    assert 0 <= index < t.word(classes + 4)
    field = classes + 6 + 2 * index
    assert t.word(field) == page - 1

    expr = "3+4="
    left = calculator(LEFT, expr, "7")
    text = [glyphs.edit(2, c) for c in "BOOT" + expr]
    literal = [glyphs.EDITOR + 5, *text, glyphs.E_CARET + len(text)]
    expected = {1: tuple(left + calculator(INNER, expr, "7")), 2: tuple(left + literal)}

    # Neither the bank glyph nor any lookup number changes. A single
    # ClassDef edit routes the original instruction to a different reader.
    for target in (page, page - 1):
        cls = target - 1
        assert cls < t.word(table + 6)
        group = table + t.word(table + 8 + 2 * cls)
        selected = names[f"memory {target}"]
        assert data[group:group + 14] == w(1, 4, 2, 1, 0, 1, selected)

        # Both arrays contain the same two Coverage fields at these
        # addresses. Only the trace can tell which reader supplied them.
        (body,) = t.subtables(selected, 1)
        cov = body + t.word(body + 2)
        assert data[cov:cov + 6] == w(2, 1, 0)
        first = (cov - body - 6) // 2
        assert t.word(address) == first + 1
        for operand, value in ((first + 1, 1), (first, 2)):
            trial = bytearray(data)
            write(trial, field, cls)
            write(trial, address, operand)
            assert (trial == data) == (target == page and value == 1)
            observe = Startup(program)
            actual = sample(trial, [SUM], observer=observe)[0][SUM]
            assert actual == sample(trial, [SUM])[0][SUM] == expected[value]
            calls = observe.check(key, selected, operand, value)
            print("Bank", key, "class", cls, "dispatch and reader", calls[2:4],
                  "returned", value, "inner result", "7" if value == 1 else "BOOT3+4=")


if __name__ == "__main__":
    data = Path("FontComputer.ttf").read_bytes()
    program = assemble()
    start = Layout(data).list - 10
    assert program.image() == data[start:start + 10 + PAGES * 65536]
    verify(data, program)
