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
ALIAS = 32716
INDEX = BASE + 13
RAM_BASE = BASE + ARENA // 2
# The directory reader starts in the directory. The reader for the
# control code starts after it, within reach of the directory reader.
CONTROL = 14336
FIRST_CONTROL_WORD = (CONTROL + 14) // 2
ADVANCE = 56


class Directory:
    """Expose every aligned word from byte 26 to byte 65534, inclusive."""

    def __init__(self, linker):
        # Keep program lookup numbers stable. The reader itself is embedded
        # in the unused prefix of the LookupList, before any active lookup.
        prefix = linker.count + len(linker.order)
        self.bridge = 2504
        assert prefix <= self.bridge // 2 - 1
        assert self.bridge + 10 <= 2 * (1276 + 1)
        linker.order.extend(["directory alias"] * (1276 - prefix))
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
        # That offset points to five unused directory entries at +2504,
        # forming an inactive lookup like those at +2 and +256.
        from boot import RESERVED
        # Unused entries can share a one-subtable identity lookup. The
        # words below override the entries that double as real headers.
        put(2, *([ALIAS] * RESERVED))
        put(2, 2, 2, 2, AUX, AUX)
        put(256, 2, 2, 2, AUX, AUX)
        put(self.bridge, 2, 2, 2, ALIAS, ALIAS)
        put(self.reader - 1, AUX, 256, 256, 256, self.bridge)
        assert head[self.reader:self.reader + 8] == w(1, 1, 1, self.bridge >> 8)
        put(self.table, 2, ALIAS, self.count)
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
    put(d.bridge + ALIAS, multiple({301: [301]}))
    put(d.coverage, coverage(range(INDEX, INDEX + d.count)))
    # The Coverage offset and substitution count both serve as lookup
    # offsets. Give each an identity lookup in an unused gap.
    for addr in (heads["directory alias"], d.count):
        put(addr, w(1, 0, 1, 8, 1, 6, 0, 1, 1, 301))
    pos = ARENA
    for name in [controller, *actions]:
        kind, (body,) = linker.ops[name]
        heads[name] = pos
        put(pos, w(kind, 0, 1, 8))
        linker.pos[name, 0] = linker.ll + pos + 8
        put(pos + 8, body)
        pos += 8 + len(body)
    assert pos <= ALIAS, pos - ARENA
    # Keep the frequently interpreted dispatch code on the same page
    # as the controller. The existing directory aliases divide the free
    # space in two, so use either gap in order of decreasing lookup size.
    windows = [[meta + 10, d.bridge + ALIAS], [d.bridge + ALIAS + len(multiple({301: [301]})), END]]
    from machine import HOST, PC
    names = ["vm tick", "vm start", "vm frame", "vm reset", "vm fetch 4",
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
