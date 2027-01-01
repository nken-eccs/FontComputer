"""Reuse failed passes while the schedule and glyphs are unchanged.

The default feature lives at word addresses below 16384. The spare two
bits of its cursor let a scanning parent record one previous clean pass
and any match in this pass. The cursor survives a recursive descent.
"""
from interpreter import ANY
from reader import FIELDS, SIZE
from tables import ctx

PREVIOUS = 16384
HIT = 32768


def install(vm):
    pop, zero = vm.call("pop"), vm.call("zero")
    matched = 2 + FIELDS.index("match")
    mode = 2 + FIELDS.index("mode")
    success = vm.codes.setdefault("success", len(vm.codes) + 1)
    common = [(matched, zero), (matched, vm.inc(1)), (0, pop)]
    vm.dispatch.extend([
        ctx([success] + [ANY] * SIZE + [range(2, HIT)],
            [(mode, vm.inc(-HIT)), *common]),
        ctx([success] + [ANY] * (matched), common),
    ])


def finish(c):
    from reader import plus, sub
    mark, put, test, go = c.mark, c.set, c.test, c.go
    mark("pass complete")
    test("mode", "=", 1, "finished")
    put("a", ("load", plus("base", "length")))
    test("mode", "<", HIT, "miss")
    put("mode", ("low", "mode"))
    test("mode", "<", PREVIOUS, "invalidate")
    put("mode", sub("mode", PREVIOUS))
    mark("invalidate")
    put("item", 0)
    go("move cursor")

    mark("miss")
    put("item", 1)
    test("mode", "<", PREVIOUS, "move cursor")
    put("mode", sub("mode", PREVIOUS))

    def header(cursor):
        # Read the occurrence in the actual feature, then its Offset16.
        return ("word", plus(("word", cursor), 1))

    mark("check repetitions")
    # Keep the last occurrence for an exact final advance and match flag.
    test(plus("mode", 2), "<", "a", "compare headers")
    go("move cursor")
    mark("compare headers")
    put("hi", header(plus("mode", 1)))
    # The DFLT word cursor exceeds the 8191 limit of the short
    # decrement instruction. Use the full-width subtract here.
    test("hi", "=", header(("sub", "mode", 1)), "reuse")
    test("hi", "=", header("mode"), "reuse")
    go("move cursor")
    mark("reuse")
    put("mode", plus("mode", 1))
    go("check repetitions")
    mark("move cursor")
    put("mode", plus("mode", 1))
    test("mode", "<", "a", "feature next")
    c.write(plus("base", "length"), 0)
    put("mode", 2)
    go("finished")
