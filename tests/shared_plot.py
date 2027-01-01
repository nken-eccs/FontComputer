"""Check the two routes to the same plot arithmetic in a finished TTF.

The only inputs are ordinary documents. The callback records call sites
and the input glyphs to each operation. A separate, unobserved shape has
to give exactly the same output. The post-link changes are made in RAM.
"""

from argparse import ArgumentParser
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import plot
from glyphs import FUNCTIONS, OPS, COLUMNS, VALUE, MINI_SECOND, MINI_FIRST, segment
from machine import BUS, LIMIT, TAG
from prefix import checksums
from shaper import Layout, sample, version, write
from vector import OPEN_TAG

FIRST = 1145
ARITHMETIC = range(FIRST, FIRST + 59)
X = [plot.enc((j - COLUMNS // 2) / 16) for j in range(COLUMNS)]


def direct_lookups(t):
    """Follow extension pointers too, so a second ID cannot hide a native call."""
    bodies = {next(t.subtables(i, 1)): i for i in ARITHMETIC}
    # Each array also wraps a smaller SingleSubst, six bytes into its
    # own body. A native invocation of that alias must count as well.
    bodies.update({offset + 6: index for offset, index in list(bodies.items())})
    direct = {}
    openers = []
    for k in range(t.word(t.list)):
        h = t.header(k)
        for j in range(t.word(h + 4)):
            kind = t.word(h)
            tab = h + t.word(h + 6 + 2 * j)
            if kind == 7:
                kind, tab = t.word(tab + 2), tab + t.long(tab + 4)
            if kind == 1 and tab in bodies:
                direct[k] = bodies[tab]
            if k >= 500 and kind == 5 and t.word(tab) == 3 and t.word(tab + 2) == 4:
                coverage = tab + t.word(tab + 6)
                if tuple(t.word(coverage + i) for i in (0, 2, 4)) == (1, 1, OPEN_TAG):
                    openers.append(k)
    assert len(openers) == 1 and all(k in direct for k in ARITHMETIC)
    return direct, openers[0]


def base_ranges(data, t):
    table = next(p for p in range(12, 12 + 16 * t.word(4), 16) if data[p : p + 4] == b"GDEF")
    gdef = t.long(table + 8)
    cls = gdef + t.word(gdef + 4)
    assert t.word(cls) == 2
    return [
        (t.word(q), t.word(q + 2))
        for q in range(cls + 4, cls + 4 + t.word(cls + 2) * 6, 6)
        if t.word(q + 4) == 1
    ]


def audit(data, line, direct, opener, bases):
    events = []

    def watch(message, tape):
        fields = message.split()
        k = int(fields[3])
        events.append((k, tape[int(fields[-1]) :]))

    watch.events = tuple(f"recursing to lookup {i} ".encode() for i in (*direct, opener))
    output = sample(data, [line])[0][line]
    assert sample(data, [line], observer=watch)[0][line] == output
    native, guest = [], []
    for who, tape in events:
        if who != opener:
            native.append((direct[who], tape[0]))
            continue
        assert tape[:2] == (OPEN_TAG, 0)
        target = tape[2] - 1
        if target not in ARITHMETIC:
            continue
        # The array operator has removed all but the first page tag of
        # this group. Stop at the next visible tag or window marker.
        for g in tape[4:]:
            if any(a <= g <= b for a, b in bases):
                continue
            if g < BUS + 3:
                break
            guest.append((target, g))
    return output, native, guest


def addresses(op):
    """The unary and binary examples use each of the 128 scalar X inputs."""
    if op in FUNCTIONS:
        return [(FIRST, BUS + 3 + FUNCTIONS.index(op) * plot.N + x) for x in X]
    if op in ("NEG", "POS"):
        return [(FIRST + 1, BUS + 3 + int(op == "POS") * plot.N + x) for x in X]
    height = (LIMIT - 12) // plot.N
    rows = [OPS.index(op) * plot.N + x for x in X]
    return [
        (FIRST + 2 + row // height, BUS + 3 + (row % height) * plot.N + x)
        for row, x in zip(rows, X, strict=True)
    ]


def cell(t, target, address):
    (sub,) = t.subtables(target, 1)
    cov = sub + t.word(sub + 2)
    assert (t.word(sub), t.word(cov), t.word(cov + 2), t.word(cov + 4), t.word(cov + 8)) == (
        2,
        2,
        1,
        BUS,
        0,
    )
    assert BUS <= address <= t.word(cov + 6)
    return sub + 6 + 2 * (address - BUS)


def formula(op):
    if op in ("NEG", "POS"):
        return "-X" if op == "NEG" else "+X"
    return f"{op}(X)" if op in FUNCTIONS else "X" + op + "X"


def documents(op):
    plot_text = "BOOTPLOT " + formula(op)
    return (
        plot_text,
        "BOOT;@FontComputer:" + plot_text,
        plot_text + ";@FontComputer:" + plot_text,
    )


def isolate_paths(data, t, run=sample):
    """Change a call site without changing either arithmetic table.

    Operand k in the first row of table 1145 is SIN(k). Row zero of
    table 1146 is unary negation. Switching the target while retaining
    every operand yields NEG(X) only on the affected side. The expression
    printed on the desktop still says SIN(X).
    """
    native = set()
    guest = set()
    for index in range(t.word(t.list)):
        h = t.header(index)
        if t.word(h) != 7 or t.word(h + 4) != 1:
            continue
        kind = t.word(h + t.word(h + 6) + 2)
        if kind not in (2, 6):
            continue
        (body,) = t.subtables(index, kind)
        cov = body + t.word(body + 2)
        if t.word(cov + 4) != TAG:
            continue
        if kind == 2 and t.word(body) == 1 and t.word(body + 4) == len(ARITHMETIC):
            first = body + t.word(body + 6)
            if [t.word(first + 2 * i) for i in range(5)] == [4, OPEN_TAG, 0, FIRST + 1, 0]:
                guest.add(first + 6)
        if kind == 6 and t.word(body) == 2 and t.word(body + 10) == len(ARITHMETIC) + 1:
            first = body + t.word(body + 14)
            row = first + t.word(first + 2)
            assert t.word(row + 14) == FIRST
            native.add(row + 14)
    assert len(native) == len(guest) == 1
    line = documents("SIN")[-1]
    original = run(data, [line])[0][line]
    half = len(original) // 2
    y = [plot.yrow(plot.unary("NEG", x)) for x in X]
    strokes = tuple(segment(a, b, True) for a, b in zip(y, y[1:]))
    for label, pointer, end in (("native", *native, half), ("guest", *guest, len(original))):
        altered = bytearray(data)
        write(altered, pointer, t.word(pointer) + 1)
        checksums(altered)
        out = run(bytes(altered), [line])[0][line]
        expected = (
            original[: end - 130]
            + (MINI_SECOND + y[0] + 65,)
            + strokes
            + (MINI_FIRST + y[-1] + 65,)
            + original[end - 1 :]
        )
        assert out == expected != original
        print(label, "call-site change kept the other graph and all labels intact")

    # Changing just the directory entry sends BOTH clients to the next
    # arithmetic instruction, without touching either client or body.
    moved = bytearray(data)
    key = t.list + 2 + 2 * FIRST
    write(moved, key, t.word(key + 2))
    checksums(moved)
    result = run(bytes(moved), [line])[0][line]
    for end in (half, len(original)):
        assert result[end - 130:end - 1] == (
            MINI_SECOND + y[0] + 65, *strokes, MINI_FIRST + y[-1] + 65)
        assert result[end - half:end - 130] == original[end - half:end - 130]
        assert result[end - 1] == original[end - 1]
    print("Changing only LookupList[1145] redirected both curves.")


def check(data):
    t = Layout(data)
    direct, opener = direct_lookups(t)
    bases = base_ranges(data, t)
    print("HarfBuzz", version().decode(), "array opener", opener)
    for op in (*FUNCTIONS, "NEG", "POS", *OPS):
        expected = addresses(op)
        if op == "POS":
            values = X
        elif op in OPS:
            values = [plot.binary(op, x, x) for x in X]
        else:
            values = [plot.unary(op, x) for x in X]
        for key, index in zip(expected, values, strict=True):
            assert t.word(cell(t, *key)) == VALUE + index
        ordinates = list(map(plot.yrow, values))
        large = tuple(segment(a, b) for a, b in zip(ordinates, ordinates[1:]))
        small = tuple(segment(a, b, True) for a, b in zip(ordinates, ordinates[1:]))
        for i, line in enumerate(documents(op)):
            result, outer, inner = audit(data, line, direct, opener, bases)
            assert outer == ([] if i == 1 else expected), (
                line,
                "native",
                len(outer),
                outer[:4],
            )
            assert inner == ([] if i == 0 else expected), (line, "guest", len(inner), inner[:4])
            if i == 0:
                assert result[-129:-2] == large
            if i == 1:
                assert result[-129:-2] == small
            if i == 2:
                half = len(result) // 2
                assert result[half - 129 : half - 2] == result[-129:-2] == small
            print(line, "direct", len(outer), "interpreted", len(inner))
    for op in ("SIN", "*"):
        # Change just f(0), or 0*0, and observe the two line segments
        # adjacent to the altered ordinate on both desktop plots.
        key = addresses(op)[64]
        addr = cell(t, *key)
        assert t.word(addr) == VALUE + plot.enc(0)
        lines = documents(op)
        ctrl = documents("COS" if op == "SIN" else "+")[-1]
        normal = sample(data, [*lines, ctrl])[0]
        test = bytearray(data)
        write(test, addr, VALUE + plot.enc(1))
        checksums(test)
        changed = sample(bytes(test), [*lines, ctrl])[0]
        assert normal[ctrl] == changed[ctrl]
        for i, line in enumerate(lines):
            before = normal[line]
            diffs = [
                j for j, (a, b) in enumerate(zip(before, changed[line], strict=True)) if a != b
            ]
            ends = [len(before)] if i < 2 else [len(before) // 2, len(before)]
            assert diffs == [j - 129 + idx for j in ends for idx in (63, 64)], (line, diffs)
        print(
            formula(op),
            "lookup",
            key[0],
            "GSUB byte",
            addr - t.list + 10,
            "single-word mutation affects only the two adjacent segments on each screen",
        )
    isolate_paths(data, t)
    print("All arithmetic sample addresses, values and rendered segments matched.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("font", nargs="?", type=Path, default=ROOT / "FontComputer.ttf")
    check(parser.parse_args().font.read_bytes())
