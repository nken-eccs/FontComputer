"""Resolve the current glyph class with ContextSubst format 2."""
from pathlib import Path

from context import COUNTERS, FALLBACK, repack
from formats import CALC, HOST, array, coverage
from move import BASE, ROOT, WINDOW, w
from shaper import CASES, EDIT, Layout, sample, version, write


def classdef(fmt, rows):
    if fmt == 1:
        start = rows[0][0]
        values = [0] * (1 + rows[-1][1] - start)
        for lo, hi, cls in rows:
            for glyph in range(lo, hi + 1):
                values[glyph - start] = cls
        return w(1, start, len(values), *values)
    assert fmt == 2
    return w(2, len(rows), *(x for row in rows for x in row))


def make(data, fmt, *, first=3, second=7, table="ranges", end=8626,
         count=1, extension=False, empty=False, continuation=5509, skip=False):
    """Use a class-based rule at PC 9, keeping the other PCs unchanged."""
    out = repack(data, context=3, counter=COUNTERS)
    # Only the selected class can reach this continuation. The shared
    # fallback table keeps the original continuation on every input.
    t = Layout(out)
    pc = HOST + CALC
    active, = t.subtables(BASE + CALC, 2)
    write(out, active + t.word(active + 6) + 4, continuation)
    rows = [(pc - 5, pc - 1, 1)]
    if first:
        rows.append((pc, pc + 2, first))
    if second:
        rows.append((end - count + 1, end, second))
    classes = classdef(fmt, rows)
    cov = coverage(table, pc)[0]
    rules = []
    if skip:
        rules.append(w(2, 1, second + 1, 0, FALLBACK))
    rules.extend((w(2, 1, second, 0, BASE + CALC), w(1, 1, 0, FALLBACK)))
    groups = [None] * (max(first, second + 1) + 1)
    if not empty:
        groups[first] = array(w(len(rules)), rules)
    off = 8 + 2 * len(groups) + sum(len(g or b"") for g in groups)
    main = array(w(2, off, off + len(cov), len(groups)), groups) + cov + classes
    default = w(3, 1, 1, 12, 0, 1312, 2, 1, HOST, HOST + 27, 0)
    # Resolve ordinary instructions first. The class table only runs
    # at PC 9. A null ClassSet falls through to the final default.
    ordinary = w(3, 1, 1, 12, 0, 1312, 2, 2, HOST, pc - 1, 0, pc + 1, HOST + 27, CALC)
    tabs = [ordinary, main, default]
    pos = t.list + WINDOW + 2400
    write(out, t.entry(ROOT), pos - t.list)
    if extension:
        # Place both tables on the last page, far from this LookupList.
        pointers = []
        for i, tab in enumerate(tabs):
            dest = t.list + 127 * 65536 + 28400 + 9000 * i
            assert not any(out[dest:dest + len(tab)])
            out[dest:dest + len(tab)] = tab
            offset = dest - (pos + 6 + 2 * len(tabs) + 8 * i)
            pointers.append(w(1, 5, offset >> 16, offset & 65535))
        tabs = pointers
    block = array(w(7 if extension else 5, 0, len(tabs)), tabs)
    assert not any(out[pos:pos + len(block)])
    out[pos:pos + len(block)] = block
    return out


def verify(data, cases=CASES):
    baseline = sample(data, cases)[0]
    variants = [
        dict(fmt=1, first=3, second=0, extension=True),
        dict(fmt=2),
        dict(fmt=2, first=0),
        dict(fmt=2, second=0),
        dict(fmt=1, first=0, second=0),
        dict(fmt=2, count=9, end=8625, skip=True),
        dict(fmt=2, end=8611, first=5, second=6, extension=True),
        dict(fmt=2, empty=True),
    ]
    for options in variants:
        out = make(data, **options)
        actual = sample(out, cases)[0]
        failed = [s for s in cases if baseline[s] != actual[s]]
        assert not failed, (options, failed, actual[failed[0]][:30])
        edited = make(data, **options, continuation=5511)
        result = sample(edited, [EDIT])[0][EDIT]
        left = [g for g in result if g in COUNTERS]
        expected = [] if options.get("empty") else [options.get("end", 8626)] * 2
        assert left == expected, (options, left, expected, result[:30])
        print(options, len(cases), "matched. Remaining counters", left)
    print(len(cases) * len(variants), "class-based contexts matched.")


if __name__ == "__main__":
    print("HarfBuzz", version().decode())
    verify(Path("FontComputer.ttf").read_bytes())
