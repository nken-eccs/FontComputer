"""Trace the real class-based dispatcher used by a nested BOOT."""

from pathlib import Path

from move import ROOT, w
from readers import reset
from run import INNER, LEFT, assemble, calculator, screen_glyphs as glyphs
from shaper import Layout, SUM, sample, write

from interpreter import BANK, TAG
from machine import HOST
from native import ADVANCE, PAGES


def verify(data, program):
    t = Layout(data)
    names = program.first
    address, bank = reset(data, program)
    key = t.word(bank)
    page = key - BANK
    assert page == PAGES - 1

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
    calls = []

    def observe(message, ids):
        if TAG not in ids:
            return
        p = ids.index(TAG)
        # A nested tick visits its parent before the active frame.
        if ids[p + 1] == 1 and int(message.split()[-1]) == p:
            calls.append((ids[p + 4], ids[p + 2]))

    observe.events = (f"recursing to lookup {names['vm tick']} ".encode(),)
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
            calls.clear()
            actual = sample(trial, [SUM], observer=observe)[0][SUM]
            assert actual == sample(trial, [SUM])[0][SUM] == expected[value]
            assert calls[:8] == [
                (names["vm reset"], HOST),
                (names["vm reset address"], HOST),
                (dispatch, key),
                (selected, operand),
                (names["vm discard page"], key),
                (names[f"vm plus {HOST - 2}"], value),
                (ADVANCE, HOST - 2 + value),
                (ROOT, HOST - 1 + value),
            ], calls
            print("Bank", key, "class", cls, "dispatch and reader", calls[2:4],
                  "returned", value, "inner result", "7" if value == 1 else "BOOT3+4=")


if __name__ == "__main__":
    data = Path("FontComputer.ttf").read_bytes()
    program = assemble()
    start = Layout(data).list - 10
    assert program.image() == data[start:start + 10 + PAGES * 65536]
    verify(data, program)
