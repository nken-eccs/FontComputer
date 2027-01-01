"""Prove absence by testing many glyphs against live Coverage bounds.

A band is a superset of the current subtable's input coverage. The
accelerator never accepts a match. A false positive costs a normal scan.
Every test uses the words read by the VM, independent of the lookup ID.
"""
from tables import coverage, ctx, storage, w
from interpreter import ANY
from reader import FIELDS

# Intervals of the machine's numeric alphabet. The more selective bands
# precede wider ones. These include both low and high ranges, so a hole
# between two groups of live glyphs can rule out a middle interval.
BANDS = (
    (450, 460), (1, 1000), (2400, 4000),
    (5000, 5260), (5260, 5500), (5500, 5800),
    (8600, 9000), (9000, 9500), (9500, 11000), (11000, 12000),
    (12000, 14000), (14000, 18000), (18000, 18300), (18300, 18600),
    (18600, 18728), (18730, 19000), (19000, 19600), (19600, 20000),
    (18000, 18600), (18600, 20000), (20000, 22000), (22000, 22740),
    (22740, 26000), (26000, 38000), (38000, 65534),
    (9500, 18000), (11000, 20000),
)
STRIDE = 46


def install(vm):
    add = vm.inc
    pop, dup, zero = map(vm.call, ("pop", "duplicate", "zero"))
    # Keep the new, unscheduled IDs below the physical arrays.
    vm.extra = iter(i for i in range(444, 500) if
                    vm.p.order[i - vm.p.count] == "directory alias")
    code = vm.codes.setdefault("miss block", len(vm.codes) + 1)
    done = vm.new("check length", 5, [
        ctx([ANY] * 35 + [[0, 2]], [(34, pop), (34, pop), (1, pop), (0, pop)]),
        ctx([ANY] * 36, [(34, pop), (34, pop), (2, pop), (0, pop)])
    ], auxiliary=True)
    for lo, hi in BANDS:
        name = f"outside {lo} {hi}"
        probe = vm.new(name, 5, [], auxiliary=True)
        # Class zero comprises every glyph outside the band, except zero
        # itself. Zero is the terminator for diagnostic padding. Reuse a
        # new zero as the first glyph of the next 46-cell comparison.
        cov = coverage(0)
        classes = w(2, 2, 0, 0, 1, lo, hi-1, 1)
        rules = []
        for n in range(STRIDE, 0, -1):
            calls = []
            if n == STRIDE:
                calls = [(n, dup), (n, zero), (n, probe),
                         (0, vm.ids["left 46"]), (n, pop)]
            # The new marker precedes cell 46. Its check overlaps this one.
            calls.append((0, add(min(n, STRIDE - 1))))
            rules.append(w(n+1, len(calls), *([0] * n),
                           *(v for pair in calls for v in pair)))
        # Only class 1 can start a rule. Within that class only 0 is
        # in Coverage. The longest passing block takes priority.
        head = w(2, 12, 12+len(cov), 2, 0, 12+len(cov)+len(classes))
        vm.rules[name][1].append(head + cov + classes + storage(w(len(rules)), rules))

        # A successful probe returns the length of a certified prefix.
        # Compare the entire declared length against it without exposing
        # the end pointer to the guest's first or last position.
        guard = [code] + [ANY] * 35
        guard[3 + FIELDS.index("item")] = range(lo, hi)
        guard[3 + FIELDS.index("a")] = range(lo, hi)
        vm.dispatch.append(ctx(guard, [
            (35, dup), (35, zero), (35, probe),
            (33, dup), (34, zero), (34, vm.ids["left 2"]), (36, pop),
            # Retain the prefix in pos. The transfer consumes its source,
            # so work on a second copy before comparing length and count.
            (34, dup), (32, zero), (32, vm.ids["left 2"]), (34, pop),
            (33, dup), (34, vm.ids["compare"]), (0, done)]))
    vm.dispatch.append(ctx([code] + [ANY] * 32, [(32, zero), (2, pop), (0, pop)]))


def compile_filter(c):
    from reader import mem, plus, half
    mark, test, put, go = c.mark, c.test, c.set, c.go
    mark("preflight")
    test("kind", "=", 6, "start at zero")
    test("kind", "=", 5, "check offset")
    mark("ordinary offset")
    put("key", plus("body", half(mem("body", 1))))
    go("bounds")
    mark("check offset")
    test(mem("body"), "=", 3, "context offset")
    go("ordinary offset")
    mark("context offset")
    put("key", plus("body", half(mem("body", 3))))
    mark("bounds")
    put("hi", mem("key", 1))
    c.zero("hi", "empty subtable")
    put("item", mem("key", 2))
    test(mem("key"), "=", 2, "range bounds")
    put("a", mem("key", 1, "hi"))
    go("query")
    mark("range bounds")
    put("a", mem("key", "hi", "hi", "hi"))
    mark("query")
    c.emit("miss block", "empty subtable")
    # For a sole subtable there cannot be an earlier competing match.
    # Reverse lookups start at the right edge regardless of the prefix.
    test("count", "=", 1, "set direction")
    mark("start at zero")
    put("pos", 0)
    go("set direction")
    mark("empty subtable")
    test("index", "=", "count", "pass complete")
    put("pos", 32760)
    go("next table")
