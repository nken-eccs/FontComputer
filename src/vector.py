"""Read dense SingleSubst arrays in groups during ordinary shaping.

Each group follows a live LookupList entry and the first subtable offset.
The linker certifies a dense array with a single Coverage range at a page
boundary. GDEF lets non-adjacent operands share an opening across separators.
This operator does not scan alternative subtables or decode arbitrary GSUB.
"""

from struct import pack, unpack_from

from interpreter import ANY, BANK
from machine import BUS, TAG
from mask import BASE_RANGES
from native import PAGES
from tables import coverage, ctx, multiple, storage, w
from window_rules import add_dispatch, route_plots
from glyphs import ANSWER

PAGE = 65536
FIRST_ARRAY_PAGE = 150
BANK_TAG = 36424
OPEN_TAG = 35
ADDRESS = 52  # The shared "scan address" lookup emitted by sweep.install.
WIDTHS = (32, 21, 8, 2, 1)


def classification():
    """Use the same GDEF base classes as the in-font context reader."""
    ranges = [field for lo, hi in BASE_RANGES for field in (lo, hi, 1)]
    return w(1, 0, 12, 0, 0, 0, 2, len(BASE_RANGES), *ranges)


def align_arrays(s, targets):
    """Place each read window and its embedded SingleSubst on one page."""
    program = s.p
    base = FIRST_ARRAY_PAGE * PAGE
    for target in targets:
        previous, = s.bodies(target)
        if previous % PAGE == 0:
            continue

        # The ten-byte Coverage at the end contains one contiguous range.
        length = s.read(previous + 2) + 10
        header = s.header(target)
        wrapper = header + s.read(header + 6)
        s.g.extend(bytes(base + length - len(s.g)))
        s.write(base, s.g[previous:previous + length])
        s.write(wrapper + 4, pack(">I", base - wrapper))

        # The embedded table starts just after the outer six-byte header.
        # Its separate extension must still point to those very same bytes.
        name = program.order[target - program.count]
        original, index = program.refs[name]
        header = s.header(program.first[original])
        wrapper = header + s.read(header + 6 + 2 * index)
        assert wrapper + unpack_from(">I", s.g, wrapper + 4)[0] == previous + 6
        s.write(wrapper + 4, pack(">I", base + 6 - wrapper))
        # Retire the unaligned allocation. The executable body and its
        # data view now occupy exactly one physical span in the font.
        assert previous // PAGE == (previous + length - 1) // PAGE
        s.write(previous, bytes(length))
        base += PAGE


def install(s):
    program = s.p
    cells = range(BUS + 3, 65534)
    ports = [program.first[f"memory {j}"] for j in range(2, PAGES)] + s.ports

    def vm(name):
        return program.first["vm " + name]

    def plus(value):
        return vm(f"plus {value}")

    def masked(name, data):
        lookup = s.add(name, 5, data)
        s.write(s.header(lookup) + 2, w(2))  # IgnoreBaseGlyphs
        return lookup

    def delta(value):
        return s.add(f"delta {value}", 1, w(1, 6, value % PAGE) + coverage(ANY))

    pop, duplicate, zero = map(vm, ("pop", "duplicate", "zero"))
    half, read, add = map(vm, ("call half", "call read", "call sum"))
    directory = program.first["directory"]
    # Reuse the index adjustment to encode a Coverage origin in 0..31.
    # First add 13 to avoid underflow at the low end of that interval.
    index_word = delta(3 - BUS)
    select_bank = delta(BANK_TAG - BANK)

    def concurrent(width):
        # Context format 2 selects one rule per physical bank. Each pair of
        # records adjusts an address, then reads that word from the bank.
        cov = coverage(range(BANK_TAG + 2, BANK_TAG + s.total))
        classes = w(1, BANK_TAG + 2, len(ports), *range(1, len(ports) + 1))
        head = 8 + 2 * (len(ports) + 1)
        start = head + len(cov) + len(classes)
        rows = []
        for port in ports:
            records = [x for j in range(1, width + 1) for x in (j, index_word, j, port)]
            rows.append(w(1, 4, width + 1, 2 * width, *([0] * width), *records))
        offsets = [start + i * len(rows[0]) for i in range(len(rows))]
        header = w(2, head, head + len(cov), len(ports) + 1, 0, *offsets)
        return masked(f"read {width}", header + cov + classes + b"".join(rows))

    contiguous = {
        "vm columns": "zip/load predicate",
        "numerals/load predicate": "numerals/load predicate",
        "add/load predicate": "add/load predicate",
        "calculate/load predicate": "calculate/load predicate",
        "operation/load span": "operation/load span",
    }
    targets = [program.first[name] for name in contiguous.values()]
    short = program.first["short column/load span"]
    division = [program.first[f"{name}/load predicate"] for name in
                ("shift dividend", "trial 8", "trial 4", "trial 2", "trial 1")]
    align_arrays(s, [*range(1145, 1204), *targets, *division, short])

    def certify(target):
        # Verify the layout, never the answer. The page number is determined
        # by following the real pointer for each group at shape time.
        body, = s.bodies(target)
        assert body % PAGE == 0 and s.read(body) == 2
        cov = body + s.read(body + 2)
        assert s.read(cov) == 2 and s.read(cov + 2) == 1
        assert s.read(cov + 4) == BUS and s.read(cov + 8) == 0
        assert s.read(cov + 6) + 1 == BUS + s.read(body + 4)

    # The array opener matches [35, 0, lookup ID + 1, 0] directly. The ID
    # is biased by one because LookupList starts with LookupCount. Read the
    # header and its first Offset16, then use the scalar reader's address
    # helper to follow the extension. The resulting word offset is zero.
    # Reuse that register for CoverageOffset, then read the first covered
    # glyph without transferring an address to an extra scratch register.
    decode = [
        (3, pop), (2, directory), (2, half), (2, duplicate), (2, duplicate),
        (2, directory), (4, plus(3)), (4, directory), (4, half),
        (3, add), (3, pop), (2, ADDRESS),
        (0, pop), (0, pop), (0, pop), (0, plus(BANK)),
        (1, plus(1)), (0, read), (1, half), (1, plus(2)), (0, read), (1, plus(13)), (1, index_word),
    ]
    open_array = s.add("open array", 5, ctx([OPEN_TAG, 0, ANY, 0], decode))

    def group(width):
        # The real first covered glyph is normalized to a five-bit
        # register. The group matches [page, first, operands...].
        # Each operand's address is (gid - first + 3). The common
        # page reader adds 3 - BUS. Adjust the remaining difference
        # in every active lane before applying that reader.
        memory = concurrent(width)
        tail = [(1, pop), (0, select_bank), (0, memory), (0, pop)]
        rows = []
        for code in range(32):
            shift = 16 - code
            if shift == 0:
                deltas = []
            elif shift < 0:
                deltas = [plus(-16), plus(16 + shift)]
            else:
                deltas = [plus(shift)]
            steps = [(j+2,d) for j in range(width) for d in deltas] + tail
            records = [v for pair in steps for v in pair]
            # With zero adjustment the child memory reader alone needs
            # to match the operands. Its parent only consumes the header.
            lanes = width if deltas else 0
            rows.append(w(lanes+2, len(steps), code+1, *([0]*lanes), *records))
        cov = coverage(range(BANK+2,BANK+s.total))
        classes = w(1,0,32,*range(1,33))
        head = 8 + 2*33
        offset = head+len(cov)+len(classes)
        header = w(2, head, head+len(cov),33,offset,*([0]*32))
        return masked(f"gather {width}", header+cov+classes+storage(w(len(rows)),rows))

    groups = {width: group(width) for width in WIDTHS}

    def schedule(label, ids):
        for target in ids:
            certify(target)
        # A grid emits alternating array tags and operands. Match the
        # longest run of equal tags and keep only its first tag for lookup.
        length = len(ids)
        seed = s.add(f"start {label}", 2, multiple({
            TAG + i: [OPEN_TAG, 0, target + 1, 0] for i, target in enumerate(ids)
        }))
        cov = coverage(range(TAG, TAG + length))
        operand = length + 1
        tags = [field for i in range(length) for field in (TAG + i, TAG + i, i + 1)]
        classes = w(2, operand, *tags, cells.start, cells.stop - 1, operand)
        head = 8 + 2 * (length + 2)
        start = head + len(cov) + len(classes)
        body = bytearray()
        offsets = []
        fused = {}
        for tag in range(1, length + 1):
            fused[tag] = []
            rows = []
            for width in WIDTHS:
                ops = [(j * 2, pop) for j in reversed(range(1, width))]
                ops += [(0, seed), (0, open_array), (0, groups[width])]
                pattern = [operand, tag] * (width - 1) + [operand]
                if label == "evaluate":
                    fused[tag].append(([], pattern, ops))
                    continue
                records = [value for pair in ops for value in pair]
                rows.append(w(width * 2, len(ops), *pattern, *records))
            if rows:
                offsets.append(start + len(body))
                body += storage(w(len(rows)), rows)
        if label == "evaluate":
            return fused
        header = w(2, head, head + len(cov), length + 2, 0, *offsets, 0)
        return masked(f"schedule {label}", header + cov + classes + body)

    outer = w(2, 1, ANSWER, ANSWER + 1, 1)
    addresses = w(2, 1, cells.start, cells.stop - 1, 1)

    # Every scalar kernel has the same request layout. The small tag
    # indexes the instruction to request, never the operation result.
    product = program.first["product/load predicate"]
    kernels = [*targets, short, product, *division]
    for target in kernels:
        certify(target)
    seed = s.add("seed arithmetic", 2, multiple({
        j: [OPEN_TAG, 0, target + 1, 0] for j, target in enumerate(kernels)
    }))

    def gather(target, width, pad=0):
        # When a packet is one column short, duplicate the first column
        # and discard the extra result. This preserves all slot indices.
        tag = kernels.index(target)
        steps = [(0, duplicate)] * (1 + pad) + [(0, zero)]
        if tag:
            steps.append((0, plus(tag)))
        steps += [(0, seed), (0, open_array), (0, groups[width+pad])]
        return steps + [(0, pop)] * pad

    def block(target):
        tests = [([1], [], [(0, target)])]
        for width in WIDTHS:
            tests.append(([], [1]*(width-1), gather(target,width)))
        return add_dispatch(s, f"block {target}", outer, addresses, {1: tests}, cells)

    def packet(target, width):
        native = [(j,target) for j in range(width)]
        interpreted = gather(target, width, int(width not in groups))
        match = [1] * (width - 1)
        tests = [([1], match, native), ([], match, interpreted)]
        return add_dispatch(s, f"packet {target}", outer, addresses, {1: tests}, cells)

    routes = {}
    for prefix, count in (("evaluate", 59), ("segments", 2), ("fraction", 5)):
        ids = [program.first[f"{prefix}/cell {i}"] for i in range(count)]
        label = "vm strokes" if prefix == "segments" else f"{prefix}/load grid"
        routes[label] = schedule(prefix, ids)
    route_plots(s, routes)
    for label, original in contiguous.items():
        routes[label] = block(program.first[original])
    routes["short column/load span"] = block(short)

    def batch(name, targets):
        # Replace each run of calls to the same table with one context.
        # All other actions, including trial commit and rollback, keep
        # their original order and are still ordinary GSUB operations.
        sweep = list(s.bodies(program.first[name + "/choose sweep"]))[-1]
        assert s.read(sweep)==3
        begin = sweep + 6 + 2*s.read(sweep+2)
        actions = [(s.read(begin+4*j), s.read(begin+4*j+2))
                   for j in range(s.read(sweep+4))]
        packets = {s.header(target): (width, packet(target, width))
                   for target,width in targets}
        out = []
        i = 0
        while i < len(actions):
            position, child = actions[i]
            h = s.header(child)
            if h in packets:
                width, dispatch = packets.pop(h)
                assert actions[i:i+width] == [(position+j, child) for j in range(width)]
                out.append((position, dispatch))
                i += width
            else:
                out.append(actions[i])
                i += 1
        assert not packets
        s.write(sweep+4, w(len(out)))
        s.write(begin, w(*(v for pair in out for v in pair)))

    groups[12] = group(12)
    batch("multiply", [(product,20)])
    # Bring down one decimal digit, then try 8, 4, 2 and 1 times the divisor.
    batch("divide", [(division[0], 11)] + [(k,12) for k in division[1:]])

    for i in s.roots:
        name = program.order[i - program.count]
        if name in routes:
            s.target(i, s.header(routes[name]))
