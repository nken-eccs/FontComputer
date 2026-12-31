"""Ask the guest to interpret the page reader that holds its own Coverage."""
from pathlib import Path

from extend import NEW_ACTION, NEW_PC
from move import ROOT, WINDOW, w
from run import INNER, LEFT, assemble, calculator, screen_glyphs as glyphs
from shaper import Layout, SUM, sample, write
from split import prepare

ADDRESS = 57


def install(data):
    """PC 35 loads an address, invokes a reader, then uses the returned ID."""
    t = Layout(data)
    root, = t.subtables(ROOT, 5)
    group = root + t.word(root + 6 + 2 * NEW_PC)
    rule = t.list + WINDOW + 3000
    write(data, group + 2, rule - group)
    data[rule:rule+16] = w(1, 3, 0, ADDRESS, 0, 0, 0, NEW_ACTION)
    word = t.list + WINDOW + 3500
    write(data, t.entry(ADDRESS), word - t.list)
    body = w(1, 0, 1, 8, 2, 8, 1, 0, 1, 1, 5260 + NEW_PC)
    data[word:word+len(body)] = body
    action, = t.subtables(NEW_ACTION, 2)
    data[action+26:action+30] = w(1, 2)
    return word + 14, rule + 10


def verify(data, program):
    t = Layout(data)
    assert program.image() == data[t.list - 10:t.list + 128 * 65536]
    trial = prepare(data, program)
    address, pointer = install(trial)
    expr = "3+4="
    text = [glyphs.edit(2, c) for c in "BOOT" + expr]
    left = calculator(LEFT, expr, "7")
    literal = [glyphs.EDITOR + 5, *text, glyphs.E_CARET + len(text)]
    expected = {1: tuple(left + calculator(INNER, expr, "7")), 2: tuple(left + literal)}
    count = 0
    for page in range(1, 128):
        reader = program.first[f"memory {page}"]
        body, = t.subtables(reader, 1)
        assert body + 6 == t.list + page * 65536
        cov = body + t.word(body + 2)
        assert data[cov:cov+4] == w(2, 1)
        # The trailer selects the test entry point in a different part
        # of the image. Preserve the header and all the words we read.
        assert data[body:body+6] == trial[body:body+6]
        assert data[cov:cov+10] == trial[cov:cov+10]
        write(trial, pointer, reader)
        for offset, value in enumerate((2, 1)):
            key = t.word(cov + 4) + (cov - body - 6) // 2 + offset
            write(trial, address, key)
            result = sample(trial, [SUM])[0][SUM]
            assert result == expected[value], (page, reader, key, value, result[:30])
            count += 1
            if page in (1, 2, 127):
                print("Reader", reader, "page", page, "address", key, "read", value,
                      "from its Coverage. Outer 7. Inner", "7." if value == 1 else "literal BOOT3+4=.")
    assert count == 254
    print(count, "guest reads of the readers' own Coverage words matched.")


if __name__ == "__main__":
    verify(Path("FontComputer.ttf").read_bytes(), assemble())
