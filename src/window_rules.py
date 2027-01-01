"""Route a desktop instruction by the nearest preceding window marker.

Both paths operate on the same SingleSubst. The native window calls it
directly. The nested window sends its operands to the font's array reader.
"""

from glyphs import MARGIN
from machine import BUS, TAG
from tables import coverage, storage, w


def add_dispatch(s, name, before, inputs, tests, covered):
    """Emit masked ChainContextSubst format 2, with no lookahead tests.

    before and inputs encode ClassDef tables. tests maps input classes to
    ordered triples of backtrack classes, remaining classes and actions.
    """
    count = max(tests) + 1
    classes = coverage(covered)
    first = 12 + 2 * count
    back = first + len(classes)
    inp = back + len(before)
    body = bytearray(classes + before + inputs)
    offsets = []
    for group in range(count):
        if group not in tests:
            offsets.append(0)
            continue
        offsets.append(first + len(body))
        records = []
        for left, rest, ops in tests[group]:
            records.append(
                w(
                    len(left),
                    *left,
                    1 + len(rest),
                    *rest,
                    0,
                    len(ops),
                    *(x for pair in ops for x in pair),
                )
            )
        body += storage(w(len(records)), records)
    # An empty lookahead has no effect. Reuse the input ClassDef.
    compiled = w(2, first, back, inp, inp, count, *offsets) + body
    lookup = s.add(name, 6, compiled)
    s.write(s.header(lookup) + 2, w(2))  # IgnoreBaseGlyphs
    return lookup


def route_plots(s, routes):
    """Each active plot sample is reduced to [table tag, operand address].

    The left and full-size windows carry MARGIN and MARGIN+1. After a
    direct substitution and tag removal the numeric result is a base
    glyph, so the next active pair sees the same marker. MARGIN+2 blocks
    this propagation and leaves the inner runs to the regular decoder.
    """
    count = 59
    tags = range(TAG, TAG + count)
    before = w(2, 1, MARGIN, MARGIN + 1, 1)
    operand = count + 1
    inputs = w(
        2,
        operand,
        *(v for j, g in enumerate(tags) for v in (g, g, j + 1)),
        BUS + 3,
        65533,
        operand,
    )
    pop = s.p.first["vm pop"]
    name = "evaluate/load grid"
    # Test the outer window first, then try the inner reader's groups
    # here. A second dispatcher would scan the same operands again.
    tests = {}
    for j in range(count):
        target = s.p.first[f"evaluate/cell {j}"]
        tests[j + 1] = [
            ([1], [operand], [(1, target), (0, pop)]),
            *routes[name][j + 1],
        ]
    routes[name] = add_dispatch(s, "plot arithmetic", before, inputs, tests, tags)
