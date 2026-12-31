"""A genuine self-call with work left to do at each return."""
from pathlib import Path
from formats import CALC, HOST, action, array, table
from move import ROOT, WINDOW, w
from shaper import CASES, SUM, EDIT, Layout, sample, write

RECURSE = 57
LEAF = 58
INCREMENT = 59


def install(data, depth, pos=0, fmt=1, extended=False):
    out = bytearray(data)
    t = Layout(out)
    ctrl, = t.subtables(ROOT, 5)
    seed = ctrl + t.word(ctrl + 6)
    add = t.word(seed + t.word(seed + 2) + 6)
    call = ctrl + t.word(ctrl + 6 + 2 * CALC)
    write(out, call + t.word(call + 2) + 6, RECURSE)
    write(out, t.entry(INCREMENT), t.word(t.entry(add)))
    key = HOST + CALC
    actions = [[(0, INCREMENT), (0, RECURSE), (pos, INCREMENT)] for i in range(depth)]
    actions.append([(0, LEAF)])
    if fmt == 1:
        rows = [w(1, 4, 1, len(seq), *(x for pair in seq for x in pair)) for seq in actions]
        tabs = [table(w(2, 1, key, key + depth, 0), rows)]
    else:
        tabs = [w(3, 1, len(seq), 8 + 4 * len(seq),
                  *(x for pair in seq for x in pair), 1, 1, key + i)
                for i, seq in enumerate(actions)]
    def put(ident, kind, at, tabs, far):
        head = t.list + at
        write(out, t.entry(ident), at)
        if far:
            ext = head + 6 + 2 * len(tabs)
            pointers = []
            for i, tab in enumerate(tabs):
                dest = t.list + (127 << 16) + 28400 + 512 * i
                assert not any(out[dest:dest + len(tab)])
                out[dest:dest + len(tab)] = tab
                offset = dest - ext
                pointers.append(w(1, kind, offset >> 16, offset & 65535))
                ext += 8
            tabs = pointers
            kind = 7
        block = array(w(kind, 0, len(tabs)), tabs)
        assert not any(out[head:head+len(block)])
        out[head:head+len(block)] = block
    put(RECURSE, 5, WINDOW + 2400, tabs, extended)
    values = [5609, 5509]
    values[pos] -= depth
    put(LEAF, 2, WINDOW + 3600, [action(key + depth, values)], False)
    return out


def verify(data):
    cases = (SUM, EDIT, "BOOT;@F:BOOT")
    baseline = sample(data, cases)[0]
    total = 0
    for fmt in (1, 3):
        for extended in (False, True):
            for depth in range(5):
                for pos in range(2):
                    test = install(data, depth, pos, fmt, extended)
                    result = sample(test, cases)[0]
                    failed = [s for s in cases if baseline[s] != result[s]]
                    if failed:
                        print("Different", fmt, extended, depth, pos, failed)
                    total += len(cases) - len(failed)
    print("Recursive variants matched", total, "of 120 outputs.")
    assert total == 120

    # There must be one increment on each return. Starting the second
    # output two steps higher changes the continuation from 9 to 11.
    test = install(data, 3, 1)
    layout = Layout(test)
    leaf, = layout.subtables(LEAF, 2)
    position = leaf + layout.word(leaf + 6) + 4
    assert layout.word(position) == 5506
    write(test, position, 5508)
    result = sample(test, [SUM])[0][SUM]
    from formats import repack
    expected = sample(repack(data, continuation=5511), [SUM])[0][SUM]
    assert result == expected and result != baseline[SUM]
    print("Three returns changed 5508 into 5511 and rerouted both displays.")


if __name__ == "__main__":
    verify(Path("FontComputer.ttf").read_bytes())
