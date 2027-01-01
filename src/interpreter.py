"""Compile the control interpreter. Frames consist entirely of live glyphs."""
from machine import PC, PC_CAPACITY, HOST, SELECT, PENDING, VP, REPEAT
from tables import ctx, w, coverage, multiple, single as single_table
from native import INDEX, PAGES, FIRST_CONTROL_WORD, ADVANCE, CONTROL

ANY = range(65534)
NZ = range(1, 65534)
TAG = 44000
# The tag identifies a live frame and carries the PC.
LIVE = range(TAG, TAG + PC_CAPACITY)
# Only an explicit call with this continuation may execute its result.
# A normal substitution can return the same nine glyphs as plain data.
EXECUTE_RESULT = LIVE.stop
REQUESTS = range(TAG, EXECUTE_RESULT + 1)
# STEP unwraps a single transition. RUN feeds the returned frame back
# to the same decoder until its phase is terminal or its budget runs out.
STEP = EXECUTE_RESULT + 1
RUN = STEP + 1


# The scalar context decoder walks one Coverage at a time.
MAX_INPUT = 24
SLIDE = 43201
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
    deferred_transfers = []

    def transfer(name, src, dest, bits, half=True, sign=1, zero=False):
        """Transfer a register into others one radix digit at a time.

        Each match removes the most significant remaining digit. For a
        byte offset, omit bit zero. The linker word-aligns all targets.
        Each recursive call removes a nonzero digit before it recurs.
        It takes at most 16 calls for a 16-bit register. Unless zero
        is requested, the source is a disposable scratch register.
        """
        origin = min(src, *dest)
        x = src - origin
        positions = [j - origin for j in dest]
        key = (x, tuple(positions), half, sign, bits, zero)
        if key in transfers:
            return [(origin, transfers[key])]
        ident = put(name, 5, [])

        def digits(width):
            for bit in reversed(range(int(half), bits, width)):
                for digit in reversed(range(1, 1 << min(width, bits - bit))):
                    yield bit, digit << bit

        # Preserve the existing delta vocabulary and allocation order.
        # Different schedules can then use the same scratch operations
        # without moving the lookup IDs referenced by the control image.
        fast_pointer = half and x == 0 and positions in ([1], [3])
        old_width = 4 if half else (2 if x and x not in (5, 7, 10, 15) else 3)
        for bit, value in digits(6 if fast_pointer else old_width):
            if (bit > int(half) or zero) and value > 2:
                add(x, -value)
            add(positions[0], sign * (value >> int(half)))

        def emit_transfer():
            # Narrow digits leave room for the second view of each rule.
            # Wide fan-out and frequently used pointers favor fewer calls.
            rows = []
            width = 3 if fast_pointer or (not x and len(positions) == 21) else 1
            for bit, value in digits(width):
                actions = []
                if bit > int(half) or zero:
                    actions = ([(x, decrements[value])] if value in (1, 2)
                               else add(x, -value))
                for j in positions:
                    actions += add(j, sign * (value >> int(half)))
                tests = [anywhere] * (max(x, *positions) + 1)
                tests[x] = range(value, min(65534, value + (1 << bit)))
                if bit > int(half):
                    actions.append((0, ident))
                rows.append(ctx(tests, actions))
            linker.ops["vm " + name] = (5, rows)

        deferred_transfers.append(emit_transfer)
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
    # Reuse the gap immediately after the last dual-purpose header.
    # Existing controller, tick and increment IDs stay stable across builds.
    slots = iter(linker.directory.free_slots)

    def reserve(label, kind):
        slot = next(slots)
        name = "vm " + label
        assert linker.order[slot - linker.count] == "directory alias"
        linker.order[slot - linker.count] = name
        linker.first[name] = slot
        linker.ops[name] = (kind, [])
        return slot

    read_word = reserve("word", 5)
    # In the range comparator, 65533 + 131 is 128 modulo 65536.
    delta_ids[131] = reserve("plus 131", 1)
    linker.ops["vm plus 131"] = (1, [w(1, 6, 131) + coverage(ANY)])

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
            tests = [context({0: 0, i - 3: range(FIRST_CONTROL_WORD)}, [(i - 3, read_word)])]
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
        return move(src, *dest, half=True)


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
    # The first transition decodes an instruction number into a tag
    # and a key. The following transition expands the key in place.
    requests = {PC + i: [TAG + i, HOST + i] for i in range(PC_CAPACITY)}
    requests[PC - 1] = [EXECUTE_RESULT, HOST - 1]
    decode_pc = put("start", 2, multiple(requests))
    step = []
    # [tag, state, target, page, id, index, cursor, left, tape]
    clear = put("zero", 1, [w(2, 6 + len(r) * 2, len(r)) + bytes(len(r) * 2) + coverage(r)
                            for r in (range(22000), range(22000, 44000), range(44000, 65534))])
    # All lookup headers fit in page zero. The offset stored in the
    # directory is a byte offset, while the reader takes a word index.
    enter = add(4, 1) + [(4, read_word)]
    # Bundle the small address calculations for consecutive fields.
    # These are arithmetic offsets. Only the following reads supply data.
    # There is no stored mapping from an offset to a target. For small
    # offsets it is cheaper to expand a cursor into several consecutive
    # addresses in one substitution. Outside these ranges use normal adds.
    cursor_limit = 9800

    def pointers(label, first, last, offsets):
        chunk = 3000
        return put(label, 2, [
            multiple({x: [x + d for d in offsets] for x in range(a, min(a + chunk, last))})
            for a in range(first, last, chunk)])
    # Convert bytes to words before expanding the pointer. A contiguous
    # input range also gives the interpreter itself a short Coverage.
    fan = put("header pointers", 2, [
        multiple({x: [x, x + 2, x + 3, x + 4, x, x]
                  for x in range(start, min(start + 3500, 24576))})
        for start in range(CONTROL // 2, 24576, 3500)])
    # On this busy interval cache only the arithmetic shift x >> 1.
    # It is independent of the contents and positions of the headers.
    interval = range(CONTROL, 22528)
    upper = range(32768, 49152)
    halve = put("shift right", 1, [
        single_table({x: x >> 1 for x in span}) for span in (interval, upper)])
    # Below the control header, construct the same six offsets by
    # arithmetic. The hot range retains its one-step expansion.
    shift = copy(4) + [(5, clear)] + advance(4, 5) + drop(4)
    expand = copy(4) * 5 + add(5, 2) + add(6, 3) + add(7, 4)
    word_address = choice("word address",
        ({4: interval}, [(4, halve), (4, fan)]),
        ({4: upper}, [(4, halve), (4, fan)]),
        ({4: range(CONTROL)}, shift + expand),
        ({4: range(49152, 65534)}, shift + expand),
        ({4: ANY}, shift + [(4, fan)]))
    even_address = word_address + [(4, directory), (5, directory)]
    locate = reserve("header", 5)
    enter += [(0, locate)]

    # [kind, remaining, cursor, header, table, ...]
    retry = copy(6) + add(7, 1) + copy(8)
    sub = [(5, decrements[1]), (6, read_word)] + advance(6, 9) + drop(6)
    sub += field(8)
    # Records beyond the first two positions move the active frame
    # past an arbitrary prefix of the tape. A saved cursor, count and
    # bank stay on the left. Fixed padding lets every position share
    # the same register transfers and the same decoder.
    width = MAX_INPUT - 1
    bias_index = 4000
    offsets = range(2, width + 1)
    blanks = reserve("stack space", 2)
    linker.ops["vm stack space"] = (2, [multiple({n: [0] * n for n in range(2, width)})])

    def padspace(where, n):
        # The temporary cells are discarded without being examined.
        if n <= 4:
            return copy(where) * n
        return copy(where) + [(where, clear)] + add(where, n) + [(where, blanks)]

    pad = choice("save prefix", *[
        ({5: bias_index + i, 9 + i: ANY}, padspace(9, width - i)) for i in offsets])
    dest = 9 + width
    shift_frame = padspace(dest, 9)
    shift_frame += move(0, dest, zero=True) + add(0, SLIDE) + add(dest + 1, ENTER)
    shift_frame += move(4, dest + 4, zero=True)
    shift_frame += copy(dest + 9) + move(dest + 9, dest + 2) + drop(dest + 9)
    shift_frame += drop(1, 4)
    shift_frame = pad + choice("shift frame", ({dest: ANY}, shift_frame))
    offset_range = range(bias_index + 2, bias_index + width + 1)
    # A root context can issue the directory load as ordinary records
    # of tick itself. ADDRESS means register 4 now holds a byte offset.
    # Both paths proceed through the same header decoder.
    ADDRESS = 16
    promote = reserve("address ready", 1)
    arrive = reserve("address consumed", 1)
    linker.ops["vm address ready"] = (1, [w(1, 6, ADDRESS - ENTER) + coverage(ANY)])
    linker.ops["vm address consumed"] = (1, [w(1, 6, (COV - ADDRESS) % 65536) + coverage(ANY)])
    aligned = [(4, halve), (4, fan), (4, directory), (5, directory),
               (5, decrements[1]), (6, directory)] + sub[2:]
    hot = reserve("header fields", 5)
    linker.ops["vm header fields"] = (5, [
        context({4: range(CONTROL, 22528, 2)}, aligned),
        context({4: range(upper.start, upper.stop, 2)}, aligned),
        context({4: ANY}, [(0, locate)] + sub)])
    ordinary = add(4, 1) + [(4, directory), (0, hot)]
    step += choice("subtable",
        ({1: ADDRESS, 8: ANY}, [(0, hot), (1, arrive)]),
        ({1: ENTER, 5: offset_range, 11: ANY}, shift_frame),
        ({1: ENTER, 4: range(INDEX - 1, 32767), 8: ANY}, ordinary + transition(ENTER, COV)),
        ({1: ENTER, 8: ANY}, enter + sub + transition(ENTER, COV)),
        ({1: SUB, 5: NZ, 8: ANY}, retry + sub + transition(SUB, COV)))

    # ExtensionSubst. Keep the high word, normalize the low word in
    # glyph units, and propagate the carry to obtain the reader number.
    # Replace the wrapper kind with the kind read from the extension.
    kinds = (1, 2, 4, 5)
    unwrap = choice("unpack kind", *[({8: k}, add(4, k - 7)) for k in kinds])
    # A wrapper on page one can read its adjacent fields directly.
    fast = drop(8) + copy(8) + add(8, -1) + [(8, pages[1])] + unwrap + drop(8)
    fast += copy(8) + [(8, pages[1])] + copy(9) + add(9, 1) + [(9, pages[1])]
    wide = drop(8) + field(8, 1) + unwrap + drop(8)
    wide += field(8, 2) + field(9, 3)
    ext = choice("extension fields", ({9: range(32768, 65531)}, fast), ({9: ANY}, wide))
    carry = choice("carry", ({10: range(32768, 65534)}, add(8, 1) + add(10, -32768)))
    ext += carry + advance(9, 10) + carry + drop(9)
    choose = choice("extension bank",
        ({8: 0, 9: ANY}, []),
        ({8: 1, 9: ANY}, add(3, BANK + 1)),
        ({8: range(2, PAGES), 9: ANY}, add(3, BANK) + move(8, 3, bits=8)))
    ext += choose + drop(8) + field(8)

    # [8 format, 9 Coverage offset, 10 table, 11 index, 12 cursor, 13 left, 14 tape]
    coverage_offset = choice("format",
        ({4: 5, 8: 3, 9: ANY}, field(9, 3)),
        ({3: 0, 9: range(FIRST_CONTROL_WORD, 32767)}, copy(9) + add(9, 1) + [(9, mem)]),
        ({9: ANY}, field(9, 1)))
    setup = coverage_offset + copy(10) + advance(9, 10) + [(9, clear)]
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
    step += choice("coverage",
        ({1: COV, 4: 5, 9: ANY}, setup),
        ({1: COV, 4: 7, 8: 1, 9: ANY}, ext + setup),
        ({1: COV, 9: ANY}, setup))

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
    # Format 1 delta substitutions and Format 3 contexts need only
    # membership. For a full-domain range both biased distances may
    # be zero. Indexed substitutions still compute the exact row.
    shift_range = choice("near range",
        ({4: 1, 8: 1, 12: 0, 13: 65533}, add(12, 128) + add(13, 131)),
        ({4: 5, 8: range(3, 5 + MAX_INPUT), 12: 0, 13: 65533}, add(12, 128) + add(13, 131)),
        ({2: range(HOST, HOST + PC_CAPACITY), 12: range(HOST - 64, HOST + 64), 13: range(HOST - 64, HOST + 64)}, local),
        *bands,
        ({14: ANY}, extra))
    probe = choice("member",
        ({1: SEARCH, 8: 1, 10: 2, 11: NZ, 13: ANY}, span + shift_range),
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
        *[({12: 128 - i, 14: ANY}, add(14, i)) for i in range(8)],
        ({14: ANY}, add(14, 128) + move(12, 14, sign=-1, bits=8)))
    near = relative + drop(9, 5) + drop(10) + accepted
    # Subtract the highest equal base-four digit from both scratch
    # words. Eight passes compare all 16 bits, without creating a
    # negative or reserved glyph ID. Both end at zero only on a match.
    def cancellation(name, distance):
        rows = []
        for bit in reversed(range(0, 16, 2)):
            for digit in (3, 2, 1):
                value = digit << bit
                interval = range(value, min(value + (1 << bit), 65534))
                minus = decrements[value] if value <= 2 else delta(-value)
                tests = [interval] + [ANY] * (distance - 1) + [interval]
                rows.append(ctx(tests, [(0, minus), (distance, minus)]))
        return put(name, 5, rows)

    cancel = cancellation("cancel digits", 11)

    # The scratch copy at position 2 moves the candidate to 13. Cancel
    # matching digits in place and accept only two zero residues.
    equal = copy(2) + [(2, cancel)] * 8
    equal += choice("word equality",
        ({2: 0, 13: 0}, drop(2) + drop(10, 4) + accepted),
        ({12: 0}, drop(2) + drop(8, 7) + transition(SEARCH, MISS)),
        ({13: ANY}, drop(2) + drop(12) + add(9, 1)))
    decide = choice("membership",
        ({1: HIT}, []),
        ({1: SEARCH, 10: 2, 12: range(129), 13: range(128, 192), 16: ANY}, near),
        ({1: SEARCH, 10: 1, 14: ANY}, equal),
        ({1: SEARCH, 10: 2, 12: range(bias + 1), 13: range(bias, 65534), 16: ANY}, found),
        ({1: SEARCH, 10: 2, 11: 0, 16: ANY}, drop(8, 9) + transition(SEARCH, MISS)),
        ({1: SEARCH, 10: 2, 16: ANY}, drop(12, 3)))
    # One further pair is part of the interpreted instruction. If the
    # search is still live next tick, batch further probes in order.
    more_points = when("more", SEARCH, 14, (probe + decide) * 7)
    step += probe + decide + when("find", SEARCH, 14, probe + decide)
    common = step
    step = []

    # [8 format, 9 row, 10 table, 11 index, 12 cursor, 13 left, 14 tape]
    select = copy(10) + add(10, 3) + move(9, 10) + drop(9) + read(9)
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
    # Format 3 of width >= 3. Insert the remaining input count just
    # after the table pointer. Slot 8 is the offset cursor plus one.
    # Except for this cursor and count, the Coverage loop is unchanged.
    remaining = 3000
    prepare = copy(10) + [(11, clear)] + move(9, 11) + [(9, clear)]
    prepare += add(11, remaining - 1) + add(8, 2)
    inspect = choice("width",
        ({10: 1, 15: ANY}, drop(10) + basic3 + transition(HIT, ISSUE)),
        ({10: 2, 12: 2, 16: ANY}, drop(10) + more),
        ({10: 2, 12: 0, 17: ANY}, drop(10) + more),
        *[({10: n, 12: 2, 14 + n: ANY}, drop(9) + prepare)
          for n in range(3, MAX_INPUT + 1)],
        ({15: ANY}, drop(8, 4) + transition(HIT, MISS)))

    # The current position is n = slot 8 - 4. Pad before the tape
    # temporarily so that one transfer can read any selected position.
    read_key = reload(14 + MAX_INPUT)
    narrow = 20
    small_key = [(2, clear)] + copy(narrow) + [(2, reserve("short key", 5))] + drop(narrow)
    key_at = choice("context operand", *[
        ({8: n + 4, 15 + n: ANY},
         copy(15) * (narrow - 15 - n) + small_key + drop(15, narrow - 15 - n))
        for n in range(1, narrow - 14)], *[
        ({8: n + 4, 15 + n: ANY},
         padspace(15, MAX_INPUT - n - 1) + read_key + drop(15, MAX_INPUT - n - 1))
        for n in range(1, MAX_INPUT)])
    following = key_at + copy(10) + copy(8) + add(8, -1)
    following += move(8, 11) + drop(8) + read(10) + copy(11) + advance(10, 11)
    following += drop(10) + field(10) + field(11, 1) + add(12, 2)
    following += add(14, -1) + add(8, 1) + transition(HIT, SEARCH)
    # On success 8 == 4 + inputCount. The records start one word earlier.
    matched = drop(11) + restore + copy(10) + add(8, -1) + move(8, 10)
    matched += drop(4, 6) + drop(6, 3) + add(5, 2) + read(5) + transition(HIT, ISSUE)
    wide_hit = choice("context cursor",
        ({1: HIT, 4: 5, 8: range(5, 5 + MAX_INPUT), 11: remaining}, matched),
        ({1: HIT, 4: 5, 8: range(5, 5 + MAX_INPUT),
          11: range(remaining + 1, remaining + MAX_INPUT)}, following))
    indexed = choice("indexed",
        ({1: (SEARCH, MISS)}, []),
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
        ({1: HIT, 4: 5, 8: 3, 14: ANY}, field(10, 1) + inspect + wide_hit),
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
    # Preserve the rule address while loading its second input.
    # On the local page one expansion gives [address + 2, address].
    local_rules = range(FIRST_CONTROL_WORD, FIRST_CONTROL_WORD + 2048)
    second_input = reserve("second pointer", 2)
    linker.ops["vm second pointer"] = (2, [multiple({
        x: [x + 2, x] for x in local_rules})])
    try_second = choice("test second",
        ({3: 0, 12: 2, 13: local_rules, 17: ANY},
         [(13, second_input), (13, mem)] + depends),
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
    # The longest ligature in the desktop has 23 components. Short
    # candidates can reuse the equality check used by Coverage.
    max_components = 23
    scratch = 19 + max_components + 1

    distant = cancellation("cancel distant digits", scratch - 14)
    trial = choice("ligature record",
        ({1: SET, 9: NZ, 16: ANY}, rule + field(13, 1) + transition(SET, READY)))
    # SET means a new candidate is needed. READY remains set only while
    # every component of this candidate matches the unchanged tape.
    def mismatch_at(name, end):
        return choice(name, ({14: 0, end: 0}, []),
                      ({end: ANY}, transition(READY, SET)))

    near_miss = mismatch_at("component result", 25)
    far_miss = mismatch_at("distant component result", scratch)
    for component in range(1, max_components):
        tests = []
        for pos in range(2):
            cell = 19 + pos + component
            # Copy the component so failure leaves the tape unchanged.
            # Padding aligns the copy with one of two comparison slots.
            if cell < 25:
                end, compare_words, mismatch = 25, cancel, near_miss
            else:
                end, compare_words, mismatch = scratch, distant, far_miss
            pad = end - (cell + 1)
            compare = field(14, component + 1)
            compare += choice(f"watch component {pos} {component}",
                              ({14: range(8611, 8643), cell + 1: range(8611, 8643)},
                               boundaries[LIMIT]))
            compare += copy(14) * pad + copy(end)
            compare += [(14, compare_words)] * 8 + mismatch
            compare += drop(end) + drop(14, 1 + pad)
            tests.append(({1: READY, 13: range(component + 1, max_components + 1),
                           15: pos, cell: ANY}, compare))
        if component == 2:
            second_cases = tests
        trial += choice(f"component {component}", *tests)

    # A pair never needs components 3 and later. Enter the remainder
    # only through the second component's length and position guards.
    linker.ops["vm component 2"] = (5, [
        context(test, ops + trial[3:]) for test, ops in second_cases])
    trial = trial[:3]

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
    further = choice("more candidates", ({1: SET, 12: ANY}, repeat_trial * 8))
    # Advance in chunks. The count and candidate cursor remain on the
    # tape if no row has matched when a tick ends.
    ligature += trial + repeat_trial * 7 + further * 3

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
    # Separate user-supplied SequenceIndex values from the private
    # tags used for a top-level call and a vector load.
    issue += choice("offset record",
        ({5: offsets, 10: ANY}, add(5, bias_index)))
    first = choice("first", ({1: ISSUE, 5: NZ, 6: ANY}, issue + transition(ISSUE, ENTER)))
    # An action reading or changing the live counter itself cannot be
    # reused. A second glyph produced by a prior expansion is independent.
    refresh = choice("counter operand", ({5: 1, 10: range(8611, 8643)}, boundaries[LIMIT]))
    refresh += choice("reload input",
        *[({1: ENTER, 2: x, 5: 0, 9: x}, []) for x in LIVE[:4]],
        *[
        ({1: ENTER, 5: i, 9 + i: ANY}, [(2, clear)] + copy(9 + i) + move(9 + i, 2) + drop(9 + i))
        for i in range(2)])
    # The first record can also select the next input on the tape.
    controls += first
    controls += choice("initial index", ({1: ENTER, 5: 1, 10: ANY}, refresh))
    # Indexed SingleSubst uses a replacement ID. Format 1 uses a signed delta.
    # A replacement array may begin on the next page. Carry the
    # three-word header first, before adding a large Coverage index.
    rebase = choice("array carry",
        ({3: range(BANK + 1, BANK + PAGES - 1), 10: range(32768, 65534)},
         add(3, 1) + add(10, -32768)),
        ({3: 0, 10: range(32768, 65534)}, add(3, BANK + 1) + add(10, -32768)))
    single = []
    for pos in range(2):
        output = 15 + pos
        done = drop(4, 8) + transition(HIT, RET)
        single.append(({1: HIT, 4: 1, 8: 2, 11: pos, output: ANY},
            copy(10) + add(10, 3) + rebase + move(9, 10) + read(10) + [(output + 1, clear)]
            +move(10, output + 1) + drop(10) + done))
        # Convert a negative two's-complement delta to its magnitude
        # before subtracting it. Adding its high digits directly could
        # transiently produce reserved glyph 65534 or 65535.
        negate = copy(10) + [(11, clear)] + move(10, 11, sign=-1, zero=True) + drop(10)
        subtract = copy(output) + [(output, clear)] + move(10, output)
        subtract += move(output, output + 1, sign=-1, zero=True) + drop(output)
        apply_delta = choice(f"apply delta {pos}",
            ({10: range(32768, 65534), output: ANY}, negate + subtract),
            ({10: range(32768), output: ANY}, move(10, output)))
        single.append(({1: HIT, 4: 1, 8: 1, 11: pos, output: ANY},
            add(10, 2) + read(10) + apply_delta + done))
    # [8 format, 9 sequence offset, 10 table, 11 index, 12 cursor, 13 left, 14 parent page, 15 tape]
    seq = advance(9, 10) + drop(4, 6) + choice("length",
        ({3: 0, 4: range(FIRST_CONTROL_WORD, cursor_limit)}, [(4, point), (4, mem)]),
        ({4: ANY}, field(4) + add(5, 1))) + transition(HIT, EMIT)
    step += choice("leaf", *single, ({1: HIT, 4: 2, 10: ANY}, seq))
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
        ({1: (ENTER, SEARCH)}, []),
        ({1: MISS, 5: NZ, 8: range(remaining)}, restore_miss + retry + transition(MISS, SUB)),
        ({1: RET, 3: 0, 5: 0, 6: ANY}, finish),
        ({1: RET, 5: 0, 6: ANY}, [(3, clear)] + finish),
        ({1: RET, 5: NZ, 6: ANY}, again),
        # A wide match saves its remaining length in front of the
        # parent frame. Remove that word before reloading the original key.
        ({1: MISS, 4: 5, 5: NZ, 8: range(remaining, remaining + MAX_INPUT), 12: ANY},
         drop(8) + restore_miss + retry + transition(MISS, SUB)),
        ({1: MISS, 4: 5, 5: 0, 8: range(remaining, remaining + MAX_INPUT), 12: ANY},
         drop(4, 8) + [(3, clear)] + transition(MISS, DONE)),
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
        ({1: (SEARCH, MISS)}, []),
        ({1: HIT, 4: 5, 11: 2, 14: ANY}, controls),
        ({1: HIT, 4: 5, 8: range(5, 5 + MAX_INPUT), 11: range(remaining, remaining + MAX_INPUT)}, wide_hit + first),
        ({1: HIT, 4: 5, 11: 0, 13: NZ, 15: ANY}, save),
        ({1: HIT, 4: 5, 11: 0, 13: 0, 15: ANY}, tail + controls),
        ({1: HIT, 4: (1, 2), 14: ANY}, payload),
        ({1: HIT, 4: 4, 8: 1, 15: ANY}, ligature),
        ({1: SET, 4: 4, 8: 1, 12: ANY}, further * 4))
    resume = step
    # A completed call can return another executable frame. Remove
    # the caller and leave the result on the same tape.
    receipt = reserve("step request", 2)
    repeat_step = reserve("repeat request", 2)
    tail_call = choice("enter result",
        ({1: (ENTER, SUB, SEARCH)}, []),
        ({0: EXECUTE_RESULT, 1: DONE, 4: LIVE, 5: ENTER, 12: ANY}, drop(0, 4) + [(0, receipt)]),
        ({0: STEP, 1: DONE, 4: LIVE, 5: ANY}, drop(0, 4)),
        ({0: RUN, 1: DONE, 4: LIVE, 5: range(1, EMIT), 12: ANY},
         drop(0, 4) + [(0, repeat_step)]))
    step = common + indexed + branch + step + tail_call
    # Leave the tape in place. Recover the tag and page, then issue the
    # parent's next record with the resulting input glyph.
    unwind = drop(5, 3) + copy(0) * 3 + [(0, clear)] + move(7, 0) + drop(7)
    unwind += [(3, clear)] + move(6, 3) + drop(6)
    unwind += add(1, ENTER - CALL) + issue + refresh
    run_child = put("nested context", 5, context({1: NESTED, 14: ANY},
                                                   transition(NESTED, HIT) + controls))
    t = put("tick", 5, [])
    tick = [(0, t)]
    # Return mode 19 enters the indexed handler. A RUN request reuses
    # this entry for each subsequent transition on the same glyph tape.
    for request, mode in (("step", STEP), ("repeat", RUN)):
        linker.ops[f"vm {request} request"] = (2, [multiple({
            key: [mode, ENTER, key, 0, t, 19 if mode == RUN else 2, 0, 0, key] for key in LIVE})])
    expand = put("frame", 2, [])
    # Reassemble a caller after a shifted application. Its prefix is
    # untouched, even if the child inserted or deleted glyphs.
    child = width + 5
    restore_prefix = copy(5) + [(5, clear)] + copy(5) * 3
    restore_prefix += move(child + 4, 5) + move(child + 6, 7) + add(6, DONE)
    restore_prefix += drop(child + 4, 4)
    restore_prefix += choice("restore prefix", *[
        ({1: bias_index + i, 8 + width: ANY}, drop(9, width - i)) for i in offsets])
    restore_prefix += drop(1) + add(0, CALL - SLIDE)
    restore_prefix += choice("tail prefix", ({2: 0, 3: ANY}, drop(0, 4)))
    stack = put("stack", 5, [
        context({0: SLIDE, child: FRAME_TAGS, child + 1: DONE, child + 3: ANY}, restore_prefix),
        context({0: SLIDE, child: ANY}, [(child, t)]),
        context({0: CALL, 4: FRAME_TAGS, 5: DONE, 8: ANY}, unwind),
        context({0: CALL, 4: FRAME_TAGS, 5: NESTED, 18: ANY}, [(4, run_child)]),
        context({0: CALL, 4: ANY}, [(4, t)]),
    ])
    assert all(pos == 0 for pos, _ in step)
    VECTOR = 17
    ACCEPTED = 18
    vector = reserve("vector", 2)
    predicate = reserve("predicate", 5)
    interpret = reserve("context vector", 5)
    linker.vectors = [linker.order[op - linker.count] for _, op in step]
    lookup = add(4, 1) + [(4, directory), (1, promote)]
    linker.ops["vm tick"] = (5, [
        ctx([range(PC - 1, PC + PC_CAPACITY)], [(0, decode_pc), (0, t)]),
        ctx([REQUESTS, range(HOST - 1, HOST + PC_CAPACITY)], [(1, expand)]),
        context({0: FRAME_TAGS, 1: ENTER, 4: range(INDEX - 1, 32767), 5: 2}, lookup + step),
        ctx([(CALL, SLIDE)], [(0, stack)]),
        context({0: FRAME_TAGS, 1: VECTOR, 12: ANY}, [(0, interpret)]),
        ctx([FRAME_TAGS, SEARCH, range(HOST, HOST + PC_CAPACITY)],
            more_points * 4 + step[5:]),
        ctx([FRAME_TAGS, range(1, EMIT)], step),
    ])
    # Stop issuing batches of ticks as soon as the outer frame finishes.
    def batch(name, ops):
        return choice(name, ({0: (CALL, SLIDE), 4: ANY}, ops), ({1: (*range(1, EMIT), VECTOR), 5: ANY}, ops))

    four = batch("four ticks", tick * 4)
    sixteen = batch("sixteen ticks", four * 4)
    rest = batch("next", tick * 2 + sixteen * 5)
    put("execute", 5, [
        ctx([REQUESTS, ENTER] + [ANY] * 7, tick * 2 + rest),
        ctx([RUN, ENTER] + [ANY] * 7, add(5, 17) + tick * 2 + rest * 2),
    ])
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
        (0, address), (0, readers[4]), (0, discard), (0, origin),
        (0, ADVANCE), (0, delta(PC - HOST)), (0, t)
    ]))
    # Both the native and interpreted dispatches read this one table.
    frames = {key: [ENTER, key, 0, root, 2, 0, 0, key]
              for key in range(HOST, HOST + PC_CAPACITY)}
    frames[HOST - 1] = [ENTER, HOST, 0, entry, 2, 0, 0, HOST]
    linker.ops["vm frame"] = (2, [multiple(frames)])
    # The controller and the array operations below enter the same tick.
    # SequenceIndex 3 is an internal request to keep a successful match
    # on the tape, before the scalar replacement is read. The array caller
    # promises a single dense Coverage range and one page of replacements.
    from machine import BUS, TAG as GRID_PAGE

    width = 21
    first_input = BUS + 3
    vector_index = 3

    def read_batch(count):
        # ContextSubst format 2. One class per page, one record per word.
        # The memory reader IDs are the same ones used by scalar loads.
        size = len(pages) - 2
        cov = coverage(range(BANK + 2, BANK + PAGES))
        classes = w(1, BANK + 2, size, *range(1, size + 1))
        pos = 8 + 2 * (size + 1)
        table = pos + len(cov) + len(classes)
        stride = 8 + 6 * count
        offsets = [table + stride * i for i in range(size)]
        head = w(2, pos, pos + len(cov), size + 1, 0, *offsets)
        rules = bytearray()
        for reader in pages[2:]:
            records = [v for j in range(1, count + 1) for v in (j, reader)]
            rules += w(1, 4, count + 1, count, *([0] * count), *records)
        return head + cov + classes + rules

    load = put("batch load", 5, read_batch(width))

    def gather(n):
        # The tick resolved the ExtensionSubst and Coverage of first_input.
        # Word 9 is its index and word 10 is the subtable pointer. The array
        # follows a three-word header. Keep [bank, address, operands...].
        ops = move(9, 10) + add(10, 3) + drop(11, 4) + drop(4, 6) + drop(0, 3)
        # Address of x = address of first_input + (x - first_input).
        ops += [(i, delta(-first_input)) for i in range(2, n + 2)]
        ops += move(1, *range(2, n + 2)) + drop(1)
        ops += [(0, load if n == width else linker.first["vm adjacent"])] + drop(0)
        guard = {0: TAG, 1: HIT, 2: first_input, 3: range(BANK + 2, BANK + PAGES),
                 4: 1, 8: 2, 11: vector_index, 14 + n: ANY}
        return choice(f"gather {n}", (guard, ops))

    batches = {n: gather(n) for n in (1, width)}
    arrays = {
        "columns": ("zip/load predicate",),
        "strokes": ("segments/cell 0", "segments/cell 1"),
    }
    frames = {}
    for targets in arrays.values():
        for label in targets:
            record = [TAG, ENTER, first_input, 0, linker.first[label], vector_index, 0, 0, 0]
            frames[label] = put("frame " + label, 2, multiple({0: record}))

    # The two callers differ in the layout of their operands. Columns
    # comprise runs of 21 or 10 cells. Each vertex pair carries a page tag.
    # A one-cell pass handles the final segment, or any shorter remainder.
    for label, targets in arrays.items():
        tagged = len(targets) > 1
        count = 17424 if tagged else 434
        cells = range(first_input, first_input + count)
        rules = []
        runs = []
        for page, target in enumerate(targets):
            for size in ((width, 1) if tagged else (width, 10, 1)):
                inputs = [GRID_PAGE + page, cells] if tagged else [cells]
                ops = [(2 * i, pop) for i in reversed(range(size))] if tagged else []
                pad = width - size if size > 1 else 0
                # Pad a short run by repeating its first operand. The
                # extra results are discarded in the same context.
                ops += copy(0) * pad
                ops += copy(0) + [(0, clear), (0, frames[target]), (0, t)]
                ops += batches[size + pad] + drop(0, pad)
                if tagged:
                    rules.append(ctx(inputs * size, ops))
                else:
                    runs.append(w(size, len(ops), *([1] * (size - 1)),
                                  *(value for pair in ops for value in pair)))
        if runs:
            # All operands in a run belong to the same contiguous class.
            # Put the longest match first and share one Coverage and ClassDef.
            from tables import storage
            cov = coverage(cells)
            classes = w(2, 1, cells.start, cells.stop - 1, 1)
            head = w(2, 12, 12 + len(cov), 2, 0, 12 + len(cov) + len(classes))
            rules.append(head + cov + classes + storage(w(len(runs)), runs))
        put(label, 5, rules)

    # The first twelve words are executable LookupList offsets. Pass a
    # common probe to the selected object and recover its address label.
    # The address, not the value returned, determines which call is issued.
    low_words = [ctx([range(INDEX, 32768)], [(0, directory)])]
    for address in range(1, INDEX):
        low_words.append(ctx([address], [(0, clear)] + add(0, 2) + [(0, address - 1)]))
    aligned = put("aligned word", 5, low_words)

    # The high bit marks a half-word cursor in the lookup header. Splice
    # adjacent big-endian words. The target subtable itself is word aligned.
    odd = add(0, -32768) + copy(0) + add(1, 1) + [(0, aligned), (1, aligned)]
    odd += copy(1) + [(2, clear)]
    for bit in (12, 8):
        for pos in (0, 1):
            rows = []
            for digit in range(15, 0, -1):
                v = digit << bit
                band = range(v, min(v + (1 << bit), 65534))
                ops = add(0, -v)
                if pos:
                    ops += add(1, v >> 8)
                rows.append(ctx([band, ANY], ops))
            odd.append((pos, put(f"nibble {bit} {pos}", 5, rows)))
    up = put("byte up", 1, single_table({x: x << 8 for x in range(256)}))
    odd += [(0, up)] + drop(1) + move(1, 0, bits=8) + drop(1)
    linker.ops["vm word"] = (5, low_words + [ctx([range(32768, 65534)], odd)])
    # For an odd base and an odd Offset16 the carry is one word.
    half = list(word_address)
    for i in (4, 5, 6, 7):
        half += add(i, 32768)
    half += add(9, 1) + [(4, read_word), (5, read_word)]
    linker.ops["vm header"] = (5, [
        context({4: range(start, end, 2)}, half)
        for start, end in ((1, 32767), (32767, 65523))
    ] + [context({4: range(2 * INDEX)}, word_address + [(4, read_word), (5, read_word)]),
         context({4: ANY}, even_address)])

    # Link extra arithmetic shortcuts after the main program so that
    # they do not renumber existing operands. These compute only sums
    # and pointer pairs. The addressed data always comes from memory.
    core = move(narrow, 2)[0][1]
    linker.ops["vm short key"] = (5, [context({narrow - 2: ANY}, [(0, core)])])
    pair = pointers("cover offset", FIRST_CONTROL_WORD, cursor_limit, [1, 0])
    linker.ops["vm format"][1].insert(1, context(
        {3: 0, 9: range(FIRST_CONTROL_WORD, cursor_limit)}, [(9, pair), (9, mem)]))
    # An offset below 1024 bytes advances by at most 511 words.
    # Both pointers therefore fit in the local cursor table.
    local_set = advance(9, 10) + drop(9) + copy(9)
    local_set += [(9, point), (9, mem)] + transition(HIT, RULE)
    linker.ops["vm sets"][1].insert(1, context(
        {1: HIT, 3: 0, 4: 5, 9: range(1, 1024),
         10: range(FIRST_CONTROL_WORD, cursor_limit - 512)}, local_set))

    # Rebuild small register values with immediate adds. Operand
    # values outside these ranges use the usual radix transfers.
    linker.ops["vm reload input"][1][-2:-2] = [
        context({1: ENTER, 5: 0, 9: base + n},
                [(2, clear)] + add(2, base) + add(2, n))
        for base in (HOST - 2, PC, SELECT, TAG) for n in range(4 if base == HOST - 2 else 3)]
    for cell in (9, 14, 15):
        ident = move(cell, 2)[0][1]
        name = linker.order[ident - linker.count]
        linker.ops[name][1][:0] = [
            context({cell - 2: base + n}, add(0, base) + add(0, n))
            for base in (HOST - 2, TAG) for n in range(5)]
    # A biased subtraction is safe when both endpoints are in
    # the target band. The index still comes from the table.
    linker.ops["vm near range"][1][3:3] = [
        context({2: x, 12: range(max(0, x - 8192), min(65534, x + 8192)),
                  13: range(max(0, x - 8192), min(65534, x + 8192))},
           add(12, bias - x) + add(13, bias - x))
        for x in (PC, BANK + PAGES - 1, TAG, HOST + 1)]

    # Reuse the +2 pointer pair for the argument count and record cursor.
    here = drop(4, 9) + drop(5, 3)
    here += [(4, second_input)] + add(5, 1) + [(5, mem)] + transition(RULE, ISSUE)
    linker.ops["vm match rule"][1].insert(0, context(
        {1: RULE, 3: 0, 12: 1, 13: local_rules, 17: ANY}, here))

    # Offset 8 addresses the first word after a one-subtable header.
    # Use the word pointer directly when this is in local memory.
    local = drop(6) + add(8, 4) + copy(8) + [(8, mem)]
    decode = choice("short offset",
        ({6: 8, 7: range(FIRST_CONTROL_WORD, 32768), 9: ANY}, local),
        ({9: ANY}, sub[2:]))
    direct = [(4, halve), (4, fan), (4, directory), (5, directory),
              (5, decrements[1]), (6, directory)] + decode
    linker.ops["vm header fields"][1][0] = context(
        {4: range(CONTROL, 22528, 2)}, direct)

    # Fuse comparison and row calculation in the first register bank.
    # A changed lower endpoint takes the general path. Always add the
    # current Coverage index and check the upper endpoint.
    linker.ops["vm near range"][1][0:0] = [
        context({1: SEARCH, 2: x, 4: 5, 8: 1, 12: HOST,
                 13: range(x, 65534), 16: ANY},
                add(14, x - HOST) + drop(9, 5) + drop(10) + transition(SEARCH, HIT))
        for x in range(HOST, HOST + len(linker.program_order))]
    # For an immediate key, compare one integer instead of eight digits.
    keys = (1, 2, SELECT, SELECT + 1, *range(HOST, HOST + 6))
    hit = drop(10, 4) + accepted
    key_compare = choice("compare immediate",
        *[({2: key, 12: key, 14: ANY}, hit) for key in keys],
        ({11: 0, 14: ANY}, drop(8, 7) + transition(SEARCH, MISS)),
        ({14: ANY}, drop(12) + add(9, 1)))
    linker.ops["vm membership"][1].insert(2,
        context({1: SEARCH, 2: keys, 10: 1, 14: ANY}, key_compare))
    # Short indices can be added directly on a single page.
    plus_index = choice("indexed address", *[
        ({9: j, 10: ANY}, drop(9) + copy(9) + add(9, 3 + j) + [(9, mem)])
        for j in range(1, 28)])
    linker.ops["vm indexed"][1].insert(2,
        context({1: HIT, 3: 0, 4: (2, 4, 5), 8: 1, 9: range(1, 28),
                 10: range(FIRST_CONTROL_WORD, 32725)}, plus_index))

    # Context format 3, using a vector read of the offset list. Enter
    # through the same LookupList load as the scalar decoder. A root
    # lacks the saved page word carried by a child, so insert zero.
    from contexts import HEADERS, BASE, WIDTH, SPAN, LINE
    from tables import words
    area = HEADERS
    header = put("vector addresses", 2, multiple({
        h: [h // 2, h // 2 + 2, h // 2 + 3, h + 65536 - BASE - 2] for h in area}))
    start = [(4, header), (4, directory), (5, directory)] + transition(COV, VECTOR)
    linker.ops["vm header fields"][1][:0] = [
        context({4: area, 5: 2, 6: ANY}, copy(6) + start),
        context({4: area, 5: 0}, start)]
    # [4 type, 5 left, 6 cursor, 7 biased base, 8 seq, 9 caller, 12 tape]
    # Compute the physical address of the Sequence prefix. Aligned
    # headers allow a single immediate add to rebase the Offset16.
    # Insert the offset after the incremented cursor.
    load = [(5, decrements[1])] + copy(6) + add(6, 1) + [(7, directory)]
    rebase = choice("vector offset", *[
        ({8: h + 65536 - BASE - 2}, add(7, h - BASE - 2)) for h in area])
    cursor = 220
    starts = []
    for label in linker.vectors:
        for table in linker.ops[label][1]:
            _, n, k, *_ = words(table)
            starts.append(cursor)
            cursor += 8 + 2*n + 4*k
    split = put("vector cursors", 2, multiple({
        a: [a, (BASE + a + 2) // 2 - 2, a] for a in starts}))
    load += rebase + [(7, split), (9, vector)]
    # [7 A, 8 record cursor, 9 fmt, 10 n, 11 k, 12 offsets..., base, seq, caller, tape]
    # Pad only the offset vector. The distance to the matching input
    # is now the same for every operand, independent of the input count.
    from tables import ligatures
    load += choice("vector width", *[
        ({9: 3, 10: n, 12 + n: ANY},
         add(8, 3 + n) + padspace(12 + n, WIDTH - n))
        for n in range(1, WIDTH + 1)])
    load += choice("absolute offsets", *[
        ({7: addr, 11 + WIDTH: ANY},
         [(i, delta(addr)) for i in range(12, 12 + WIDTH)])
        for addr in starts])
    load += choice("test offsets", *[
        ({10: n, 11 + n: ANY}, [(i, predicate) for i in range(12, 12 + n)])
        for n in range(1, WIDTH + 1)])
    # Once every tested address is zero, collapse the verified run in
    # one operation. Untested padding is discarded independently.
    folds = {n: put(f"verified {n}", 4, ligatures([((0,) * n, 0)]))
             for n in range(2, WIDTH + 1)}

    def consume(n):
        shrink = [(12, folds[n])] if n > 1 else []
        return shrink + drop(12, WIDTH - n + 1) + transition(VECTOR, ACCEPTED)

    matched = choice("vector match", *[
        ({9: 3, 10: n, **{12 + j: 0 for j in range(n)}}, consume(n))
        for n in range(1, WIDTH + 1)], ({11 + WIDTH: ANY}, drop(12, WIDTH)))
    load += matched + drop(9, 2) + drop(7)
    # [7 record cursor, 8 k, 9 base, 10 seq, 11 caller, 14 tape]
    # Align a vector child with the same operand window as a scalar call.
    slots = range(19)
    offset = put("align operand", 2, multiple({i: [i] * (19 - i) for i in slots}))
    fold = put("release operand", 4, ligatures(
        ((i,) * (19 - i), 0) for i in slots[:-1]))
    vector_ids = {linker.first[name] for name in linker.vectors}
    # If a child is another interpreted context, enter it through
    # LookupList on a fresh frame. Keep the caller to the left.
    pos = 27
    nested_ids = sorted(vector_ids)
    begin = put("nested vector", 2, multiple({
        child: [TAG, ENTER, 0, 0, child, 2, 0, 0] for child in nested_ids}))
    call = copy(pos) + [(pos, clear)] + copy(0) + move(0, pos + 1) + drop(0)
    call += [(pos, begin)] + [(pos, t)] * 12 + drop(pos, 4)
    apply = put("invoke", 5, [context({0: nested_ids, pos: ANY}, call)])
    first_word = BASE // 2 - 2
    pointer = pointers("vector records", first_word, first_word + SPAN // 2, (1, 0, 2))
    issue_pair = [(7, pointer), (7, pages[1]), (8, pages[1]),
                  (8, offset), (7, apply), (8, fold)] + drop(7, 2)
    # The vector window accepts up to 24 records. The actual count
    # in the subtable determines how many times to advance.
    records = choice("vector count", *[
        ({8: count, 14: ANY}, issue_pair * count) for count in range(1, 25)])
    leave = drop(4, 7) + transition(ACCEPTED, RET)
    over = choice("vector result",
        ({1: ACCEPTED, 14: ANY}, records + leave),
        ({1: VECTOR, 5: 0, 14: ANY}, drop(4, 7) + transition(VECTOR, RET)),
        ({1: VECTOR, 5: NZ, 14: ANY}, drop(7, 2)))
    # A child may shorten its input. Re-match before a return.
    linker.ops["vm context vector"] = (5, [
        context({4: 5, 5: NZ, 12: ANY}, load + over + resume + tail_call)])

    # Decode a compact MultipleSubst with one two-glyph Sequence. The
    # pointer expansion is arithmetic only. Read and validate every live
    # header and the sole Coverage key before using the payload addresses.
    # A differently packed table resumes the ordinary decoder unchanged.
    compact = range(8000, 8512)
    byte_headers = range(2 * (compact.start - 4), 2 * (compact.stop - 4), 2)
    relative = (-4, -2, -1, 0, 1, 2, 3, 4, 7, 8, 9, 5, 6, 0)
    addresses = put("inline sequence cursors", 2, multiple({
        h: [h // 2 + 4 + offset for offset in relative] for h in byte_headers}))
    check = put("inline sequence check", 4, ligatures(
        ((key, 0, 2, 1, 8, 1, 14, 1, 8, 2, 1, 1, key), key)
        for key in range(HOST, HOST + PC_CAPACITY)))
    inline = [(4, addresses)] + [(i, directory) for i in range(4, 7)]
    inline += [(i, mem) for i in range(7, 15)] + [(2, check)]
    accept = copy(3) + [(3, clear), (4, mem), (5, mem)] + drop(6, 6)
    # A miss leaves the decoded header and its word pointer intact.
    # Restore the remaining-subtable counter and both base registers.
    fallback = drop(7, 10) + copy(7) * 2 + add(8, -4) + add(9, -4)
    fallback += [(5, decrements[1])] + decode
    inline += choice("inline sequence result",
        ({3: range(compact.start + 5, compact.stop + 5), 10: ANY},
         accept + transition(COV, DONE)),
        ({3: 0, 22: ANY}, fallback))
    linker.ops["vm header fields"][1].insert(0, context(
        {1: ENTER, 2: range(HOST, HOST + PC_CAPACITY), 3: 0,
         4: byte_headers, 5: 0, 7: 0, 9: ANY}, inline))
    # A local ContextSubst rule set can have one input and any number of records.
    # Expand the set pointer to the seven fields that establish this
    # shape. The validated record supplies the target and SequenceIndex.
    # Noncontiguous records and longer matches keep the normal rule walk.
    pack_limit = 8184
    pack = pointers("inline set cursors", 7800, pack_limit,
                    (0, 1, 2, 5, 4, 6, 3, 0))
    loaded = [(10, pack)] + [(i, mem) for i in (10, 11, 12, 13, 14, 16)]
    unpack = drop(4, 9) + [(7, decrements[1])] + drop(8, 3)
    unpack += transition(HIT, ENTER)
    resume_set = drop(10, 7) + local_set[1:]
    packed_set = advance(9, 10) + loaded + choice("inline set result",
        ({10: 1, 11: 4, 12: 1, 14: 0, 16: range(1, 8192), 21: ANY}, unpack),
        ({21: ANY}, resume_set))
    linker.ops["vm sets"][1].insert(0, context(
        {1: HIT, 3: 0, 4: 5, 8: 1, 9: range(1, 512),
         10: range(7800, pack_limit - 256), 11: 2, 12: 0, 13: 0, 14: ANY},
        packed_set))
    # Compare short control-register values directly. Both operands come
    # from the current tape: the live component and the ligature record.
    # Positions outside this interval use the digit-wise comparator.
    small = range(PENDING, PENDING + 4)
    equals = choice("small components",
        *[({14: v, 21: v}, []) for v in small],
        ({21: ANY}, transition(READY, SET)))
    linker.ops["vm component 1"][1].insert(0, context(
        {1: READY, 13: 2, 15: 0, 20: small},
        field(14, 2) + equals + drop(14)))

    for emit_transfer in deferred_transfers:
        emit_transfer()
    # When moving a known register value, one addition can transfer
    # all its digits. Only specialize disposable source registers.
    def immediate(src, dst, base, digits):
        op = move(src, dst)[0][1]
        label = linker.order[op - linker.count]
        origin = min(src, dst)
        linker.ops[label][1][:0] = [
            context({src - origin: base + n, dst - origin: ANY},
                    add(dst - origin, base) + add(dst - origin, n))
            for n in digits]

    immediate(7, 0, TAG, (1, 2, EXECUTE_RESULT - TAG, STEP - TAG))
    immediate(7, 0, HOST, (0, 1, 2))
    immediate(child + 4, 5, TAG, (STEP - TAG,))
    immediate(12, 19, HOST, (1, 2))
    immediate(9, 10, HOST, (0, 1))
    immediate(10, 16, HOST, (0, 1))

    # A range starting at 1 is common in dense arrays.
    # Keep the upper bound and the live startCoverageIndex in the sum.
    linker.ops["vm near range"][1][:0] = [
        context({1: SEARCH, 2: x, 4: 1, 8: 2, 12: 1, 13: range(x, 65534), 16: ANY},
                add(14, HOST) + add(14, x - HOST - 1) + drop(9, 5) + drop(10) + accepted)
        for x in (HOST + 1, HOST + 2)]
    linker.ops["vm near range"][1].insert(0,
        context({1: SEARCH, 2: first_input, 4: 1, 8: 2, 12: BUS,
                 13: range(first_input, 65534), 16: ANY},
                add(14, first_input - BUS) + drop(9, 5) + drop(10) + accepted))
    # Accelerate the high-use arithmetic offsets in this small ROM.
    op = advance(9, 10)[0][1]
    linker.ops[linker.order[op - linker.count]][1][:0] = [
        context({0: value, 1: ANY}, add(1, value // 2))
        for value in (426, *range(16, 42, 2))]

    # Prefix padding of at least five cells consists entirely of zeroes.
    # Fold a verified run before removing any remaining scratch cells.
    for i in offsets:
        padding = MAX_INPUT - 1 - i
        if padding < 5:
            continue
        batch = min(padding, WIDTH)
        linker.ops["vm restore prefix"][1][i - 2] = context(
            {1: bias_index + i, 8 + MAX_INPUT - 1: ANY},
            [(9, folds[batch])] + drop(9, padding - batch + 1))

    # Select a high memory page in one add when the selector lies
    # in the top four banks. All other selectors use the general move.
    linker.ops["vm extension bank"][1][:0] = [
        context({8: index, 9: ANY}, add(3, BANK + index))
        for index in range(PAGES - 4, PAGES)]
    # A zero-distance range has exactly the bias in both directions.
    sub_index = move(12, 14, sign=-1)[0][1]
    linker.ops[linker.order[sub_index - linker.count]][1].insert(
        0, context({0: bias, 2: ANY}, add(2, -bias)))
    from recursive import compile_calls
    compile_calls(linker, pos, t, copy, drop, clear, delta, context, put, tail_call)
    # The addressed operand is a zero scratch word. Transfer common
    # field values directly, without selecting or issuing an instruction.
    # The receiver still loads the ID via LookupList and decodes it.
    fast_numbers = [mem, directory, dup, pop, clear, decrements[1],
                    delta(1), delta(2), delta(4)]
    linker.ops["vm call move index"][1][:0] = [
        context({0: x, 44: 0}, add(44, x)) for x in fast_numbers]
    linker.ops["vm call vector index"][1][:0] = [
        context({0: x, pos + 1: 0}, add(pos + 1, x)) for x in fast_numbers]
    return ["vm execute", "vm continue", "vm retire"]
