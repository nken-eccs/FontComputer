"""Binary OpenType linker. The original VM keeps its byte aliases.
PLOT uses extension lookups. Repeated passes share immutable subtable bytes.
"""

from itertools import groupby
from struct import pack, unpack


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
        # Script and required feature precede LookupList so its offset budget
        # can be spent on lookup headers. No byte inside the VM is recompiled.
        f = w(1, 0x6363, 0x6D70, 8, 0, len(self.roots), *self.roots)
        sl = w(1, 0x4446, 0x4C54, 8, 4, 0, 0, 0, 0)
        self.ll = 10 + len(sl) + len(f)
        lead = w(1, 0, 10, 10 + len(sl), self.ll) + sl + f
        n = self.count + len(self.order)
        hsize = 2 + 2 * n
        heads = {}
        from native import link_control
        new, layer = link_control(self, *self.control, hsize)
        heads.update(new)
        hsize += len(layer)
        for key, (_, tabs) in self.ops.items():
            if key in new:
                continue
            heads[key] = hsize
            hsize += 6 + 10 * len(tabs)
        self.ram_word = (self.ll + hsize) // 2
        self.shift = self.ram_word - self.ram
        old = [a + 10 + hsize - 2 * self.ram for a in self.prefix[6 : 6 + self.count]]
        for name, i in self.cpu_refs.items():
            heads[name] = old[i]
        assert max(old) < 65536, (max(old), hsize, n, len(self.ops))
        head = bytearray(w(n, *old, *(heads[k] for k in self.order)))
        head += layer
        self.directory.populate(head)
        body = bytearray(self.boot[2 * self.ram :])
        for key, (kind, tabs) in self.ops.items():
            if key in self.refs or key in new:
                continue
            for j, tab in enumerate(tabs):
                prefix, suffix = self.wrap.get((key, j), (b"", b""))
                self.pos[key, j] = self.ll + hsize + len(body) + len(prefix)
                body += prefix + tab + suffix
        for key, (kind, tabs) in self.ops.items():
            if key in new:
                continue
            assert heads[key] == len(head)
            start = 6 + 2 * len(tabs)
            head += w(7, 0, len(tabs), *(start + 8 * i for i in range(len(tabs))))
            for j, tab in enumerate(tabs):
                if key in self.refs:
                    ref = self.refs[key]
                    self.pos[key, j] = self.pos[ref] - len(self.wrap[ref][0])
                else:
                    assert tab and len(tab) < 65536, (key, len(tab))
                head += pack(">HHI", 1, kind, self.pos[key, j] - self.ll - len(head))
        assert len(head) == hsize
        return lead + head + body
