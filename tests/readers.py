"""Ask the guest to interpret the page reader that holds its own Coverage."""
from pathlib import Path

from move import ROOT, w
from run import INNER, LEFT, assemble, calculator, screen_glyphs as glyphs
from shaper import Layout, SUM, sample, write
from native import ADVANCE, PAGES


from interpreter import BANK


def reset(data, program):
    """Find the page and address operands of the ordinary entry point."""
    t = Layout(data)
    names = program.first
    entry, = t.subtables(names["vm reset"], 5)
    assert data[entry:entry + 6] == w(3, 1, 6)
    first = entry + 8
    assert t.word(first + 2) == names["vm reset address"]
    assert t.word(first + 6) == names["vm fetch 4"]
    assert t.word(first + 10) == names["vm discard page"]
    assert t.word(first + 18) == ADVANCE and t.word(first + 22) == ROOT
    assert t.header(ADVANCE) == t.header(names["vm plus 1"])
    address, = t.subtables(names["vm reset address"], 2)
    pair = address + t.word(address + 6)
    assert t.word(pair) == 2 and t.word(pair + 2) == BANK + PAGES - 1
    return pair + 4, pair + 2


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
