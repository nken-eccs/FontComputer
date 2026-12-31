"""Assemble real control words by expansion followed by a ligature."""
from pathlib import Path

from formats import CALC, EXTRA, HOST, action, array, coverage, repack, table
from move import BASE, ROOT, WINDOW, w
from shaper import CASES, SUM, Layout, sample, version, write


def make(data, *, pos=1, components=(5123,), kind="single", misses=0,
         previous=False, extension=False, gap=0, miss=False):
    """Replace the action at PC 9 in a compiled font, leaving the VM intact."""
    out = repack(data, records=2, sequence_index=1)
    t = Layout(out)
    root, = t.subtables(ROOT, 5)
    group = root + t.word(root + 6 + 2 * CALC)
    rule = group + t.word(group + 2)
    assert t.word(rule + 8) == 1
    write(out, rule + 8, pos)

    # The first record expands one glyph into several. The second must
    # collapse exactly the new component sequence to recover the original
    # two-word instruction. A nonmatching lookup leaves that pair alone.
    first = 5518 if pos else 5617
    result = 5509 if pos else 5609
    expansion = (first, *components)
    values = (5609, *expansion) if pos else (*expansion, 5509)
    if miss:
        first = 5509
        values = (5609, 5509)
    block = w(2, 0, 1, 8) + action(HOST + CALC, values)
    at = t.list + WINDOW + 3200
    write(out, t.entry(BASE + CALC), at - t.list)
    out[at:at + len(block)] = block

    # The earlier alternatives differ only in the last component.
    valid = w(result, len(components) + 1, *components)
    wrong = w(5511, len(components) + 1, *components[:-1], components[-1] + 1)
    options = [wrong] if miss else [wrong] * misses + [valid]
    cov, index, rows = coverage(kind, first)
    sets = [array(w(1), [wrong])] * rows
    sets[index] = array(w(len(options)), options)
    main = table(cov, sets, gap)
    prefix = table(w(1, 1, first), [array(w(1), [wrong])])
    tables = ([prefix] if previous else []) + [main]
    at = t.list + WINDOW + 3400
    write(out, t.entry(EXTRA), at - t.list)
    if extension:
        # Put each table at a different address on the last page.
        entry = next(i for i in range(12, 12 + 16 * t.word(4), 16)
                     if data[i:i + 4] == b"GSUB")
        page = t.long(entry + 8) + t.long(entry + 12) - 65536
        pointers = []
        for i, sub in enumerate(tables):
            dest = page + 28400 + 512 * i
            assert not any(out[dest:dest + len(sub)])
            out[dest:dest + len(sub)] = sub
            offset = dest - (at + 6 + 2 * len(tables) + 8 * i)
            pointers.append(w(1, 4, offset >> 16, offset & 65535))
        block = array(w(7, 0, len(tables)), pointers)
    else:
        block = array(w(4, 0, len(tables)), tables)
    out[at:at + len(block)] = block

    # Read back the physical records for the two one-word mutations below.
    start = list(t.subtables(EXTRA, 4))[-1]
    chosen = start + t.word(start + 6 + 2 * index)
    first_rule = chosen + t.word(chosen + 2)
    last_rule = chosen + t.word(chosen + 2 * len(options))
    assert t.word(first_rule + 2) == len(components) + 1
    return out, last_rule, first_rule + 2 + 2 * len(components)


VARIANTS = {
    "index-zero": dict(pos=0),
    "index-one": {},
    "three-components": dict(components=(267, 1337)),
    "four-components": dict(pos=0, components=(208, 1317, 250)),
    "five-components": dict(components=(534, 63820, 17854, 2233)),
    "twenty-three-components": dict(components=tuple(range(151, 173)), extension=True),
    "list": dict(kind="list"),
    "ranges": dict(kind="ranges"),
    "order": dict(misses=2),
    "subtables": dict(previous=True),
    "extension": dict(extension=True),
    "extended-subtables": dict(extension=True, previous=True),
    "no-match": dict(miss=True),
    "mixed": dict(components=(530, 63820, 7, 2323), misses=2,
                  previous=True, kind="ranges", gap=34),
}


def verify(data):
    baseline = sample(data, CASES)[0]
    skipped = sample(repack(data, continuation=5511), [SUM])[0][SUM]
    assert skipped != baseline[SUM]
    for name, options in VARIANTS.items():
        font, output, earlier = make(data, **options)
        actual = sample(font, CASES)[0]
        failed = [s for s in CASES if actual[s] != baseline[s]]
        assert not failed, (name, failed, actual[failed[0]][:32])
        print(name, "matched", len(CASES), "inputs.")
        if options.get("miss") or options.get("pos") == 0:
            continue
        # Change only the result of the selected ligature.
        assert Layout(font).word(output) == 5509
        write(font, output, 5511)
        assert sample(font, [SUM])[0][SUM] == skipped, name
        if options.get("misses"):
            # Restore it, then let the first candidate match as well.
            # Its alternative continuation must have priority.
            write(font, output, 5509)
            write(font, earlier, Layout(font).word(earlier) - 1)
            assert sample(font, [SUM])[0][SUM] == skipped, name
    print("Edited ligature results and candidate priority verified.")


if __name__ == "__main__":
    print("HarfBuzz", version().decode())
    verify(Path("FontComputer.ttf").read_bytes())
