"""A SingleSubst view of the LookupList and the following control data.

All byte offsets are relative to the beginning of the GSUB LookupList.
"""

from struct import pack_into

from tables import coverage, multiple, w

AUX = 0x3B00
ARENA = 15680
END = 38000
PAGES = 128
SIZE = END - ARENA
BASE = 0
INDEX = BASE + 52
RAM_BASE = BASE + ARENA // 2


class Directory:
    """Expose every aligned word from byte 104 to byte 65534, inclusive."""

    def __init__(self, linker):
        # Keep program lookup numbers stable. The reader itself is embedded
        # in the unused prefix of the LookupList, before any active lookup.
        prefix = linker.count + len(linker.order)
        assert prefix <= 1276
        linker.order.extend(["directory alias"] * (1276 - prefix))
        self.reader = 39
        self.table = self.reader + (AUX >> 8)
        assert self.table == 98
        self.first = self.table // 2 + 2
        self.count = 32767 - self.first
        self.coverage = self.table + AUX
        assert INDEX == BASE + self.first + 1
        assert INDEX + self.count == 32768
        linker.directory = self

    def populate(self, head):
        def put(at, *args):
            pack_into(f">{len(args)}H", head, at, *args)

        # Each word also serves as an offset in the LookupList. Every such
        # offset names a complete, inactive lookup at 2, 256, AUX, or count.
        from boot import RESERVED
        put(2, *([2] * RESERVED))
        put(2, 2, 2, 2, AUX, AUX)
        put(256, 2, 2, 2, AUX, AUX)
        put(self.reader - 1, AUX, 256, 256, 256, AUX)
        assert head[self.reader:self.reader + 8] == w(1, 1, 1, AUX >> 8)
        put(self.table, 2, AUX, self.count)
        assert self.table + 6 == 2 + 2 * self.first
        assert self.table + 6 + 2 * self.count == 65536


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
    heads = {"memory": d.reader, "directory": d.reader, "directory alias": d.count}
    for name in ("memory", "directory"):
        linker.pos[name, 0] = linker.ll + d.table
    layer = bytearray(END - start)

    def put(pos, data):
        assert start <= pos and pos + len(data) <= END
        layer[pos - start:pos - start + len(data)] = data

    put(AUX, auxiliary())
    put(d.coverage, coverage(range(INDEX, INDEX + d.count)))
    # The substitution count is itself one of the reserved LookupList
    # offsets. Give it a harmless identity lookup in an unused gap.
    put(d.count, w(1, 0, 1, 8, 1, 6, 0, 1, 1, 301))
    pos = ARENA
    for name in [controller, *actions]:
        kind, (body,) = linker.ops[name]
        heads[name] = pos
        put(pos, w(kind, 0, 1, 8))
        linker.pos[name, 0] = linker.ll + pos + 8
        put(pos + 8, body)
        pos += 8 + len(body)
    assert pos <= d.count, pos - ARENA
    return heads, layer
