"""The GSUB stack processor used by the byte-oriented reader.

All instructions execute on live glyphs. The code store is a MultipleSubst.
Each of its rows emits an opcode, the next instruction address and operands.
No row is selected by a guest lookup number.
"""
from struct import pack_into, unpack_from
from tables import w, words, ctx, ligatures, multiple, coverage
from interpreter import ANY, BANK

BASE = 46000
STOP = 45999
WINDOW = 44
SCRIPT = 11289
FEATURE = SCRIPT + 17
REQUEST = 104
# Slot 56 belongs to the original program. Other inactive directory
# entries provide 46 more chances to continue the same live request.
RESUME = (*range(14, 16), *range(57, 101))


class Processor:
    def __init__(self, p):
        self.p = p
        self.slots = iter(range(126, 100, -1))
        self.ids = {}
        self.extra = iter((*range(55, 24, -1), *range(19, 15, -1)))
        self.rules = {}
        self.codes = {}
        self.dispatch = []

    def new(self, label, kind, tables, *, auxiliary=False):
        if label not in self.ids:
            self.ids[label] = next(self.extra if auxiliary else self.slots)
        self.rules[label] = kind, list(tables)
        return self.ids[label]

    def call(self, name):
        return self.p.first["vm " + name]

    def inc(self, amount):
        return self.call(f"plus {amount}")

    def move(self, distance, right, bits):
        """Consume one nonzero digit per call in a fixed-width window."""
        name = f"{'right' if right else 'left'} {distance}"
        ident = self.new(name, 5, [])
        a, b = (0, distance) if right else (distance, 0)
        # The bit ranges are disjoint. Testing small values first avoids
        # repeatedly traversing the whole transfer window on small loads.
        # For long transfers peel a whole base-four digit. Each
        # nonzero digit requires exactly one pair of adjustments.
        radix = 2 if distance == WINDOW + 2 else 1
        for i in range(0, bits, radix):
            for digit in range(1, 1 << radix):
                v = digit << i
                guard = [ANY] * (distance + 1)
                guard[a] = range(v, min(65534, v + (1 << i)))
                steps = [(b, self.inc(v))]
                if i:
                    shift = self.inc(-v) if v > 2 else self.call("decrement 2")
                    steps += [(a, shift), (0, ident)]
                self.rules[name][1].append(ctx(guard, steps))
        return ident

    def operations(self):
        dup, pop, zero = map(self.call, ("duplicate", "pop", "zero"))
        window = WINDOW
        gap = window + 2
        push = self.move(gap, True, 16)
        pull = self.move(gap, False, 16)
        short = self.move(2, False, 16)
        # One transfer window is enough for a dynamically indexed stack.
        # Padding moves the requested slot to a fixed distance. Recurse
        # past a complete window for an index outside that interval.
        padding = self.new("align", 2, [multiple({
            i: [i] * (window + 1 - i) for i in range(window)})])
        fold = self.new("collapse", 4, ligatures(
            ((i,) * (window + 1 - i), 0) for i in range(window)))
        # The slot handlers are called on [value, index, data...].
        handlers = {}
        for op in ["get", "put", "insert", "remove"]:
            target = self.new(op, 5, [])
            handlers[op] = target
            local = []
            if op == "get":
                local += [(gap, dup), (0, pull), (gap, pop)]
            elif op == "remove":
                local += [(gap, pop)]
            else:
                if op == "insert":
                    local.append((gap, dup))
                local += [(gap, zero), (0, push)]
            aligned = self.new("aligned " + op, 5, [ctx([ANY] * (gap + 1), local)])
            local = [(1, padding), (0, aligned), (1, fold)]
            # Insert two temporary cells just before the suffix. The caller
            # may lose its scratch values during transfer. Only get returns one.
            end = window + 2
            far = [(end, dup), (end, zero), (end, dup)]
            # Transfer the operand and its reduced index to the next window.
            far += [(1, self.inc(-32)), (1, self.inc(-8)), (1, self.inc(-4))]
            far += [(0, push), (1, push)]
            if op == "get":
                far += [(0, zero)]
            far += [(end, target)]
            if op == "get":
                far += [(0, pull)]
            far += [(end, pop), (end, pop)]
            self.rules[op][1].extend([
                ctx([ANY, range(window), ANY], local),
                ctx([ANY, range(window, 65534)] + [ANY] * (window + 1), far)])
        compare = self.new("compare", 5, [])
        for i in reversed(range(16)):
            v = 1 << i
            high = range(v, min(65534, 2 * v))
            low = range(v)
            rows = self.rules["compare"][1]
            if i:
                minus = self.inc(-v) if i > 1 else self.call("decrement 2")
                rows.append(ctx([high, high], [(0, minus), (1, minus), (0, compare)]))
            rows.append(ctx([high, low], [(1, zero), (1, self.inc(1))]))
            rows.append(ctx([low, high], [(1, zero), (1, self.inc(2))]))
        self.rules["compare"][1].append(ctx([ANY, ANY], [(1, zero)]))

        def emit(label, extra, actions):
            opcode = self.codes.setdefault(label, len(self.codes) + 1)
            self.dispatch.append(ctx([opcode, ANY, *extra], actions))

        def remove(pos, n=1):
            return [(pos, pop)] * n

        # A get leaves the read value in a new stack cell. A put takes
        # the new value from the cell following the index.
        scratch = [(2, dup), (2, zero)]
        emit("load", [ANY, ANY], scratch + [(2, handlers["get"])] + remove(3) + remove(0))
        for op in ["put", "insert"]:
            emit(op, [ANY] * 3, scratch + [(2, short), (4, pop), (2, handlers[op])]
                 + remove(2, 2) + remove(0))
        emit("remove", [ANY] * 2, scratch + [(2, handlers["remove"])]
             + remove(2, 2) + remove(0))
        for label, target in (("add", "call sum"), ("delta", "call signed"), ("cmp", "compare")):
            ident = compare if label == "cmp" else self.call(target)
            emit(label, [ANY, ANY], [(2, ident), (2, pop), (0, pop)])
        # Subtraction requires lhs >= rhs. Remove a common high bit first.
        half = self.inc(-32768)
        emit("sub", [range(32768, 65534), ANY],
             [(2, half), (3, half), (2, self.call("call subtract")), (2, pop), (0, pop)])
        emit("sub", [ANY, ANY], [(2, self.call("call subtract")), (2, pop), (0, pop)])
        emit("high", [range(32768, 65534)], [(2, zero), (2, self.inc(1)), (0, pop)])
        emit("high", [ANY], [(2, zero), (0, pop)])
        emit("low", [range(32768, 65534)], [(2, half), (0, pop)])
        emit("low", [ANY], [(0, pop)])
        for label, target in (("half", "call half"), ("word", "word")):
            emit(label, [ANY], [(2, self.call(target)), (0, pop)])
        emit("read", [0, range(1, 13)], [(3, self.call("word")), (2, pop), (0, pop)])
        emit("read", [ANY, range(32768, 65534)], [
             (2, self.inc(1)), (3, half), (2, self.inc(BANK)),
             (2, self.call("call read")), (2, pop), (0, pop)])
        emit("read", [ANY, ANY], [(2, self.inc(BANK)), (2, self.call("call read")),
                                  (2, pop), (0, pop)])
        # A conditional row is [opcode, fallthrough, destination, flag...].
        for label, value in (("jz", 0), ("jlt", 1), ("jgt", 2)):
            emit(label, [ANY, value], [(3, pop), (1, pop), (0, pop)])
            emit(label, [ANY, ANY], [(3, pop), (2, pop), (0, pop)])
        for value in (*range(9), 32):
            emit("if " + str(value), [ANY, value], [(3, pop), (1, pop), (0, pop)])
            emit("if " + str(value), [ANY, ANY], [(3, pop), (2, pop), (0, pop)])
        emit("jmp", [], remove(0))
        emit("odd", [range(32768,65534)], [
             (2, half), (2, dup), (2, self.call("call half")), (2, dup),
             (2, self.call("call sum")), (2, pop),
             (2, self.call("call subtract")), (2, pop), (0, pop)])
        emit("odd", [ANY], [(2, dup), (2, self.call("call half")), (2, dup),
             (2, self.call("call sum")), (2, pop),
             (2, self.call("call subtract")), (2, pop), (0, pop)])
        emit("ret", [ANY], remove(0, 2))
        emit("drop", [ANY], [(2, pop), (0, pop)])
        emit("dup", [ANY], [(2, dup), (0, pop)])
        emit("inc", [ANY], [(2, self.inc(1)), (0, pop)])
        emit("dec", [ANY], [(2, self.call("decrement 1")), (0, pop)])
        emit("drop8", [ANY]*8, remove(2, 8) + remove(0))

    def compile(self, program):
        self.operations()
        import sweep
        sweep.install(self)
        import fusion
        fused = fusion.lower(self, program)
        import direct
        direct.install(self)
        import runs
        runs.install(self)
        import history
        history.install(self)
        import packets
        packets.lower(self, program, fused)
        import routes
        branches = self.new("op", 5, routes.index(self))
        bytecode = {}
        for pc, (operation, *args) in enumerate(program, BASE):
            next_pc = pc + 1
            if operation == "jmp":
                next_pc, = args
                args = []
            if operation == "halt":
                next_pc = STOP
                operation = "jmp"
            if operation == "lit":
                operation = "jmp"
            bytecode[pc] = [self.codes[operation], next_pc, *args]
        bytecode.update(fused)
        routes.thread(bytecode, program)
        assert max(bytecode) < 65534
        rom = self.new("code", 2, [multiple(bytecode)])
        pcs = range(BASE, BASE + len(program))
        # Issue four fetch/dispatch pairs at the same live PC. A branch
        # immediately redirects the next fetch. STOP is outside both
        # domains, so the remaining pairs cannot modify a halted tape.
        clock = self.new("step", 5, [ctx([pcs], [(0, rom), (0, branches)] * 4)])
        for n in range(1, 6):
            clock = self.new(f"clock {16**n}", 5, [ctx([pcs], [(0, clock)] * (4 if n == 1 else 64 if n == 5 else 16))])
        # Run a request only at the start of the physical buffer. A guest
        # can contain the *same* marker followed by a valid PC. In that
        # case the first chaining rule consumes the pair without calling
        # the physical clock, even when the guest is the gate itself.
        keys = coverage(STOP) + coverage(pcs)
        ignore = w(3, 1, 16, 2, 26, 32, 0, 0) + coverage(ANY) + keys
        enter = w(3, 0, 2, 18, 24, 0, 1, 1, clock) + keys
        return self.new("request", 6, [ignore, enter])


def install(p, raw, vm):
    """Use existing reserved lookup IDs. Place all code in word-readable pages."""
    origin = raw[:10]
    data = bytearray(raw[10:])
    # Share the last few passes through a single gate. Its operand filter
    # is a product of the first and second component sets. The original
    # ligature table still tests whether the particular pair occurs.
    source = "copy/pair index"
    keys, seconds = [], set()
    for part in p.ops[source][1]:
        row = words(part)
        for off in row[3:3+row[2]]:
            g = off // 2
            for r in row[g+1:g+1+row[g]]:
                seconds.add(row[g+r//2+2])
        c = row[1] // 2
        if row[c] == 1:
            keys.extend(row[c+2:c+2+row[c+1]])
        else:
            for j in range(c+2,c+2+3*row[c+1],3):
                keys.extend(range(row[j],row[j+1]+1))
    assert not seconds.intersection(keys)
    vm.new("pair gate", 5, [ctx([keys, sorted(seconds)], [(0, p.first[source])])])
    passes = [i for i in p.roots if p.order[i-p.count] == source]

    def read(at):
        return unpack_from(">H", data, at)[0]

    def place(at, body):
        assert not any(data[at:at+len(body)]), (at, len(body))
        assert max(words(body)) < 65534
        data[at:at+len(body)] = body

    # The discard-page lookup is a MultipleSubst of empty sequences.
    # These zero words are live counts, even though the bytes look free.
    # Point every row at the last empty sequence before reusing its peers.
    discard = read(2 + 2 * p.first["vm discard page"])
    assert read(discard) == 2 and read(discard + 4) == 1
    sub = discard + read(discard + 6)
    count = read(sub + 4)
    offsets = [read(sub + 6 + 2*i) for i in range(count)]
    assert read(sub) == 1 and not any(read(sub + d) for d in offsets)
    empty = sub + offsets[-1]
    assert sub + offsets[0] == 33936 and empty >= 34216
    for i in range(count):
        pack_into(">H", data, sub + 6 + 2*i, offsets[-1])

    # Present one selected glyph to the interpreter on a four-letter document.
    # Interpret the real selector in place and return its glyph to isolate.
    from glyphs import EDITOR
    selector = p.first["select port"]
    start = vm.new("select input", 2, [multiple({
        EDITOR + 2: [BASE, selector, 0, 1, 0, EDITOR + 2],
    })])
    finish = vm.new("select return", 5, [
        ctx([STOP, 1, 1, 1, 0, ANY], [(0, vm.call("pop"))] * 5)])
    h = read(2 + 2 * p.first["isolate"])
    e = h + read(h + 6 + 2 * (read(h + 4) - 1))
    body = e + unpack_from(">I", data, e + 4)[0]
    assert read(body) == 3 and read(body + 2) == 5
    record = body + 6 + 2 * read(body + 2)
    assert read(record) == 0 and read(record + 2) == selector
    # Splice the three calls into the existing context, preserving every
    # other input and record and leaving the rest of the desktop in place.
    from glyphs import ascii_gids
    n = read(body + 4)
    calls = [(read(record + 4*j), read(record + 4*j + 2)) for j in range(n)]
    operands = [EDITOR + 2] + [ascii_gids] * 4
    original = ctx(operands, calls)
    assert data[body:body+len(original)] == original
    calls[:1] = [(0, start), (0, vm.ids["clock 1048576"]), (0, finish)]
    extended = ctx(operands, calls)
    port = 141 * 65536 + 9000
    place(port, extended)
    pack_into(">I", data, e + 4, port-e)
    assert read(e + 6) < 65534

    pointer = 17460
    heads = {}
    extra = 16920
    for label, (kind, tables) in vm.rules.items():
        size = 6 + 2 * len(tables)
        if (label == "op" or label.startswith("dispatch ")) and extra + size <= 17408:
            heads[label] = extra
            extra += size
            continue
        heads[label] = pointer
        pointer += 6 + 2 * len(tables)
    high = [n * 65536 for n in range(138, 142)]
    for label, (kind, tables) in vm.rules.items():
        h = heads[label]
        offsets = []
        for table in tables:
            assert len(table) < 65512
            n = next(i for i, a in enumerate(high) if a % 65536 + len(table) <= 65512)
            at = high[n]
            high[n] += len(table)
            place(at, table)
            if (at - pointer) % 65536 == 65534:
                pointer += 2
            # The forward ExtensionOffsets can occupy disjoint holes.
            # Preserve the small gap before the context tables.
            for end, restart in ((19440, 20000), (21350, 21350), (21600, 33936), (34016, 34136),
                                 (34216, 64272), (64320, 64332), (64384, 64402), (64448, 64784), (65280, 65468)):
                if end < pointer + 8 <= restart + 7:
                    pointer = restart
            if 65520 < pointer + 8 < 65544:
                pointer = 65536
            if (at - pointer) % 65536 == 65534:
                pointer += 2
            offsets.append(pointer-h)
            place(pointer, w(1, kind) + (at-pointer).to_bytes(4, "big"))
            pointer += 8
        place(h, w(7, 0, len(tables), *offsets))
        addr = 2 + 2 * vm.ids[label]
        assert read(addr) == 32716
        pack_into(">H", data, addr, h)
    assert pointer <= 65536 + 512, pointer
    # Reserve room for the reader within the shaper's subtable limit.
    # Leave the actual pair substitution and its first pass in place.
    assert len(passes) > 210
    for i in passes[-210:]:
        pack_into(">H", data, 2+2*i, heads["pair gate"])
    # The diagnostic entry is a separate required feature. Multiple
    # passes can resume a stack that grew by a whole frame during an
    # earlier pass. A completed request has no live instruction pointer.
    assert vm.ids["request"] == REQUEST
    for i in RESUME:
        assert read(2 + 2*i) == 32716
        pack_into(">H", data, 2 + 2*i, heads["request"])
    script = w(2, 0x4446, 0x4C54, 14, 0x6772, 0x656B, 24,
               4, 0, 0, 0, 0, 4, 0, 0, 1, 0)
    assert 2 * SCRIPT + len(script) == 2 * FEATURE
    passes = (*RESUME, REQUEST)
    ordinary = w(0, len(p.roots), *p.roots)
    tests = w(0, len(passes), *passes)
    features = w(2, 0x6363, 0x6D70, 14, 0x726C, 0x6967, 34016 - 2 * FEATURE)
    payload = script + features + ordinary
    assert 34016 + len(tests) <= 34136
    place(34016, tests)
    assert words(origin) == (1, 0, 22610, 22628, 10)
    start = 2 * SCRIPT
    assert data[start+48:start+48+len(ordinary)] == ordinary
    assert len(payload) == 48 + len(ordinary) and not any(data[start:22600])
    data[start:start+len(payload)] = payload
    import document
    document.install(p, vm, data, read, place)
    assert read(empty) == 0
    assert sum(read(read(2 + 2*i) + 4) for i in range(read(0))) < 16384
    return w(1, 0, 10 + 2*SCRIPT, 10 + 2*FEATURE, 10) + data


def assemble_reader(program, raw):
    from reader import compile_reader
    vm = Processor(program)
    code, _ = compile_reader()
    vm.compile(code)
    return install(program, raw, vm)
