"""Generic GSUB instructions for directory, Coverage and replacement reads.

Each instruction checks its structural assumptions before committing a
result. The caller can resume at the scalar decoder on the original frame.
"""
from interpreter import ANY, BANK
from reader import FIELDS
from tables import ctx


def install(vm):
    dup, pop, zero, half, word, add, shift, dec = map(vm.call, (
        "duplicate", "pop", "zero", "call half", "word", "call sum",
        "shift 8", "decrement 1"))

    def helper(name, *parts):
        return vm.new(name, 5, [ctx(guard, calls) for guard, calls in parts],
                      auxiliary=True)

    def remove(at, n):
        return [(at, pop)] * n

    # Test the nth Context format 3 input from right to left. Preserve
    # [op, fallback, again, miss, hit, body, n, start] between probes.
    # "start" is the tape origin plus the current match position.
    # After comparison, positions 6 and 7 hold scratch and the flag.
    done = helper("predicate result",
        ([ANY] * 7 + [0, 1, ANY], remove(5, 5) + remove(0, 4)),
        ([ANY] * 7 + [0, ANY, ANY],
         [(8, dec)] + remove(6, 2) + remove(3, 2) + remove(0, 2)),
        ([ANY] * 10, remove(4, 6) + remove(0, 3)))

    # Compare only a one-element Coverage format 1. A range or a longer
    # array sends the untouched input back to the regular search routine.
    # [op, fallback, again, miss, hit, body, format, count, key, glyph, n, start]
    one = helper("predicate kind",
        ([ANY] * 6 + [1, 1] + [ANY] * 4,
         remove(6, 2) + [(6, vm.ids["compare"]), (0, done)]),
        ([ANY] * 12, remove(2, 10) + [(0, pop)]))

    # Restrict the three-word read to directly addressable words in the
    # same bank as Four. Other pages, including crossings, use normal reads.
    # The saved start register precedes the tape, so start+n addresses
    # its nth input (one-based).
    predicate_word = vm.p.first["memory 2"]
    read = helper("predicate address",
        ([ANY] * 6 + [range(13, 32766), ANY, ANY], [
            (7, dup), (9, dup), (8, add), (8, pop),
            (8, dup), (8, zero), (8, vm.ids["get"]), (9, pop),
            # [body, address, n, source, start] becomes
            # [body, format, count, key, source, n, start].
            (6, dup), (6, dup), (6, dup), (6, predicate_word),
            (7, vm.inc(1)), (7, predicate_word), (8, vm.inc(2)), (8, predicate_word),
            (9, zero), (9, vm.ids["left 2"]), (11, pop), (0, one)]),
        ([ANY] * 9, remove(2, 7) + [(0, pop)]))

    op = vm.codes.setdefault("predicate", len(vm.codes) + 1)
    # Offset16[n-1] starts at body + n + 2 words. Its byte value is
    # relative to body. Keep even the largest n on this page.
    vm.dispatch.append(ctx([op] + [ANY] * 4 + [range(13, 32702), range(1, 65), ANY], [
        (6, dup), (5, dup), (5, vm.inc(2)), (5, shift), (5, pop),
        (6, predicate_word), (6, half), (5, dup), (5, shift), (5, pop), (0, read)]))
    vm.dispatch.append(ctx([op] + [ANY] * 7, remove(2, 6) + [(0, pop)]))

    # At an odd header the first byte of a valid lookup type is zero and
    # appears as the low byte of the preceding word. Only an aligned
    # supported lookup can produce a first word in [1,8].
    # [op, fallback, success, type, header, count, frame...]
    reset = []
    for name, initial in (("index", 1), ("width", 1), ("b", 0), ("match", 0)):
        slot = 6 + FIELDS.index(name)
        reset.append((slot, zero))
        if initial:
            reset.append((slot, vm.inc(initial)))
    header = helper("first subtable",
        ([ANY] * 3 + [range(1, 9), range(13, 32765), range(1, 65534)] + [ANY] * 27,
         reset + [(4, dup), (4, dup), (5, vm.inc(3)), (5, word), (5, half),
                  (4, add), (4, pop), (3, vm.ids["scan address"]), (1, pop), (0, pop)]),
        ([ANY] * 6, remove(2, 4) + [(0, pop)]))
    op = vm.codes.setdefault("open", len(vm.codes) + 1)
    vm.dispatch.append(ctx([op, ANY, ANY, ANY], [
        (3, vm.inc(1)), (3, word), (3, half), (3, dup), (3, dup),
        (3, word), (5, vm.inc(2)), (5, word), (0, header)]))

    # SingleSubst format 2. The replacement array starts at body + 3
    # words. Normalize page carries at both additions, then read rank.
    op = vm.codes.setdefault("substitute", len(vm.codes) + 1)
    carry = vm.ids["scan carry"]
    vm.dispatch.append(ctx([op, ANY, ANY, ANY, ANY], [
        (2, vm.inc(BANK)), (3, vm.inc(3)), (2, carry), (3, add), (3, pop),
        (2, carry), (2, vm.call("call read")), (2, pop), (0, pop)]))


    # A single-subtable cursor keeps its decoded body and page registers.
    # A successful nested context may have overwritten its caller scratch
    # registers. The next position in that case starts from a fresh header.
    revisit = vm.codes.setdefault("revisit", len(vm.codes) + 1)
    def scan_guard(kinds, matched=ANY):
        guard = [revisit, ANY, ANY, ANY] + [ANY] * 27
        guard[4 + FIELDS.index("count")] = 1
        guard[4 + FIELDS.index("kind")] = kinds
        guard[4 + FIELDS.index("match")] = matched
        return guard

    restore = [(4 + FIELDS.index("width"), zero), (4 + FIELDS.index("width"), vm.inc(1)),
               (4 + FIELDS.index("match"), zero)]
    # Only simple kinds retain the same Coverage pointer. A reverse chain
    # and a context may instead retain only their top-level subtable fields.
    vm.dispatch.append(ctx(scan_guard([1, 2, 4]), restore + remove(0, 3)))
    resume = restore + remove(3, 1) + remove(0, 2)
    vm.dispatch.append(ctx(scan_guard([5, 6], 0), resume))
    vm.dispatch.append(ctx(scan_guard(8), resume))
    vm.dispatch.append(ctx([revisit, ANY, ANY, ANY], remove(2, 2) + remove(0, 1)))


    import blocks
    blocks.install(vm)
