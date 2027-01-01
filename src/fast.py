"""Reduce the cost of repeated decimal, column and plot operations in GSUB."""

from struct import pack

import plot
from arithmetic import OPERATION, PLACES, digit_bank
from glyphs import NUMBERS, OPERATOR, STOP, TOKEN
from machine import BUS
from tables import rev, single, w

PAGE = 65536


def _replace_body(stream, wrapper, body):
    """Reuse an ExtensionSubst wrapper and point it at a new subtable."""
    # The last 24 bytes of a page hold the memory reader's metadata.
    offset = stream.payload % PAGE
    if offset + len(body) > PAGE - 24:
        stream.payload += PAGE - offset
    # The offset's low word must itself fit in the font's glyph range.
    if (stream.payload - wrapper) % PAGE == PAGE - 2:
        stream.payload += 2
    stream.write(wrapper + 4, pack(">I", stream.payload - wrapper))
    if stream.payload > len(stream.g):
        stream.g.extend(bytes(stream.payload - len(stream.g)))
    stream.write(stream.payload, body)
    stream.payload += len(body)


def specialize(stream):
    """Replace ten tests per decimal operation with two right-to-left rules."""
    program = stream.p
    header = stream.header(program.first["lanes/match predicate"])
    count = stream.read(header + 4)
    # The first 24 rules handle short divisors. The last six handle left
    # operands. Only the four groups of right-operand rules change here.
    assert PLACES == 10 and count == 24 + 4 * PLACES + 6
    wrappers = [header + stream.read(header + 6 + 2 * i) for i in range(count)]
    selected = wrappers[:24]

    for group in range(4):
        # The first 24 rules each own two addresses. Each following group
        # reserves ten possible digits at each of ten decimal positions.
        base = BUS + 3 + 48 + group * 100
        mapping = {glyph: base + i for i, glyph in enumerate(digit_bank)}
        operation = OPERATION + 2 * group
        operators = range(operation, operation + 2)
        # Recognize the last digit of a complete operand. A reverse scan
        # can then select each earlier digit from its translated neighbor.
        first = rev([digit_bank] * (PLACES - 1) + [operators], mapping, [])
        chain = rev([], mapping, [range(base, base + 10)])
        for i, body in enumerate((first, chain)):
            wrapper = wrappers[24 + group * PLACES + i]
            _replace_body(stream, wrapper, body)
            selected.append(wrapper)

    selected.extend(wrappers[-6:])
    stream.write(header + 4, w(len(selected), *(addr - header for addr in selected)))
    _expand_columns(stream)


def _expand_columns(stream):
    """Use the freed subtable budget where successive passes double the columns."""
    program = stream.p
    count = 0
    for lookup in stream.roots:
        index = lookup - program.count
        if program.order[index] != "copy/pair index":
            continue
        assert program.order[index + 2] == "copy/expand"
        # Eight rounds have 32 slots each. Only a prefix of each selected
        # round uses the full pair table and its matching expansion.
        round_index, step = divmod(count, 32)
        if (round_index < 3 and step < 11) or (3 <= round_index <= 6 and step < 24):
            stream.target(lookup, stream.header(program.first["copy/pair index"]))
            stream.target(lookup + 2, stream.header(program.first["copy/unpack"]))
        count += 1
    assert count == 8 * 32


def _operand_map():
    """Assign each pending plot symbol a distinct temporary glyph."""
    symbols = {
        *range(11200, 11216),
        *range(12000, 12000 + 5 * plot.N),
        *range(TOKEN + 32, TOKEN + 128),
        *range(TOKEN + 130, TOKEN + 146),
        *NUMBERS,
        *range(OPERATOR, OPERATOR + 12),
    }
    # These ranges are free during the pair test. Preserve their order to
    # keep assignments stable. A document may still contain STOP (8703)
    # or a live loop counter while the other window evaluates a plot.
    ranges = (
        (36600, 38000), (20100, 20610), (8704, 9200), (22800, 22900),
        (8550, 8600), (21000, 21132), (21200, 21332), (22400, 22532),
        (22600, 22740), (2349, 2550), (797, 1000),
    )
    scratch = [glyph for start, end in ranges for glyph in range(start, end)]
    assert len(set(scratch)) == len(scratch) >= len(symbols)
    assert max(scratch) < BUS and symbols.isdisjoint(scratch)
    assert set(scratch).isdisjoint(range(8610, STOP + 1))
    return dict(zip(sorted(symbols), scratch))


def defer(stream):
    """Process only the rightmost ready pair in each sample on each round."""
    program = stream.p
    shadow = _operand_map()
    # Once a pair has produced an address, the reverse scan temporarily
    # renames each earlier symbol up to the sample boundary. A renamed
    # symbol propagates the same condition to its neighbor on the left.
    addresses = range(BUS, BUS + 5 * plot.N + 18)
    fan = rev([], shadow, [[*shadow.values(), *addresses]])
    guard = stream.add("defer", 8, fan)
    restore = stream.add("resume operands", 1, single({v: k for k, v in shadow.items()}))

    # The new lookup tries the deferral rule before the three original
    # pair tests. Nearby wrappers keep all four Offset16 values in range.
    # Their Offset32 values refer to the existing subtable bodies.
    original = program.first["evaluate/pair guard"]
    bodies = [*stream.bodies(guard), *stream.bodies(original)]
    assert len(bodies) == 4
    base = stream.lo
    header_size = 6 + 2 * len(bodies)
    offsets = [header_size + 8 * i for i in range(len(bodies))]
    stream.lo += header_size + 8 * len(bodies)
    assert stream.lo <= stream.limit
    stream.write(base, w(7, 0, len(bodies), *offsets))
    for offset, target in zip(offsets, bodies):
        wrapper = base + offset
        stream.write(wrapper, w(1, 8) + pack(">I", target - wrapper))

    for lookup in stream.roots:
        name = program.order[lookup - program.count]
        if name == "evaluate/pair guard":
            stream.target(lookup, base)
        elif name == "evaluate/drop page":
            stream.target(lookup, stream.header(restore))
