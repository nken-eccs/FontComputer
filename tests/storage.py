"""Check the final GSUB for duplicate arithmetic tables and stale pointers."""

from hashlib import sha256
from pathlib import Path
import sys

from fontTools.ttLib.sfnt import calcChecksum
from shaper import Layout

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from glyphs import FUNCTIONS, OPS, VALUE
from machine import LIMIT
import plot

CALC = (559, 583, 599, 607, 623, 668, 703, 718, 729, 738, 746, 957)
PLOT = tuple(range(1145, 1204))


def check_plot(t):
    # Static cross-check only. The document tests independently trace
    # actual addresses during shaping, without supplying any values.
    starts = [next(t.subtables(i, 1)) + 12 for i in PLOT]
    n = plot.N
    height = (LIMIT - 12) // n
    used = set()
    count = 0

    def check(page, row, column, expected):
        nonlocal count
        offset = starts[page] + 2 * (row * n + column)
        assert t.word(offset) == VALUE + expected, (page, row, column)
        used.add(page)
        count += 1

    for j in range(n):
        for i, function in enumerate(FUNCTIONS):
            check(0, i, j, plot.unary(function, j))
        check(1, 0, j, plot.unary("NEG", j))
        check(1, 1, j, j)
    for index, op in enumerate(OPS):
        for i in range(n):
            page, row = divmod(index * n + i, height)
            for j in range(n):
                check(page + 2, row, j, plot.binary(op, i, j))
    assert used == set(range(len(PLOT)))
    print("Checked", count, "encoded outputs across", len(used), "plot arrays.")


def verify(data):
    t = Layout(data)
    assert calcChecksum(data) == 0xB1B0AFBA
    print("TTF SHA-256", sha256(data).hexdigest())
    print("Lookup entries", t.word(t.list))
    seen = set()
    for i in (*CALC, *PLOT):
        (body,) = t.subtables(i, 1)
        assert t.word(body) == 2
        cov = body + t.word(body + 2)
        assert [t.word(cov + j) for j in (0, 2, 4, 8)] == [2, 1, 38000, 0]
        assert t.word(body + 4) == t.word(cov + 6) - 38000 + 1
        assert cov == body + 6 + 2 * t.word(body + 4)
        page, offset = divmod(body - t.list, 65536)
        assert page not in seen and offset == 0
        seen.add(page)
        # The six-byte header immediately before this page is the read
        # port. Its first substitute word is the target's format field.
        port = body - 6
        assert t.word(port) == 2 and t.word(port + 4) == 32768
        assert data.count(data[body:cov + 10]) == 1, i
        print(f"Lookup {i:4}    GSUB byte {body-t.list+10:8}    page {page:3}"
              f"    words {t.word(body+4):5}    physical copies 1")
    check_plot(t)
    print(len(CALC), "calculator and display arrays,", len(PLOT), "plot arithmetic arrays")


if __name__ == "__main__":
    verify((ROOT / "FontComputer.ttf").read_bytes())
