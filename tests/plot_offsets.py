"""Post-link coverage and location changes for both graphs of SIN(X).

This suite expects the interpreter that reads the first covered GID at
run time. It must fail on a build that presumes the same GID for all loads.
"""

from argparse import ArgumentParser
from pathlib import Path
from struct import pack_into

from shared_plot import (
    ROOT,
    FIRST,
    BUS,
    Layout,
    documents,
    sample,
    write,
    checksums,
    plot,
    X,
    segment,
    MINI_FIRST,
    MINI_SECOND,
    VALUE,
)


def verify(data, run=sample):
    t = Layout(data)
    (s,) = t.subtables(FIRST, 1)
    assert t.word(s) == 2
    cov = s + t.word(s + 2)
    assert t.word(cov) == 2 and t.word(cov + 2) == 1 and t.word(cov + 4) == BUS
    cmd = documents("SIN")[-1]
    normal = run(data, [cmd])[0][cmd]
    n = len(normal) // 2

    def check(variant, offset):
        checksums(variant)
        result = run(bytes(variant), [cmd])[0][cmd]
        y = [plot.yrow(plot.unary("SIN", g - offset)) for g in X]
        strokes = tuple(segment(a, b, True) for a, b in zip(y, y[1:]))
        shape = (MINI_SECOND + y[0] + 65, *strokes, MINI_FIRST + y[-1] + 65)
        expect = list(normal)
        for at in (n, 2 * n):
            expect[at - 130 : at - 1] = shape
        assert result == tuple(expect)
        return result

    # The source arrays and both invocation sites stay intact. A change
    # in the range origin alone must move both plots by the same amount.
    for offset in (-16, -2, -1, 1, 2, 15):
        b = bytearray(data)
        for p in (cov + 4, cov + 6):
            write(b, p, t.word(p) + offset)
        assert check(b, offset) != normal
    print("Six Coverage shifts changed both plots as expected.")

    # Exchange the two real arithmetic bodies, including nested views.
    # This works with no unused page. The old location now holds the
    # negation table. Move the sine Coverage to the end of its new page.
    free, = t.subtables(FIRST + 1, 1)
    size = t.word(free + 2) + 10
    assert (s - t.list) % 65536 == (free - t.list) % 65536 == 0
    assert size <= cov - s and not any(data[free + size:free + 65536 - 24])
    b = bytearray(data)
    b[s:s + size] = data[free:free + size]
    b[s + size:cov + 10] = bytes(cov + 10 - s - size)
    back = free + 65536 - 64
    b[free:free + cov - s] = data[s:cov]
    b[back:back + 10] = data[cov:cov + 10]
    write(b, free + 2, back - free)
    locations = {s: free, free: s, s + 6: free + 6, free + 6: s + 6}
    for index in (FIRST - 1, FIRST, FIRST + 1):
        h = t.header(index)
        assert t.word(h) == 7
        for k in range(t.word(h + 4)):
            wrapper = h + t.word(h + 6 + 2*k)
            before = wrapper + t.long(wrapper + 4)
            if before in locations:
                pack_into(">I", b, wrapper + 4, locations.pop(before) - wrapper)
    assert not locations
    # The nearby table is still usable through both routes.
    other = documents("NEG")[-1]
    checksums(b)
    assert run(bytes(b), [other])[0][other] == run(data, [other])[0][other]
    assert check(b, 0) == normal
    for p in (back + 4, back + 6):
        write(b, p, t.word(cov + p - back) - 1)
    assert check(b, -1) != normal
    print("Both paths followed the relocated body and newly positioned Coverage.")


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("font", nargs="?", type=Path, default=ROOT / "FontComputer.ttf")
    verify(ap.parse_args().font.read_bytes())
