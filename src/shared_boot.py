"""Use one physical set of Coverage tables for each occurrence of BOOT.

The existing four-letter table is already both executable GSUB and data in
the read port. Put the other contexts in the gap preceding it so that all
their forward Offset16 fields can point to those same words. The selector,
the application handoff and the display remain distinct operations.
"""

from struct import pack, unpack_from

from boot import BOOT, RESERVED
from document import DOCUMENT
from tables import coverage, ligatures, w


def install(stream):
    read, write = stream.read, stream.write
    original = stream.g

    def wrapper(index, sub):
        h = stream.header(index)
        assert read(h) == 7 and sub < read(h + 4)
        return h + read(h + 6 + 2 * sub)

    def body(edge):
        return edge + unpack_from(">I", original, edge + 4)[0]

    four = body(wrapper(RESERVED, 2))
    assert four == body(wrapper(DOCUMENT, 3))
    guards = [four + read(four + 6 + 2 * j) for j in range(4)]
    for test, glyph in zip(guards, BOOT):
        assert original[test : test + 6] == coverage(glyph)

    # Page two starts with an unused interval ending at the original CPU.
    # Place the contexts in that interval without moving the CPU or tables.
    pos = 2 * 65536 + 32
    limit = 3 * 65536 - stream.p.cpu.bank_split

    def emit(edge, chunk):
        nonlocal pos
        if (pos - edge) % 65536 == 65534:
            pos += 2
        assert edge < pos and pos + len(chunk) <= limit
        assert not any(original[pos : pos + len(chunk)])
        write(edge + 4, pack(">I", pos - edge))
        write(pos, chunk)
        pos += len(chunk)

    def share(index, sub, fields):
        """Copy a context, relocating only the chosen Coverage references."""
        edge = wrapper(index, sub)
        source = body(edge)
        kind = read(edge + 2)
        if kind == 5:
            slots = [6 + 2 * i for i in range(read(source + 2))]
            size = 6 + 2 * len(slots) + 4 * read(source + 4)
        elif kind == 6:
            offset, slots = 2, []
            for _ in range(3):
                n = read(source + offset)
                slots.extend(offset + 2 + 2 * i for i in range(n))
                offset += 2 + 2 * n
            size = offset + 2 + 4 * read(source + offset)
        else:
            assert kind == 8
            n = read(source + 4)
            assert read(source + 6 + n * 2) == 0
            slots = [2] + [6 + 2 * i for i in range(n)]
            size = 10 + 2 * n + 2 * read(source + 8 + 2 * n)
        assert min(read(source + k) for k in slots) == size
        # The set of unique non-BOOT guards is usually just a single set
        # of possible text glyphs, even for long editor documents.
        at = pos + 2 * ((pos - edge) % 65536 == 65534)
        chunk = bytearray(original[source : source + size])
        copied = {}
        for rank, offset in enumerate(slots):
            source_cov = source + read(source + offset)
            if rank in fields:
                j = fields[rank]
                assert original[source_cov : source_cov + 6] == coverage(BOOT[j])
                relative = guards[j] - at
            else:
                if source_cov not in copied:
                    copied[source_cov] = len(chunk)
                    fmt = read(source_cov)
                    assert fmt in (1, 2)
                    length = 4 + read(source_cov + 2) * (2 if fmt == 1 else 6)
                    chunk.extend(original[source_cov : source_cov + length])
                relative = copied[source_cov]
            chunk[offset : offset + 2] = w(relative)
        emit(edge, chunk)

    head = dict(enumerate(range(4)))
    tail = {i + 1: i for i in range(4)}
    share(DOCUMENT, 0, head)
    share(DOCUMENT, 1, tail)
    for j in (1, 2):
        share(24, j, head)
    for j in (0, 2):
        share(433, j, head)
    share(433, 1, {i: i % 4 for i in range(8)})
    # A semicolon becomes an editor boundary only after the same prefix.
    # Backtrack coverages are in reverse textual order.
    menu = stream.p.first["open document"]
    for j in range(read(stream.header(menu) + 4)):
        share(menu, j, {j + 1 + i: 3 - i for i in range(4)})

    # A ligature handles the launched outer expression after the guest
    # returns. Separate the legacy triple-boot alternative from the normal
    # text path so the latter can use the same singleton first-letter test.
    bind = stream.p.first["bind host"]
    old = body(wrapper(bind, 0))
    assert read(old + 4) == 2
    table = 15224
    assert not any(original[table : table + 26])
    write(table, w(7, 0, 2, 10, 18))
    for i, first in enumerate((3, BOOT[0])):
        edge = table + 10 + 8 * i
        write(edge, w(1, 4))
        group = old + read(old + 6 + 2 * i)
        rows = []
        for j in range(read(group)):
            at = group + read(group + 2 + 2 * j)
            inputs = (first, *(read(at + 4 + 2 * k) for k in range(read(at + 2) - 1)))
            rows.append((inputs, read(at)))
        (block,) = ligatures(rows)
        if first == BOOT[0]:
            assert block[-6:] == coverage(first)
            block = block[:2] + w(guards[0] - pos) + block[4:-6]
        emit(edge, block)
    stream.target(bind, table)
