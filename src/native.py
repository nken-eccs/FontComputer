"""Two views over real GSUB data. All addresses in this module are byte
offsets from the LookupList. Nothing in the reader depends on action order.
"""

from struct import pack_into

from tables import coverage, multiple, w

AUX = 0x3B00
INDEX = 43000
RAM_BASE = 38000
ARENA = 15680
SIZE = 1824


class Directory:
    """Read a contiguous part of lookupOffsets[] as SingleSubst Format 2."""

    def __init__(self, linker):
        # A lookup can point only forward, so the reader starts within an
        # earlier part of the array itself. Its header begins on an odd byte.
        prefix = linker.count + len(linker.order)
        self.reader = 2 * (prefix + 1) + 1
        self.table = self.reader + (AUX >> 8)
        assert self.table % 2 == 0
        self.first = self.table // 2 + 2
        self.count = 256
        self.coverage = self.table + AUX
        linker.order.extend(["directory alias"] * (self.first - prefix))
        linker.directory = self

    def populate(self, head):
        def put(at, *args):
            pack_into(f">{len(args)}H", head, at, *args)

        # Entries used in both roles point to actual, inactive lookup tables.
        # At 2 and 256 the shared offsets also form Type 2 headers.
        from boot import RESERVED
        put(2, *([2] * RESERVED))
        put(2, 2, 2, 2, AUX, AUX)
        put(256, 2, 2, 2, AUX, AUX)
        put(self.reader - 1, AUX, 256, 256, 256, AUX)
        assert head[self.reader:self.reader + 8] == w(1, 1, 1, AUX >> 8)
        put(self.table, 2, AUX, self.count)
        assert self.table + 6 == 2 + 2 * self.first
        assert self.first + self.count <= int.from_bytes(head[:2], 'big')


def auxiliary():
    # This portion is not selected by a feature or a contextual call.
    # Ensure that every dual-purpose offset references a complete lookup.
    area = bytearray(560)

    def put(offset, data):
        area[offset:offset + len(data)] = data

    # At 0, a Type 2 header with 13 offsets. At 2, a MultipleSubst with
    # 2 sequences at +64 and a Coverage beginning at +13.
    offsets = [2, 64, 64, 64, 256, 256, 512, 384, 64, 64, 64, 64, 64]
    put(0, w(2, 1, len(offsets), *offsets))
    assert area[15:23] == w(1, 2, 1, 32768)
    # The two +64 sequence references both select the same twelve words.
    put(64, multiple({301: [301]}) + w(*([301] * 5)))
    for addr in (256, 384, 512):
        put(addr, multiple({addr: [addr]}))
    return area


def link_control(linker, actions, controller, first, start):
    d = linker.directory
    assert start <= AUX, (start, AUX)
    assert first == RAM_BASE
    assert ARENA + SIZE + 10 < d.coverage
    origin = ARENA - 14
    heads = {"memory": origin, "directory": d.reader, "directory alias": AUX}
    linker.pos["memory", 0] = linker.ll + origin + 8
    linker.pos["directory", 0] = linker.ll + d.table
    layer = bytearray(d.coverage + 10 - start)

    def put(pos, data):
        assert start <= pos and pos + len(data) <= start + len(layer)
        layer[pos - start:pos - start + len(data)] = data

    put(AUX, auxiliary())
    put(d.coverage, coverage(range(INDEX, INDEX + d.count)))
    put(origin, w(1, 0, 1, 8, 2, 6 + SIZE, SIZE // 2))
    put(ARENA + SIZE, coverage(range(RAM_BASE, RAM_BASE + SIZE // 2)))
    pos = ARENA
    for name in [controller, *actions]:
        kind, (body,) = linker.ops[name]
        heads[name] = pos
        put(pos, w(kind, 0, 1, 8))
        linker.pos[name, 0] = linker.ll + pos + 8
        put(pos + 8, body)
        pos += 8 + len(body)
    assert pos <= ARENA + SIZE, pos - ARENA
    return heads, layer
