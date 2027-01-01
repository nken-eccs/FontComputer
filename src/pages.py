"""Expose appended GSUB pages through the existing in-font readers.

A SingleSubst reads words directly from each 64 KiB page. Extend scalar
and simultaneous reads by giving every new page its own selector class.
"""

from struct import pack, unpack_from

from interpreter import BANK
from native import PAGES
from tables import coverage, w

PAGE = 65536


def extend(s, total):
    """Add the new readers after emitting all bodies, before finalizing GSUB."""
    assert PAGES < total <= 256 and len(s.g) <= total * PAGE
    s.g.extend(bytes(total * PAGE - len(s.g)))
    read, write = s.read, s.write
    readers = [s.p.first[f"memory {j}"] for j in range(2, PAGES)]

    for j in range(PAGES, total):
        # Start the SingleSubst six bytes before the page so that the
        # substitute array coincides exactly with the 32768 page words.
        base = j * PAGE
        port = base - 6
        cov = base + PAGE - 24
        assert not any(s.g[port:base]) and not any(s.g[cov:cov + 10])
        write(port, w(2, cov - port, PAGE // 2))
        write(cov, coverage(range(PAGE // 2)))

        key = s.ports[j-PAGES]
        h = s.lo
        s.lo += 16
        assert s.lo <= s.limit
        write(h, w(7, 0, 1, 8, 1, 1) + pack(">I", port - h - 8))
        s.target(key, h)
        s.positions[f"memory {j}"] = key
        readers.append(key)

    def install(data, edge):
        # Leave space for Coverage and for the next page's header.
        # The low word of ExtensionOffset must also be a valid glyph.
        if (s.payload - edge) % PAGE == PAGE - 2:
            s.payload += 2
        if s.payload % PAGE + len(data) > PAGE - 24:
            s.payload += PAGE - s.payload % PAGE
        addr = s.payload
        s.payload += len(data)
        assert s.payload <= len(s.g) and s.payload % PAGE <= PAGE - 24
        write(addr, data)
        return addr

    def widen(at):
        # Each ContextSubst class has one rule. Keep the original
        # SequenceIndex values and assign each class its own reader.
        n = len(readers)
        classes = w(1, BANK + 2, n, *range(1, n + 1))
        cov = coverage(range(BANK + 2, BANK + total))
        pos = 10 + 2 * n
        start = pos + len(cov) + len(classes)
        first = at + read(at + 10)
        width, count = read(first + 4), read(first + 6)
        slots = [read(first + 6 + width * 2 + k * 4) for k in range(count)]

        def row(reader):
            return w(1, 4, width, count, *([0] * (width - 1)),
                     *(v for slot in slots for v in (slot, reader)))

        stride = len(row(readers[0]))
        for k, reader in enumerate(readers[:PAGES - 2]):
            block = at + read(at + 10 + 2 * k)
            assert s.g[block:block + stride] == row(reader)
        offsets = [start + stride * k for k in range(n)]
        header = w(2, pos, pos + len(cov), n + 1, 0, *offsets)
        return header + cov + classes + b"".join(map(row, readers))

    # A carry may advance the bank once. Its last admissible selector
    # therefore precedes the last bank by one.
    bounds = {
        (BANK, BANK + PAGES - 1): BANK + total - 1,
        (BANK + 1, BANK + PAGES - 2): BANK + total - 2,
        (BANK + 2, BANK + PAGES - 1): BANK + total - 1,
    }
    bank = s.header(s.p.first["vm extension bank"])
    old_coverage = coverage(range(BANK + 2, BANK + PAGES))
    seen = set()
    dispatch = {}
    for h in sorted({s.header(i) for i in range(read(0))}):
        if read(h) != 7:
            continue
        for i in range(read(h + 4)):
            edge = h + read(h + 6 + i * 2)
            if read(edge + 2) != 5 or edge in seen:
                continue
            seen.add(edge)
            at = edge + unpack_from(">I", s.g, edge + 4)[0]
            if read(at) == 2 and read(at + 6) == PAGES - 1:
                # Shared dispatch bodies only need to be relocated once.
                addr = at + read(at + 2)
                if s.g[addr:addr + len(old_coverage)] == old_coverage:
                    if at not in dispatch:
                        dispatch[at] = install(widen(at), edge)
                    assert (dispatch[at] - edge) % PAGE < PAGE - 2
                    write(edge + 4, pack(">I", dispatch[at] - edge))
            elif read(at) == 3:
                for k in range(read(at + 2)):
                    c = at + read(at + 6 + 2 * k)
                    if read(c) != 2 or read(c + 2) != 1 or read(c + 8):
                        continue
                    pair = read(c + 4), read(c + 6)
                    if pair in bounds:
                        write(c + 6, w(bounds[pair]))
                    elif h == bank and pair == (2, PAGES - 1):
                        write(c + 6, w(total - 1))
    return readers[PAGES - 2:]
