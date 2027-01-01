"""Binary OpenType linker. The original VM keeps its byte aliases.
PLOT uses extension lookups. Repeated passes share immutable subtable bytes.
"""

from itertools import groupby
from struct import pack, pack_into, unpack, unpack_from


def words(data):
    return unpack(f">{len(data) // 2}H", data)


def w(*xs):
    """Encode unsigned 16-bit words in OpenType byte order."""
    return pack(">" + str(len(xs)) + "H", *xs)


def coverage(vals):
    """Use the smaller of an explicit glyph list and sorted contiguous ranges."""
    if type(vals) == int:
        vals = [vals]
    if isinstance(vals, range) and vals.step == 1 and len(vals) > 3:
        return w(2, 1, vals.start, vals.stop - 1, 0)
    vs = sorted(set(vals))
    assert vs and min(vs) >= 0 and max(vs) < 65534
    a = []
    for _, group in groupby(enumerate(vs), key=lambda t: t[1] - t[0]):
        run = list(group)
        index, first = run[0]
        last = run[-1][1]
        a.extend((first, last, index))
    if len(a) < len(vs):
        return w(2, len(a) // 3, *a)
    return w(1, len(vs), *vs)


def storage(prefix, entries):
    units = []
    extra = bytearray()
    for x in entries:
        units.append(len(prefix) + 2 * len(entries) + len(extra))
        extra += x
    return prefix + w(*units) + extra


def single(m):
    src = sorted(m)
    return w(2, 6 + len(m) * 2, len(m), *(m[x] for x in src)) + coverage(src)


def multiple(m):
    src = sorted(m)
    return storage(
        w(1, 6 + 2 * len(src) + 2 * sum(1 + len(m[x]) for x in src), len(src)),
        [w(len(m[x]), *m[x]) for x in src],
    ) + coverage(src)


def ligatures(rows):
    # Groups already have priority order for sources sharing a first glyph.
    # Never split one LigatureSet between subtables.
    src = []
    body = []
    length = 0
    for k, group in groupby(rows, key=lambda q: q[0][0]):
        records = [w(v, len(a), *a[1:]) for a, v in group]
        chunk = storage(w(len(records)), records)
        assert len(chunk) < 64000
        if length + len(chunk) > 64000:
            yield storage(
                w(1, 6 + 2 * len(src) + sum(map(len, body)), len(src)), body
            ) + coverage(src)
            src = []
            body = []
            length = 0
        assert not src or src[-1] < k
        src.append(k)
        body.append(chunk)
        length += len(chunk) + 4
    if src:
        yield storage(w(1, 6 + 2 * len(src) + sum(map(len, body)), len(src)), body) + coverage(
            src
        )


def ctx(tests, ops):
    covs = bytearray()
    addresses = {}
    offsets = []
    for t in tests:
        c = coverage(t)
        if c not in addresses:
            addresses[c] = 6 + len(tests) * 2 + len(ops) * 4 + len(covs)
            covs.extend(c)
        offsets.append(addresses[c])
    return w(3, len(tests), len(ops), *offsets, *(x for pair in ops for x in pair)) + covs


def rev(before, change, after):
    # ReverseChainSingleSubst. Backtrack is in closest-first order.
    src = sorted(change)
    cs = [coverage(x) for x in [src, *before, *after]]
    pos = 10 + 2 * (len(before) + len(after) + len(src))
    offsets = []
    for c in cs:
        offsets.append(pos)
        pos += len(c)
    j = 1 + len(before)
    return w(
        1,
        offsets[0],
        len(before),
        *offsets[1:j],
        len(after),
        *offsets[j:],
        len(src),
        *(change[x] for x in src),
    ) + b"".join(cs)


class Linker:
    """Lay out the boot table, the desktop rules and their overlapping read windows."""

    def __init__(self, boot, ram):
        self.boot = boot
        self.ram = ram
        self.prefix = words(boot[: 2 * ram])
        assert self.prefix[4] == 10
        self.count = self.prefix[5]
        self.ops = {}
        self.regions = {}
        self.order = []
        self.first = {}
        self.roots = []
        self.wrap = {}
        self.refs = {}
        self.cpu_refs = {}
        self.pos = {}
        self.banks = {}

    def alias(self, name, kind, source, index, prefix, suffix):
        assert (source, index) not in self.wrap
        self.wrap[source, index] = (prefix, suffix)
        if source not in self.ops:
            raise ValueError(source)
        self.refs[name] = (source, index)
        return self.op(name, kind, [b""], False)

    def core(self, name, ident):
        self.cpu_refs[name] = ident
        self.first[name] = self.count + len(self.order)
        self.order.append(name)
        self.roots.append(self.first[name])

    def op(self, name, k, data, root=True):
        assert name not in self.ops, name
        self.ops[name] = (k, [data] if isinstance(data, bytes) else list(data))
        self.first[name] = self.count + len(self.order)
        self.order.append(name)
        if root:
            self.roots.append(self.first[name])
        return self.first[name]

    def repeat(self, *ops):
        for key in ops:
            self.roots.append(self.count + len(self.order))
            self.order.append(key)

    def lig(self, name, m):
        rows = sorted(m.items(), key=lambda pair: (pair[0][0], -len(pair[0])))
        return self.op(name, 4, ligatures(rows))

    def image(self):
        """Resolve byte offsets and return the complete binary GSUB table."""
        # ScriptList and FeatureList live inside page zero. Their offsets
        # are measured from GSUB, while bank addresses start at LookupList.
        f = w(1, 0x6363, 0x6D70, 8, 0, len(self.roots), *self.roots)
        sl = w(1, 0x4446, 0x4C54, 8, 4, 0, 0, 0, 0)
        self.ll = 10
        script = 22600
        feature = script + len(sl)
        from native import ALIAS, PAGES, link_control
        from boot import RESERVED

        assert feature + len(f) <= ALIAS
        lead = w(1, 0, self.ll + script, self.ll + feature, self.ll)
        n = self.count + len(self.order)
        hsize = hsize0 = 2 + 2 * n

        heads, layer = link_control(self, *self.control, hsize)
        from contexts import layout, TEST, HEAD
        packed, shared = layout(self, self.vectors)
        heads.update(packed)
        native = set(heads)
        hsize += len(layer)

        # Readers share the same address glyphs. Each additional bank is
        # a SingleSubst whose replacement array occupies 65536 bytes. Its
        # 6-byte prefix is the very end of the preceding bank. The first
        # extra reader uses an ordinary header. Later ones use Type 7.
        page = 1 << 16
        pages = [f"memory {i}" for i in range(1, PAGES)]
        direct, *indirect = pages
        for i, name in enumerate(pages, 1):
            self.pos[name, 0] = self.ll + i * page - 6
        heads[direct] = page - 14
        native.update(pages)

        # The directory stores 16-bit offsets to lookup headers. Each header
        # has its own 16-bit reach. Pack only the headers into the first 64 KiB,
        # then put all 32-bit extension records together, beyond the headers.
        packets = []

        def add(name, kind, targets):
            assert kind != 7 and targets
            packets.append((name, kind, targets))

        # Native BOOT tables are also an address space read by the small VM.
        # Preserve all addresses relative to the boot machine's own base.
        # A fresh set of Type 7 headers points straight to the same subtables.
        start = 2 * self.ram
        boot = self.boot[start:]
        for index in range(RESERVED, self.count):
            at = 10 + self.prefix[6 + index] - start
            kind, flags, count = unpack_from(">HHH", boot, at)
            assert not flags
            offsets = unpack_from(f">{count}H", boot, at + 6)
            add(index, kind, [at + x for x in offsets])

        # Fold identical non-VM arrays before assigning header addresses.
        # Keep individual headers for all code visible to the call decoder.
        identical, reused = {}, {}
        for key, (kind, tabs) in self.ops.items():
            if key in heads:
                continue
            if (kind in (1, 2) and not key.startswith("vm ") and key not in self.refs
                    and key not in self.calls.programs
                    and not any((key, j) in self.wrap for j in range(len(tabs)))):
                owner = identical.setdefault((kind, tuple(tabs)), key)
                if owner != key:
                    reused[key] = owner
                    continue
            add(key, kind, [(key, j) for j in range(len(tabs))])

        # Place the longest fan-outs close to the final extension records.
        # The gaps are between the prefix, controller, probe and feature data.
        packets.sort(key=lambda packet: len(packet[2]))
        holes = [[hsize0, 14336], [14350, 15104], [19440, 20000],
                 [21600, 22000], [22016, script - 18], [feature + len(f), ALIAS]]
        for key, _, targets in packets:
            size = 6 + 2 * len(targets)
            space = next((r for r in holes if r[1] - r[0] >= size), None)
            if space:
                heads[key] = space[0]
                space[0] += size
            else:
                heads[key] = hsize
                hsize += size
        for key, owner in reused.items():
            heads[key] = heads[owner]
        for key, index in self.cpu_refs.items():
            heads[key] = heads[index]
        assert hsize <= HEAD, (hsize, n, len(self.ops))
        body_base = 3 * page - self.cpu.bank_split
        assert 2 * page <= body_base and body_base + len(boot) <= 4 * page - 24
        # Place complete desktop subtables inside word-readable banks.
        # The first four banks hold the native controller, extension
        # records and the standalone BOOT machine. Pack largest blocks first.
        bundles, offsets = self.calls.clusters(self)
        blocks = [(key, j, block, 0) for (key, j), block in bundles.items()]
        for key, (_, tabs) in self.ops.items():
            if key in self.refs or key in native:
                continue
            for j, tab in enumerate(tabs):
                if (key, j) in offsets:
                    continue
                assert tab and len(tab) < 65536
                prefix, suffix = self.wrap.get((key, j), (b"", b""))
                block = prefix + tab + suffix
                assert max(words(block)) < 65534, (key, j)
                blocks.append((key, j, block, len(prefix)))
        high = [0] * PAGES
        contents = {}
        for key, j, block, lead_in in sorted(blocks, key=lambda item: -len(item[2])):
            for i in range(4, PAGES):
                if high[i] + len(block) > page - 24:
                    continue
                at = i * page + high[i]
                contents[at] = block
                self.pos[key, j] = self.ll + at + lead_in
                high[i] += len(block)
                break
            else:
                raise ValueError("Increase the configured capacity for code pages.")
        for term, (key, start) in offsets.items():
            self.pos[term] = self.pos[key] + start
        for key, ref in self.refs.items():
            self.pos[key, 0] = self.pos[ref] - len(self.wrap[ref][0])

        old = [2] * RESERVED + [heads[i] for i in range(RESERVED, self.count)]
        head = bytearray(w(n, *old, *(heads[k] for k in self.order))) + layer
        self.directory.populate(head)
        # The inner entry point and the address adder use the very same rule.
        from native import ADVANCE
        pack_into(">H", head, 2 + 2 * ADVANCE, heads["vm plus 1"])
        spare = hsize
        ext = bytearray(512)  # Register processor extension slots on page one.
        head += bytes(HEAD - len(head))
        aliases, same = {}, {}
        for name, (kind, tabs) in self.ops.items():
            if name in native or name in self.refs or name.startswith("vm call "):
                continue
            for j, body in enumerate(tabs):
                if (name, j) not in self.wrap:
                    self.pos[name, j] = same.setdefault((kind, body), self.pos[name, j])

        # Resolve the addresses reserved by the first pass without changing
        # any table lengths. These slots hold pointers, never guest results.
        self.calls.bind(self, heads)
        relocations = {"vm call addresses", "vm call class pointers", "vm call header",
                       "vm call page", "vm call literal pointers"}
        arrays = ("vm call ligature ", "vm call array ", "vm call payload ")
        for key in self.ops:
            if key in relocations or key.startswith(arrays):
                address = self.pos[key, 0] - self.ll
                replacement = self.ops[key][1][0]
                assert len(contents[address]) == len(replacement), key
                contents[address] = replacement

        # A Type 7 wrapper uses a 32-bit forward displacement. Its low
        # word must also be a valid glyph ID in the memory reader.
        for key, kind, targets in packets:
            h = heads[key]
            offsets = []
            for item in targets:
                pos = page + len(ext)
                dest = body_base + item if isinstance(item, int) else self.pos[item] - self.ll
                if (kind, dest) in aliases:
                    pos = aliases[kind, dest]
                elif h <= spare <= HEAD - 8 and (dest - spare) % page != 65534:
                    pos = spare
                    spare += 8
                    head[pos:pos + 8] = pack(">HHI", 1, kind, dest - pos)
                else:
                    if (dest - pos) % page == 65534:
                        ext += bytes(2)
                        pos += 2
                    ext += pack(">HHI", 1, kind, dest - pos)
                aliases[kind, dest] = pos
                offsets.append(pos - h)
            assert min(offsets) > 0 and max(offsets) < 65536, (key, h, max(offsets))
            head[h:h + 6 + 2 * len(offsets)] = w(7, 0, len(offsets), *offsets)
        self.ram_word = (self.ll + body_base) // 2
        self.shift = self.ram_word - self.ram
        hsize = len(head)
        assert page + len(ext) <= TEST, len(ext)
        image = head + bytes(page * PAGES - hsize)
        image[script:feature] = sl
        image[feature:feature + len(f)] = f
        image[body_base:body_base + len(boot)] = boot
        for at, data in (contents | shared).items():
            image[at:at + len(data)] = data
        image[page:page + len(ext)] = ext
        image[page - 14:page - 6] = w(1, 0, 1, 8)
        for i, name in enumerate(pages, 1):
            pos = self.pos[name, 0] - self.ll
            image[pos:pos + 6] = w(2, page - 18, page // 2)
            cov = pos + page - 18
            image[cov:cov + 10] = coverage(range(32766, 65534) if i == 1 else range(32768))
        for pos in range(0, len(image), page):
            assert max(words(image[pos:pos + page])) < 65534
        from processor import assemble_reader

        return assemble_reader(self, lead + image)
