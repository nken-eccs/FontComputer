"""Link the ordinary desktop as a stream of data-parallel operations.

All addresses here are byte offsets from the LookupList. The scalar reader
and the array operators use word offsets at run time. Both see this image.
"""
from itertools import chain
from struct import unpack_from

import fast
import line_reader
import ordered
import shared_boot
import short_triple
import pages
import vector
from long_document import extend
from machine import HOST, PC
from native import PAGES
from tables import w

# Header space reclaimed from the tail of the original required feature.
HEADERS = 30340
END_HEADERS = 31698
UNUSED = 32716
FIRST_ARRAY_PAGE = 150
TOTAL_PAGES = 163
PAGE = 65536


class Stream:
    def __init__(self, program, raw):
        self.p = program
        self.g = bytearray(raw[10:])
        self.prefix = raw[:10]
        self.roots = []
        self.positions = {}
        self.lo = HEADERS
        self.limit = END_HEADERS
        # Allocate headers in a deterministic order. Snapshot the free list
        # before aliases change, so no newly vacated ID can be reused.
        order = chain(range(2100, 2440), range(500, 2100))
        self.ids = iter([i for i in order if self.header(i) == UNUSED])
        self.payload = len(self.g)

    def read(self, at):
        return unpack_from(">H", self.g, at)[0]

    def header(self, i):
        return self.read(2 + i * 2)

    def write(self, at, data):
        assert at <= len(self.g)
        self.g[at:at + len(data)] = data

    def target(self, i, offset):
        self.write(2 + 2 * i, w(offset))

    def add(self, name, kind, rows):
        """Use an ExtensionSubst per body and reserve each page's read port."""
        if isinstance(rows, bytes):
            rows = [rows]
        key = next(self.ids)
        h = self.lo
        self.lo += 6 + len(rows) * 10
        assert self.lo <= self.limit, (name, self.lo)
        ptr = h + 6 + len(rows) * 2
        offsets = [ptr - h + 8 * j for j in range(len(rows))]
        self.write(h, w(7, 0, len(rows), *offsets))
        for data in rows:
            assert 0 < len(data) <= PAGE - 24, (name, len(data))
            if self.payload % PAGE + len(data) > PAGE - 24:
                self.payload = (self.payload // PAGE + 1) * PAGE
            # The low word of a live offset must fit the glyph alphabet.
            if (self.payload - ptr) % PAGE == 65534:
                self.payload += 2
            assert self.payload % PAGE + len(data) <= PAGE - 24
            self.write(ptr, w(1, kind) + (self.payload - ptr).to_bytes(4, "big"))
            if self.payload > len(self.g):
                self.g.extend(bytes(self.payload - len(self.g)))
            self.write(self.payload, data)
            self.payload += len(data)
            ptr += 8
        self.target(key, h)
        self.positions[name] = key
        return key

    def bodies(self, i):
        h = self.header(i)
        assert self.read(h) == 7
        for j in range(self.read(h + 4)):
            e = h + self.read(h + 6 + j * 2)
            yield e + unpack_from(">I", self.g, e + 4)[0]

    def build(self):
        p = self.p
        assert PAGES == 142 and len(self.g) == PAGES * PAGE
        # Fold both affine permutations into the following expansion.
        for label in ("copy", "duplicate"):
            for table in self.bodies(p.first[label + "/unpack"]):
                cov = table + self.read(table + 2)
                assert self.read(cov) == 2 and self.read(cov + 2) == 1
                self.write(cov + 4, w(self.read(cov + 4) + 3, self.read(cov + 6) + 3))

        # Return both expressions to the common desktop controller. This
        # explicitly leaves application scheduling outside the scalar VM.
        for body in self.bodies(p.first["trailer"]):
            for n in range(self.read(body + 4)):
                at = body + self.read(body + 6 + 2 * n)
                assert self.read(at + 6) == PC - 1
                self.write(at + 6, w(HOST))

        # The shared short division table now returns a packed pair
        # (remainder, quotient). Only split that pair for the next step.
        unpack = self.header(p.first["short column/program sequence 0"])
        for i in p.roots:
            if p.order[i - p.count] == "short column/sequence index 0":
                self.target(i, unpack)

        # The plot join now emits its sequence index as a ligature.
        # Apply the existing expansion to that index in the second pass.
        unpack = self.header(p.first["join/program sequence 0"])
        for i in p.roots:
            if p.order[i - p.count] == "join/load sequence 0":
                self.target(i, unpack)

        skip = {
            "vm execute gate", "vm continue gate", "vm retire gate",
            "copy/load permutation", "duplicate/load permutation", "short column/load sequence 0",
        }
        self.roots = [i for i in p.roots if p.order[i - p.count] not in skip]
        self.write(HEADERS, bytes(END_HEADERS - HEADERS))
        self.g.extend(bytes(3 * PAGE))
        self.lo, self.payload = extend(p, self.g, self.read, self.write, headers=self.lo)
        shared_boot.install(self)
        fast.specialize(self)
        fast.defer(self)
        self.total = TOTAL_PAGES
        # Grow from the tail after the first 14 ports to keep the lookup
        # numbers of the scalar and array readers stable across builds.
        free = list(self.ids)
        tail = [free.pop() for _ in range(self.total - PAGES - 14)]
        self.ids = iter(free)
        self.ports = [next(self.ids) for _ in range(14)] + tail
        vector.install(self)
        pages.extend(self, self.total)
        assert self.payload <= FIRST_ARRAY_PAGE * PAGE
        ordered.order(self)
        line_reader.install(self)
        short_triple.install(self)
        return self.finish()

    def finish(self):
        assert sorted(set(self.roots)) == self.roots
        start = 22612 + 14
        assert self.read(start + 2) == 4540
        assert start + 4 + 2 * len(self.roots) <= HEADERS
        self.write(start, w(0, len(self.roots), *self.roots))
        assert sum(self.read(self.header(i) + 4) for i in range(self.read(0))) < 16384
        return self.prefix + bytes(self.g)
