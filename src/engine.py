"""Compile the glyph-register machine for the standalone BOOTBOOTBOOT experiment.

The ordinary desktop uses the controller in machine.py. This smaller machine
interprets a bounded sequence of actual boot lookups. Pointers count 16-bit words.
"""

ALL = (0, 65533)
# Active call and its suspended callers. The top of a continuation is the
# NEXT record, never the address of the child that has just been entered.
MODE, LENGTH, DEPTH = 0, 1, 2
STACK = 3
LEVELS = 3
BASE = STACK + 4 * LEVELS
# Register addresses. Keeping these in order is part of the byte format.
PC, RECORDS, ID, HEAD, SKIP, LEFT, KIND = range(BASE + 1, BASE + 8)
SUBTABLE, FORMAT, REMAINING, TAIL = range(BASE + 8, BASE + 12)
COVERAGE, COVERAGE_FORMAT, LO, HI, INDEX = range(BASE + 12, BASE + 17)
FLAG, TEMP, POSITION, VALUE, COPY = range(BASE + 17, BASE + 22)
BRIDGE = COPY  # The copy temporary is dead during tape I/O.
TAPE = BRIDGE + 4
SIZE = 24
MEM = "Memory"
DIRECTORY = "Directory"
ENTER, SUB, TEST, FETCH, POP, WRITE = 1, 2, 3, 4, 5, 6
CLOCK = 144


def initial(ident, length, scan=False):
    state = [0] * TAPE
    state[MODE] = ENTER
    state[ID] = ident
    state[LENGTH] = length
    if scan:
        # A driver frame has RECORDS=0, impossible for a saved child call.
        # PC=1 waits for a match. Use a one-glyph advance by default.
        assert length > 0
        state[DEPTH] = 1
        state[STACK : STACK + 4] = [ident, 1, 0, length - 1]
    return state


class Machine:
    def __init__(self, cpu):
        self.cpu = cpu
        self.rules = {}
        self.deltas = {}
        for k in [MEM, DIRECTORY, "Fold", "Clear"]:
            cpu.add(k, 1)
        for k in ["Insert", "Erase"]:
            cpu.add(k, 2)
        self.full = set()
        self.program()
        # Narrow transfers only see counts/indices no larger than 64.
        # Share a full-width mover when another call needs the same route.
        for key, rows in self.rules.items():
            if isinstance(key, tuple) and key[0] == "Move" and key not in self.full:
                self.rules[key] = [row for row in rows if row[0][key[1]][0] <= 64]

    def case(self, name, guard, ops):
        if name not in self.rules:
            self.cpu.add(name, 5)
            self.rules[name] = []
        n = max([0, *guard, *(j for j, k in ops)]) + 1
        assert n <= 64, (n, name)
        self.rules[name].append(([guard.get(j, ALL) for j in range(n)], ops))
        return [(0, name)]

    def add(self, j, v):
        v %= 65536
        if v > 65533:
            return self.add(j, v - 65533) + self.add(j, -3)
        if not v:
            return []
        if v not in self.deltas:
            key = "Delta." + str(v)
            self.deltas[v] = key
            self.cpu.add(key, 1)
        return [(j, self.deltas[v])]

    def transfer(self, src, *dest, sign=1, half=False, borrow=False, small=False):
        """Move one register into the destinations by repeated power-of-two additions."""
        positions = [src, *dest] + ([FLAG] if borrow else [])
        base = min(positions)
        x = src - base
        ends = tuple(y - base for y in dest)
        name = ("Move", x, *ends, "s", sign, int(half), FLAG - base if borrow else None)
        if not small:
            self.full.add(name)
        # The low six bits use base 4. Higher positions use individual
        # bits. Every successful move clears the most significant remaining
        # digit before the tail call. At most 13 digits for a uint16;
        # zero falls through without entering another move.
        if name not in self.rules:
            steps = [n << bridge for bridge in range(0, 6, 2) for n in (1, 2, 3)]
            steps.extend(1 << bridge for bridge in range(6, 16))
            for v in reversed(steps):
                ops = []
                if borrow:
                    key = ("Borrow", ends[0], FLAG - base, v)
                    if key not in self.rules:
                        self.case(key, {ends[0]: (0, v - 1)}, self.add(FLAG - base, 1))
                    ops += [(0, key)]
                ops += self.add(x, -v)
                for y in ends:
                    ops += self.add(y, sign * (v // 2 if half else v))
                self.case(name, {x: (v, 65533)}, ops + [(0, name)])
        return [(base, name)]

    def clear(self, *cells):
        return [(i, k) for i in cells for k in ("Fold", "Clear")]

    def program(self):
        """Emit the fetch, match, call, write and return phases of each virtual tick."""
        move, add, clear, case = self.transfer, self.add, self.clear, self.case

        def call(*keys):
            return [(POSITION if k in ("Get", "Put") else 0, k) for k in keys]

        def read(j, offset=0):
            return add(j, offset) + [(j, MEM)]

        def copy(src, *dest, small=False):
            return move(src, *dest, COPY, small=small) + move(COPY, src, small=small)

        def state(src, dst):
            return add(MODE, dst - src)

        def short(src, *dest):
            return move(src, *dest, small=True)

        # Route a virtual address through four intermediate lanes. A transfer
        # only depends on the distance between its ends.
        for i in range(SIZE):
            t = TAPE + i
            bridge = BRIDGE + i % 4

            def route(name, gid, ops, i=i, t=t):
                case(name, {0: i, t - POSITION: gid}, [(j - POSITION, k) for j, k in ops])

            route("Get", ALL, move(t, bridge) + move(bridge, VALUE))
            route("Put", ALL, move(VALUE, bridge) + move(bridge, t))
            case("Grow", {POSITION: i, t: 0}, [(t, "Insert")] + add(LENGTH, 1))
            case("Shrink", {POSITION: i, t: 0}, [(t, "Erase")] + add(LENGTH, -1))
        # Directory is a link map of word addresses. Header, offsets,
        # coverage and records are subsequently read from live bytes.
        enter = clear(HEAD, SKIP, LEFT, KIND) + [(ID, DIRECTORY)] + move(ID, HEAD, KIND, LEFT)
        enter += read(KIND) + read(LEFT, 2) + state(ENTER, SUB)
        case("Enter", {}, enter)
        # Skip contexts that cross the right edge, including the longer
        # prefix preceding a shorter valid rule in the lookup.
        reject = add(LEFT, -1) + add(SKIP, 1) + state(TEST, SUB)
        case("Reject", {}, reject)
        case(
            "Width",
            {KIND: 5},
            copy(LENGTH, TEMP, small=True)
            + copy(BASE, COVERAGE, small=True)
            + move(COVERAGE, TEMP, sign=-1, small=True)
            + copy(REMAINING, COVERAGE, small=True)
            + move(COVERAGE, TEMP, sign=-1, borrow=True, small=True)
            + call("CheckWidth")
            + clear(TEMP),
        )
        case("CheckWidth", {FLAG: (1, 65533)}, call("Reject"))
        case("CheckWidth", {}, short(TEMP, TAIL))
        case("Sub", {LEFT: 0}, state(SUB, POP))
        inspect_subtable = clear(
            SUBTABLE, FORMAT, REMAINING, RECORDS, TAIL, PC, POSITION, COVERAGE, FLAG
        )
        inspect_subtable += (
            copy(HEAD, SUBTABLE, TEMP)
            + copy(SKIP, TEMP)
            + read(TEMP, 3)
            + move(TEMP, SUBTABLE, half=True)
        )
        inspect_subtable += (
            copy(SUBTABLE, FORMAT, REMAINING, RECORDS, PC)
            + read(FORMAT)
            + read(REMAINING, 1)
            + read(RECORDS, 2)
            + add(PC, 3)
        )
        inspect_subtable += copy(BASE, POSITION, small=True) + state(SUB, TEST) + call("Width")
        case("Sub", {}, inspect_subtable)
        # For a context, PC points to the current CoverageOffset, then to
        # the next SequenceLookupRecord. Scalar subtables carry it in REMAINING.
        case("Address", {KIND: 5}, copy(PC, TEMP) + read(TEMP) + add(PC, 1))
        case("Address", {}, move(REMAINING, TEMP))
        check_coverage = (
            clear(COVERAGE, COVERAGE_FORMAT, LO, HI, INDEX, FLAG, TEMP)
            + call("Address")
            + move(TEMP, COVERAGE, half=True)
            + copy(SUBTABLE, COVERAGE)
        )
        check_coverage += (
            copy(COVERAGE, COVERAGE_FORMAT, LO, HI)
            + read(COVERAGE_FORMAT)
            + read(LO, 2)
            + call("Field")
        )
        case("Field", {COVERAGE_FORMAT: 1}, read(HI, 1))
        case("Field", {COVERAGE_FORMAT: 2}, read(HI, 3))
        case("Test", {}, check_coverage + call("Compare", "Commit"))
        # A full-range predicate cannot reject a 16-bit word. Other
        # predicates compare the virtual input, keeping a copy for Put.
        case("Compare", {KIND: 5, COVERAGE_FORMAT: 2, LO: 0, HI: 65533}, [])
        compare = copy(VALUE, TEMP) + move(LO, TEMP, sign=-1) + call("Equal") + clear(TEMP)
        case("Equal", {TEMP: (1, 65533)}, add(FLAG, 1))
        case("Vector", {HI: 1}, compare)
        case("Find", {TEMP: 0}, add(FLAG, -1))
        case("NextMember", {FLAG: 1}, add(COVERAGE, 1) + add(HI, -1) + add(INDEX, 1))
        case(
            "Member",
            {FLAG: 1, HI: (1, 65533)},
            copy(COVERAGE, TEMP)
            + read(TEMP)
            + copy(VALUE, LO)
            + move(LO, TEMP, sign=-1)
            + call("Find", "NextMember")
            + clear(TEMP),
        )
        case("Vector", {}, clear(LO) + add(FLAG, 1) + add(COVERAGE, 2) + call("Member") * 64)
        case("Predicate", {COVERAGE_FORMAT: 1}, call("Vector"))
        case(
            "Predicate",
            {COVERAGE_FORMAT: 2},
            copy(VALUE, INDEX, TEMP)
            + move(LO, INDEX, sign=-1, borrow=True)
            + move(TEMP, HI, sign=-1, borrow=True),
        )
        case("Compare", {}, call("Get", "Predicate"))
        case("Restore", {KIND: 5, COVERAGE_FORMAT: 2, LO: 0, HI: 65533}, [])
        case("Restore", {}, call("Put"))
        case("Commit", {FLAG: (1, 65533)}, call("Put", "Reject"))
        # Save the number of untouched glyphs only for the first
        # matched context of a top-level invocation, before any child.
        case(
            "Mark",
            {DEPTH: 1, STACK + 2: 0, STACK + 1: 1},
            clear(STACK + 3) + copy(TAIL, STACK + 3, small=True) + add(STACK + 1, -1),
        )
        case("Continue", {REMAINING: 0}, call("Mark") + state(TEST, FETCH))
        case("Continue", {}, add(POSITION, 1))
        case("Commit", {KIND: 5}, call("Restore") + add(REMAINING, -1) + call("Continue"))
        case(
            "Commit",
            {KIND: 1, FORMAT: 1},
            move(RECORDS, VALUE) + call("Put") + state(TEST, POP),
        )
        case(
            "Commit",
            {KIND: 1, FORMAT: 2},
            clear(VALUE)
            + move(INDEX, PC)
            + read(PC)
            + move(PC, VALUE)
            + call("Put")
            + state(TEST, POP),
        )
        case(
            "Commit",
            {KIND: 2},
            clear(VALUE, REMAINING)
            + move(INDEX, PC)
            + read(PC)
            + move(PC, SUBTABLE, half=True)
            + copy(SUBTABLE, REMAINING)
            + read(REMAINING)
            + state(TEST, WRITE)
            + call("Capacity"),
        )
        # The input cell is empty after Get. Insert one zero in front of
        # the suffix for each additional output and read each live word.
        case("Capacity", {REMAINING: 0}, call("Shrink") + state(WRITE, POP))
        case(
            "Capacity",
            {},
            copy(LENGTH, TEMP, small=True)
            + copy(REMAINING, TAIL)
            + move(TAIL, TEMP)
            + call("Limit")
            + clear(TEMP),
        )
        case("Limit", {TEMP: (SIZE + 2, 65533)}, state(WRITE, 90))
        case("Space", {REMAINING: (2, 65533)}, call("Grow"))
        case(
            "Write",
            {},
            call("Space")
            + add(SUBTABLE, 1)
            + copy(SUBTABLE, VALUE)
            + read(VALUE)
            + call("Put")
            + add(POSITION, 1)
            + add(REMAINING, -1)
            + call("EndWrite"),
        )
        case("EndWrite", {REMAINING: 0}, state(WRITE, POP))
        # Resume top-level scanning at length - unconsumed suffix.
        # Nested calls, including tail calls, never initiate a scan.
        case("Pop", {DEPTH: 1, STACK + 2: 0, STACK + 3: 0}, add(DEPTH, -1) + state(POP, 0))
        resume = (
            clear(BASE, ID, STACK + 1, COVERAGE)
            + copy(STACK, ID)
            + copy(LENGTH, BASE, small=True)
        )
        resume += copy(STACK + 3, COVERAGE, small=True) + move(
            COVERAGE, BASE, sign=-1, small=True
        )
        resume += add(STACK + 3, -1) + add(STACK + 1, 1) + state(POP, ENTER)
        case("Pop", {DEPTH: 1, STACK + 2: 0}, resume)
        # Virtual stack. Tail calls have no continuation to save.
        for j in range(LEVELS):
            k = STACK + j * 4
            case(
                "Save",
                {DEPTH: j},
                short(BASE, k)
                + move(PC, k + 1)
                + move(RECORDS, k + 2)
                + short(TAIL, k + 3)
                + add(DEPTH, 1),
            )
            case(
                "Pop",
                {DEPTH: j + 1},
                clear(BASE, PC, RECORDS, TAIL)
                + short(k, BASE)
                + move(k + 1, PC)
                + move(k + 2, RECORDS)
                + short(k + 3, TAIL)
                + add(DEPTH, -1)
                + state(POP, FETCH),
            )
        case("Pop", {DEPTH: 0}, state(POP, 0))
        case("Save", {}, state(ENTER, 91))
        case("Push", {RECORDS: 0}, clear(BASE))
        case("Push", {}, call("Save"))
        case("Fetch", {RECORDS: 0}, state(FETCH, POP))
        fetch = (
            clear(POSITION, ID, TEMP)
            + copy(PC, POSITION, ID)
            + read(POSITION)
            + read(ID, 1)
            + add(PC, 2)
            + add(RECORDS, -1)
        )
        # The untouched suffix of a matched context is stable under
        # substitutions. Recompute its right edge after every child.
        fetch += (
            copy(BASE, POSITION, small=True) + clear(COVERAGE) + copy(LENGTH, TEMP, small=True)
        )
        fetch += (
            copy(POSITION, COVERAGE, small=True)
            + copy(TAIL, COVERAGE, small=True)
            + move(COVERAGE, TEMP, sign=-1, small=True)
        )
        case(
            "Invoke",
            {TEMP: (1, SIZE)},
            state(FETCH, ENTER) + call("Push") + short(POSITION, BASE),
        )
        case("Fetch", {}, fetch + call("Invoke") + clear(TEMP))
        for mode, key in enumerate(("Enter", "Sub", "Test", "Fetch", "Pop", "Write"), 1):
            case("Tick", {MODE: mode}, call(key))
        case("Drive", {MODE: ENTER, TAPE - 1: ALL}, call("Tick") * CLOCK)
        case("Clean", {MODE: 0}, clear(*range(TAPE)))
