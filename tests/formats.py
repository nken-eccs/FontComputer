"""Repack the control program of a finished font and test the two computers.

Each variant contains normal OpenType substitutions. The Python code runs
before shaping, never between steps of the interpreter.
"""
from argparse import ArgumentParser
from pathlib import Path

from move import BASE, COUNT, ROOT, SIZE, WINDOW, w
from shaper import CASES, SUM, Layout, sample, version, write

HOST = 5260
CALC = 9
END = HOST + COUNT
WRONG = 1314
EXTRA = 1315
MARKER = 19939


def array(prefix, items):
    """Append Offset16 references and their targets. None means a null offset."""
    data = bytearray(prefix + bytes(2 * len(items)))
    for i, item in enumerate(items):
        if item is not None:
            write(data, len(prefix) + 2 * i, len(data))
            data.extend(item)
    return bytes(data)


def coverage(kind, glyph, count=1):
    """Return Coverage bytes, index of the first live item and total count."""
    if kind == "single":
        return w(1, count, *range(glyph, glyph + count)), 0, count
    if kind == "list":
        return w(1, count + 1, glyph - 2, *range(glyph, glyph + count)), 1, count + 1
    if kind == "range":
        return w(2, 1, glyph, glyph + count - 1, 0), 0, count
    if kind == "ranges":
        # The target belongs to the second range, one past its beginning.
        return (w(2, 2, glyph - 5, glyph - 4, 0, glyph - 1, glyph + count - 1, 2),
                3, count + 3)
    raise ValueError(kind)


def table(cov, rows, gap=0):
    """Context format 1 and Multiple format 1 have the same initial fields."""
    start = 6 + 2 * len(rows) + sum(len(row or b'') for row in rows) + gap
    return array(w(1, start, len(rows)), rows) + bytes(gap) + cov


def action(glyph, seq, kind="single", gap=0):
    cov, first, count = coverage(kind, glyph)
    rows = [w(2, 5609, 5511)] * count
    rows[first] = w(len(seq), *seq)
    return table(cov, rows, gap)


def lookup(kind, body, miss, count, gap=0):
    """Place earlier, nonmatching subtables before the one that should fire."""
    tabs = [miss] * (count - 1) + [body]
    data = array(w(kind, 0, count), tabs)
    if not gap:
        return data
    index = 6 + 2 * (count - 1)
    before = len(data) - len(body)
    return data[:index] + w(before + gap) + data[index+2:before] + bytes(gap) + body


def repack(data, *, root_coverage="range", child_coverage="single",
           rules=1, records=1, root_tables=1, child_tables=1,
           tail=(), sequence_index=0, start=WINDOW, size=SIZE,
           target=BASE + CALC, continuation=5509, gap=0, remap=False):
    """Construct the program independently of the compiler's layout.

    The changes target instruction 9. Instruction 27 may additionally emit
    trailing glyphs. Gaps and start are byte counts relative to LookupList.
    Only the supplied storage region and participating directory entries
    change. Use reserved, inactive directory entries for alternate targets.
    """
    assert start % 2 == gap % 2 == 0 and gap >= 0
    assert 1 <= rules <= 3 and 1 <= records <= 2
    assert root_tables >= 1 and child_tables >= 1
    assert sequence_index in (0, 1) and sequence_index < records
    assert not remap or (records == 2 and sequence_index == 0)
    original = Layout(data)
    out = bytearray(data)
    pos = start

    def install(number, block):
        nonlocal pos
        assert pos + len(block) <= start + size, (pos + len(block) - start, size)
        write(out, original.entry(number), pos)
        off = original.list + pos
        out[off:off + len(block)] = block
        pos += len(block)

    glyph = HOST + CALC
    key = glyph + int(remap)
    steps = [(0, target)]
    if records == 2:
        if sequence_index:
            # The first record expands one glyph to two. Record two now
            # addresses the continuation that was inserted at position 1.
            steps.append((1, EXTRA))
        else:
            steps.insert(0, (0, EXTRA))

    cov, first, count = coverage(root_coverage, HOST, COUNT)
    rows = [None] * count
    for i in range(COUNT):
        if i != CALC:
            clauses = [w(1, 1, 0, BASE + i)]
        else:
            clauses = [w(1, len(steps), *(x for pair in steps for x in pair))]
            if rules > 1:
                # A two-glyph pattern fails because the next glyph at PC 9
                # is a countdown value in 8611..8626.
                clauses.insert(0, w(2, 1, 8610, 0, WRONG))
            if rules > 2:
                clauses.append(w(1, 1, 0, WRONG))
        rows[first + i] = array(w(len(clauses)), clauses)
    miss = table(w(1, 1, HOST - 1), [w(1, 4, 1, 1, 0, BASE)])
    install(ROOT, lookup(5, table(cov, rows), miss, root_tables, gap))

    for i in range(COUNT):
        source, = original.subtables(BASE + i, 2)
        output = source + original.word(source + 6)
        assert original.word(output) == 2
        values = (original.word(output + 2), original.word(output + 4))
        if i == CALC:
            values = (5609, 5511 if sequence_index else continuation)
            live = action(key, values, child_coverage, gap)
            miss = action(key - 1, (5609, 5511))
            install(BASE + i, lookup(2, live, miss, child_tables, gap))
            if target != BASE + i:
                # Keep the native row valid, but let the controller call a
                # separate directory entry for the same physical lookup.
                write(out, original.entry(target), Layout(out).word(original.entry(BASE + i)))
        else:
            if i == COUNT - 1:
                values += tuple(tail)
            install(BASE + i, w(2, 0, 1, 8) + action(HOST + i, values))

    if rules > 1:
        install(WRONG, w(2, 0, 1, 8) + action(glyph, (5609, 5511)))
    if records == 2:
        first, outputs = (5511, (continuation,)) if sequence_index else (glyph, (key,))
        install(EXTRA, w(2, 0, 1, 8) + action(first, outputs))
    return out


VARIANTS = {
    "plain": {},
    "root-list": dict(root_coverage="list"),
    "root-ranges": dict(root_coverage="ranges"),
    "child-list": dict(child_coverage="list"),
    "child-range": dict(child_coverage="range"),
    "child-ranges": dict(child_coverage="ranges"),
    "two-rules": dict(rules=2),
    "priority": dict(rules=3),
    "root-subtables": dict(root_tables=2),
    "child-subtables": dict(child_tables=2),
    "two-records": dict(records=2),
    "remap": dict(records=2, remap=True),
    "index-one": dict(records=2, sequence_index=1),
    "three-outputs": dict(tail=(END,)),
    "mixed": dict(root_coverage="list", child_coverage="ranges", rules=2,
                  records=2, root_tables=2, child_tables=2, tail=(END,), gap=14),
}


def verify(data, names, host_only=False):
    cases = ("BOOT3+4=", "BOOT6*7=", "BOOTPLOT SIN(X)") if host_only else CASES
    baseline = sample(data, cases)[0]
    example = cases[0]
    skipped = sample(repack(data, continuation=5511), [example])[0][example]
    assert skipped != baseline[example]
    for name in names:
        options = VARIANTS[name]
        font = repack(data, **options)
        observed = sample(font, cases)[0]
        failed = [line for line in cases if observed[line] != baseline[line]]
        assert not failed, (name, failed, observed[failed[0]][:30])
        # Changing the one active continuation alone must reroute both PCs.
        alt = repack(data, continuation=5511, **options)
        assert font != alt
        result = sample(alt, [example])[0][example]
        assert result == skipped, (name, result, skipped)
        print(name, "matched", len(cases), "inputs and the edited continuation")
    if "three-outputs" in names:
        # A reader that always drops the third output would pass the END
        # variant above. Here it must propagate an observable marker.
        font = repack(data, tail=(MARKER,))
        result = sample(font, [example])[0][example]
        line = baseline[example]
        expected = tuple(v for gid in line for v in
                         ((gid, MARKER) if gid in (5020, 5021, 5022) else (gid,)))
        assert result == expected, (result, expected)
        print("The third output survives in both displays.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("variants", nargs="*", metavar="variant", help=", ".join(VARIANTS))
    parser.add_argument("--font", type=Path, default=Path("FontComputer.ttf"))
    parser.add_argument("--outer", action="store_true", help="test the native controller alone")
    args = parser.parse_args()
    print("HarfBuzz", version().decode())
    verify(args.font.read_bytes(), args.variants or VARIANTS, args.outer)
