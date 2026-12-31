"""Inspect FontComputer's shipped GSUB graph without importing the compiler.

The DFLT default language supplies the root indices. Edges come from
SequenceLookupRecords in the font, not from hidden interpreter state.
Reachability is a structural upper bound, not an execution trace.
"""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from struct import iter_unpack, unpack_from


def table(font, tag):
    for pos in range(12, 12 + 16 * unpack_from(">H", font, 4)[0], 16):
        if font[pos:pos + 4] == tag:
            offset, length = unpack_from(">II", font, pos + 8)
            assert offset + length <= len(font)
            return font[offset:offset + length]
    raise ValueError(f"Missing {tag!r}")


@dataclass
class Lookup:
    kind: int
    flags: int
    formats: Counter = field(default_factory=Counter)
    calls: list = field(default_factory=list)
    maxima: Counter = field(default_factory=Counter)

    def measure(self, **values):
        for key, value in values.items():
            self.maxima[key] = max(value, self.maxima[key])


class Census:
    """Parse the layouts used here. All offsets below are relative to GSUB."""

    def __init__(self, font):
        self.raw = table(font, b"GSUB")
        self.glyphs = unpack_from(">H", table(font, b"maxp"), 4)[0]
        version, scripts, features, directory = unpack_from(">I3H", self.raw)
        assert version == 0x10000
        self.directory = directory
        self.headers = self.pointers(directory)
        self.features = self.default_features(scripts, features)
        self.roots = tuple(sorted({i for ids in self.features.values() for i in ids}))
        assert self.roots and self.roots[-1] < len(self.headers)
        self.lookups = {h: self.lookup(h) for h in sorted(set(self.headers))}
        self.edges = {i: {target for _, target in self.lookups[h].calls}
                      for i, h in enumerate(self.headers)}
        self.reachable = set()
        pending = list(self.roots)
        while pending:
            i = pending.pop()
            if i not in self.reachable:
                self.reachable.add(i)
                pending.extend(self.edges[i])

    def u16(self, p):
        return unpack_from(">H", self.raw, p)[0]

    def words(self, p):
        return unpack_from(f">{self.u16(p)}H", self.raw, p + 2)

    def pointers(self, p, base=None):
        if base is None:
            base = p
        return tuple(base + step if step else None for step in self.words(p))

    def default_features(self, scripts, features):
        records = unpack_from(">H", self.raw, scripts)[0]
        script = next(scripts + offset for tag, offset in
                      iter_unpack(">4sH", self.raw[scripts + 2:scripts + 2 + 6 * records])
                      if tag == b"DFLT")
        assert self.u16(script)
        language = script + self.u16(script)
        required = self.u16(language + 2)
        indices = self.words(language + 4)
        if required != 0xFFFF:
            indices = (required, *indices)
        result = {}
        for i in indices:
            assert i < self.u16(features)
            tag, step = unpack_from(">4sH", self.raw, features + 2 + 6 * i)
            result[tag.decode("ascii")] = self.words(features + step + 2)
        return result

    def coverage(self, base, step):
        assert step
        p = base + step
        fmt, n = unpack_from(">HH", self.raw, p)
        if fmt == 1:
            glyphs = self.words(p + 2)
            assert all(x < y for x, y in zip(glyphs, glyphs[1:]))
            assert not glyphs or glyphs[-1] < self.glyphs
            return n
        assert fmt == 2
        total, last = 0, -1
        for j in range(n):
            lo, hi, index = unpack_from(">3H", self.raw, p + 4 + 6 * j)
            assert last < lo <= hi < self.glyphs and index == total
            last, total = hi, total + hi - lo + 1
        return total

    def lookup(self, h):
        kind, flags = unpack_from(">HH", self.raw, h)
        assert flags in (0, 1, 2)
        item = Lookup(kind, flags)
        pointers = self.pointers(h + 4, h)
        item.measure(subtables=len(pointers))
        for p in pointers:
            effective = kind
            if kind == 7:
                fmt, effective, offset = unpack_from(">HHI", self.raw, p)
                assert fmt == 1 and offset and effective != 7
                p += offset
            self.subtable(item, p, effective)
        assert len({kind for kind, fmt in item.formats}) == 1
        return item

    def records(self, item, p, width, n):
        item.measure(inputs=width, records=n)
        for j in range(n):
            slot, target = unpack_from(">HH", self.raw, p + 4 * j)
            # A preceding substitution can have expanded the input.
            assert target < len(self.headers)
            assert slot < width or j > 0, (slot, width, target)
            item.calls.append((slot, target))
            item.measure(sequence_index=slot)

    def subtable(self, item, p, kind):
        fmt = self.u16(p)
        item.formats[kind, fmt] += 1
        if (kind, fmt) in ((5, 3), (6, 3), (8, 1)):
            # Shared structure: lengths and lists of relative Coverage offsets.
            q = p + 2
            if kind == 8:
                count = self.coverage(p, self.u16(q))
                q += 2
            for field in ("backtrack", "inputs", "lookahead"):
                if (field == "inputs" and kind == 8) or (field != "inputs" and kind == 5):
                    continue
                if kind == 5:
                    width, n = unpack_from(">HH", self.raw, q)
                    offsets = unpack_from(f">{width}H", self.raw, q + 4)
                    q += 2
                else:
                    offsets = self.words(q)
                    if field == "inputs":
                        width = len(offsets)
                item.measure(**{field: len(offsets)})
                for step in offsets:
                    self.coverage(p, step)
                q += 2 + 2 * len(offsets)
            if kind == 8:
                outputs = self.words(q)
                assert len(outputs) == count and max(outputs) < self.glyphs
            elif kind == 5:
                self.records(item, q, width, n)
            else:
                self.records(item, q + 2, width, self.u16(q))
            return

        size = self.coverage(p, self.u16(p + 2))
        if kind == 1:
            assert fmt in (1, 2)
            if fmt == 2:
                outputs = self.words(p + 4)
                assert len(outputs) == size and max(outputs) < self.glyphs
            return
        assert (kind, fmt) in ((2, 1), (4, 1), (5, 1), (5, 2))
        if fmt == 2:
            classes = p + self.u16(p + 4)
            sets = self.pointers(p + 6, p)
            if self.u16(classes) == 1:
                assert max(self.words(classes + 4)) < len(sets)
            else:
                assert self.u16(classes) == 2
                end = -1
                for j in range(self.u16(classes + 2)):
                    lo, hi, cls = unpack_from(">HHH", self.raw, classes + 4 + j * 6)
                    assert end < lo <= hi < self.glyphs and cls < len(sets)
                    end = hi
        else:
            sets = self.pointers(p + 4, p)
            assert len(sets) == size
        for group in sets:
            if kind == 2:
                outputs = self.words(group)
                assert not outputs or max(outputs) < self.glyphs
                item.measure(outputs=len(outputs))
            elif group:
                for rule in self.pointers(group):
                    if kind == 4:
                        width = self.u16(rule + 2)
                        assert self.u16(rule) < self.glyphs
                        tail = unpack_from(f">{width - 1}H", self.raw, rule + 4)
                        assert all(g < self.glyphs for g in tail)
                        item.measure(inputs=width)
                    else:
                        width, n = unpack_from(">HH", self.raw, rule)
                        self.records(item, rule + 2 + 2 * width, width, n)

    def cycles(self):
        """Strongly connected components containing a recursive call."""
        stack, active, order, low = [], set(), {}, {}

        def visit(i):
            stack.append(i)
            active.add(i)
            order[i] = low[i] = len(order)
            for j in self.edges[i]:
                if j not in order:
                    yield from visit(j)
                    low[i] = min(low[i], low[j])
                elif j in active:
                    low[i] = min(low[i], order[j])
            if low[i] == order[i]:
                component = []
                while i in active:
                    component.append(stack.pop())
                    active.remove(component[-1])
                if len(component) > 1 or i in self.edges[i]:
                    yield tuple(sorted(component))

        for i in self.edges:
            if i not in order:
                yield from visit(i)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, default=Path("FontComputer.ttf"))
    args = parser.parse_args()
    scan = Census(args.font.read_bytes())
    print("Directory", len(scan.headers), "distinct headers", len(scan.lookups))
    print("Features", {tag: len(ids) for tag, ids in scan.features.items()})
    groups = (("Roots", scan.roots), ("Reachable", scan.reachable),
              ("All", range(len(scan.headers))))
    for label, indices in groups:
        bodies = [scan.lookups[h] for h in {scan.headers[i] for i in indices}]
        print(label, len(indices), "distinct headers", len(bodies))
        print("  Kinds", Counter(b.kind for b in bodies))
        print("  Flags", Counter(b.flags for b in bodies))
        print("  Subtable references", sum((b.formats for b in bodies), Counter()))
        for kind in sorted({k for b in bodies for k, fmt in b.formats}):
            maxima = Counter()
            for b in bodies:
                if any(k == kind for k, fmt in b.formats):
                    maxima |= b.maxima
            print(" ", kind, dict(maxima))
    print("Recursive components", len(list(scan.cycles())))
