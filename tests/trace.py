"""Prove that one actual LookupList word controls both reads of action 9."""

from pathlib import Path
from shaper import Layout, SUM, sample, version, write
from move import ROOT, BASE, WINDOW, SIZE, w


def view(t, ident, lookup):
    p, = t.subtables(lookup, 1)
    assert t.word(p) == 2
    index, rest = divmod(t.entry(ident) - (p + 6), 2)
    assert rest == 0 and 0 <= index < t.word(p + 4)
    coverage = p + t.word(p + 2)
    assert t.word(coverage) == 2 and t.word(coverage + 2) == 1
    return t.word(coverage + 4) + index


def prove(raw, label, expected, show=True):
    """Use only completed glyph sequences and read-only HarfBuzz messages."""
    t = Layout(raw)
    context, = t.subtables(ROOT, 5)
    pc = 5269
    cov = context + t.word(context + 2)
    row = pc - t.word(cov + 4)
    rules = context + t.word(context + 6 + 2 * row)
    record = rules + t.word(rules + 2)
    ident = t.word(record + 6)
    addr = view(t, ident, 1307)
    offset = t.word(t.entry(ident))
    child, = t.subtables(ident, 2)
    p = child + t.word(child + 6)
    count = 38000 + (p - t.list - WINDOW) // 2
    words = (t.word(p), t.word(p+2), t.word(p+4))
    assert words in ((2, 5609, 5509), (2, 5609, 5511))

    key = 44009
    stages = [
        (key, view(t, ROOT, 1307)),
        (key, t.header(ROOT) - t.list),
        (key, ident, 8650),
        (key, addr),
        (key, offset),
        (8652, count, count + 1, count + 2),
        (8652, *words),
    ]
    observed = []
    trace = []
    raw_sum = (9400, 9500) + (9510,) * 5 + (9517,) + (9510,) * 4 + (9402,)
    intermediate = []

    def read(message, glyphs):
        if not message.startswith(b"end lookup "):
            return
        stage = stages[len(observed) % len(stages)]
        if stage[0] in glyphs:
            j = glyphs.index(stage[0])
            if glyphs[j:j+len(stage)] == stage:
                observed.append(int(message.split()[2]))
                trace.append(glyphs[j:j+len(stage)])
        if not intermediate and 5021 in glyphs and 5022 in glyphs:
            ends = [glyphs.index(g) for g in (5021, 5022)]
            if all(glyphs[j-len(raw_sum):j] == raw_sum for j in ends):
                intermediate.append(int(message.split()[2]))

    output = sample(raw, [SUM])[0][SUM]
    with_trace = sample(raw, [SUM], observer=read)[0][SUM]
    assert with_trace == output and intermediate
    times = 16 if words[-1] == 5509 else 1
    assert trace == stages * times, (label, trace[:7], stages)
    if expected is not None:
        assert output == expected
        result = "7 / 7"
    else:
        for side in (1, 2):
            field = output[output.index(5060 + side) + 1:output.index(5020 + side)]
            assert field and set(field) == {700}
        result = "blank / blank"
    if show:
        print(f"{label}: Coverage index {row}, lookup {ident}, input glyph {addr}")
        print(f"  LookupList + {offset} -> glyphs {count}..{count+2} -> {words}")
        print(f"  {times} read(s), {result}. Both sums +000007.0000 at {intermediate[0]}.")
        print("  First observed packet", trace[:7])
    return output


def experiment(data):
    t = Layout(data)
    expected = sample(data, [SUM])[0][SUM]
    assert expected[6::8] == (19939, 20011)
    print("HarfBuzz", version().decode(), SUM)
    reader, = t.subtables(1307, 1)
    old, = t.subtables(BASE+9, 2)
    old_value = old + t.word(old+6) + 4
    entry = t.entry(BASE + 9)
    assert entry == reader + 6 + 2 * (BASE + 9 - BASE)
    print(f"Same two bytes at file position {entry:#x}, relative to LookupList {entry-t.list}.")
    print("Directory window", t.word(reader+4), "words")
    # Prepare an equivalent copy once, leaving the old lookup intact.
    both = bytearray(data)
    moved = 17102
    head = t.list + moved
    body = head + 22
    seq = body + 14
    assert head > old_value and body + 38 < t.list + WINDOW + SIZE
    assert not any(both[head:body+38])
    both[head:head+8] = w(2, 0, 1, 22)
    both[body:body+8] = w(1, 32, 1, 14)
    both[seq:seq+6] = w(2, 5609, 5509)
    both[body+32:body+38] = w(1, 1, 5269)
    prove(both, "A. Existing target", expected)
    selected = both.copy()
    write(selected, entry, moved)
    assert selected[:entry] == both[:entry] and selected[entry+2:] == both[entry+2:]
    prove(selected, "B. Only LookupList[1285] changed", expected)
    old_edit = selected.copy()
    write(old_edit, old_value, 5511)
    prove(old_edit, "C. Edit only the inactive continuation from B", expected)
    live_edit = selected.copy()
    write(live_edit, seq+4, 5511)
    prove(live_edit, "D. Edit only the active continuation from B", None)
    write(live_edit, entry, t.word(entry))
    prove(live_edit, "E. Only restore LookupList[1285] in D", expected)


if __name__ == "__main__":
    experiment(Path("FontComputer.ttf").read_bytes())
