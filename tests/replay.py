"""Replay distinct successful leaf operations observed while shaping a line.

The original line and each replay have separate, independent buffers. No
output from a replay is substituted into the original shaping call.
"""
from collections import Counter
from pathlib import Path

from census import Census
from probe import ENTER, FRAME, DONE, PRIVATE, fixture
from run import assemble
from shaper import Layout, PLOT, SUM, sample, version


def collect(data, scan, line):
    active, root, request, leaves = False, None, None, Counter()
    opening = (b"multiplying glyph ", b"ligating glyphs ", b"replacing glyph ", b"deleting glyph ")
    closing = (b"multiplied glyph", b"ligated glyph ", b"replaced glyph ", b"deleted glyph ")
    pending = None
    errors = []

    def observe(message, tape):
        nonlocal active, pending, root, request
        if message.startswith(b"start table "):
            active = message.startswith(b"start table GSUB")
        elif message.startswith(b"end table "):
            active = False
        elif not active:
            return
        elif message.startswith(b"start lookup "):
            root, request = int(message.split()[2]), None
        elif message.startswith(b"end lookup "):
            assert root == int(message.split()[2])
            root = request = None
        elif message.startswith(b"recursing to lookup "):
            # A failed match need not produce a return message. A leaf
            # action belongs to the last dispatch, never to a caller that
            # already invoked a child (which must be contextual).
            request = int(message.split()[3])
        elif message.startswith(b"recursed to lookup "):
            request = None
        elif message.startswith(opening):
            if pending is not None or root is None:
                errors.append(message)
                return
            lookup = request if request is not None else root
            hdr = scan.headers[lookup]
            kind = next(iter(scan.lookups[hdr].formats))[0]
            if kind not in (1, 2, 4, 8):
                errors.append((message, lookup, kind))
            at = int(message.split(b" at ")[1].split()[0].split(b",")[0])
            pending = lookup, kind, at, tape
        elif message.startswith(closing):
            if pending is None:
                errors.append(message)
                return
            lookup, kind, i, before = pending
            pending = None
            if kind not in (1, 2, 4):
                return
            delta = len(tape) - len(before)
            n = 1 - delta if kind == 4 else 1
            if before[:i] != tape[:i] or before[i+n:] != tape[i+n+delta:]:
                errors.append(message)
            leaves[lookup, kind, before[i:i+n], tape[i:i+n+delta]] += 1

    observe.events = opening + closing + (b"start table ", b"end table ", b"start lookup ",
                                          b"end lookup ", b"recursing to lookup ", b"recursed to lookup ")
    result = sample(data, [line], observer=observe)[0]
    assert result == sample(data, [line])[0]
    assert not errors and pending is None and root is None, (len(errors), errors[:4], pending, root)
    return leaves


def replay(data, program, scan, line):
    leaves = collect(data, scan, line)
    cases = {}
    for lookup, kind, inputs, outputs in leaves:
        frame = (FRAME, ENTER, inputs[0], 0, lookup, 0, 0, 0, 0, *inputs)
        text = "".join(chr(PRIVATE + x) for x in frame)
        assert text not in cases
        cases[text] = lookup, kind, inputs, outputs
    execute = program.first["vm execute"]
    stages = [execute, program.first["vm continue"]]
    actual = sample(fixture(data, [execute]), cases)[0]
    pending = [s for s in cases if actual[s][:2] == (FRAME, 11)]
    if pending:
        actual.update(sample(fixture(data, stages), pending)[0])
    gaps, total, matched = Counter(), Counter(), Counter()
    print(line, sum(leaves.values()), "successful Type 1, 2 and 4 operations")
    for s, (lookup, kind, inputs, expected) in cases.items():
        out = actual[s]
        total[kind] += 1
        if out[:2] == (FRAME, DONE) and out[4:] == expected:
            matched[kind] += 1
        else:
            gaps[lookup] += 1
            if gaps[lookup] == 1 and len(gaps) <= 10:
                print("  Gap", lookup, "input", inputs[:10], "expected", expected[:8],
                      "frame and output", out[:12])
    for k in (1, 2, 4):
        print("  Type", k, matched[k], "of", total[k], "distinct calls")
    print("  Gaps by lookup", dict(gaps.most_common(20)), "across", len(gaps), "IDs")


if __name__ == "__main__":
    print("HarfBuzz", version().decode())
    font = Path("FontComputer.ttf").read_bytes()
    program = assemble()
    start = Layout(font).list - 10
    raw = program.image()
    assert raw == font[start:start + len(raw)]
    scan = Census(font)
    for line in ("BOOT;@F:BOOT", SUM, PLOT):
        replay(font, program, scan, line)
