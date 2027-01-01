"""Share successful substitutions after proving that they are independent.

One scan can interpret a whole chain of one-cell contexts once, preserve
its original operand, then replay the live output slice for equal inputs.
A failed check falls back to the reader without undoing the initial match.
"""
from reader import FIELDS, SIZE, INNER, SAVED, plus, sub, cell, mem
from interpreter import ANY
from tables import ctx

# Sequence record counts in this font are all smaller than 4096.
ARMED, LOCAL = 4097, 4098


def install(vm):
    pop, zero = vm.call("pop"), vm.call("zero")

    def guard(label, nargs, **fields):
        code = vm.codes.setdefault(label, len(vm.codes) + 1)
        row = [code] + [ANY] * (nargs + SIZE)
        for reg, value in fields.items():
            row[1 + nargs + FIELDS.index(reg)] = value
        return row

    def drops(n, at=0):
        return [(at, pop)] * n

    def branch(label, **fields):
        vm.dispatch.append(ctx(guard(label, 2, **fields), drops(2)))
        vm.dispatch.append(ctx([vm.codes[label], ANY, ANY], [(2, pop), (0, pop)]))

    from distinct import SPAN
    active = dict(kind=[1, 2], index=1)
    vm.dispatch.append(ctx(guard("offer", 3, match=SPAN, **active), drops(3)))
    vm.dispatch.append(ctx(guard("offer", 3, base=SIZE, mode=range(1, 65534), **active),
                           [(3, pop), *drops(2)]))
    for depth, base in ((SAVED, SIZE + SAVED), (INNER, range(SIZE + SAVED + INNER, SIZE + SAVED + 64 * INNER, INNER))):
        row = guard("offer", 3, base=base, **active)
        at = 4 + depth + FIELDS.index("left")
        row.extend([ANY] * (at + 5 - len(row)))
        row[at], row[at + 4] = ARMED, 1
        vm.dispatch.append(ctx(row, [(3, pop), *drops(2)]))
    vm.dispatch.append(ctx([vm.codes["offer"]] + [ANY] * 3, [*drops(2, 2), (0, pop)]))

    # Only the first subtable can certify independence. A preceding
    # unsuccessful rule could have depended on the original neighbors.
    # A multi-cell context is safe only at the scan root. A nested
    # context must certify that it saw just the single selected cell.
    vm.dispatch.append(ctx(guard("one record", 2, width=range(2, 65),
                                 mode=range(1, 65534), index=1, left=1), drops(2)))
    branch("one record", width=1, index=1, left=1)
    branch("remember", left=ARMED)

    # The child has completed a local substitution. The still-suspended
    # parent must have guarded a one-record call on the same operand.
    # Longer contexts, failures, and other formats leave the tag unchanged.
    match = 2 + FIELDS.index("match")
    for depth, base in [(SAVED, SIZE + SAVED),
                        (INNER, [SIZE + INNER, *range(SIZE + SAVED + INNER, 8192)])]:
        row = guard("success", 1, base=base, kind=[1, 2, 3], index=1)
        at = 2 + depth + FIELDS.index("left")
        row.extend([ANY] * (at + 1 - len(row)))
        row[at] = ARMED
        vm.dispatch.append(ctx(row, [(at, vm.inc(1)), (match, zero),
                                     (match, vm.inc(1)), (0, pop)]))

    # The continuation of an uncertified call must still handle a resize,
    # a missing child, or GDEF's original-position map.
    row = guard("resume record", 2, left=LOCAL)
    vm.dispatch.append(ctx(row, drops(2)))
    at = 3 + FIELDS.index("left")
    vm.dispatch.append(ctx(guard("resume record", 2, left=ARMED),
                           [(at, zero), (at, vm.inc(1)), (2, pop), (0, pop)]))
    vm.dispatch.append(ctx([vm.codes["resume record"], ANY, ANY], [(2, pop), (0, pop)]))
    branch("repeat", match=1, index=1, kind=[1, 2, 3])


def compile_runs(c):
    mark, put, go, test = c.mark, c.set, c.go, c.test
    mark("check record position")
    put("slot", mem("record"))
    test("slot", "<", "width", "arm")
    go("records")
    mark("arm")
    put("limit", "width")
    put("left", ARMED)
    go("child")

    mark("save operand")
    put("slot", cell("slot"))
    go("push scan")

    mark("local return")
    # Only an actually matched child can signal LOCAL. A chain of these
    # contexts reads one original glyph, even if it expands or deletes it.
    test("limit", "=", 1, "one cell")
    go("row return")
    mark("one cell")
    put("width", sub("tail", sub("length", 1)))
    put("length", "tail")
    put("index", 1)
    put("kind", 3)  # Internal certificate. This font has no AlternateSubst.
    put("target", "slot")
    go("success")

    mark("run")
    put("pos", plus("pos", "width"))
    test("pos", "<", "length", "try repeat")
    go("pass complete")
    mark("try repeat")
    test(cell(), "=", "target", "repeat match")
    go("advance scan")
    mark("repeat match")
    # The previous output remains immediately before pos. Replace one
    # original glyph by that slice, reading backwards into the insertion
    # point. No fixed output lengths or precomputed answers are required.
    c.expr(plus("base", "pos"))
    c.emit("remove")
    put("length", plus(sub("length", 1), "width"))
    put("cursor", 0)
    mark("copy output")
    test("cursor", "=", "width", "run")
    put("cursor", plus("cursor", 1))
    end = plus("base", "pos")
    c.write(end, ("load", sub(end, "cursor")), "insert")
    go("copy output")


    # A successful row consists of left context, one output sequence
    # and right context. All guards refer to the old row. Keep only the
    # overwritten operand. Both unchanged flanks are still in the tape.
    mark("row return")
    put("record", mem("record"))
    put("width", sub(plus("tail", "limit"), "length"))
    put("length", "tail")
    put("kind", 5)
    c.emit("success")
    mark("next row")
    put("pos", plus("pos", "width"))
    test("pos", "=", "length", "pass complete")
    test(plus("pos", "limit"), ">", "length", "advance scan")
    put("cursor", 0)
    put("row", plus("base", "pos"))
    mark("row test")
    test("cursor", "=", "limit", "repeat row")
    put("target", cell("cursor"))
    test("cursor", "=", "record", "row middle")
    test("cursor", "<", "record", "row left")
    # Right context is aligned with the end of the previous result.
    put("key", sub(plus("row", "cursor"), "limit"))
    go("row compare")
    mark("row left")
    put("key", sub(plus("row", "cursor"), "width"))
    mark("row compare")
    test(("load", "key"), "=", "target", "row next")
    go("advance scan")
    mark("row middle")
    test("slot", "=", "target", "row next")
    go("advance scan")
    mark("row next")
    put("cursor", plus("cursor", 1))
    go("row test")
    mark("repeat row")
    # The verified flanks already have the correct values. Copy only
    # the variable-length result in the middle, including an empty one.
    put("key", plus("row", "record"))
    c.expr("key")
    c.emit("remove")
    put("length", sub(plus("length", "width"), "limit"))
    put("cursor", sub(plus("width", 1), "limit"))
    mark("copy row")
    c.zero("cursor", "next row")
    put("cursor", sub("cursor", 1))
    c.write("key", ("load", sub(plus("key", "cursor"), "width")), "insert")
    go("copy row")
