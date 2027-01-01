"""A short interpreter for the three document shapes used by the desktop.

The document class selects a subtable number, never a byte address. Read
all pointers, Coverage keys, and actions from the font during shaping.
A failed guard suppresses the entire action list.
"""
from struct import pack

from document import DOCUMENT
from glyphs import START, ascii_gids
from interpreter import ANY
from tables import ctx, multiple

FRAME = 25001
PAGE = 65536
GET, PUT, CMP = 121, 119, 113
ADDRESS = 52


def install(s):
    """Link a bounded GSUB reader for one document or a nested pair.

    All offsets in the linker are byte offsets from LookupList. In the
    live frame an address is a page number and a word index on that page.
    The page header views, memory lookups and arithmetic are shared with
    the existing scalar machine. Only its long instruction loop is skipped.
    """
    p, read, write = s.p, s.read, s.write
    saved = s.lo, s.limit, s.payload
    s.payload = 2 * PAGE + 24300
    stop = 3 * PAGE - p.cpu.bank_split
    assert not any(s.g[s.payload:stop])
    # Free header intervals within Offset16 reach of the directory.
    spans = [(15126, 15152), (15250, 15300), (15634, 15680), (17380, 17408), (15598, 15616)]

    def emit(name, kind, tables):
        """Allocate a header and its extension wrappers by best fit."""
        need = 6 + 10 * (1 if isinstance(tables, bytes) else len(tables))
        avail = [(b - a, a, b) for a, b in spans if b - a >= need]
        _, a, b = min(avail)
        spans.remove((a, b))
        spans.append((a + need, b))
        s.lo, s.limit = a, b
        assert not any(s.g[a:a + need])
        return s.add(name, kind, tables)

    def relocate(index, sub, data):
        h = s.header(index)
        wrapper = h + read(h + 6 + 2 * sub)
        assert read(h) == 7 and read(wrapper) == 1
        write(wrapper + 4, pack(">I", s.payload - wrapper))
        write(s.payload, data)
        s.payload += len(data)

    def vm(label):
        return p.first["vm " + label]

    def plus(n):
        return vm(f"plus {n}")

    dup, pop, zero = map(vm, ("duplicate", "pop", "zero"))
    half, add, sub = map(vm, ("call half", "call sum", "call subtract"))
    directory, page = p.first["directory"], p.first["memory 2"]

    def drop(at, n=1):
        return [(at, pop)] * n

    def open_table(at, index):
        # [id] -> [type, page, word]. The first word in LookupList
        # holds its size. A lookup header has three fixed words.
        a, b, c = at, at + 1, at + 2
        return [(a, plus(1)), (a, directory), (a, half), (a, dup), (a, dup),
                (a, directory), (c, plus(3 + index)), (c, directory), (c, half),
                (b, add), (b, pop), (a, ADDRESS)]

    # Return the body-relative word address by reading the Offset16
    # at the given slot. Keep a copy of the original body.
    def relative(a, slot, mem):
        return [(a, dup), (a + 1, dup), (a + 2, plus(slot)), (a + 2, mem),
                (a + 2, half), (a + 1, add), (a + 1, pop)]

    # The font selector has one covered glyph. A second call against
    # an already translated port must leave it unchanged.
    s.lo, s.limit = 15152, 15168
    assert not any(s.g[s.lo:s.limit])
    selector_page = next(s.bodies(p.first["select port"])) // PAGE
    commit = s.add("write selector", 5, ctx([ANY, 0, ANY, ANY],
        [(0, plus(3)), (0, p.first[f"memory {selector_page}"]), (1, pop), (0, PUT), (0, dup)]))

    # [kind, page, body, sequence index, tape...] -> change one tape cell.
    # A range beginning at index zero and a singleton have the same key
    # position. Both SingleSubst bodies use two-byte substitution entries.
    def single(bank):
        mem = p.first[f"memory {bank}"]
        # Preserve the SequenceIndex so the write reaches the same slot.
        ops = [(3, dup), (3, dup), (3, zero), (4, plus(1)), (3, GET), (4, pop)]
        # [kind, page, body, input, sequence, tape...]
        ops += relative(2, 1, mem) + [(3, plus(2)), (3, mem), (3, sub), (3, pop)]
        if bank == selector_page:
            ops += [(2, commit), (3, pop)]
        else:
            ops += [(2, plus(3)), (2, add), (2, pop), (2, mem), (2, PUT)]
        return ctx([1, bank, ANY, ANY, ANY], ops)

    apply = emit("apply single", 5, [single(2), single(selector_page)])
    # The nested call re-enters the same document interpreter. The
    # selector is the first input of the second context.
    port = START + 2
    request = emit("inner frame", 2, multiple({port: [FRAME, DOCUMENT, 1, port]}))
    # The live action is [target, sequence + skipped registers, ...].
    # No expansion crosses the boundary of the selected input.
    depth = 4 + 3 + 5
    invoke = emit("invoke", 5, [
        ctx([DOCUMENT, depth] + [ANY] * depth + [port],
            [(2 + depth, request), (2 + depth, DOCUMENT), (2 + depth, 23)]),
        ctx([[133, 365], ANY, ANY], open_table(0, 0) + [(0, apply)] + drop(0, 2)),
    ])

    def run(width, count):
        # Stack = [body, format, width, count, comparisons..., text...].
        # Materialize one pair at a time. Only read a later record after
        # the preceding child has returned its text to this frame.
        actions = []
        for j in range(count):
            offset = 3 + width + 2 * j
            actions += [(0, dup), (0, dup), (1, plus(offset + 1)), (1, page),
                        (2, plus(offset)), (2, page), (2, plus(3 + width)), (1, invoke)]
            actions += drop(1, 2)
        return ctx([ANY, 3, width, count] + [0] * width + [ANY] * width, actions)

    # The fixed profile describes (subtable number, width, record count).
    # The input letters, offsets and lookup records come from GSUB itself.
    forms = [(0, 5, 3), (1, 5, 1), (3, 4, 1)]
    execute = emit("run records", 5, [run(n, k) for _, n, k in forms])

    def match(index, width):
        # [FRAME, id, subtable index, text...] -> [FRAME, id, text...]
        ops = [(2, pop), (1, dup)] + open_table(2, index)
        body = 4
        for i in reversed(range(width)):
            # On page two all boot guards are singleton Coverage format 1.
            # The input glyph remains at a constant distance from the
            # body because we retain one flag per comparison on the stack.
            ops += relative(body, 3 + i, page)
            # A fixed eight-cell transfer avoids the scalar reader's
            # 46-cell alignment for every compared letter.
            # "shift 24" is the name of transfer primitive 24, from
            # relative position 8 to 0. It is not a distance of 24.
            pad = 8 - width
            ops += [(5, plus(2)), (5, page), (6, dup), (6, zero)]
            ops += [(6, dup)] * pad
            ops += [(14, dup), (6, vm("shift 24")), (14, pop)]
            ops += drop(7, pad) + [(5, CMP), (5, pop)]
        for i in (2, 1, 0):
            ops.append((body, dup))
            if i:
                ops.append((body + 1, plus(i)))
            ops.append((body + 1, page))
        ops += [(body, execute)] + drop(2, 6 + width)
        return ctx([FRAME, DOCUMENT, index] + [ANY] * width, ops)

    start = emit("open document rule", 5, [match(i, n) for i, n, _ in forms])
    for index, which in [(21, 3), (22, 0)]:
        relocate(index, 0, multiple({g: [FRAME, DOCUMENT, which, g] for g in ascii_gids}))
    relocate(DOCUMENT, 2, ctx([FRAME, DOCUMENT], [(0, start)]))
    relocate(23, 0, ctx([FRAME, DOCUMENT], drop(0, 2)))
    assert s.payload <= stop
    s.lo, s.limit, s.payload = saved
