"""A SingleSubst view of the LookupList and the following control data.

All byte offsets are relative to the beginning of the GSUB LookupList.
"""

from struct import pack_into

from tables import coverage, multiple, w

AUX = 0x3B00
ARENA = 15680
END = 35240
PAGES = 142
SIZE = END - ARENA
BASE = 0
ALIAS = 32716
INDEX = BASE + 13
RAM_BASE = BASE + ARENA // 2
# The directory reader starts in the directory. The reader for the
# control code starts after it, within reach of the directory reader.
CONTROL = 14336
FIRST_CONTROL_WORD = (CONTROL + 14) // 2
ADVANCE = 56


class Directory:
    """Expose words 1–12 through labelled targets, then a contiguous array."""

    def __init__(self, linker):
        # Keep program lookup numbers stable. The reader itself is embedded
        # in the dual-purpose prefix of the LookupList, before any active lookup.
        prefix = linker.count + len(linker.order)
        self.bridge = 2504
        assert prefix <= self.bridge // 2 - 1
        assert self.bridge + 10 <= 2 * (1276 + 1)
        linker.order.extend(["directory alias"] * (1276 - prefix))
        self.free_slots = range((self.bridge + 10) // 2 - 1, 1276)
        self.reader = 11
        self.table = self.reader + (self.bridge >> 8)
        assert self.table == 20
        self.first = self.table // 2 + 2
        self.count = 32767 - self.first
        self.coverage = self.table + ALIAS
        assert INDEX == BASE + self.first + 1
        assert INDEX + self.count == 32768
        linker.directory = self

    def populate(self, head):
        def put(at, *args):
            pack_into(f">{len(args)}H", head, at, *args)

        # Each word also serves as an offset in the LookupList. Every such
        # offset names a complete lookup. The low byte of the offset at
        # +10 and the next seven bytes make the eight-byte reader header.
        # Its subtable offset, 9, is the high byte of the offset at +18.
        # That offset also references the labelled lookup at +2504.
        # On input 2 each of these targets returns its own byte offset.
        from boot import RESERVED
        # Fill the reserved rows first, then lay down the overlapping
        # offsets, lookup headers, and SingleSubst header.
        put(2, *([ALIAS] * RESERVED))
        put(2, 2, 256, 2, AUX, AUX)
        put(256, 2, 256, 2, AUX, AUX)
        put(self.bridge, 2, 256, 2, ALIAS, ALIAS)
        put(self.reader - 1, AUX, 256, 256, 256, self.bridge)
        assert head[self.reader:self.reader + 8] == w(1, 1, 1, self.bridge >> 8)
        put(self.table, 2, ALIAS, self.count)
        assert self.table + 6 == 2 + 2 * self.first
        assert self.table + 6 + 2 * self.count == 65536


def auxiliary():
    # The probe at +2 leaves glyph 2 unchanged. The probes at AUX and
    # +256 emit their own addresses through different MultipleSubst rows.
    area = bytearray(560)

    def put(offset, data):
        area[offset:offset + len(data)] = data

    # The lookup at AUX and the one at +2 share the same Type 2
    # subtable at AUX + 2. Its two ranges also supply the offsets
    # of the lookup at AUX. The first Sequence starts at its own +2.
    put(0, w(2, 1, 4, 2, 2, 64, 64, 0, 128, 128, 1))
    put(64, multiple({2: [AUX]}))
    for addr in (256, 384, 512):
        put(addr, multiple({2: [addr]}))
    return area


def link_control(linker, actions, controller, first, start):
    d = linker.directory
    assert start <= CONTROL < AUX - 14, (start, CONTROL)
    assert first == RAM_BASE
    heads = {"memory": CONTROL, "directory": d.reader, "directory alias": ALIAS}
    linker.pos["directory", 0] = linker.ll + d.table
    linker.pos["memory", 0] = linker.ll + CONTROL + 8
    layer = bytearray(END - start)

    def put(pos, data):
        assert start <= pos and pos + len(data) <= END
        layer[pos - start:pos - start + len(data)] = data

    # These two arrays overlap. Word indices remain relative to LookupList.
    # A reader's Coverage also lies in its own replacement array.
    meta = d.coverage + 48
    put(CONTROL, w(1, 0, 1, 8, 2, meta - CONTROL - 8, 32768 - FIRST_CONTROL_WORD))
    put(meta, coverage(range(FIRST_CONTROL_WORD, 32768)))
    put(AUX, auxiliary())
    put(d.bridge + ALIAS, multiple({2: [d.bridge]}))
    put(d.coverage, coverage(range(INDEX, INDEX + d.count)))
    # The Coverage offset and substitution count both serve as lookup
    # offsets. On glyph 2 a signed delta returns the physical address.
    for addr in (heads["directory alias"], d.count):
        padding = addr % 2
        put(addr, w(1, 0, 1, 8 + padding) + bytes(padding) + w(1, 6, addr - 2, 1, 1, 2))
    pos = ARENA
    for name in [controller, *actions]:
        kind, (body,) = linker.ops[name]
        heads[name] = pos
        put(pos, w(kind, 0, 1, 8))
        linker.pos[name, 0] = linker.ll + pos + 8
        put(pos + 8, body)
        pos += 8 + len(body)
    linker.control_end = pos
    assert pos <= ALIAS, pos - ARENA
    # Keep the frequently interpreted dispatch code on the same page
    # as the controller. The existing directory aliases divide the free
    # space in two, so use either gap in order of decreasing lookup size.
    windows = [[meta + 10, d.bridge + ALIAS], [d.bridge + ALIAS + len(multiple({2: [d.bridge]})), END]]
    from machine import HOST, PC
    names = ["vm tick", "vm start", "vm frame", "vm reset",
             "vm reset address", "vm discard page", f"vm plus {HOST - 2}", f"vm plus {PC - HOST}"]
    def size(name):
        _, tabs = linker.ops[name]
        return 6 + 2 * len(tabs) + sum(map(len, tabs))
    for name in sorted(names, key=size, reverse=True):
        kind, tabs = linker.ops[name]
        length = size(name)
        window = next((w for w in windows if w[1] - w[0] >= length), None)
        if window is None:
            continue
        base = window[0]
        window[0] += length
        heads[name] = base
        cursor = 6 + 2 * len(tabs)
        offsets = []
        for i, body in enumerate(tabs):
            offsets.append(cursor)
            linker.pos[name, i] = linker.ll + base + cursor
            put(base + cursor, body)
            cursor += len(body)
        put(base, w(kind, 0, len(tabs), *offsets))
    return heads, layer
