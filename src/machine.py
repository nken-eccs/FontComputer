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
REPEAT = 8460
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
            for part in chunks({BUS + i: [y, x] for i, (x, y) in enumerate(pairs)}, 8000)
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


def merge_predicates(linker):
    """Merge adjacent reverse substitutions with the same context."""
    from tables import words

    def combine(group):
        if isinstance(group, bytes):
            return group
        (left, right, tail), mapping = group
        keys = sorted(mapping)
        first = 10 + 2 * (left + right + len(keys))
        header = coverage(keys)
        offsets = []
        cursor = 0
        for _ in range(left + right):
            offsets.append(first + len(header) + 2 * cursor)
            width = 1 if tail[cursor] == 1 else 3
            cursor += 2 + width * tail[cursor + 1]
        rule = w(1, first, left, *offsets[:left], right, *offsets[left:],
                 len(keys), *(mapping[k] for k in keys))
        return rule + header + w(*tail)

    for kind, tables in linker.ops.values():
        if kind != 8 or len(tables) < 2:
            continue
        packed = []
        for table in tables:
            row = words(table)
            start = row[1] // 2
            if row[start:start + 2] != (1, 1):
                packed.append(table)
                continue
            tests = row[2], row[3 + row[2]], row[start + 3:]
            source, target = row[start + 2], row[start - 1]
            if packed and isinstance(packed[-1], tuple) and packed[-1][0] == tests:
                packed[-1][1].setdefault(source, target)
            else:
                packed.append((tests, {source: target}))
        tables[:] = [combine(group) for group in packed]


def clock(linker, registers):
    """Thread the instruction store. PC selects a real ContextSubst.
    The next two payload words are the issue port and its continuation.
    A mismatched port stays pending. A loop can reuse its decoded
    action if the match is independent of its counter.
    """
    merge_predicates(linker)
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
    # store. PC 0 first calls the interpreter's increment lookup, then
    # chooses the issue port and continuation from the new glyph ID.
    fetch = controller(linker, program, order)
    # Most commands select the next instruction in order. Do not park
    # and immediately restore every register in the common case.
    # First mask register runs that do not end in any issue port.
    ports = range(SELECT, SELECT + len(order))
    inactive = set(range(65534)).difference(registers, ports)
    linker.op("stall", 8, rev([], park, [inactive]), False)
    linker.op("restore", 1, single(active), False)
    linker.program_phases = {}
    for j, name in enumerate(order):
        _code, grid, _, _, slots, n = linker.regions[name]
        op = SELECT + j
        wake = "issue " + name
        done = "commit " + name
        if j + 1 == len(order):
            linker.op(wake, 8, rev([], active, [[*registers, op]]), False)
        else:
            # Other issue ports stay idle. Reverse matching propagates a
            # parked register back to the beginning of its run.
            skip = [*active, *(p for p in ports if p != op)]
            linker.op(wake, 8, rev([], park, [skip]), False)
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
                    m[pattern] = stamp = 2400 + len(tails)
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
        if n > 1:
            # A memoized instruction is valid while count > stop.
            # When count reaches stop the guest re-reads the program.
            for stop in range(n):
                pat = (op, REPEAT + stop)
                next_pc = [PC + j, 8610 + stop] if stop else [PC + j + 1]
                ret(pat + (8611 + stop,), next_pc)
                for count in range(stop + 2, n + 1):
                    ret(pat + (8610 + count,), [*pat, 8609 + count])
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
        # These dense loads now run through the controller's GSUB decoder.
        # Keep the target lookup bodies in place as its source of data.
        loads = {"zip/load predicate": "vm columns", "segments/load grid": "vm strokes"}
        slots = [loads.get(slot, slot) for slot in slots]
        for _ in range(n):
            linker.repeat(*fetch, gate, wake, *slots)
            if j + 1 < len(order):
                linker.repeat("restore")
            linker.repeat(*finish)
        linker.program_phases[name] = (start, len(linker.roots))
    # Deferred reverse-context predicates are only invoked as root passes.
    # Keep one directory slot per scheduled pass, not an extra copy of all
    # of their subtables under the unused construction-time lookup ID.
    scheduled = set(linker.roots)
    for index in linker.roots:
        name = linker.order[index - linker.count]
        if name.endswith("/match predicate") and linker.first[name] not in scheduled:
            base = linker.first[name] - linker.count
            assert linker.order[base] == name and linker.ops[name][0] == 8
            linker.order[base] = "directory alias"
            linker.first[name] = index
    # Schedule a small predicate at each repeated pass. Its single call
    # shares the same large subtable across all positions in the schedule.
    from interpreter import FRAME_TAGS

    def gate(source, guards, wrapper=None):
        wrapper = wrapper or source + " gate"
        linker.op(wrapper, 5, ctx(guards, [(0, linker.first[source])]), False)
        for index in linker.roots:
            if linker.order[index - linker.count] == source:
                linker.order[index - linker.count] = wrapper

    for source in ("copy/unpack", "duplicate/unpack"):
        gate(source, [range(BUS, BUS + LIMIT)], source.replace("unpack", "expand"))
    gate("evaluate/form address", [range(38000, 38049)])
    gate("duplicate/pair index", [range(9070, 18427), range(18032, 18127)])
    gate("vm continue", [FRAME_TAGS])
    gate("vm execute", [FRAME_TAGS, 1])
    gate("vm retire", [FRAME_TAGS])

    shared = {"copy/pair index", "copy/unpack", "duplicate/pair index", "duplicate/unpack"}
    for i, name in enumerate(linker.order, linker.count):
        if name in shared and linker.first[name] != i and i not in scheduled:
            linker.order[i - linker.count] = "directory alias"
    link_controller(linker, order)
    linker.op("halt", 2, multiple({PC + pc: [], HOST + pc: []}))


def controller(linker, program, order):
    """Follow the native directory and relative offsets during shaping."""
    from native import RAM_BASE, Directory

    d = Directory(linker)
    n = len(order)
    assert n < PC_CAPACITY

    def put(name, kind, data):
        return linker.op(name, kind, data, False)

    def group(name, tests, actions):
        return put(name, 5, ctx(tests, actions))

    actions = ["action " + name for name in order]
    # Boot first uses the very same increment lookup as the interpreter.
    # Its result is the key that distinguishes recognition from plain text.
    for i, name in enumerate(actions):
        rows = {HOST + i: program[PC + i]}
        if i == 0:
            rows = {HOST + 1: program[PC], HOST + 2: program[PC + 1]}
        put(name, 2, multiple(rows))
    root = put("controller", 5, b"")
    group("enter controller", [range(HOST, HOST + PC_CAPACITY)], [(0, root)])
    linker.control = (actions, "controller", RAM_BASE)
    mem = put("memory", 1, b"")
    put("directory", 1, b"")
    linker.order.extend(["directory alias"] * 8)
    from native import PAGES
    for page in range(1, PAGES):
        put("memory " + str(page), 1, b"")
    from interpreter import compile_reader
    fetch = compile_reader(linker, mem, root)
    targets = [*range(HOST, HOST + PC_CAPACITY), *range(PC - 1, PC + PC_CAPACITY)]
    entry = ctx([targets], [(0, root), (0, linker.first["vm tick"])])
    linker.ops["enter controller"] = (5, [entry])
    return ["enter controller", *fetch]


def link_controller(linker, order):
    """Resolve the controller's self-references once its clock is linked."""
    from tables import storage

    n = len(order)
    ids = [linker.first["action " + name] for name in order]
    sets = [w(1, 4, 1, 1, 0, ident) for ident in ids]
    sets[0] = w(1, 4, 1, 2, 0, linker.first["vm plus 1"], 0, ids[0])
    # To find the key for the next boot stage, call this same controller
    # with the preceding PC and feed the returned pair to the actual
    # ligature that advances that stage. The two calls have different
    # pending records. Preserve both cursors until their children return.
    for pc in range(1, 3):
        name = "commit " + order[pc - 1]
        commit = next(i for i in linker.roots if linker.order[i - linker.count] == name)
        records = [linker.first["vm decrement 1"], linker.first["controller"],
                   commit, ids[pc]]
        sets[pc] = w(1, 4, 1, len(records), *(v for k in records for v in (0, k)))
    cov = coverage(range(HOST, HOST + n))
    body = storage(w(1, 6 + 2 * n + sum(map(len, sets)), n), sets) + cov
    linker.ops["controller"] = (5, [body])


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


def select_row(linker, name, width, alternatives):
    """Use one leading cell to select a substitution for the entire row.

    Each column can be updated independently after the selector is known.
    A column outside the selected map stays unchanged.
    """
    tables = []
    for label, selector, values in alternatives:
        target = linker.op(f"{name}/{label}", 1, single(values), False)
        tables.append(ctx([selector] + [range(65534)] * width,
                          [(i, target) for i in range(width + 1)]))
    return [(0, linker.op(name, 5, tables, False))]


def packet_step(linker, name, cells, actions, code, indices, *, alternatives=None):
    """Apply the ordered sweeps, then consume/expand the end cells. Child
    calls execute only when the packet matches, on the current tape."""
    r = Region(linker, code, name)
    start = len(linker.roots)
    sequences(r, code)
    index, _load = linker.roots[start:]
    del linker.roots[start:]
    consume = [(p, index) for p in indices]
    actions = actions + consume
    if alternatives is not None:
        # Share one dispatch across all scheduled copies of this packet.
        prepare, rules = alternatives(consume)
        rules.append(ctx(cells, actions))
        actions = prepare + [(0, r.op("choose sweep", 5, rules, False))]
    r.op("packet", 5, ctx(cells, actions))
    if any(seq for seq, _ in code.emit.values()):
        r.repeat("load sequence 0")
    slots = [linker.order[i - linker.count] for i in linker.roots[start:]]
    del linker.roots[start:]
    linker.regions[name] = (code, {}, start, start, slots, 1)
