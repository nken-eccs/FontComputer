"""Compile indexed GSUB calls for the interpreter's own subroutines.

The compiler builds a selector for each supported lookup and indexes its
Coverage tests. The linker resolves the record and payload addresses once
it knows where each subtable will live. At shaping time the generated
lookups read those words and issue calls against the current glyph tape.
"""

from collections import defaultdict

from interpreter import ANY, BANK, FRAME_TAGS, page_dispatch
from native import PAGES
from tables import coverage, ctx, ligatures, multiple, single, w, words


def compile_calls(program, outer, tick, copy, drop, clear, delta, context, put, tail_call):
    """Emit the call handlers in lookup order, reserving forward references."""

    def define(label, kind, data):
        return put("call " + label, kind, data)

    def choose(name, *rows):
        return define(name, 5, [context(guards, actions) for guards, actions in rows])

    def bump(pos, amount):
        if not amount:
            return []
        # Neither -1 nor -2 is a valid glyph ID when read as an unsigned word.
        if amount in (-1, -2):
            return [(pos, delta(3 + amount)), (pos, delta(-3))]
        return [(pos, delta(amount))]

    def send(name, dst, bits, sign=1):
        # Add the unsigned register at 0 to another register, modulo 65536.
        lookup = define(name, 5, [])
        rows = program.ops["vm call " + name][1]
        digit_bits = 3
        for bit in reversed(range(0, bits, digit_bits)):
            for digit in reversed(range(1, 1 << min(digit_bits, bits - bit))):
                value = digit << bit
                actions = bump(dst, sign * value)
                if bit:
                    actions += bump(0, -value) + [(0, lookup)]
                sources = range(value, min(65534, value + (1 << bit)))
                rows.append(context({0: sources, dst: ANY}, actions))
        return lookup

    # A SequenceIndex identifies the operand relative to the current tape.
    # Insert enough padding to align it with cell 44, then undo the padding
    # after the child returns. The skipped glyphs retain their positions.
    end = 44
    transfer = send("move index", end, 12)
    enter = define("enter", 5, [])
    shift = define("padding", 2, multiple({i: [i] * (end - 1 - i) for i in range(end - 1)}))
    release = define("shrink", 4, ligatures(((i,) * (end - 1 - i), 0) for i in range(end - 2)))
    call = copy(end) + [(end, clear), (0, transfer), (end, enter)]
    aligned = choose("aligned", ({end: ANY}, call))

    # Allow empty-tape returns, including a deletion of the last operand.
    apply_at = choose(
        "offset",
        ({1: 0, 2: ANY}, drop(1) + [(0, enter)]),
        ({1: range(1, end - 1), 2: ANY}, [(1, shift), (0, aligned), (1, release)] + drop(0, 2)),
        ({1: end - 1, 2: ANY}, drop(1) + [(0, aligned)] + drop(0)),
        ({1: ANY}, drop(0, 2)),
    )

    # For a vector request the two words in front of the tape are still
    # needed by the caller. Prepare the same movable register privately.
    parent = program.ops["vm invoke"][1]
    dest = outer + 1
    move = send("vector index", dest, 12)
    invoke = copy(0) + copy(dest) + [(dest, clear), (0, move), (dest, enter)] + drop(0)
    parent.append(context({outer: ANY}, invoke))

    # These reads are indexed by a physical page number only.
    ports = [program.first[f"memory {i}"] for i in range(2, PAGES)]
    read = define("read", 5, page_dispatch(ports, 1))

    fetch_pair = define("read pair", 5, page_dispatch(ports, 2))
    # [count, bank, cursor, tape...] -> [count, bank, next, id, seq, tape...]
    # Expand consecutive word addresses in a single operation.
    next_pair = define("pair", 2, [])
    # Two reads precede any change to the guest. Read the more distant
    # word first, keeping small addresses in the class-zero gap.
    # Use [next, op, seq] so that the instruction cursor survives a call.
    program.ops["vm call pair"] = (2, [
        multiple({x: [x + 2, x + 1, x] for x in range(i, min(i + 4200, 32768))})
        for i in range(0, 32768, 4200)
    ])
    read_index = define("read index", 5, page_dispatch(ports, 3))
    for bank_name, distance in (("read", 1), ("read pair", 2), ("read index", 3)):
        program.ops["vm call " + bank_name][1].extend([
            context({0: BANK, distance: ANY}, [(distance, program.first["directory"])]),
            context(
                {0: BANK + 1, distance: ANY},
                bump(distance, 32766) + [(distance, program.first["memory 1"])],
            ),
        ])
    issue = [(2, next_pair), (1, read_index), (1, fetch_pair), (3, apply_at)]
    repeat = choose("records", *[
        ({0: k, 2: ANY}, issue * k + drop(0, 3)) for k in range(51)])

    addresses = define("addresses", 2, [])
    header = define("header", 1, [])
    select = define("match", 5, [])
    more = define("more", 5, [])
    last = define("last", 5, [])
    extra = define("extra", 5, [])
    tail = define("tail", 5, [])
    scalar = define("scalar", 5, [])

    # Fetch the count separately, then discard the first copy of its bank.
    # [page, countPtr, page, first record, ...]
    run = [(0, addresses), (0, read)] + drop(0) + [(0, repeat)]

    # A request frame keeps its caller's four return registers.
    program.ops["vm tick"][1].insert(3, context(
        {0: FRAME_TAGS, 1: 1, 5: 19, 8: ANY},
        drop(5, 3) + [(4, enter)] + bump(1, 11) + tail_call,
    ))

    programs, formats = gather(program)
    additions = [*program.vectors, "vm tick", "vm address ready"]
    for name in additions:
        if name not in programs:
            programs.append(name)
            formats[name] = program.ops[name][0]
    program.calls = Index(program, programs, formats)
    index = program.calls
    for j in range(index.longest):
        index.nth.append(delta(j + 1))

    # Isolated requests and calls from a matched vector enter this very
    # same subroutine. The register preceding the tape is consumed.
    directory = program.first["directory"]
    decode = bump(0, 1) + [(0, directory), (0, header)]
    compact = define("class key", 4, ligatures(sorted(
        ((x + j + 1, z), v) for (x, z, j), v in index.class_ops.items())))
    class_addr = define("class pointers", 2, [])
    classes = sorted(set(x + j + 1 for (x, z, j) in index.class_ops))
    matcher = choose("test row", (
        {0: sorted(index.bases.values())},
        [(0, select), (0, more), (0, last), (0, extra), (0, tail)],
    ))
    decode.append((0, matcher))
    finish = choose(
        "decode",
        ({0: classes, 1: ANY}, [(0, compact), (0, class_addr)] + run[1:]),
        ({0: index.codes, 1: ANY}, run),
        ({0: ANY}, [(0, scalar)]),
    )
    program.ops["vm call enter"] = (5, [
        context({0: ANY, 1: ANY}, decode + [(0, finish)]),
        ctx([ANY], drop(0)),
    ])

    # The offset array of a MultipleSubst is read one word at a time.
    # Convert the selected byte offset to a word, then fetch the length
    # and the actual glyphs.
    halve = define("half", 1, [
        single({x: x // 2 for x in chunk})
        for chunk in (range(24000), range(24000, 48000), range(48000, 65534))
    ])

    # A zero displacement can enter the shared decoder on the current stack.
    program.ops["vm call offset"][1].insert(0, context(
        {0: range(12, 65534), 1: 0, 2: ANY},
        drop(1) + decode + [(0, finish)],
    ))

    addition = send("sum", 1, 16)
    subtract = send("subtract", 1, 15, -1)
    magnitude = define("magnitude", 1, [
        single({v: 65536 - v for v in r}) for r in (range(32769, 50000), range(50000, 65534))])
    signed = choose("signed",
        ({0: range(32769, 65534), 1: ANY}, [(0, magnitude), (0, subtract)]),
        ({0: ANY, 1: ANY}, [(0, addition)]))

    # The first twelve directory entries overlap the directory reader.
    # Convert their physical byte positions to word indices before reading.
    prefix = define("prefix pointer", 1, single({
        1: 15360 // 2 + 5, 3: 15168 // 2 + 5, 4: 15168 // 2 + 5, 5: 15360 // 2 + 5,
        6: 15360 // 2 + 5, 7: 15360 // 2 + 5, 8: 35220 // 2 + 5,
        10: 32724 // 2 + 2, 11: 32764 // 2 + 2}))
    program.ops["vm call enter"][1][:0] = [
        ctx([[10, 11], 2], [(0, prefix), (0, directory), (0, signed)] + drop(0)),
        ctx([[1, 3, 4, 5, 6, 7, 8], 2], [(0, prefix), (0, directory)] + drop(1)),
        ctx([range(12)], drop(0))]
    literals = define("literal pointers", 2, [])
    table_page = define("page", 1, [])

    # [page, length, cursor] -> [page, cursor, data...]
    # Append from the last word. Each read uses a class-zero gap.
    emit = []
    for size in range(23):
        get = drop(1)
        if size:
            get += bump(1, size)
            get += copy(1) + [(0, fetch_pair)]
            for _ in range(size - 1):
                get += bump(1, -1) + copy(1) + [(0, fetch_pair)]
        emit.append(({1: size, 2: ANY}, get + drop(0, 2)))
    expand = choose("sequence", *emit)

    index.groups = {}
    index.tables = []
    index.literals = {}
    index.data = {}

    # Header tokens divide the ROM into data windows. Nothing below
    # this point issues a guest lookup on its input glyph.
    dispatch = []
    for key in programs:
        kind, subtables = program.ops[key]
        if kind == 4:
            # Fixed-arity ligatures, one alternative for each first glyph.
            # Compile the component tests, but fetch the replacement glyph
            # through the same word interface as an array substitution.
            code = 10000 + program.first[key]
            index.bases[key] = code
            slot = define("ligature " + str(code), 2, [])
            for j, tab in enumerate(subtables):
                body = words(tab)
                count = body[2]
                first = body[1] // 2
                cov = body[first:]
                assert cov[:2] == (2, 1)
                for rank in range(count):
                    group = body[3 + rank] // 2
                    assert body[group] == 1
                    row = group + body[group + 1] // 2
                    width = body[row + 1]
                    head = cov[2] + rank
                    index.groups.setdefault(slot, {})[head] = (key, j, row)
                    params = [code, head, *body[row + 2:row + 1 + width]]
                    actions = drop(2, width - 1) + drop(0) + [(0, slot), (0, read)] + drop(0)
                    dispatch.append((dict(enumerate(params)), actions))
            continue

        if kind not in (1, 2) or key.startswith("memory") or key == "directory":
            continue
        code = 10000 + program.first[key]
        index.bases[key] = code
        if kind == 1 and words(subtables[0])[0] == 1:
            index.literals[code] = (key, 0)
            continue

        # A contiguous Coverage needs only a subtraction. Disjoint entries
        # use a separate mapping from input glyph to Coverage index.
        for j, table in enumerate(subtables):
            fmt, offset, count = words(table[:6])
            style, length, first_glyph = words(table[offset:offset + 6])
            if style != 2 or length != 1:
                if style == 1:
                    points = words(table[offset + 4:offset + 4 + length * 2])
                    if points != tuple(range(first_glyph, first_glyph + length)):
                        index.data[code] = (key, j)
                        ranks = {glyph: rank for rank, glyph in enumerate(points)}
                        route = define("rank " + str(code), 1, single(ranks))
                        condition = points
                        first_glyph = 0
                    else:
                        condition = range(first_glyph, first_glyph + count)
                        route = None
                else:
                    points = []
                    for pos in range(offset + 4, offset + 4 + length * 6, 6):
                        start, end, _ = words(table[pos:pos + 6])
                        points.extend(range(start, end + 1))
                    ranks = {glyph: rank for rank, glyph in enumerate(points)}
                    route = define("rank " + str(code), 1, single(ranks))
                    condition = points
                    first_glyph = 0
            else:
                route = None
                condition = range(first_glyph, first_glyph + count)

            token = 17000 + len(index.tables)
            location = (key, j)
            bias = define("array " + str(token), 1, b"")
            payload = define("payload " + str(token), 1, b"") if kind == 2 else None
            index.tables.append((token, location, first_glyph, bias, payload))
            actions = bump(0, token - code) + [(0, table_page)]
            if route:
                actions += [(1, route)]
            actions += [(1, bias), (0, read)]
            if kind == 2:
                actions += [(1, halve), (1, payload)] + copy(1) + [(0, read), (0, expand)]
            else:
                actions += drop(0)
            dispatch.append(({0: code, 1: condition}, actions))

    for i in range(2, PAGES):
        index.bases[f"memory {i}"] = BANK + i
    index.bases["directory"] = 9680
    index.bases["memory"] = 9901
    index.bases["memory 1"] = 9902
    dispatch.extend([
        ({0: range(BANK + 2, BANK + PAGES), 1: range(32768)}, [(0, read)] + drop(0)),
        ({0: 9680, 1: range(13, 32768)}, bump(0, BANK - 9680) + [(0, read)] + drop(0)),
        ({0: 9901, 1: range(7175, 32768)}, bump(0, BANK - 9901) + [(0, read)] + drop(0)),
        ({0: 9902, 1: range(32766, 65534)},
         bump(0, BANK + 1 - 9902) + bump(1, -32766) + [(0, read)] + drop(0)),
        ({0: sorted(index.literals), 1: ANY},
         [(0, literals), (0, read)] + drop(0) + [(0, signed)] + drop(0)),
        ({0: ANY}, drop(0))])
    program.ops["vm call scalar"] = (5, [context(guards, actions) for guards, actions in dispatch])
    index.bind(program)


def gather(program):
    """Collect the vector dependencies and order them by their lookup IDs."""
    pending = list(program.vectors)
    seen = set()
    kinds = {}
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        kind, subtables = program.ops[key]
        kinds[key] = kind
        if kind != 5:
            continue
        for tab in subtables:
            fmt, width, count, *fields = words(tab)
            if fmt == 3:
                for ident in fields[width + 1:width + 2 * count:2]:
                    if ident >= program.count:
                        pending.append(program.order[ident - program.count])
            else:
                assert fmt == 2
                pending.extend("memory " + str(i) for i in range(2, PAGES))
    for name, (kind, _) in program.ops.items():
        if name.startswith("vm plus ") or name.startswith("memory") or name == "directory":
            seen.add(name)
            kinds[name] = kind
    return sorted(seen - set(program.vectors), key=program.first.get), kinds


def guards(tab):
    """Read the Coverage bytes for each operand of a format 3 context."""
    fmt, width, _, *tail = words(tab)
    assert fmt == 3
    result = []
    for offset in tail[:width]:
        style, count = words(tab[offset:offset + 4])
        result.append(tab[offset:offset + 4 + count * (2 if style == 1 else 6)])
    return tuple(result)


class Index:
    """Group identical tests while retaining each original subtable address."""

    def __init__(self, program, programs, formats):
        self.bases = {}
        self.keys = {}
        self.class_rows = {}
        self.class_ops = {}
        self.guards = defaultdict(list)
        self.nth = []
        self.longest = 0
        base_id = 1
        for key in programs:
            if formats[key] != 5:
                continue
            self.bases[key] = base_id
            for j, subtable in enumerate(program.ops[key][1]):
                if words(subtable)[0] == 2:
                    # The definition is a contiguous list of input classes.
                    # Build only a location index for the SubClassRules.
                    table = words(subtable)
                    _, cov, class_def, sets = table[:4]
                    start = class_def // 2
                    assert table[start] == 1
                    first_glyph, size = table[start + 1:start + 3]
                    for rank, class_id in enumerate(table[start + 3:start + 3 + size]):
                        base = table[4 + class_id] // 2
                        assert table[base] == 1
                        row = base + table[base + 1] // 2
                        width = table[row]
                        assert not any(table[row + 2:row + width + 1])
                        token = 25000 + len(self.class_rows)
                        self.class_rows[token] = (key, j, first_glyph + rank, row, width)
                        self.class_ops[base_id, first_glyph + rank, j] = token
                    other = coverage([*range(first_glyph), *range(first_glyph + size, 65534)])
                    first = coverage(range(first_glyph, first_glyph + size))
                    tests = (first,) + (other,) * (width - 1)
                    self.guards[j, tests].append(base_id)
                    self.longest = max(self.longest, j + 1)
                    continue
                self.keys[base_id + j + 1] = (key, j)
                self.guards[j, guards(subtable)].append(base_id)
                self.longest = max(self.longest, j + 1)
            base_id += len(program.ops[key][1]) + 1
        self.codes = sorted(self.keys)
        self.programs = programs

    def bind(self, program, heads=None):
        """Reserve the tables on the first pass and fill addresses after layout."""
        # Match against the original operand Coverages. Compact the selector
        # first, so different headers can reuse one matching pattern.
        first = "vm call "

        def install(key, kind, data):
            program.ops[first + key] = kind, data

        selectors = {}
        for i, (key, token) in enumerate(self.bases.items()):
            selectors[heads[key] if heads else i] = token
        ordered = sorted(selectors)
        install("header", 1, [w(
            2, 6 + 2 * len(selectors), len(selectors),
            *(selectors[address] for address in ordered),
            1, len(selectors), *ordered,
        )])

        match = []
        for (j, tests), ids in sorted(self.guards.items(), key=lambda item: item[0][0]):
            width = len(tests) + 1
            offsets = []
            pool = b""
            cache = {}
            for item in (coverage(ids), *tests):
                if item not in cache:
                    cache[item] = 10 + 2 * width + len(pool)
                    pool += item
                offsets.append(cache[item])
            match.append(w(3, width, 1, *offsets, 0, self.nth[j]) + pool)
        install("match", 5, match[:300])
        install("more", 5, match[300:600])
        install("last", 5, match[600:900])
        install("extra", 5, match[900:1200])
        install("tail", 5, match[1200:])

        records = {}
        for code, (key, j) in self.keys.items():
            width = words(program.ops[key][1][j])[1]
            addr = program.pos[key, j] - program.ll if heads else 4 * 65536
            bank = BANK + addr // 65536
            cursor = addr % 65536 // 2
            assert bank >= BANK, (key, j, addr)
            records[code] = [bank, cursor + 2, bank, cursor + 3 + width]
        install("addresses", 2, [multiple(records)])

        classes = {}
        for token, (key, j, z, row, width) in self.class_rows.items():
            addr = program.pos[key, j] - program.ll if heads else 4 * 65536
            bank = BANK + addr // 65536
            cursor = addr % 65536 // 2 + row
            assert bank >= BANK, (key, j, addr)
            classes[token] = [bank, cursor + 1, bank, cursor + width + 1, z]
        install("class pointers", 2, [multiple(classes)])

        def page_location(keypos):
            at = program.pos[keypos] - program.ll if heads else 4 * 65536
            return BANK + at // 65536, at % 65536 // 2

        for slot, groups in self.groups.items():
            pointers = {}
            for head, (name, j, row) in groups.items():
                page, cursor = page_location((name, j))
                pointers[head] = [page, cursor + row]
            program.ops[program.order[slot - program.count]] = (2, [multiple(pointers)])

        targets = {}
        for code, pair in self.literals.items():
            page, cursor = page_location(pair)
            targets[code] = [page, cursor + 2]
        install("literal pointers", 2, [multiple(targets)])

        pages = {}
        for code, pair, lo, bias, body in self.tables:
            page, cursor = page_location(pair)
            pages[code] = page
            for op, change in [(bias, cursor + 3 - lo), (body, cursor)]:
                if op is None:
                    continue
                assert change % 65536 < 65534, (pair, change)
                key = program.order[op - program.count]
                program.ops[key] = (1, [w(1, 6, change % 65536) + coverage(ANY)])
        install("page", 1, [single(pages)])

    def clusters(self, program):
        """Place the dispatch test and its rules before a shared Coverage pool.

        The first operand selects a lookup. The remaining operands point
        to the Coverage tables used by the original context rules.
        """
        groups = {}
        addresses = {}
        handlers = ("vm call match", "vm call more", "vm call last",
                    "vm call extra", "vm call tail")
        ordered = sorted(self.guards.items(), key=lambda item: item[0][0])
        for number, ((j, tests), bases) in enumerate(ordered):
            terms = [self.keys[base + j + 1] for base in bases if base + j + 1 in self.keys]
            if any(name in program.vectors or name == "vm tick" for name, _ in terms):
                continue
            if not terms:
                continue
            assert len(terms) == len(bases)
            key = (handlers[number // 300], number % 300)
            items = [(key, (coverage(bases), *tests))]
            items.extend((term, tests) for term in terms)
            members = {}
            size = 0
            for (name, row), sets in items:
                table = program.ops[name][1][row]
                fmt, width, count = words(table[:6])
                assert fmt == 3 and len(sets) == width
                code = table[6 + 2 * width:6 + 2 * width + 4 * count]
                members[name, row] = (size, sets, code)
                size += 6 + 2 * width + 4 * count
            block = bytearray(size)
            pool = {}
            for term, (start, sets, code) in members.items():
                offsets = []
                for data in sets:
                    if data not in pool:
                        pool[data] = len(block)
                        block.extend(data)
                    offsets.append(pool[data] - start)
                head = w(3, len(sets), len(code) // 4, *offsets) + code
                block[start:start + len(head)] = head
                addresses[term] = (key, start)
            assert len(block) < 65512
            groups[key] = bytes(block)
        return groups, addresses
