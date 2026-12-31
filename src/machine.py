"""A parallel indexed GSUB interpreter. Application state and continuations
live on the tape. Each tick evaluates predicates, reduces local spans, and
unpacks instructions. No application, device, character or formula is known
here. Operand indexes are static, transitions live in GSUB subtables.
"""

from struct import unpack_from

from tables import coverage, ctx, ligatures, multiple, rev, single, w

BUS = 38000
LIMIT = 65534 - BUS
TAG = 22740
HOST = 5260
PC = 5350
PC_CAPACITY = 40  # The next bank starts at HOST + 40.
VP = 8540
PCMARK = 8650
PCPAGE = 8652
PENDING = 5500
SELECT = 5600
PARK = 27300


def word(d, i):
    return unpack_from(">H", d, 2 * i)[0]


# Each address is a glyph ID. The first three words of a SingleSubst
# format 2 subtable are the format, the Coverage offset and the count.
# Address BUS + 3 therefore points at the first substitution value.
class Code:
    """A group of substitution rules, with labels for tracing the compiled bytes."""

    def __init__(self):
        self.tests = []
        self.keys = {}
        self.emit = {}
        self.blocks = []
        self.locations = {}
        self.phase = ""
        self.xfers = []
        self.trans = []

    def label(self, name):
        self.phase = name

    def guard(self, left, values, right):
        """Select substitutions by context. The closest neighbor comes first."""
        self.tests.append((left, values, right, self.phase))

    def change(self, values):
        self.guard([], values, [])

    def key(self, pattern, dst):
        """Reduce a sequence of glyphs to a single glyph."""
        t = tuple(pattern)
        assert t not in self.keys and len(t) >= 2, t
        self.keys[t] = (dst, self.phase)

    def put(self, src, seq):
        """Expand one glyph into a sequence, possibly empty."""
        assert src not in self.emit, src
        self.emit[src] = (list(seq), self.phase)
        return src

    def block(self, rs, cs, f):
        self.blocks.append((list(rs), list(cs), f, self.phase))

    def exchange(self, right, left):
        self.xfers.append((list(right), list(left)))

    def fan(self, m, watch):
        """Propagate a substitution backwards from a marker in the watch set."""
        self.trans.append((m, watch, self.phase))


def chunks(d, limit=3000):
    items = list(d)
    for j in range(0, len(items), limit):
        yield {x: d[x] for x in items[j : j + limit]}


def reader(linker, name, body, index, base=BUS, execute=False):
    """Expose the same bytes through a SingleSubst array of unsigned words."""
    n = len(linker.ops[body][1][index]) // 2
    assert n <= LIMIT, (body, index, n)
    k = linker.alias(name, 1, body, index, w(2, 6 + 2 * n, n), coverage(range(base, base + n)))
    if execute:
        linker.repeat(name)
    return k


def bus(linker, label, rows, seqs):
    # A real native array of GSUB words is used for the control store.
    assert rows and len(rows) < LIMIT - 8, (label, len(rows))
    data = single({BUS + 3 + i: v for i, v in enumerate(rows)})
    name = "program " + label
    linker.op(name, 1, data, False)
    reader(linker, "load " + label, name, 0, execute=True)
    for i, q in enumerate(seqs):
        linker.program.locations[q] = (name, 0, 3 + i)


def indexed(linker, code):
    for kind in ("predicate", "span"):
        if not (code.tests if kind == "predicate" else code.keys):
            continue
        rows = []
        labels = []

        def addr(tag, v, labels=labels, rows=rows):
            labels.append(tag)
            rows.append(v)
            return BUS + len(rows) + 2

        if kind == "predicate":
            tbl = []
            for j, (before, m, r, phase) in enumerate(code.tests):
                tbl.append(rev(before, {k: addr((phase, j, k), v) for k, v in m.items()}, r))
            linker.op("match predicate", 8, tbl)
        else:
            tbl = {p: addr((phase, p), v) for p, (v, phase) in code.keys.items()}
            linker.lig("match span", tbl)
        bus(linker, kind, rows, labels)


def dispatch(pageids, lo, n):
    size = len(pageids)
    cov = coverage(range(TAG, TAG + size))
    cls = w(
        2,
        size + 1,
        *(v for i in range(size) for v in (TAG + i, TAG + i, i + 1)),
        lo,
        lo + n - 1,
        size + 1,
    )
    h = 8 + 2 * (size + 2)
    st = h + len(cov) + len(cls)
    return (
        w(2, h, h + len(cov), size + 2, 0, *(st + 14 * i for i in range(size)), 0)
        + cov
        + cls
        + b"".join(w(1, 4, 2, 1, size + 1, 1, r) for r in pageids)
    )


def blocks(linker, code):
    # Factor the operands of dense two-symbol spans into a page and index.
    pages = []
    prefix = {}
    index = {}
    ids = []
    pos = {}
    groups = {}
    for rs, cs, f, phase in code.blocks:
        height = min(len(rs), (LIMIT - 12) // len(cs))
        tup = tuple(cs)
        groups[tup] = max(groups.get(tup, 0), height)
    offsets = {}
    n = 0
    for t, h in groups.items():
        offsets[t] = n
        n += h
    assert n < LIMIT
    for rs, cs, f, phase in code.blocks:
        h = (LIMIT - 12) // len(cs)
        assert h > 0
        base = offsets[tuple(cs)]
        for start in range(0, len(rs), h):
            p = len(pages)
            vals = []
            for i, a in enumerate(rs[start : start + h]):
                assert a not in prefix, (phase, a)
                prefix[a] = [TAG + p, BUS + base + i]
                for j, c in enumerate(cs):
                    index[BUS + base + i, c] = BUS + 3 + i * len(cs) + j
                    vals.append(f(start + i, j))
                pos[a] = (p, 3 + i * len(cs), cs)
            pages.append(
                w(2, 6 + 2 * len(vals), len(vals), *vals)
                + coverage(range(BUS + 3, BUS + 3 + len(vals)))
            )
    assert TAG + len(pages) < BUS
    linker.op("program grid", 1, pages, False)
    linker.grid = pos
    for p in range(len(pages)):
        ids.append(reader(linker, "cell " + str(p), "program grid", p))
    # Form an address only when both operands are present. In particular,
    # a final unpaired element passes through unchanged.
    heads = {v: BUS + j for j, v in enumerate(prefix)}
    tests = [rev([], {a: heads[a] for a in rs}, [cs]) for rs, cs, _, _ in code.blocks]
    linker.op("pair guard", 8, tests)
    linker.op(
        "split address",
        2,
        [multiple(m) for m in chunks({heads[a]: v for a, v in prefix.items()})],
    )
    linker.lig("form address", index)
    linker.op("load grid", 5, dispatch(ids, BUS + 3, LIMIT - 3))
    linker.op("drop page", 2, multiple({TAG + p: [] for p in range(len(pages))}))


def sequences(linker, code):
    src = sorted(code.emit)
    groups = []
    pending = {}
    cost = 5
    for k in src:
        seq, _ = code.emit[k]
        if cost + 3 + len(seq) >= 20800:
            groups.append(pending)
            pending = {}
            cost = 5
        pending[k] = seq
        cost += 3 + len(seq)
    if pending:
        groups.append(pending)
    for page, sub in enumerate(groups):
        body = "program sequence " + str(page)
        data = multiple(sub)
        linker.op(body, 2, data, False)
        m = {}
        for j, k in enumerate(sub):
            pos = word(data, 3 + j) // 2
            assert word(data, pos) == len(sub[k])
            m[k] = [BUS + pos + 1 + i for i in range(word(data, pos))]
            linker.program.locations[code.emit[k][1], k] = (body, 0, pos + 1)
        linker.op("sequence index " + str(page), 2, [multiple(t) for t in chunks(m, 1600)])
        reader(linker, "load sequence " + str(page), body, 0, execute=True)


def broadcast(linker, code):
    rows = []
    labels = []
    tabs = []
    for j, (m, watch, phase) in enumerate(code.trans):
        src = {}
        for k, v in m.items():
            src[k] = BUS + 3 + len(rows)
            rows.append(v)
            labels.append((phase, "fan", j, k))
        tabs.append(rev([], src, [[*watch, *src.values()]]))
    linker.op("select vector", 8, tabs)
    bus(linker, "vector", rows, labels)


def network(linker, code):
    # Generic stable partition of two interleaved fields, with no observation
    # of field contents. Pair codes carry the permuted two-symbol indices.
    pairs = [(x, y) for xs, ys in code.xfers for x in xs for y in ys]
    assert len(pairs) < LIMIT - 8, len(pairs)
    linker.lig("pair index", {pair: BUS + 3 + i for i, pair in enumerate(pairs)})
    bus(
        linker,
        "permutation",
        [BUS + i for i in range(len(pairs))],
        [("pair", x, y) for x, y in pairs],
    )
    linker.op(
        "unpack",
        2,
        [
            multiple(part)
            for part in chunks({BUS + i: [y, x] for i, (x, y) in enumerate(pairs)}, 7500)
        ],
    )
    for _ in range(31):
        linker.repeat("pair index", "load permutation", "unpack")


class Region:
    """Qualify lookup names and relocate aliases within one instruction group."""

    def __init__(self, linker, c, name):
        self.linker = linker
        self.code = c
        self.name = name + "/"

    def __getattr__(self, key):
        return getattr(self.linker, key)

    def op(self, name, *args, **kw):
        return self.linker.op(self.name + name, *args, **kw)

    def alias(self, name, kind, source, *args):
        return self.linker.alias(self.name + name, kind, self.name + source, *args)

    def repeat(self, *args):
        return self.linker.repeat(*(self.name + k for k in args))

    def lig(self, name, m):
        return self.linker.lig(self.name + name, m)

    @property
    def ops(self):
        class Access:
            def __getitem__(_, name):
                return self.linker.ops[self.name + name]

        return Access()

    @property
    def program(self):
        return self.code


def run(linker, name, code, limit=1):
    """Compile a named group and defer execution order to the clock."""
    # Same interpreter, specializing only the address index and omitting
    # empty ports. The program supplies continuations (including loop exits).
    r = Region(linker, code, name)
    start = len(linker.roots)
    if code.trans:
        broadcast(r, code)
    indexed(r, code)
    if code.blocks:
        blocks(r, code)
    if code.emit:
        sequences(r, code)
    if code.xfers:
        network(r, code)
    end = len(linker.roots)
    slots = [linker.order[i - linker.count] for i in linker.roots[start:end]]
    del linker.roots[start:]
    linker.regions[name] = (
        code,
        getattr(r, "grid", {}),
        start,
        len(linker.roots),
        slots,
        limit,
    )


def clock(linker, registers):
    """Thread the instruction store. PC selects a real ContextSubst.
    The next two payload words are the issue port and its continuation.
    A mismatched port stays pending. Even identical arithmetic passes
    require a fresh fetch. There are no application-specific host calls.
    """
    registers = sorted(set(registers))
    assert PARK + len(registers) < BUS, len(registers)
    park = {v: PARK + i for i, v in enumerate(registers)}
    active = {v: k for k, v in park.items()}
    order = list(linker.regions)
    pc = 0
    program = {}
    for j, name in enumerate(order):
        limit = linker.regions[name][-1]
        linker.regions[name][0].pc = pc
        program[PC + pc] = [SELECT + j, PENDING + pc + int(limit == 1)]
        pc += 1
    assert pc < 100 and len(order) < 100
    linker.program_order = order
    linker.instructions = program
    # Native controller and interpreted controller share a single backing
    # store. A rule pc -> (0,child) calls a MultipleSubst with a two-word
    # result. Fetch and decode the actual Context and Multiple on the guest.
    fetch = controller(linker, program, order)
    linker.op("stall", 1, single(park), False)
    linker.op("restore", 1, single(active), False)
    linker.program_phases = {}
    for j, name in enumerate(order):
        _code, grid, _, _, slots, n = linker.regions[name]
        op = SELECT + j
        wake = "issue " + name
        done = "commit " + name
        linker.op(wake, 8, rev([], active, [[*registers, op]]), False)
        # The next address is live data. Jumping over a block leaves
        # its registers parked throughout that block's physical slots.
        # A self target is a back edge. Counter and PC are ordinary cells.
        # The two-word continuation record is also used to enter a loop.
        m = {}
        tails = {}
        for bank, pend in [(HOST, PENDING), (PC, VP)]:

            def ret(pattern, result, m=m, tails=tails):
                if len(result) == 1:
                    m[pattern] = result[0]
                else:
                    m[pattern] = stamp = 2450 + len(tails)
                    tails[stamp] = result

            for i in range(PC_CAPACITY):
                pat = (op, pend + i)
                if i == j and n > 1:
                    ret(pat + (8610 + 1,), [bank + j + 1])
                    for count in range(2, n + 1):
                        ret(pat + (8610 + count,), [bank + j, 8610 + count - 1])
                else:
                    size = linker.regions[order[i]][-1] if i < pc else 1
                    ret(pat, [bank + i] + ([8610 + size] if size > 1 else []))
        linker.op(done, 4, ligatures(m.items()), False)
        finish = [done]
        if tails:
            cont = "resume " + name
            linker.op(cont, 2, multiple(tails), False)
            finish.append(cont)
        gate = "stall"
        if j + 1 == len(order):
            gate = "park terminal operands"
            linker.op(gate, 1, single({q: park[q] for q in grid}), False)
        start = len(linker.roots)
        for _ in range(n):
            linker.repeat(*fetch, gate, wake, *slots)
            if j + 1 < len(order):
                linker.repeat("restore")
            linker.repeat(*finish)
        linker.program_phases[name] = (start, len(linker.roots))
    linker.op("halt", 2, multiple({PC + pc: [], HOST + pc: []}))


def controller(linker, program, order):
    """Follow the native directory and relative offsets during shaping."""
    from native import ARENA, INDEX, RAM_BASE, SIZE, Directory

    d = Directory(linker)
    n = len(order)
    assert n < PC_CAPACITY

    def put(name, kind, data):
        return linker.op(name, kind, data, False)

    def group(name, tests, actions):
        return put(name, 5, ctx(tests, actions))

    actions = ["action " + name for name in order]
    ids = [put(name, 2, multiple({HOST + i: program[PC + i]}))
           for i, name in enumerate(actions)]
    # SequenceContext Format 1 indexes rule sets through the coverage index.
    # One matching rule for a single PC per set, with an arbitrary placement.
    from tables import storage
    sets = [w(1, 4, 1, 1, 0, ident) for ident in ids]
    cov = coverage(range(HOST, HOST + n))
    body = storage(w(1, 6 + 2 * n + sum(map(len, sets)), n), sets) + cov
    root = put("controller", 5, body)
    group("enter controller", [range(HOST, HOST + PC_CAPACITY)], [(0, root)])
    linker.control = (actions, "controller", RAM_BASE)
    mem = put("memory", 1, b"")
    put("directory", 1, b"")
    linker.order.extend(["directory alias"] * 8)
    anywhere = range(65534)
    pointers = range(RAM_BASE, RAM_BASE + SIZE // 2)
    delta_ids = {}

    def delta(value):
        if value not in delta_ids:
            table = w(1, 6, value % 65536) + coverage(anywhere)
            delta_ids[value] = put(f"plus {value}", 1, table)
        return delta_ids[value]

    transfers = {}

    def transfer(name, src, dest, bits, half=True, sign=1):
        """Transfer a register into others one hexadecimal digit at a time.

        Each match removes the most significant remaining digit. For a
        byte offset, bit zero remains as a check on word alignment.
        The same arithmetic serves every supported address.
        """
        positions = [j - src for j in dest]
        rows = []
        radix_bits = 4
        key = (tuple(positions), half, sign, bits)
        calls = (bits - int(half) + radix_bits - 1) // radix_bits
        if key in transfers:
            return [(src, transfers[key])] * calls
        for b in reversed(range(int(half), bits, radix_bits)):
            digit = min(radix_bits, bits - b)
            for digit_value in reversed(range(1, 1 << digit)):
                v = digit_value << b
                ops = [(0, delta(-v))]
                ops.extend((j, delta(sign * (v >> int(half)))) for j in positions)
                tests = [range(v, v + (1 << b))] + [anywhere] * max(positions)
                rows.append(ctx(tests, ops))
        ident = put(name, 5, rows)
        transfers[key] = ident
        return [(src, ident)] * calls

    tag = 44000
    current = range(tag, tag + PC_CAPACITY)
    index = INDEX + root - d.first
    base = RAM_BASE
    # Format 1 uses the coverage index to locate a SequenceRuleSet.
    # All supported first glyphs belong to a single contiguous range.
    # Offset of pointer = 3 + (HOST + i) - rangeStart, in 16-bit words.
    bias = 32
    frames = {}
    for i in range(PC_CAPACITY):
        seed = [base + j for j in (3, 1, 2, 3 + i + bias, 0, 1, 0, 1, 2, 3)]
        frames[PC + i] = [tag + i, index, *seed, PCMARK]
    put("begin read", 2, multiple(frames))
    # Registers 1..11: header, table, coverage, range start, RuleSet,
    # rule count, rule offset, input count, action count, sequence, child.
    # Decode header and table from their respective bases. Each loaded
    # offset then advances only the pointers relative to that structure.
    scan = [(1, delta(-ARENA))]
    scan += transfer("root header", 1, range(2, 12), 11)
    scan += [(2, mem)] + transfer("root body", 2, range(3, 12), 11)
    scan += [(3, mem)] + transfer("root coverage", 3, [4], 11)
    scan += [(4, mem), (4, delta(bias - HOST))]
    scan += transfer("range start", 4, [5], 6, half=False, sign=-1)
    scan += [(5, mem)] + transfer("set offset", 5, range(6, 12), 11)
    scan += [(6, mem), (7, mem)] + transfer("rule offset", 7, range(8, 12), 11)
    scan += [(j, mem) for j in range(8, 12)]
    good = put("check rule", 4, ligatures([
        ((tag + i, 0, 0, 0, 0, 0, 1, 0, 1, 1, 0), tag + i) for i in range(PC_CAPACITY)]))
    scan += [(0, good)]
    header_range = range(ARENA, ARENA + SIZE)
    group("find child", [current, header_range] + [pointers] * 10, scan)
    # [tag, offset, ptr to table, ptr to sequence, ptr to Coverage, count,
    #  three Coverage words, three output words]
    seeds = [base + j for j in (3, 3, 1, 2, 0, 1, 2, 0, 1, 2)]
    setup = put("add registers", 2, multiple({PCMARK: seeds}))
    # The input glyph for lookup i is INDEX + (i - directory.first).
    # The following directory pass replaces it with the actual Offset16.
    group("convert ID", [current, range(d.first, d.first + d.count), PCMARK],
          [(1, delta(INDEX - d.first)), (2, setup)])

    child = [(1, delta(-ARENA))]
    child += transfer("child header", 1, range(2, 12), 11)
    child += [(2, mem)] + transfer("child table", 2, range(3, 12), 11)
    child += [(3, mem), (4, mem), (5, mem)]
    child += transfer("coverage offset", 4, range(6, 9), 11)
    child += transfer("sequence offset", 3, range(9, 12), 11)
    child += [(j, mem) for j in range(6, 9)]
    accept = put("accept", 4, ligatures([
        ((tag + i, 0, 0, 0, 0, 1, 1, 1, HOST + i), PCPAGE) for i in range(PC_CAPACITY)]))
    child += [(0, accept)]
    group("read action", [current, header_range] + [pointers] * 10, child)
    end = put("retire", 2, multiple({PCPAGE: [], 2: []}))
    group("return", [PCPAGE, 2, range(SELECT, SELECT + n), range(PENDING, PENDING + PC_CAPACITY)],
          [(3, delta(VP - PENDING)), (1, end), (0, end)])
    return ["enter controller", "begin read", "directory", "find child",
            "convert ID", "directory", "read action", "memory", "return"]


def bundle(linker, name, pipeline, repeat=1):
    """Issue a list of generic instruction groups on one controller tick.
    Groups retain their individual program addresses for byte-level tracing.
    The same group can occur more than once within an issue sequence.
    """
    pieces = {s: linker.regions.pop(s) for s in dict.fromkeys(pipeline)}
    if not hasattr(linker, "groups"):
        linker.groups = {}
    linker.groups.update(pieces)
    first = pieces[pipeline[0]]
    linker.regions[name] = (*first[:4], [op for s in pipeline for op in pieces[s][4]], repeat)


def scan(code, states, cells, transition, last=None, initial=0):
    """Reverse finite-state transducer on a contiguous range of cells.
    Each destination is an address in the indexed predicate store. While
    scanning right to left, the *address* at the next cell carries state.
    Only the subsequent normal load turns addresses into return values.
    """
    offset = BUS + 3 + sum(len(m) for _, m, _, _ in code.tests)
    groups = {i: [] for i in states}
    table = []
    for state in [i for i in states if i != initial] + [initial]:
        values = {}
        for cell in cells:
            new, value = transition(cell, state)
            groups[new].append(offset)
            offset += 1
            values[cell] = value
        table.append((state, values))
    for state, values in table:
        if state == initial:
            code.change(values)
        elif groups[state]:
            code.guard([], values, [groups[state]])
        else:
            raise ValueError("unreachable scan state")
    if last:
        last(groups)


def chained(left, src, right, lookup):
    """An indexed predicate applied at one position by a packet instruction."""
    parts = [coverage(t) for t in [*left, src, *right]]
    at = 14 + 2 * len(parts)
    offsets = []
    for part in parts:
        offsets.append(at)
        at += len(part)
    i = len(left)
    return w(
        3, i, *offsets[:i], 1, offsets[i], len(right), *offsets[i + 1 :], 1, 0, lookup
    ) + b"".join(parts)


def row_step(linker, name, code):
    """Lower the same predicate store to a callable right-to-left sweep.
    The caller supplies the SequenceIndexes of a fixed-width row. The
    addresses survive until the entire row has propagated its carry.
    """
    r = Region(linker, code, name)
    rows = []
    labels = []
    rules = []
    for j, (before, m, t, phase) in enumerate(code.tests):
        values = {}
        for src, dest in m.items():
            values[src] = BUS + 3 + len(rows)
            labels.append((phase, j, src))
            rows.append(dest)
        route = r.op("index " + str(j), 1, single(values), False)
        rules.append(chained(before, values, t, route))
    lookup = r.op("lookup", 6, rules, False)
    bus(r, "predicate", rows, labels)
    load = linker.roots.pop()

    def visit(indices):
        indices = list(indices)
        return [(i, lookup) for i in reversed(indices)] + [(i, load) for i in indices]

    if not hasattr(linker, "groups"):
        linker.groups = {}
    linker.groups[name] = (code, {}, 0, 0, [], 1)
    return visit


def packet_step(linker, name, cells, actions, code, indices):
    """Apply the ordered sweeps, then consume/expand the end cells. Child
    calls execute only when the packet matches, on the current tape."""
    r = Region(linker, code, name)
    start = len(linker.roots)
    sequences(r, code)
    index, _load = linker.roots[start:]
    del linker.roots[start:]
    actions = actions + [(p, index) for p in indices]
    r.op("packet", 5, ctx(cells, actions))
    if any(seq for seq, _ in code.emit.values()):
        r.repeat("load sequence 0")
    slots = [linker.order[i - linker.count] for i in linker.roots[start:]]
    del linker.roots[start:]
    linker.regions[name] = (code, {}, start, start, slots, 1)
