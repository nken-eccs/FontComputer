"""Share range tests and rule decoding across *different* operands.

The interval comes from the selected leaf Coverage intersected with every
suspended one-cell guard. Nothing here indexes a guest lookup by number.
"""
from reader import FIELDS, SIZE, SAVED, INNER, plus, sub, mem, cell, half

SPAN = 4099


def compile_distinct(c):
    mark, put, go, test = c.mark, c.set, c.go, c.test
    fail = "ordinary success"
    mark("span candidate")
    put("cursor", plus("pos", "width"))
    test("cursor", "=", "length", fail)
    put("item", ("load", plus("base", "cursor")))
    # Equal inputs are cheaper to handle by replaying the output slice.
    test("item", "=", "target", fail)
    test(mem("key"), "=", 2, "span format")
    go(fail)
    mark("span format")
    test(mem("key", 1), "=", 1, "span interval")
    go(fail)
    mark("span interval")
    put("lo", mem("key", 2))
    put("hi", mem("key", 3))
    put("mid", "lo")                   # Preserve the leaf's rank origin.
    put("return", mem("key", 4))
    test("base", "=", SIZE, "span check")
    put("sets", INNER)

    def parent(name):
        return ("load", plus("sets", FIELDS.index(name)))

    def read(*args):
        return ("read", plus(*args), "a")

    # For every suspended frame, ARMED proves that this was the first
    # subtable, a format 3 context with exactly one valid record. A one-
    # cell row implies SequenceIndex 0. Its record is at body + 4 words.
    from runs import ARMED
    mark("span parent")
    test(plus("sets", 4 + SIZE), "=", "base", "span root")
    test(plus("sets", SIZE), ">", "base", fail)
    go("span guard")
    mark("span root")
    put("sets", plus("sets", 4))
    c.zero(parent("mode"), fail)
    mark("span guard")
    test(parent("left"), "=", ARMED, "span armed")
    go(fail)
    mark("span armed")
    test(parent("limit"), "=", 1, "span local")
    go(fail)
    mark("span local")
    put("a", parent("page"))
    put("record", parent("record"))
    put("row", plus(sub("record", 4), half(read(("sub", "record", 1)))))
    test(read("row"), "=", 2, "span guard format")
    go(fail)
    mark("span guard format")
    test(read("row", 1), "=", 1, "span lower")
    go(fail)
    mark("span lower")
    put("rank", read("row", 2))
    test("rank", "<", "lo", "span upper")
    put("lo", "rank")
    mark("span upper")
    put("rank", read("row", 3))
    test("rank", ">", "hi", "span intersected")
    put("hi", "rank")
    mark("span intersected")
    test(plus("sets", SIZE), "=", "base", "span check")
    put("sets", plus("sets", INNER))
    go("span parent")

    mark("span check")
    test("item", "<", "lo", fail)
    test("item", ">", "hi", fail)
    put("match", SPAN)
    mark("span apply")
    put("pos", "cursor")
    put("target", "item")
    put("rank", plus("return", sub("target", "mid")))
    test("kind", "=", 1, "single")
    go("multiple")

    mark("span again")
    put("cursor", plus("pos", "width"))
    test("cursor", "=", "length", "span end")
    put("item", ("load", plus("base", "cursor")))
    test("item", "<", "lo", "span end")
    test("item", ">", "hi", "span end")
    go("span apply")

    mark("span end")
    test("base", "=", SIZE, fail)
    # Every suspended frame was proved to have an exact one-cell
    # effect. Report the final match's individual width, including zero.
    for name in ("pos", "length", "width"):
        c.write(plus("sets", FIELDS.index(name)), name)
    mark("span unwind")
    test("base", "=", SIZE + SAVED, "span leave")
    put("limit", sub("base", INNER))
    c.emit("drop8")
    go("span unwind")
    mark("span leave")
    c.emit("drop8")
    for _ in range(SAVED - INNER):
        c.emit("drop")
    put("kind", 5)
    go(fail)
