"""Build the BOOT entry points and link the small recursive boot machine."""

from engine import ALL, DIRECTORY, LENGTH, MEM, MODE, SIZE, TAPE, Machine, initial
from tables import w

GLYPH_B, GLYPH_O, GLYPH_T = 100, 101, 102
BOOT = [GLYPH_B, GLYPH_O, GLYPH_O, GLYPH_T]


class WordBuffer:
    """Collect words and deferred byte offsets, resolving labels at the end."""

    def __init__(self):
        self.mem = []
        self.sym = {}

    def label(self, k):
        assert k not in self.sym, k
        self.sym[k] = len(self.mem)
        return self.sym[k]

    def put(self, *v):
        p = len(self.mem)
        self.mem.extend(v)
        return p

    def off(self, src, dest):
        return lambda: 2 * (self.sym[dest] - src)

    def pad(self, n):
        assert n >= len(self.mem), (n, len(self.mem))
        self.put(*[0] * (n - len(self.mem)))

    def pack(self):
        out = [x() if callable(x) else x for x in self.mem]
        assert min(out) >= 0 and max(out) < 65536
        return w(*out)


def cov(x):
    return x if isinstance(x, tuple) else (x, x)


class Assembler:
    def __init__(self):
        self.types = {}
        self.cases = {}
        self.tab = {}
        self.names = {}

    def add(self, key, k):
        assert key not in self.types
        self.types[key] = k
        self.cases[key] = []
        self.names[key] = RESERVED + len(self.names)

    def case(self, lookup, pat, actions, label=None):
        cc = self.cases[lookup]
        if label is None:
            label = (lookup, len(cc))
        cc.append(label)
        self.tab[label] = (pat, actions)
        return label

    def head(self, buffer, tops):
        buffer.put(1, 0, buffer.off(0, "script"), buffer.off(0, "features"), 10)
        d = buffer.label("list")
        buffer.put(RESERVED + len(self.names), *([2] * RESERVED),
                   *[buffer.off(d, lookup) for lookup in self.names])
        buffer.label("script")
        buffer.put(1, 0x4446, 0x4C54, 8, 4, 0, 0, 0, 0)
        buffer.label("features")
        buffer.put(1, 0x6363, 0x6D70, 8, 0, len(tops), *[self.names[k] for k in tops])

    def header(self, buffer, name):
        base = buffer.label(name)
        cc = self.cases[name]
        buffer.put(self.types[name], 0, len(cc), *[buffer.off(base, label) for label in cc])


READ = "Read"
MAIN = "Main"
DECODE = "Decode"
STEP = "Step"
CALCULATOR = "Calculator"
LOAD = "Open"
RAM = 512
RESERVED = 132


class CPU(Assembler):
    """Generate the entry rules for one, two or three consecutive BOOT tokens."""

    def __init__(self):
        super().__init__()
        self.buffer = WordBuffer()
        for k, t in [
            (MAIN, 5),
            (READ, 1),
            (LOAD, 2),
            (DECODE, 1),
            ("Cycle", 5),
            (STEP, 5),
            ("Rise", 1),
            ("Init", 2),
            (CALCULATOR, 5),
            ("Paint", 1),
            ("Convert", 1),
            ("Add", 5),
            ("Counters", 2),
            ("Dispatch", 5),
        ]:
            self.add(k, t)
        for k, t in [
            ("Board", 5),
            ("Application", 5),
            ("Graph", 1),
            ("Calc", 1),
            ("Window", 1),
            ("Inset", 1),
        ]:
            self.add(k, t)
        self.unit = Machine(self)
        self.code()
        self.math()

    def code(self):
        # The first four letters supply the register file, leaving the
        # following eight ordinary characters as the initial virtual tape.
        a = self.unit.add
        launch = (
            a(0, -GLYPH_B)
            + a(1, -GLYPH_O)
            + a(2, -GLYPH_O)
            + [(3, "Init"), (3, "Drive"), (3, "Finish"), (3, "Clean")]
        )
        self.case(MAIN, BOOT * 3, launch, "Twelve")
        self.case(MAIN, BOOT * 2, [(0, LOAD), (0, "Cycle")], "Eight")
        self.case(MAIN, BOOT, [(3, READ)], "Four")
        self.case(
            "Board",
            [ALL] * 4,
            [(0, MAIN), (3, "Application"), (3, "Window"), (3, "Inset")],
            "Run",
        )
        self.case("Application", [3001, 480, 476, 101, 102], [(0, "Graph")], "SelectPlot")
        self.case("Application", [3001, ALL], [(0, "Calc")], "SelectCalc")
        # Open's first Sequence is Four itself, including the live record.
        # Decode converts relative byte offsets to glyph array word indices.
        ops = [(i, k) for i in range(3, 7) for k in (DECODE, READ)]
        self.case("Cycle", [3] + [ALL] * 6, ops + [(0, STEP)], "InterpretFirst")
        self.case(STEP, [3, 4, 1, *BOOT, ALL], [(7, "Dispatch")], "Check")
        # The 4-character bootstrap has one record and singleton guards.
        for pos in (3, 0, 1, 2):
            self.case(
                "Dispatch",
                [pos, self.names[READ]] + [ALL] * 7,
                [(5 + pos, READ), (5 + pos, "Rise")],
                ("Dispatch", pos),
            )
        # Only a returned guest may advance the terminal. The last output
        # location depends on actual expansion, not a fixed display slot.
        for i in range(SIZE):
            self.unit.case(
                "Finish",
                {MODE: 0, LENGTH: i + 1, TAPE + i: 3002},
                a(TAPE + i, 1) + [(TAPE + i, "Calculator")],
            )

    def math(self):
        """A separate single-digit multiplication demo for three consecutive boots."""
        self.paint = {}
        self.convert = {}
        for shift in (1600, 1700):
            for x in range(82):
                self.paint[shift + x] = shift + x + 1
                self.convert[shift + x] = 8832 + x // 10 if shift == 1600 else 8848 + x % 10
        digit = (448, 457)
        for x in range(10):
            self.paint[448 + x] = 8768 + x
            self.paint[464 + x] = 8800 + x
            self.convert[448 + x] = 464 + x
            self.case(
                "Add",
                [3003, 448 + x, 442, digit, 461, ALL, ALL],
                [(5, "Paint"), (6, "Paint")] * x,
            )
        self.paint[442] = 8794
        self.paint[461] = 8827
        self.paint[3003] = 5403
        self.case(
            "Add", [5403, ALL, ALL, ALL, 8827, ALL, ALL], [(5, "Convert"), (6, "Convert")]
        )
        draw = [
            (0, "Paint"),
            (1, "Paint"),
            (2, "Paint"),
            (3, "Convert"),
            (3, "Paint"),
            (4, "Paint"),
        ]
        for y in range(10):
            self.case(
                CALCULATOR,
                [3003, digit, 442, 448 + y, 461],
                [(4, "Counters")] + [(0, "Add")] * y + draw + [(0, "Add")],
                ("Product", y),
            )
        for n in (3, 2, 1):
            self.case(
                CALCULATOR,
                [3003, digit, 442, digit][: 1 + n],
                [(i, k) for i, k in draw if i <= n],
                ("Typing", n),
            )

    def emit(self):
        buffer = self.buffer
        self.head(buffer, [MAIN])
        m = self.unit
        m.base = RAM
        buffer.pad(RAM)
        q = buffer.label(MEM)
        buffer.put(1, 0, 2, 10, buffer.off(q, "bootstrap"))
        s = buffer.label("aperture")
        buffer.put(2, buffer.off(s, "memrange"), lambda: buffer.sym["limit"] - q - 8)
        ranges = {}

        def guard(s, x):
            r = cov(x)
            ranges[r] = None
            return buffer.off(s, ("guard", r, len(pools)))

        pools = []

        def pool():
            for r in ranges:
                buffer.label(("guard", r, len(pools)))
                if r[0] == r[1]:
                    buffer.put(1, 1, r[0])
                else:
                    buffer.put(2, 1, *r, 0)
            ranges.clear()
            pools.append(len(buffer.mem))

        def ctx(tag, tests, ops):
            s = buffer.label(tag)
            buffer.put(3, len(tests), len(ops), *[guard(s, t) for t in tests])
            buffer.label(("ops", tag))
            for j, k in ops:
                buffer.put(j, self.names[k])

        def one(key, n=1):
            a = buffer.label(key)
            buffer.put(
                self.types[key], 0, n, *[buffer.off(a, ("data", key, j)) for j in range(n)]
            )

        def data(key, j=0):
            return buffer.label(("data", key, j))

        def vector(key, lo, values):
            one(key)
            d = data(key)
            buffer.put(2, guard(d, (lo, lo + len(values) - 1)), len(values), *values)

        def multi(key, gid, label):
            one(key)
            d = data(key)
            buffer.put(1, guard(d, gid), 1, buffer.off(d, label))

        def delta(key, v, span=ALL):
            one(key)
            d = data(key)
            buffer.put(1, guard(d, span), v)

        def body(key):
            for tag in self.cases[key]:
                ctx(tag, *self.tab[tag])

        for k in (MAIN, "Cycle", STEP, "Dispatch"):
            self.header(buffer, k)
        multi(LOAD, GLYPH_B, "Packet")
        buffer.pad(RAM + 48)
        one(READ)
        d = data(READ)
        buffer.put(2, guard(d, (0, 127)), 128)
        r = buffer.label("Page")
        buffer.pad(r + 15)
        buffer.label("Packet")
        buffer.put(9)
        ctx("Four", *self.tab["Four"])
        first = buffer.sym["Four"] - r
        for x in BOOT:
            if ("letter", x) not in buffer.sym:
                buffer.label(("letter", x))
                buffer.put(1, 1, x)
        for i, x in enumerate(BOOT):
            buffer.mem[buffer.sym["Four"] + 3 + i] = buffer.off(
                buffer.sym["Four"], ("letter", x)
            )
        buffer.pad(r + GLYPH_B)
        buffer.put(3005, 3006, 3001)
        buffer.pad(r + 128)
        vector(DECODE, 0, [first + 2 + i // 2 for i in range(128)])
        delta("Rise", 1, (3001, 3002))
        for tag in ("Eight", "Twelve"):
            ctx(tag, *self.tab[tag])
        body("Cycle")
        body(STEP)
        body("Dispatch")
        multi("Init", GLYPH_T, "State")
        buffer.label("State")
        buffer.put(TAPE, *initial(self.names[MAIN], 8, scan=True))
        pool()
        for k in ("Board", "Application"):
            self.header(buffer, k)
            body(k)
        vector("Graph", 3001, [5320])
        vector("Calc", 3001, [5321])
        vector("Window", 5320, [5001, 5000])
        one("Inset", 2)
        for j, (lo, values) in enumerate([(3001, [5004]), (5000, [5004, 5005])]):
            d = data("Inset", j)
            buffer.put(2, guard(d, (lo, lo + len(values) - 1)), len(values), *values)
        for k in (CALCULATOR, "Add"):
            self.header(buffer, k)
            body(k)
        multi("Counters", 461, "Pair")
        buffer.label("Pair")
        buffer.put(3, 461, 1600, 1700)
        for name, vals in [("Paint", self.paint), ("Convert", self.convert)]:
            # Store populated intervals separately to keep the 16-bit
            # lookup offsets small when linking the desktop and arithmetic.
            from itertools import groupby

            groups = [
                [v for _, v in items]
                for _, items in groupby(enumerate(sorted(vals)), key=lambda j: j[1] - j[0])
            ]
            one(name, len(groups))
            for j, keys in enumerate(groups):
                d = data(name, j)
                buffer.put(
                    2, guard(d, (keys[0], keys[-1])), len(keys), *[vals[x] for x in keys]
                )
        vector(DIRECTORY, RESERVED, [(lambda key=k: buffer.sym[key] - q) for k in self.names])
        vector("Clear", 0, [0] * 512)
        one("Fold", 127)
        for i in range(1, 128):
            d = data("Fold", i - 1)
            buffer.put(1, guard(d, (512 * i, min(65533, 512 * i + 511))), 65536 - 512 * i)
        for key, n in [("Insert", 2), ("Erase", 0)]:
            multi(key, 0, "zeros" + str(n))
            buffer.label("zeros" + str(n))
            buffer.put(n, *([0] * n))
        for v, name in m.deltas.items():
            delta(name, v)
        buffer.label("memrange")
        buffer.put(2, 1, 8, lambda: buffer.sym["limit"] - q - 1, 0)
        d = buffer.label("bootstrap")
        buffer.put(2, guard(d, (0, 7)), 8, *buffer.mem[q : q + 8])
        pool()

        def head(key):
            items = m.rules[key]
            h = buffer.label(key)
            buffer.put(
                5, 0, len(items), *[buffer.off(h, ("unit", key, j)) for j in range(len(items))]
            )

        tail = []
        for key, items in m.rules.items():
            if len(buffer.mem) > 7800 and not tail:
                tail = list(m.rules)[list(m.rules).index(key) :]
                for k in tail:
                    head(k)
            if not tail:
                head(key)
            # The two page readers share this gap. Resolve the boot
            # machine's own offsets after reserving their bytes.
            if len(buffer.mem) - q > 9750 and not hasattr(self, "bank_split"):
                self.bank_split = 2 * (len(buffer.mem) - q) + 24
                buffer.put(*([0] * 12))
            for j, (tests, ops) in enumerate(items):
                ctx(("unit", key, j), tests, ops)
            if len(buffer.mem) - pools[-1] > 15000:
                pool()
        pool()
        buffer.label("limit")
        assert max(buffer.sym[k] for k in self.names) < 32773
        for i, k in enumerate(buffer.mem):
            x = k() if callable(k) else k
            assert 0 <= x < 65536, (i, x)
        self.raw = buffer.pack()
        return self.raw
