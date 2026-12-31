"""Compile the control interpreter. Frames consist entirely of live glyphs."""
from machine import PC, PC_CAPACITY, HOST, SELECT, PENDING, VP, REPEAT
from tables import ctx, w, coverage, multiple, single as single_table
from native import PAGES, FIRST_CONTROL_WORD, ADVANCE

ANY = range(65534)
NZ = range(1, 65534)
TAG = 44000
# The tag identifies a live frame and carries the PC.
LIVE = range(TAG, TAG + PC_CAPACITY)


BANK = 60000
STRIDE = 64
LIMIT = 32
FRAME_TAGS = range(TAG, TAG + STRIDE * (LIMIT + 1))


def page_dispatch(pages, distance):
    # Context format 2. Class zero is used by all intermediate fields,
    # and each bank selector names the reader for exactly one page.
    size = len(pages)
    cov = coverage(range(BANK + 2, BANK + 2 + size))
    classes = w(1, BANK + 2, size, *range(1, size + 1))
    pos = 8 + 2 * (size + 1)
    entries = pos + len(cov) + len(classes)
    length = 12 + 2 * distance
    return (w(2, pos, pos + len(cov), size + 1, 0, *(entries + length * i for i in range(size))) +
            cov + classes + b"".join(w(1, 4, distance + 1, 1, *([0] * distance), distance, lookup)
                                  for lookup in pages))


def compile_reader(linker, mem, root):
    """Emit GSUB lookups for one control instruction.

    Indices are zero-based offsets from the frame tag. Words 0 to 3
    identify the current instruction, phase, input and bank. The remaining
    fields form a stack. Inserting or popping a glyph renumbers every
    field to its right. Each comment below describes the next stack shape.
    """
    def put(name, kind, data):
        return linker.op("vm " + name, kind, data, False)

    anywhere = ANY
    delta_ids = {}

    def delta(value):
        if value not in delta_ids:
            table = w(1, 6, value % 65536) + coverage(anywhere)
            delta_ids[value] = put(f"plus {value}", 1, table)
        return delta_ids[value]

    transfers = {}

    def transfer(name, src, dest, bits, half=True, sign=1, zero=False):
        """Transfer a register into others one radix digit at a time.

        Each match removes the most significant remaining digit. For a
        byte offset, omit bit zero. The linker word-aligns all targets.
        Each recursive call removes a nonzero digit before it recurs.
        It takes at most eight calls for a 16-bit register. Unless zero
        is requested, the source is a disposable scratch register.
        """
        origin = min(src, *dest)
        x = src - origin
        positions = [j - origin for j in dest]
        rows = []
        radix_bits = 4 if half else (2 if x else 3)
        key = (x, tuple(positions), half, sign, bits, zero)
        if key in transfers:
            return [(origin, transfers[key])]
        ident = put(name, 5, [])
        for b in reversed(range(int(half), bits, radix_bits)):
            digit = min(radix_bits, bits - b)
            for digit_value in reversed(range(1, 1 << digit)):
                v = digit_value << b
                ops = []
                if b > int(half) or zero:
                    ops = [(x, decrements[v])] if v in (1, 2) else add(x, -v)
                for j in positions:
                    ops += add(j, sign * (v >> int(half)))
                tests = [anywhere] * (max(x, *positions) + 1)
                tests[x] = range(v, min(65534, v + (1 << b)))
                if b > int(half):
                    ops.append((0, ident))
                rows.append(ctx(tests, ops))
        linker.ops["vm " + name] = (5, rows)
        transfers[key] = ident
        return [(origin, ident)]

    def context(guards, ops):
        width = max(*guards, 0) + 1
        return ctx([guards.get(i, ANY) for i in range(width)], ops)

    def choice(name, *cases):
        return [(0, put(name, 5, [context(k, ops) for k, ops in cases]))]

    def when(name, state, width, ops):
        guards = {width - 1: ANY, 1: state}
        return choice(name, (guards, ops))

    decrements = {}
    for value in (1, 2):
        xs = range(value, 8192)
        decrements[value] = put(f"decrement {value}", 1,
            w(2, 6 + 2 * len(xs), len(xs), *range(len(xs))) + coverage(xs))

    def add(i, n):
        # Signed deltas -1 and -2 would encode reserved glyph numbers
        # in the second view of these bytes. Compose them from two adds.
        if n in (-1, -2):
            return [(i, delta(3 + n)), (i, delta(-3))]
        return [(i, delta(n))] if n else []

    # Word pointers in the first 128 KiB select either page directly.
    # Explicit bank selectors address one page and its successor.
    directory = linker.first["directory"]
    pages = [mem] + [linker.first[f"memory {k}"] for k in range(1, PAGES)]
    readers = {}

    # A previously read word may itself look like a page selector. In
    # that case a class-zero gap will not match. Bring a copy of the
    # page next to the address and try the same dispatch without a gap.
    # Pad the temporary frame so that every load can share one transfer.
    def bank_tables(col):
        direct = page_dispatch(pages[2:], col)
        if col == 1:
            return [direct]
        if "vm adjacent" not in linker.first:
            put("adjacent", 5, page_dispatch(pages[2:], 1))
        slot = 13
        pad = slot - col - 1
        assert pad >= 0
        ops = copy(1) * pad + copy(0) + add(0, -BANK)
        ops += copy(slot) + [(slot, clear)] + add(slot, BANK) + move(0, slot, bits=8)
        ops += [(slot, linker.first["vm adjacent"])] + drop(slot) + drop(0) + drop(1, pad)
        fallback = context({0: range(BANK + 2, BANK + PAGES), col: ANY}, ops)
        return [direct, fallback]

    def fetch(i):
        if i not in readers:
            tests = [context({0: 0, i - 3: range(FIRST_CONTROL_WORD)}, [(i - 3, directory)])]
            for high in range(2):
                g = {0: 0, i - 3: range(32768 * high, min(65534, 32768 * (high + 1)))}
                ops = add(i - 3, -2 * high) + [(i - 3, pages[high])]
                tests.append(context(g, ops))
            # An offset can carry the requested word into the next
            # page. Rebase this one load, preserving the caller's bank.
            # This also covers the actual memory readers, whose arrays
            # start on the following page after a six-byte header.
            col = i - 3
            banks = bank_tables(col)
            next_page = put(f"across {i}", 5, banks)
            cross = add(col, -32768) + add(0, 1) + [(0, next_page)] + add(0, -1)
            tests.append(context({0: range(BANK + 1, BANK + PAGES - 1), col: range(32768, 65534)}, cross))
            tests.append(context({0: BANK + 1, col: range(32768)}, add(col, 32766) + [(col, pages[1])]))
            if col == 1:
                # The one-word load has no gap. Try an explicit bank
                # first, while checking overflow before direct access.
                tests = [tests[-2], *banks, *tests[:-2], tests[-1]]
            else:
                tests.extend(banks)
            readers[i] = put(f"fetch {i}", 5, tests)
        return (3, readers[i])

    def read(*positions):
        return [fetch(i) for i in positions]

    def move(src, *dest, bits=16, half=False, sign=1, zero=False):
        label = f"shift {len(transfers)}"
        return transfer(label, src, dest, bits, half=half, sign=sign, zero=zero)

    def advance(src, *dest):
        # The adjacent slot can become the initial Coverage index.
        return move(src, *dest, half=True, zero=dest == (src + 1,))

    # A generic stack primitive. The same two operations serve every pointer
    # and data word, irrespective of which program or rule it occurs in.
    def unary(name, f):
        return put(name, 2, [multiple({x: f(x) for x in range(a, min(a + 5800, 65534))})
                           for a in range(0, 65534, 5800)])

    dup = unary("duplicate", lambda x:[x, x])
    # All deletion rows point to the same empty sequence.
    def deletions(glyphs):
        end = 6 + 2 * len(glyphs)
        return w(1, end + 2, len(glyphs)) + w(end) * len(glyphs) + w(0) + coverage(glyphs)
    pop = put("pop", 2, [deletions(range(a, min(a + 22000, 65534))) for a in range(0, 65534, 22000)])

    def drop(start, count=1):
        return [(start, pop)] * count

    def copy(i):
        return [(i, dup)]

    def field(i, offset=0):
        return copy(i) + add(i, offset) + read(i)

    def transition(src, dst):
        return add(1, dst - src)

    # Initial tape contains the controller's input glyph. The register
    # immediately before it is the return address of a pending context.
    ENTER, SUB, COV, SEARCH, HIT, MISS, SET, RULE, READY, ISSUE, EMIT, DONE, RET = range(1, 14)
    frame = {PC + i: [TAG + i, ENTER, HOST + i, 0, root, 2, 0, 0, HOST + i] for i in range(PC_CAPACITY)}
    put("start", 2, multiple(frame))
    step = []
    # [tag, state, target, page, id, index, cursor, left, tape]
    clear = put("zero", 1, [w(2, 6 + len(r) * 2, len(r)) + bytes(len(r) * 2) + coverage(r)
                            for r in (range(22000), range(22000, 44000), range(44000, 65534))])
    # All lookup headers fit in page zero. The offset stored in the
    # directory is a byte offset, while the reader takes a word index.
    half = put("halve", 1, [
        w(2, 6 + len(r) * 2, len(r), *(n // 2 for n in r)) + coverage(r)
        for r in (range(22000), range(22000, 44000), range(44000, 65534))])
    enter = add(4, 1) + [(4, directory), (4, half)]
    # Bundle the small address calculations for consecutive fields.
    # These are arithmetic offsets. Only the following reads supply data.
    # There is no stored mapping from an offset to a target. For small
    # offsets it is cheaper to expand a cursor into several consecutive
    # addresses in one substitution. Outside these ranges use normal adds.
    header_limit = 12000
    cursor_limit = 9800

    def pointers(label, first, last, offsets):
        chunk = 3000
        return put(label, 2, [
            multiple({x: [x + d for d in offsets] for x in range(a, min(a + chunk, last))})
            for a in range(first, last, chunk)])
    fan = pointers("header pointers", 0, header_limit, [0, 2, 3, 4, 0, 0])
    enter += choice("header",
        ({4: range(header_limit)}, [(4, fan), (4, directory), (5, directory)]),
        ({4: ANY}, copy(4) + [(4, directory)] + copy(5) + add(5, 2) + [(5, directory)]
         + copy(6) + add(6, 3) + copy(6) + add(7, 1) + copy(8)))

    # [kind, remaining, cursor, header, table, ...]
    retry = copy(6) + add(7, 1) + copy(8)
    sub = [(5, decrements[1]), (6, directory)] + advance(6, 9) + drop(6)
    sub += field(8)
    step += choice("subtable",
        ({1: ENTER, 8: ANY}, enter + sub + transition(ENTER, COV)),
        ({1: SUB, 5: NZ, 8: ANY}, retry + sub + transition(SUB, COV)))

    # ExtensionSubst. Keep the high word, normalize the low word in
    # glyph units, and propagate the carry to obtain the reader number.
    # Replace the wrapper kind with the kind read from the extension.
    kinds = (1, 2, 4, 5)
    unwrap = choice("unpack kind", *[({8: k}, add(4, k - 7)) for k in kinds])
    ext = drop(8) + field(8, 1) + unwrap + drop(8)
    ext += field(8, 2) + field(9, 3)
    carry = choice("carry", ({10: range(32768, 65534)}, add(8, 1) + add(10, -32768)))
    ext += carry + advance(9, 10) + carry + drop(9)
    choose = choice("extension bank",
        ({8: 0, 9: ANY}, []),
        ({8: 1, 9: ANY}, add(3, BANK + 1)),
        ({8: range(2, PAGES), 9: ANY}, add(3, BANK) + move(8, 3, bits=8)))
    ext += choose + drop(8) + field(8)
    extend = choice("extension", ({1: COV, 4: 7, 8: 1, 9: ANY}, ext))

    # [8 format, 9 Coverage offset, 10 table, 11 index, 12 cursor, 13 left, 14 tape]
    coverage_offset = choice("format",
        ({4: 5, 8: 3, 9: ANY}, field(9, 3)),
        ({3: 0, 9: range(FIRST_CONTROL_WORD, 32767)}, copy(9) + add(9, 1) + [(9, mem)]),
        ({9: ANY}, field(9, 1)))
    setup = coverage_offset + copy(10) + advance(9, 10)
    # Consecutive reads can share one page check. At an edge or on
    # any other page, keep the full dispatch for each field.
    def consecutive(name, reg, count):
        local, general = [], []
        for i in range(count):
            local += copy(reg + i) + add(reg + i, i) + [(reg + i, mem)]
            general += field(reg + i, i)
        span = pointers("pointers " + name, FIRST_CONTROL_WORD, cursor_limit, range(count + 1))
        fast = [(reg, span)] + [(reg + i, mem) for i in range(count)]
        return choice(name,
            ({3: 0, reg: range(FIRST_CONTROL_WORD, cursor_limit)}, fast),
            ({3: 0, reg: range(FIRST_CONTROL_WORD, 32769 - count)}, local + add(reg + count, count)),
            ({reg: ANY}, general + add(reg + count, count)))

    setup += consecutive("coverage header", 10, 2) + transition(COV, SEARCH)
    step += when("coverage", COV, 10, extend + setup)

    # [9 row, 10 style, 11 items, 12 coverage cursor, 13 table]
    # Bias both differences to avoid a negative or reserved glyph ID.
    def difference(*cols):
        return copy(2) + move(2, *(x + 1 for x in cols), sign=-1, bits=14) + drop(2)

    # A tag is a PC plus the greatest countdown value at which a
    # previously tested condition can change. An equality x == n can
    # change at x (x < n) or on the very next iteration (x == n).
    # Comparisons with x > n stay false as n decreases.
    loops = {j: linker.regions[name][-1] for j, name in enumerate(linker.program_order)
             if linker.regions[name][-1] > 1}
    boundaries = {}
    for stop in range(1, LIMIT + 1):
        mapping = {TAG + j + STRIDE * old: TAG + j + STRIDE * stop
                   for j in loops for old in range(stop)}
        boundaries[stop] = [(0, put(f"expire {stop}", 1, single_table(mapping)))]

    def point_limit(name, col, counter):
        return choice(name, *[
            ({col: 8610 + x, counter: range(8610 + x, 8643)}, boundaries[x])
            for x in range(1, LIMIT + 1)])

    # Only a second Coverage is applied to the iteration counter. For
    # an interval [lo,hi], a mismatch above hi can change at hi, and a
    # match can change at lo-1. Failing below lo is permanent.
    counter_point = point_limit("counter item", 12, 2)
    counter_range = choice("counter range",
        *[({2: range(8611 + x, 8643), 13: 8610 + x}, boundaries[x])
          for x in range(1, LIMIT)],
        *[({2: range(8611 + x, 8643), 12: 8611 + x}, boundaries[x])
          for x in range(1, LIMIT)])
    bias = 12000
    point = pointers("point cursor", FIRST_CONTROL_WORD, cursor_limit, [0, 1])
    one = [(11, decrements[1])] + field(12) + add(13, 1)
    span = [(11, decrements[1])] + consecutive("coverage range", 12, 3)
    extra = []
    for col in (12, 13):
        extra += choice(f"high bound {col}", ({col: range(16384, 65534)}, [(col, clear)] + add(col, 16384)))
    extra += add(12, bias) + add(13, bias) + difference(12, 13)
    # A small difference is enough for intervals in the PC register bank.
    local = choice("compare PC", *[
        ({2: x, 13: ANY}, add(12, 128 - x) + add(13, 128 - x))
        for x in range(HOST, HOST + PC_CAPACITY)])
    # Normalize distant ranges into the target's 8192-glyph band. If
    # the range started in an earlier band, advance its Coverage index
    # by the number of skipped glyphs before moving its lower bound.
    bands = []
    for start in range(8192, 65534, 8192):
        stop = min(65534, start + 8192)
        # A range disjoint from this band cannot contain this target.
        reject = [(12, clear), (13, clear)] + add(12, bias + 1)
        adjust = copy(12) + [(13, clear)] + add(13, start)
        adjust += move(12, 13, sign=-1, zero=True) + move(13, 15)
        adjust += drop(13) + add(12, start)
        normalize = choice(f"lower {start}", ({12: range(start), 14: ANY}, adjust))
        if stop < 65534:
            normalize += choice(f"upper {start}",
                ({13: range(stop, 65534)}, [(13, clear)] + add(13, stop - 1)))
            bands.append(({2: range(start, stop), 12: range(stop, 65534), 13: ANY}, reject))
        normalize += add(12, bias - start) + add(13, bias - start)
        normalize += copy(2) + add(2, -start) + move(2, 13, 14, bits=14, sign=-1) + drop(2)
        bands.append(({2: range(start, stop), 13: range(start)}, reject))
        bands.append(({2: range(start, stop), 14: ANY}, normalize))
    shift_range = choice("near range",
        ({2: range(HOST, HOST + PC_CAPACITY), 12: range(HOST - 64, HOST + 64), 13: range(HOST - 64, HOST + 64)}, local),
        *bands,
        ({14: ANY}, extra))
    probe = choice("member",
        ({1: SEARCH, 4: 5, 8: 4, 10: 1, 11: NZ, 13: ANY}, one + counter_point),
        ({1: SEARCH, 4: 5, 8: 4, 10: 2, 11: NZ, 13: ANY}, span + counter_range + shift_range),
        ({1: SEARCH, 3: 0, 10: 1, 11: NZ, 12: range(FIRST_CONTROL_WORD, cursor_limit), 13: ANY},
         [(11, decrements[1]), (12, point), (12, mem)]),
        ({1: SEARCH, 10: 1, 11: NZ, 13: ANY}, one),
        ({1: SEARCH, 10: 2, 11: NZ, 13: ANY}, span + shift_range))
    accepted = transition(SEARCH, HIT)
    # For a range derive startCoverageIndex + target - rangeStart.
    found = add(14, bias) + move(12, 14, sign=-1) + drop(9, 5) + drop(10) + accepted
    # A register add with a small immediate is common for short ranges.
    relative = choice("relative index",
        *[({12: 128 - i, 14: ANY}, add(14, i)) for i in range(16)],
        ({14: ANY}, add(14, 128) + move(12, 14, sign=-1, bits=8)))
    near = relative + drop(9, 5) + drop(10) + accepted
    # Subtract the highest equal base-four digit from both scratch
    # words. Eight passes compare all 16 bits, without creating a
    # negative or reserved glyph ID. Both end at zero only on a match.
    distance = 11
    rows = []
    for bit in reversed(range(0, 16, 2)):
        for digit in (3, 2, 1):
            value = digit << bit
            interval = range(value, min(value + (1 << bit), 65534))
            minus = decrements[value] if value <= 2 else delta(-value)
            tests = [interval] + [ANY] * (distance - 1) + [interval]
            rows.append(ctx(tests, [(0, minus), (distance, minus)]))
    cancel = put("cancel digits", 5, rows)

    # The scratch copy at position 2 moves the candidate to 13. Cancel
    # matching digits in place and accept only two zero residues.
    equal = copy(2) + [(2, cancel)] * 8
    equal += choice("word equality",
        ({2: 0, 13: 0}, drop(2) + drop(10, 4) + accepted),
        ({12: 0}, drop(2) + drop(8, 7) + transition(SEARCH, MISS)),
        ({13: ANY}, drop(2) + drop(12) + add(9, 1)))
    decide = choice("membership",
        ({1: SEARCH, 10: 2, 12: range(129), 13: range(128, 192), 16: ANY}, near),
        *[({1: SEARCH, 2: x, 10: 1, 12: x, 14: ANY}, drop(10, 4) + accepted)
          for x in range(HOST, HOST + PC_CAPACITY)],
        # The preceding equality rows decide every control key. Only
        # other glyphs need the general word comparison above.
        ({1: SEARCH, 2: range(HOST, HOST + PC_CAPACITY), 10: 1, 11: 0, 14: ANY},
         drop(8, 7) + transition(SEARCH, MISS)),
        ({1: SEARCH, 2: range(HOST, HOST + PC_CAPACITY), 10: 1, 14: ANY},
         drop(12) + add(9, 1)),
        ({1: SEARCH, 10: 1, 14: ANY}, equal),
        ({1: SEARCH, 10: 2, 12: range(bias + 1), 13: range(bias, 65534), 16: ANY}, found),
        ({1: SEARCH, 10: 2, 11: 0, 16: ANY}, drop(8, 9) + transition(SEARCH, MISS)),
        ({1: SEARCH, 10: 2, 16: ANY}, drop(12, 3)))
    again = when("more", SEARCH, 14, (probe + decide) * 5) * 9
    step += probe + decide + when("find", SEARCH, 14, again)
    common = step
    step = []

    # [8 format, 9 row, 10 table, 11 index, 12 cursor, 13 left, 14 tape]
    select = copy(10) + add(10, 3) + move(9, 10, bits=8) + drop(9) + read(9)
    # A format 3 match points directly at its record array.
    basic3 = drop(4, 6) + drop(5, 3) + copy(4) + add(4, 4) + add(5, 2) + read(5)
    # Format 3 has an array of Coverage offsets, one per input.
    more = field(10, 4) + copy(11) + advance(10, 11)
    more += drop(10) + field(10) + field(11, 1) + add(12, 2)
    # A nested frame saves a page between the caller and the tape.
    # Both the top-level and nested patterns may test any second glyph.
    def reload(cell):
        return [(2, clear)] + copy(cell) + move(cell, 2) + drop(cell)

    more += choice("second input",
        ({14: 2, 18: ANY}, reload(18)),
        ({14: 0, 19: ANY}, reload(19)))
    more += add(8, 1) + transition(HIT, SEARCH)
    restore = choice("first input",
        ({11: 2, 14: ANY}, reload(14)),
        ({11: 0, 15: ANY}, reload(15)))
    inspect = choice("width",
        ({10: 1, 15: ANY}, drop(10) + basic3 + transition(HIT, ISSUE)),
        ({10: 2, 12: 2, 16: ANY}, drop(10) + more),
        ({10: 2, 12: 0, 17: ANY}, drop(10) + more),
        ({15: ANY}, drop(8, 4) + transition(HIT, MISS)))
    indexed = choice("indexed",
        ({1: HIT, 3: 0, 4: (2, 4, 5), 8: 1, 9: 0, 10: range(FIRST_CONTROL_WORD, 32765)},
         drop(9) + copy(9) + add(9, 3) + [(9, mem)]),
        ({1: HIT, 4: (2, 4, 5), 8: 1, 10: ANY}, select))
    # ContextSubst format 2 admits a first glyph by Coverage, then
    # dispatches by ClassDef instead of by the Coverage index. Resolve
    # each class from the current subtable and restore the target before
    # applying the records. Class zero also covers unassigned glyphs.
    # [9 scratch, 10 style, 11 first or count, 12 class pointer, 13 table]
    classify = [(9, clear)] + field(10, 2) + copy(11) + advance(10, 11)
    classify += drop(10) + field(10) + field(11, 1)
    # ClassDef format 1. A dense array is a single interval starting
    # at startGlyphID. Convert the glyph ID into an array position.
    # [12 lo, 13 hi, 14 index, 15 cursor]
    dense = field(12, 2) + copy(11) * 2 + add(14, -1)
    dense += move(14, 13, zero=True) + add(15, 3) + counter_range + shift_range
    watch = choice("watch class array", ({2: range(8611, 8643)}, boundaries[LIMIT]))
    get_class = watch + move(14, 15) + read(15) + drop(9, 6)
    dense += choice("class index",
        ({12: range(129), 13: range(128, 192), 15: ANY}, relative + get_class),
        ({12: range(bias + 1), 13: range(bias, 65534), 15: ANY},
         add(14, bias) + move(12, 14, sign=-1) + get_class),
        ({15: ANY}, drop(10, 6)))
    # ClassDef format 2. Reuse the Coverage range test, but return the
    # constant class of the matching range rather than a relative index.
    # Preserve the class word across normalization of distant intervals.
    # On a hit, slot 10 is once again the subtable pointer. Keep an
    # explicit search state to avoid mistaking a pointer for a format.
    SEARCH_CLASS = 15
    hit_class = drop(9, 6) + drop(10) + transition(SEARCH_CLASS, HIT)
    peek = span + copy(14) + counter_range + shift_range
    peek += choice("test class range",
        ({12: range(129), 13: range(128, 192), 16: ANY}, hit_class),
        ({12: range(bias + 1), 13: range(bias, 65534), 16: ANY}, hit_class),
        ({16: ANY}, drop(12, 4)))
    check_class = choice("next class range", ({1: SEARCH_CLASS, 11: NZ, 12: ANY}, peek))
    more_class = choice("class block", ({1: SEARCH_CLASS, 11: NZ, 12: ANY}, check_class * 8))
    sparse = add(12, 2) + transition(HIT, SEARCH_CLASS) + more_class * 6
    sparse += when("default class", SEARCH_CLASS, 13, drop(10, 3) + transition(SEARCH_CLASS, HIT))
    classify += choice("class format",
        ({10: 1, 12: ANY}, dense), ({10: 2, 12: ANY}, sparse))
    # Resolve the leading class and retain its rule-set offset at 11.
    classes = classify + copy(10) + add(11, 4) + move(9, 11) + read(11)
    # [9 scratch, 10 table, 11 set offset, 12 index, 15 tape, 16 next]
    # Store class+2 at position 8. Zero means no second glyph and one
    # is reserved for exact comparisons in ContextSubst format 1.
    second = [(2, clear)] + copy(16) + move(16, 2) + drop(16)
    second += classify + add(9, 2) + [(2, clear)] + copy(15) + move(15, 2) + drop(15)
    classes += choice("second class", ({11: NZ, 16: ANY}, second), ({9: ANY}, [(9, clear)]))
    classes += drop(8)
    class_start = advance(10, 9) + drop(10) + field(9) + copy(10) + add(10, 1)
    classes += choice("class set",
        ({10: 0}, drop(8, 3) + transition(HIT, MISS)),
        ({10: NZ}, class_start + transition(HIT, RULE)))
    step += choice("context header",
        ({1: HIT, 4: 5, 8: 2, 14: ANY}, classes),
        ({1: HIT, 4: 5, 8: 3, 14: ANY}, field(10, 1) + inspect),
        ({1: HIT, 4: 5, 8: 4, 14: ANY}, restore + basic3 + add(4, 1) + transition(HIT, ISSUE)))

    begin = advance(9, 10) + drop(9) + field(9) + copy(10) + add(10, 1)
    step += choice("sets",
        ({1: HIT, 4: 5, 9: 0, 10: ANY}, drop(8, 3) + transition(HIT, MISS)),
        ({1: HIT, 4: 5, 10: ANY}, begin + transition(HIT, RULE)))

    # [9 rules left, 10 cursor, 11 set, 12 rule, 13 index, ...]
    rule = [(9, decrements[1])] + field(10) + add(11, 1) + copy(12) + advance(10, 13) + drop(10) + field(12)

    # [12 inputCount, 13 rule, 14 index, 15 old cursor, 16 old count, 17 tape]
    accept = drop(4, 9) + drop(5, 3)
    # [4 rule, 5 tape] -> [4 record cursor, 5 count, 6 tape]
    accept += copy(4) + add(4, 2) + add(5, 1) + read(5) + transition(RULE, ISSUE)
    # If there is a second input, its value is the current countdown.
    # A test of that value makes the result dependent on the iteration.
    depends = choice("watch rule", ({0: LIVE, 13: range(8611, 8643)}, boundaries[LIMIT]))
    test2 = field(13, 2) + depends
    try_second = choice("test second",
        ({3: 0, 12: 2, 13: range(FIRST_CONTROL_WORD, 32766), 17: ANY},
         copy(13) + add(13, 2) + [(13, mem)] + depends),
        ({12: 2, 17: ANY}, test2))
    local_rule = [(9, decrements[1]), (10, point), (10, mem)]
    local_rule += copy(12) + advance(10, 13) + drop(10) + field(12)
    try_rule = choice("try rule",
        ({1: RULE, 3: 0, 9: NZ, 10: range(FIRST_CONTROL_WORD, cursor_limit), 12: ANY}, local_rule + try_second),
        ({1: RULE, 9: NZ, 12: ANY}, rule + try_second))
    take_two = when("accept two", RULE, 18, drop(13) + accept + add(4, 1))
    # Exact 16-bit comparison using the same scratch distance as
    # Coverage. Save the cached class for the next candidate.
    compare = copy(8) + add(8, -2) + copy(14) * 5 + [(8, cancel)] * 8
    clean = drop(8) + drop(13, 5)
    reject_two = choice("reject second",
        ({9: 0, 18: ANY}, drop(8, 7) + transition(RULE, MISS)),
        ({18: ANY}, drop(12, 3)))
    compare += choice("class equality",
        ({8: 0, 19: 0}, clean + take_two), ({19: ANY}, clean + reject_two))
    match = choice("match rule",
        ({1: RULE, 12: 1, 17: ANY}, accept),
        ({1: RULE, 8: range(2, 65534), 12: 2, 19: ANY}, compare),
        *[({1: RULE, 12: 2, 13: x, 19: x}, take_two) for x in range(8611, 8643)],
        ({1: RULE, 12: 2, 9: 0, 18: ANY}, drop(8, 7) + transition(RULE, MISS)),
        ({1: RULE, 12: 2, 18: ANY}, drop(12, 3)),
        ({1: RULE, 9: 0, 17: ANY}, drop(8, 6) + transition(RULE, MISS)),
        ({1: RULE, 17: ANY}, drop(12, 2)))
    checks = try_rule + match
    rest = when("rules", RULE, 13, checks * 5) * 4
    step += checks + when("more rules", RULE, 13, rest)
    controls = step
    # LigatureSubst Format 1 shares the Coverage and relative-offset
    # machinery of the Format 1 contextual rule sets. A candidate now
    # starts with the result glyph, followed by the component count.
    # The first component has already matched through Coverage.
    # [12 result, 13 count, 14 candidate, 15 index, 16 return,
    #  17 remaining, 18 parent page, 19 tape...]
    max_components = 5
    scratch = 19 + max_components + 1

    assert scratch - 14 == distance
    trial = choice("ligature record",
        ({1: SET, 9: NZ, 16: ANY}, rule + field(13, 1) + transition(SET, READY)))
    # SET means a new candidate is needed. READY remains set only while
    # every component of this candidate matches the unchanged tape.
    mismatch = choice("component result",
        ({14: 0, scratch: 0}, []),
        ({scratch: ANY}, transition(READY, SET)))
    for component in range(1, max_components):
        tests = []
        for pos in range(2):
            cell = 19 + pos + component
            # Pad after the reference value to give all word comparisons
            # the same register distance and reuse one cancellation lookup.
            pad = scratch - (cell + 1)
            compare = field(14, component + 1)
            compare += choice(f"watch component {pos} {component}",
                              ({14: range(8611, 8643), cell + 1: range(8611, 8643)},
                               boundaries[LIMIT]))
            compare += copy(14) * pad + copy(scratch)
            compare += [(14, cancel)] * 8 + mismatch
            compare += drop(scratch) + drop(14, 1 + pad)
            tests.append(({1: READY, 13: range(component + 1, max_components + 1),
                           15: pos, cell: ANY}, compare))
        trial += choice(f"component {component}", *tests)

    commit = []
    for pos in range(2):
        cell = 19 + pos
        for count in range(2, max_components + 1):
            contract = [(cell, clear)] + move(12, cell) + drop(cell + 1, count - 1)
            contract += drop(4, 12) + transition(READY, RET)
            commit.append(({1: READY, 13: count, 15: pos,
                            cell + count - 1: ANY}, contract))
    commit.append(({1: READY}, transition(READY, SET)))
    trial += choice("form ligature", *commit)
    trial += choice("reject ligature",
        ({1: SET, 9: 0, 14: ANY}, drop(8, 7) + transition(SET, MISS)),
        ({1: SET, 14: ANY}, drop(12, 3)))
    ligature = begin + transition(HIT, SET)
    ligature += choice("empty ligature set",
        ({9: 0, 11: ANY}, drop(8, 4) + transition(SET, MISS)))
    repeat_trial = choice("another candidate", ({1: SET, 12: ANY}, trial))
    ligature += trial + repeat_trial * 7

    step = []

    # [4 record cursor, 5 count, 6 tape] -> [4 id, 5 index, 6 cursor, 7 count, 8 page, 9 tape]
    # Load the pair in the order ID, SequenceIndex.
    operands = pointers("record pointers", FIRST_CONTROL_WORD, cursor_limit, [1, 0, 2])
    issue = [(5, decrements[1])] + choice("record",
        ({3: 0, 4: range(FIRST_CONTROL_WORD, cursor_limit)}, [(4, operands), (4, mem), (5, mem)]),
        ({3: 0, 4: range(FIRST_CONTROL_WORD, 32767)}, copy(4) + add(4, 1) + [(4, mem)] + copy(5) + [(5, mem)] + add(6, 2)),
        ({5: ANY}, field(4, 1) + field(5) + add(6, 2)))
    # The return frame contains the parent page as well as its program
    # counter. A child can live several megabytes away from its caller.
    issue += copy(7) + [(8, clear)] + choice("save page",
        ({3: range(BANK, BANK + PAGES), 8: ANY}, add(3, -BANK) + move(3, 8, bits=8, zero=True) + add(8, BANK)))
    first = choice("first", ({1: ISSUE, 5: NZ, 6: ANY}, issue + transition(ISSUE, ENTER)))
    # An action reading or changing the live counter itself cannot be
    # reused. A second glyph produced by a prior expansion is independent.
    refresh = choice("counter operand", ({5: 1, 10: range(8611, 8643)}, boundaries[LIMIT]))
    refresh += choice("reload input", *[
        ({1: ENTER, 5: i, 9 + i: ANY}, [(2, clear)] + copy(9 + i) + move(9 + i, 2) + drop(9 + i))
        for i in range(2)])
    # The first record can also select the next input on the tape.
    controls += first
    controls += choice("initial index", ({1: ENTER, 5: 1, 10: ANY}, refresh))
    # Indexed SingleSubst uses a replacement ID. Format 1 uses a signed delta.
    single = []
    for pos in range(2):
        output = 15 + pos
        done = drop(4, 8) + transition(HIT, RET)
        single.append(({1: HIT, 4: 1, 8: 2, 11: pos, output: ANY},
            copy(10) + add(10, 3) + move(9, 10) + read(10) + [(output + 1, clear)]
            +move(10, output + 1) + drop(10) + done))
        single.append(({1: HIT, 4: 1, 8: 1, 11: pos, output: ANY},
            add(10, 2) + read(10) + move(10, output) + done))
    step += choice("single", *single)
    # [8 format, 9 sequence offset, 10 table, 11 index, 12 cursor, 13 left, 14 parent page, 15 tape]
    seq = advance(9, 10) + drop(4, 6) + choice("length",
        ({3: 0, 4: range(FIRST_CONTROL_WORD, cursor_limit)}, [(4, point), (4, mem)]),
        ({4: ANY}, field(4) + add(5, 1))) + transition(HIT, EMIT)
    step += choice("sequence", ({1: HIT, 4: 2, 10: ANY}, seq))
    # [4 count, 5 first word, 6 index, 7 cursor, 8 left, 9 parent page, 10 tape]
    # Read the length from the Sequence, then walk its words backwards.
    # The output cursor stays at the replaced cell. A duplicate is read
    # into the next cell, so the last word copied appears first on tape.
    # Avoid setting up a loop when the sequence fits in one read pair.
    # Both the pair and the loop use the pointer and count from the table.
    # A final two-word replacement at tape position zero can leave its
    # pointer in place. Drop the rest of the finished frame and the old
    # input, then load the two output glyphs directly into the tape.
    pair = drop(4) + drop(5, 5) + [(4, point), (4, mem), (5, mem)]
    emit = [({1: EMIT, 3: 0, 4: 2, 5: range(FIRST_CONTROL_WORD, cursor_limit),
              6: 0, 8: 0, 10: ANY}, pair + transition(EMIT, DONE))]
    pending = []
    for pos in range(2):
        cell = 10 + pos
        position = [(cell, clear)] + move(5, cell)
        done = drop(4, 3) + transition(EMIT, RET)
        emit.append(({1: EMIT, 4: 0, 6: pos, cell: ANY}, drop(cell) + done))
        emit.append(({1: EMIT, 4: 1, 6: pos, cell: ANY}, position + read(cell) + done))
        pair = field(cell) + add(cell + 1, 1) + read(cell + 1)
        emit.append(({1: EMIT, 4: 2, 6: pos, cell: ANY}, position + pair + done))
        position += copy(4) + move(4, cell + 1) + drop(4)
        one_word = [(4, decrements[1])] + add(cell, -1) + copy(cell) + read(cell + 1)
        more_words = choice(f"emit word {pos}", ({4: NZ, cell: ANY}, one_word))
        # Leave room for the frame fields within one context match.
        # Each of the three passes can insert four groups of 13 words.
        batch = choice(f"emit group {pos}", ({4: NZ, cell: ANY}, more_words * 13))
        finish = drop(cell) + done
        commit = choice(f"end sequence {pos}", ({4: 0, cell: ANY}, finish))
        chunk = batch * 4 + commit
        guard = {1: EMIT, 6: pos, cell: ANY}
        emit.append((guard, position + chunk))
        pending.append((guard, chunk))
    step += choice("write", *emit)
    payload = step
    step = []
    restore_miss = choice("restore first input",
        ({4: 5, 8: 2, 11: ANY}, reload(11)),
        ({4: 5, 8: 0, 12: ANY}, reload(12)))
    # If a child exhausts its subtables the enclosing context resumes
    # without changing the tape. Otherwise the next offset is relative
    # to the original header, even after resolving a Type 7 extension.
    wrap = choice("restore kind", *[({4: k, 7: 7}, add(4, 7 - k)) for k in kinds])
    retry = [(3, clear)] + field(7) + wrap + drop(7)
    exhausted = drop(4, 5)
    exit_page = choice("exit page", ({3: range(BANK, BANK + PAGES)}, [(3, clear)]))
    back = choice("reload parent", ({6: range(BANK, BANK + PAGES)}, add(6, -BANK) + move(6, 3, bits=8) + add(3, BANK)))
    # Combine return with the next call. Reload the target glyph from
    # the current tape in case the previous substitution expanded it.
    assert DONE == RET - 1
    finish = drop(4, 3) + [(1, decrements[1])]
    again = exit_page + back + drop(6) + issue + transition(RET, ENTER) + refresh
    step += choice("resume",
        ({1: RET, 3: 0, 5: 0, 6: ANY}, finish),
        ({1: RET, 5: 0, 6: ANY}, [(3, clear)] + finish),
        ({1: RET, 5: NZ, 6: ANY}, again),
        ({1: MISS, 5: NZ, 7: ANY}, restore_miss + retry + transition(MISS, SUB)),
        ({1: MISS, 4: 5, 5: 0, 8: 2, 11: ANY},
         drop(4, 7) + [(3, clear)] + transition(MISS, DONE)),
        ({1: MISS, 4: (1, 2, 4, 5), 5: 0, 10: 0, 12: ANY},
         exhausted + [(3, clear)] + drop(4, 3) + transition(MISS, DONE)),
        ({1: MISS, 4: (1, 2, 4, 5), 5: 0, 10: NZ, 12: ANY},
         exhausted + transition(MISS, RET) + again))
    # Skip branches which cannot apply to this lookup.
    # Resolve the Coverage index before dispatching to the matching kind.
    # SequenceIndex 2 is an internal marker for the root context. When a
    # child is itself contextual, preserve the caller only if records remain.
    # Its four-word prefix is [CALL, next record, records left, page].
    CALL = 43200
    NESTED = 14
    tail = add(11, 2) + drop(14)
    save = copy(0) * 4 + [(i, clear) for i in range(4)] + add(0, CALL)
    save += move(16, 1) + move(17, 2) + move(18, 3)
    save += drop(18) + add(15, 2) + add(5, NESTED - HIT)
    branch = choice("kind",
        ({1: HIT, 4: 5, 11: 0, 13: NZ, 15: ANY}, save),
        ({1: HIT, 4: 5, 11: 0, 13: 0, 15: ANY}, tail + controls),
        ({1: HIT, 4: 5, 11: 2, 14: ANY}, controls),
        ({1: HIT, 4: (1, 2), 14: ANY}, payload),
        ({1: HIT, 4: 4, 8: 1, 15: ANY}, ligature))
    resume = step
    step = common + indexed + branch + step
    # Leave the tape in place. Recover the tag and page, then issue the
    # parent's next record with the resulting input glyph.
    unwind = drop(5, 3) + copy(0) * 3 + [(0, clear)] + move(7, 0) + drop(7)
    unwind += [(3, clear)] + move(6, 3) + drop(6)
    unwind += add(1, ENTER - CALL) + issue + refresh
    run_child = put("nested context", 5, context({1: NESTED, 14: ANY},
                                                   transition(NESTED, HIT) + controls))
    t = put("tick", 5, [])
    tick = [(0, t)]
    linker.ops["vm tick"] = (5, [
        context({0: FRAME_TAGS, 1: range(1, EMIT), 5: ANY}, step),
        context({0: CALL, 4: FRAME_TAGS, 5: DONE, 8: ANY}, unwind),
        context({0: CALL, 4: FRAME_TAGS, 5: NESTED, 18: ANY}, [(4, run_child)]),
        context({0: CALL, 4: ANY}, [(4, t)]),
    ])
    # Stop issuing batches of ticks as soon as the outer frame finishes.
    def batch(name, ops):
        return choice(name, ({0: CALL, 4: ANY}, ops), ({1: range(1, EMIT), 5: ANY}, ops))

    rest = batch("next", tick * 2 + batch("four ticks", tick * 4) * 9)
    put("execute", 5, ctx([LIVE, ENTER] + [ANY] * 7, tick * 2 + rest))
    block = choice("next chunk", *pending)
    continuation = ctx([FRAME_TAGS, EMIT] + [ANY] * 9, block + resume + tick * 8)
    reuse = choice("reuse", *[
        ({0: TAG + j + STRIDE * stop, 3: 0, 4: SELECT + j, 5: PENDING + j,
          6: range(8611 + stop, 8611 + n)}, add(5, REPEAT + stop - j - VP))
        for j, n in loops.items() for stop in range(n)])
    end = reuse + add(5, VP - PENDING) + drop(0, 4)
    cleanup = ctx([FRAME_TAGS, DONE, ANY, ANY, range(SELECT, SELECT + 28),
                   range(PENDING, PENDING + PC_CAPACITY)], end)
    checkpoint = put("continue", 5, [cleanup, continuation])
    finish = put("finish", 5, cleanup)
    put("retire", 5, ctx([FRAME_TAGS], [(0, checkpoint), (0, finish)]))
    # Resolve the initial instruction through the last reader. Its Coverage
    # is also part of its replacement array. The number of ranges (one)
    # selects the first instruction. Reading the adjacent format (two)
    # would advance directly to the literal-text instruction instead.
    # These are ordinary GSUB records. The tick loop has no boot opcode.
    address = put("reset address", 2, multiple({HOST: [BANK + PAGES - 1, (65518 - 6) // 2 + 1]}))
    discard = put("discard page", 2, multiple({i: [] for i in [0, *range(BANK + 1, BANK + PAGES)]}))
    origin = delta(HOST - 2)
    entry = put("reset", 5, ctx([HOST], [
        (0, address), (0, readers[4]), (0, discard), (0, origin), (0, ADVANCE), (0, root)
    ]))
    frame[PC][4] = entry
    linker.ops["vm start"] = (2, [multiple(frame)])
    return ["vm execute", "vm continue", "vm retire"]

