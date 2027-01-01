"""A word-addressable view of ContextSubst format 3.

The prefix preceding each subtable is a Sequence length. It makes the
format, counts and offset vector readable in one MultipleSubst without
copying those fields. The actual record pairs remain in page memory.
All offsets here are bytes relative to LookupList unless noted otherwise.
"""
from tables import coverage, w, words

HEAD = 64256
LINE = 64
HEADERS = range(HEAD, HEAD + 16 * LINE, LINE)
BASE = 127156
SPAN = 3810
WIDTH = 17
# Predicate subtables share the physical Coverage with each context.
TEST = 124780


def layout(program, names):
    """Build ordinary Type 5 lookups and a read-only view of their data."""
    headers = {}
    blocks = {}
    offsets_to_sequences = []
    pool = {}
    rows = []
    # Headers occupy 64-byte slots. The variable-length bodies are
    # word-aligned and follow the array of offsets to their sequences.
    cursor = 220
    for i, name in enumerate(names):
        start = HEADERS[i]
        headers[name] = start
        kind, tabs = program.ops[name]
        assert kind == 5 and 6 + 2 * len(tabs) <= LINE
        offsets = []
        for j, raw in enumerate(tabs):
            fmt, n, count, *tail = words(raw)
            assert fmt == 3 and n <= WIDTH
            record = tail[n:n + 2 * count]
            tests = []
            for pos in tail[:n]:
                style, length, *_ = words(raw[pos:])
                size = 4 + length * (2 if style == 1 else 6)
                item = raw[pos:pos + size]
                tests.append(item)
                pool.setdefault(item, None)
            addr = BASE + cursor + 2
            offsets_to_sequences.append(cursor)
            offsets.append(addr - start)
            rows.append((addr, n, count, record, tests))
            program.pos[name, j] = program.ll + addr
            cursor += 8 + 2 * n + 4 * count
        blocks[start] = w(5, 0, len(tabs), *offsets)
    for item in pool:
        pool[item] = BASE + cursor
        blocks[BASE + cursor] = item
        cursor += len(item)
    assert cursor < SPAN, cursor
    for addr, n, count, record, tests in rows:
        blocks[addr - 2] = w(3 + n, 3, n, count, *(pool[c] - addr for c in tests), *record)

    # A pointer x selects the Sequence at byte offset x. This directory
    # contains addresses only, never input values, records, or answers.
    offsets = offsets_to_sequences
    blocks[BASE] = w(1, 6 + 2 * len(offsets), len(offsets), *offsets) + coverage(offsets)
    assert len(blocks[BASE]) <= min(offsets)
    load = HEADERS.stop
    headers["vm vector"] = load
    blocks[load] = w(2, 0, 1, BASE - load)

    # Look up one Coverage by its absolute address. Offset i and operand
    # i stay a constant distance apart. A match clears only the pointer.
    match = load + 8
    headers["vm predicate"] = match
    targets = []
    anywhere = BASE - 12
    blocks[anywhere] = coverage(range(65534))
    at = TEST
    for pos in pool.values():
        targets.append(at - match)
        width = WIDTH + 6
        length = 6 + 2 * width + 4
        blocks[at] = w(3, width, 1, length, *([anywhere - at] * (width - 2)),
                       pos - at, 0, program.first["vm zero"]) + coverage(pos - BASE - 2)
        at += len(blocks[at])
    assert at <= anywhere
    blocks[match] = w(5, 0, len(targets), *targets)
    assert match + len(blocks[match]) < 65522
    ordered = sorted(blocks)
    for start, end in zip(ordered, ordered[1:]):
        assert start + len(blocks[start]) <= end, (start, end)
    assert ordered[-1] + len(blocks[ordered[-1]]) < 2 * 65536 - 24
    return headers, blocks
