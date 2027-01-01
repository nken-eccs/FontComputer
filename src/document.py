"""Execute a recursive document rule on the editor's own glyphs.

The menu has already made one glyph for the selected face. The adapter
frames one or two four-character documents. It accepts any four printable
characters. Only the guest decides whether those characters start a machine.
"""

from struct import pack_into
from boot import BOOT, RESERVED
from glyphs import ascii_gids, EDITOR, START, STOP as END
from interpreter import ANY
from processor import BASE, STOP
from tables import ctx, coverage, multiple, single, w

DOCUMENT = 20


def chain(back, current, ahead, actions):
    """Chaining Context format 3 with relative Coverage offsets."""
    head = [3]
    slots = []
    for section in (back, current, ahead):
        head.append(len(section))
        for test in section:
            slots.append((len(head), coverage(test)))
            head.append(0)
    head.append(len(actions))
    for call in actions:
        head.extend(call)
    data = bytearray()
    for pos, cov in slots:
        head[pos] = 2 * len(head) + len(data)
        data.extend(cov)
    return w(*head) + data


def install(p, vm, data, read, place):
    # Small free intervals in the first page hold headers. All large
    # tables share the same word-readable memory as the original desktop.
    spans = [[15300, 15360], [15426, 15488], [15506, 15616], [15634, 15680]]
    at = 141 * 65536 + 11000

    def body(raw):
        nonlocal at
        base = at
        assert base + len(raw) <= 142 * 65536 - 24
        place(base, raw)
        at += len(raw)
        return base

    def header(index, kind, tables, shared=()):
        # Keep the two frequently read Context bodies in the first page.
        # The remaining wrappers can point into the last bank.
        n = len(tables) + len(shared)
        size = 6 + 2 * n + 8 * len(tables)
        gap = ([15186, 15300] if index == DOCUMENT else
               next(x for x in spans if x[0] + size <= x[1]))
        h = gap[0]
        gap[0] += size
        wrappers = []
        offsets = []
        for i, table in enumerate(tables):
            off = 6 + 2 * n + 8 * i
            offsets.append(off)
            if index == DOCUMENT and i < 2:
                address = [17408, 15378][i]
                place(address, table)
            else:
                address = body(table)
            wrappers.append(w(1, kind) + (address - h - off).to_bytes(4, 'big'))
        offsets.extend(x - h for x in shared)
        place(h, w(7, 0, n, *offsets) + b''.join(wrappers))
        assert read(2 + 2 * index) == 32716
        pack_into(">H", data, 2 + 2 * index, h)
        return index

    def directory(index):
        return read(2 + 2 * index)

    # The processor enters on [BASE, DOCUMENT, ...]. Inside the reader,
    # the very same header instead sees typed letters. The recursive
    # call revisits the selector at position 4 after it has changed.
    # Only an enabled font token admits the inner branch. A standalone
    # document shares the actual Four subtable with the Main lookup.
    main = directory(RESERVED)
    assert read(main + 4) == 3
    four = main + read(main + 10)
    selector = p.first['select port']
    selected = EDITOR + 2
    port = START + 2
    parent = ctx(BOOT + [selected], [(3, RESERVED+1), (4, selector), (4, DOCUMENT)])
    leaf = ctx([port] + BOOT, [(4, RESERVED+1)])
    enter = ctx([BASE, DOCUMENT], [(0, vm.ids["clock 4096"])])
    header(DOCUMENT, 5, [parent, leaf, enter], [four])

    def request(index, length):
        return header(index, 2, [multiple({
            g: [BASE, DOCUMENT, 0, length, 0, g] for g in ascii_gids
        })])

    short = request(21, 4)
    pair = request(22, 9)
    drop = vm.call("pop")
    unpack = header(23, 5, [ctx([STOP, ANY, ANY, [4, 9], 0], [(0, drop)] * 5)])
    left = header(391, 2, [multiple({3001: [9012, END]})])
    right = header(399, 2, [multiple({3001: [9014, END]})])

    def window(pos, role):
        return [(pos, role), (pos, p.first["window/match span"]),
                (pos, p.first["window/load span"])]

    # A returned 3001 is a launch token, not a final screen glyph. Use
    # the existing desktop's span matcher and shared display table.
    style = header(424, 1, [single({port: EDITOR+5, START+1: EDITOR+4})])

    def literal(face):
        return [(4, style)] + [(j, p.first[f"face{face}"]) for j in range(5, 8)] + [
            (8, p.first[f"last face{face}"])] + window(3, left) + [(0, drop)] * 3

    render = header(411, 5, [
        ctx([ANY] * 3 + [3001, port] + [ANY] * 3 + [3001],
            window(8, right) + window(3, left) + [(4, drop)] * 4 + [(0, drop)] * 3),
        ctx([ANY] * 3 + [3001, port] + [ascii_gids] * 4, literal(2)),
        ctx([ANY] * 3 + [3001, START+1] + [ascii_gids] * 4, literal(1)),
    ])

    # Anchoring is structural. Do not truncate a longer caption or
    # steal the first four letters of an expression or another line.
    anchor = header(24, 6, [
        chain([ANY], [ANY], [], []),
        chain([], [ANY], [ANY] * 9, []),
        chain([], [ascii_gids] * 4 + [selected] + [ascii_gids] * 4, [],
              [(0, pair), (0, DOCUMENT), (0, unpack), (0, render)]),
        chain([], [ANY], [ANY] * 4, []),
        chain([], [ascii_gids] * 4, [], [(0, short), (0, DOCUMENT), (0, unpack)]),
    ])

    # Prepend one subtable to isolate. Existing extension wrappers
    # and their bodies stay at their original addresses.
    index = p.first["isolate"]
    old = directory(index)
    n = read(old + 4)
    assert read(old) == 7 and n == 40
    h = 65372
    first = 6 + 2 * (n + 1)
    ext = [old + read(old + 6 + 2 * i) - h for i in range(n)]
    entry = body(ctx([ascii_gids] * 4, [(0, anchor)]))
    place(h, w(7, 0, n + 1, first, *ext, 1, 5) + (entry - h - first).to_bytes(4, 'big'))
    pack_into(">H", data, 2 + 2 * index, h)
