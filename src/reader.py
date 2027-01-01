"""Assemble a word-oriented GSUB reader for the in-font stack processor.

A fresh frame is 32 words. The input is [lookup, cursor, length, mode,
glyphs..., end]. The tape follows the frames, so nested calls can resize
it while their caller's program counter remains untouched.

Mode 0 applies one lookup at the requested cursor. Mode 1 scans the tape.
Mode 2 reads the DFLT schedule. Mode 3 interprets a range of that schedule
with lookup and cursor reinterpreted as the initial index and pass count.
Indices supplied by diagnostic requests must be in range.
"""
from processor import BASE, SCRIPT, FEATURE

FIELDS = """
header count index body fmt match sets row cursor key target rank return
lo hi mid item a b
kind base id tail slot left page width record limit pos length mode
""".split()
SIZE = len(FIELDS)
assert SIZE == 32
SCRATCH = FIELDS.index("base")
SAVED = SIZE - SCRATCH
assert (SCRATCH, SAVED) == (20, 12)
INNER = 8
assert FIELDS[-3:] == ["pos", "length", "mode"]
assert FIELDS.index("length") - INNER == FIELDS.index("tail")


def plus(x, *others):
    for y in others:
        if y == 0:
            continue
        x = ("inc", x) if y == 1 else ("add", x, y)
    return x


def sub(x, y):
    return ("dec", x) if y == 1 else ("sub", x, y)


def half(x):
    return ("half", x)


def mem(x, *more):
    return ("read", plus(x, *more), "page")


def cell(offset=0):
    return ("load", plus("base", "pos", offset))


class Code:
    def __init__(self):
        self.ops = []
        self.labels = {}

    def mark(self, label):
        assert label not in self.labels
        self.labels[label] = BASE + len(self.ops)

    def emit(self, op, *args):
        self.ops.append((op, *args))

    def expr(self, value, extra=0):
        if isinstance(value, str):
            self.emit("load", FIELDS.index(value) + extra)
        elif isinstance(value, int):
            self.emit("lit", value)
        else:
            op, *args = value
            if op in ("add", "sub", "cmp") and isinstance(args[-1], int):
                self.expr(args[0], extra)
                self.emit(op, args[-1])
                return
            for i, arg in enumerate(args):
                self.expr(arg, extra + i)
            self.emit(op)

    def set(self, name, value):
        if isinstance(value, int):
            self.emit("put", FIELDS.index(name), value)
        else:
            self.expr(value)
            self.emit("put", FIELDS.index(name))

    def write(self, address, value, operation="put"):
        self.expr(value)
        self.expr(address, 1)
        self.emit(operation)

    def go(self, label):
        self.emit("jmp", label)

    def zero(self, expr, label):
        self.expr(expr)
        self.emit("jz", label)

    def test(self, x, relation, y, label):
        if relation == "=" and isinstance(y, int) and y in (0, 1, 2, 3, 4, 5, 6, 7, 8, SIZE):
            self.expr(x)
            self.emit("if " + str(y), label)
            return
        self.expr(("cmp", x, y))
        self.emit({"<": "jlt", ">": "jgt", "=": "jz"}[relation], label)

    def call(self, routine):
        after = "return " + str(len(self.ops))
        self.emit("put", FIELDS.index("return"), after)
        self.go(routine)
        self.mark(after)

    def ret(self):
        self.expr("return")
        self.emit("ret")

    def link(self):
        return [(op, *(self.labels[v] if isinstance(v, str) else v for v in args))
                for op, *args in self.ops]


def compile_reader():
    c = Code()
    mark, emit, go = c.mark, c.emit, c.go
    put, test, zero = c.set, c.test, c.zero
    # The entire frame prefix is emitted by one MultipleSubst. Its size
    # is independent of all lookup headers, record counts and tape lengths.
    mark("start")
    emit("lit", *([0] * SCRATCH), SIZE, *([0] * (SAVED - 5)))
    # Initial request stores the lookup number at index 28.
    put("id", "limit")
    zero("mode", "lookup")
    zero("length", "finished")
    test("mode", "=", 1, "new pass")
    go("feature")

    mark("child")
    # A nested call resumes the record list and therefore needs just
    # eight slots. A scan retains its lookup ID and position metadata.
    def save_parent(n):
        def child_field(name, value):
            index = FIELDS.index(name) - n
            assert 0 <= index < SIZE - n
            if isinstance(value, int):
                emit("put", index, value)
            else:
                c.expr(value)
                emit("put", index)

        child_field("base", plus("base", n))
        child_field("id", mem("record", 1))
        child_field("pos", plus("pos", "slot"))
        child_field("length", "length")
        child_field("mode", 0)
        if n == SAVED:
            emit("remember", "save operand")
            mark("push scan")
        emit("lit", *([0] * n))

    zero("mode", "nested")
    save_parent(SAVED)
    go("lookup")
    mark("nested")
    save_parent(INNER)

    mark("lookup")
    c.expr("id")
    emit("open", "first loaded")
    put("a", ("word", plus("id", 1)))
    put("b", ("odd", "a"))
    put("header", half("a"))
    zero("b", "even")
    put("header", plus("header", 32768))
    mark("even")
    put("count", ("word", plus("header", 2)))
    put("index", 0)
    mark("next table")
    put("match", 0)
    put("width", 1)
    test("index", "=", "count", "return lookup")
    # Most headers are word aligned. Resolve the Type 7 indirection
    # with the same memory primitives in one instruction. A half-word
    # address needs the general byte reader for the split fields.
    zero("b", "aligned table")
    put("kind", ("word", "header"))
    put("a", ("word", plus("header", 3, "index")))
    put("index", plus("index", 1))
    put("a", plus(("low", "header"), half("a"), "b"))
    put("page", ("high", "a"))
    put("body", ("low", "a"))
    test("kind", "=", 7, "extension")
    go("format")
    mark("extension")
    put("kind", mem("body", 1))
    put("a", plus("body", half(mem("body", 3))))
    put("page", plus("page", mem("body", 2), ("high", "a")))
    put("body", ("low", "a"))
    go("format")
    mark("aligned table")
    c.expr("index")
    c.expr("header", 1)
    emit("resolve")
    emit("put", FIELDS.index("kind") + 2)
    emit("put", FIELDS.index("page") + 1)
    emit("put", FIELDS.index("body"))
    put("index", plus("index", 1))
    go("format")
    mark("first loaded")
    for n, field in enumerate(("kind", "page", "body", "header", "count")):
        emit("put", FIELDS.index(field) + 4 - n)
    mark("format")
    zero("mode", "decode")
    test("pos", "=", 32760, "first position")
    go("decode")
    mark("first position")
    go("preflight")
    mark("set direction")
    test("kind", "=", 8, "reverse start")
    go("decode")
    mark("reverse start")
    put("pos", sub("length", 1))
    mark("decode")
    put("fmt", mem("body"))
    mark("decoded")
    test("kind", "=", 6, "chain")
    test("kind", "=", 5, "context")
    go("covered")
    mark("context")
    test("fmt", "=", 3, "context3")
    mark("covered")
    put("key", plus("body", half(mem("body", 1))))
    mark("covered position")
    put("target", cell())
    # A one-record Coverage needs no search interval or return frame.
    # Use the stored startCoverageIndex even for a single range.
    test(mem("key", 1), "=", 1, "one coverage")
    c.call("coverage")
    zero("match", "next table")
    go("covered hit")
    mark("one coverage")
    test(mem("key"), "=", 2, "one range")
    put("rank", 0)
    test("target", "=", mem("key", 2), "covered hit")
    go("next table")
    mark("one range")
    put("a", mem("key", 2))
    zero("a", "domain begins at zero")
    test("target", "<", "a", "next table")
    test("target", ">", mem("key", 3), "next table")
    put("rank", plus(mem("key", 4), sub("target", "a")))
    go("covered hit")
    mark("domain begins at zero")
    test("target", ">", mem("key", 3), "next table")
    put("rank", plus(mem("key", 4), "target"))
    mark("covered hit")
    test("kind", "=", 1, "single")
    test("kind", "=", 2, "multiple")
    test("kind", "=", 8, "reverse")
    test("kind", "=", 4, "set")
    test("fmt", "=", 1, "set")
    put("key", plus("body", half(mem("body", 2))))
    c.call("class")
    put("sets", plus("body", 4))
    go("group")

    mark("single")
    test("fmt", "=", 1, "single delta")
    c.expr("rank")
    c.expr("body", 1)
    c.expr("page", 2)
    emit("substitute")
    c.expr(plus("base", "pos"), 1)
    emit("put")
    go("success")
    mark("single delta")
    put("item", ("delta", "target", mem("body", 2)))
    mark("replace")
    c.write(plus("base", "pos"), "item")
    go("success")

    mark("multiple")
    put("row", plus("body", half(mem("body", 3, "rank"))))
    put("width", mem("row"))
    c.expr(plus("base", "pos"))
    emit("remove")
    put("length", sub("length", 1))
    put("left", "width")
    mark("expand")
    zero("left", "success")
    c.write(plus("base", "pos"), mem("row", "left"), "insert")
    put("length", plus("length", 1))
    put("left", sub("left", 1))
    go("expand")

    # LigatureSubst and the two rule-set formats of ContextSubst.
    mark("set")
    put("sets", plus("body", 3))
    mark("group")
    put("a", mem("sets", "rank"))
    zero("a", "next table")
    put("sets", plus("body", half("a")))
    put("limit", mem("sets"))
    put("cursor", 0)
    test("kind", "=", 4, "ordered candidates")
    mark("next rule")
    test("cursor", "=", "limit", "next table")
    put("cursor", plus("cursor", 1))
    put("row", plus("sets", half(mem("sets", "cursor"))))
    put("width", mem("row"))
    test("kind", "=", 5, "components")
    put("width", mem("row", 1))
    mark("components")
    test(plus("pos", "width"), ">", "length", "next rule")
    put("slot", 1)
    test("fmt", "=", 2, "flagged components")
    mark("component")
    test("slot", "=", "width", "row matched")
    put("target", cell("slot"))
    test("fmt", "=", 2, "class cell")
    put("rank", "target")
    go("compare component")
    mark("class cell")
    c.call("class")
    mark("compare component")
    test("rank", "=", mem("row", 1, "slot"), "matched cell")
    test("kind", "=", 4, "ligature mismatch")
    go("next rule")
    mark("ligature mismatch")
    from ordered import THRESHOLD
    test("limit", "<", THRESHOLD, "next rule")
    go("inspect candidate")
    mark("matched cell")
    put("slot", plus("slot", 1))
    go("component")
    mark("row matched")
    test("kind", "=", 4, "ligature")
    put("record", plus("row", 1, "width"))
    put("left", mem("row", 1))
    go("records")
    mark("ligature")
    test("width", "=", 1, "ligature output")
    c.expr(plus("base", "pos"))
    emit("remove")
    put("length", sub("length", 1))
    put("width", sub("width", 1))
    go("ligature")
    mark("ligature output")
    put("item", mem("row"))
    go("replace")

    # A sequence of Coverage offsets, in one of three directions.
    mark("context3")
    # Input coverages are pure predicates. Check the two ends first,
    # then walk backwards through the middle. Calls still run in the
    # exact order encoded after the coverage offsets.
    put("width", mem("body", 1))
    test(plus("pos", "width"), ">", "length", "next table")

    test("page", "=", 2, "check singletons")
    go("context fallback")
    mark("check singletons")
    c.expr(plus("base", "pos"))
    c.expr("width", 1)
    c.expr("body", 2)
    mark("probe next")
    emit("predicate", "probe next", "next table", "context accepted")
    mark("context fallback")
    def context_member(name, source, accepted):
        # Singletons and single ranges require no binary search. Since
        # membership alone is used here, startCoverageIndex is irrelevant.
        test(mem("key", 1), "=", 1, name + " one")
        put("target", source)
        c.call("coverage")
        zero("match", "next table")
        go(accepted)
        mark(name + " one")
        test(mem("key"), "=", 2, name + " range")
        test(source, "=", mem("key", 2), accepted)
        go("next table")
        mark(name + " range")
        put("a", mem("key", 2))
        zero("a", name + " from zero")
        put("target", source)
        test("target", "<", "a", "next table")
        test("target", ">", mem("key", 3), "next table")
        go(accepted)
        mark(name + " from zero")
        put("a", mem("key", 3))
        test("a", "=", 65533, name + " every glyph")
        test(source, ">", "a", "next table")
        go(accepted)
        mark(name + " every glyph")
        # Remember the actual offset of this verified full-domain range,
        # scoped to this subtable. Zero cannot be a Coverage offset.
        if name == "first":
            put("row", mem("body", 3))
            go("context tail")
        else:
            put("row", "record")
            go(accepted)

    put("key", plus("body", half(mem("body", 3))))
    context_member("first", cell(), "first accepted")
    mark("first accepted")
    test("width", "=", 1, "context accepted")
    put("row", 0)
    mark("context tail")
    put("slot", "width")
    mark("context previous")
    put("slot", sub("slot", 1))
    zero("slot", "context accepted")
    put("record", mem("body", 3, "slot"))
    zero("row", "check record")
    test("record", "=", "row", "context previous")
    mark("check record")
    put("key", plus("body", half("record")))
    context_member("remaining", cell("slot"), "context previous")
    mark("context accepted")
    put("record", plus("body", 3, "width"))
    put("left", mem("body", 2))
    emit("one record", "check record position")
    go("records")
    mark("chain")
    put("cursor", plus("body", 1))
    go("backwards")
    mark("reverse")
    put("sets", "rank")
    put("cursor", plus("body", 2))
    mark("backwards")
    put("limit", mem("cursor"))
    put("cursor", plus("cursor", 1))
    test("limit", ">", "pos", "next table")
    put("slot", 0)
    mark("behind")
    test("slot", "=", "limit", "after backtrack")
    put("slot", plus("slot", 1))
    put("target", ("load", plus("base", sub("pos", "slot"))))
    put("key", plus("body", half(mem("cursor"))))
    c.call("coverage")
    zero("match", "next table")
    put("cursor", plus("cursor", 1))
    go("behind")
    mark("after backtrack")
    test("kind", "=", 8, "ahead")
    put("width", mem("cursor"))
    put("cursor", plus("cursor", 1))
    mark("forward")
    put("limit", "width")
    put("slot", 0)
    mark("ahead loop")
    test(plus("limit", "pos"), ">", "length", "next table")
    mark("forward next")
    test("slot", "=", "limit", "forward end")
    put("target", cell("slot"))
    put("key", plus("body", half(mem("cursor"))))
    c.call("coverage")
    zero("match", "next table")
    put("slot", plus("slot", 1))
    put("cursor", plus("cursor", 1))
    go("forward next")
    mark("forward end")
    test("kind", "=", 5, "direct context")
    test("width", "=", "limit", "check ahead")
    go("end ahead")
    mark("check ahead")
    # This is the first visit for a chain. Reverse contexts skip the
    # input array; a zero-length lookahead finishes immediately.
    test("kind", "=", 8, "end ahead")
    mark("ahead")
    put("slot", "width")
    put("limit", plus("width", mem("cursor")))
    put("cursor", plus("cursor", 1))
    test("slot", "=", "limit", "end ahead")
    go("ahead loop")
    mark("end ahead")
    test("kind", "=", 8, "reverse output")
    put("left", mem("cursor"))
    put("cursor", plus("cursor", 1))
    mark("direct context")
    put("record", "cursor")
    go("records")
    mark("reverse output")
    put("item", mem("cursor", 1, "sets"))
    go("replace")

    mark("records")
    put("limit", "width")
    mark("more records")
    zero("left", "sequence complete")
    put("slot", mem("record"))
    test("slot", "<", "width", "usable")
    go("next record")
    mark("usable")
    test(plus("pos", "slot"), "<", "length", "descend")
    go("next record")
    mark("descend")
    go("child")
    mark("resume")
    emit("resume record", "local return")
    zero("width", "mapped resume")
    test("tail", "=", "length", "next record")
    # The updated length is in tail. A non-resizing call skips this.
    put("slot", mem("record"))
    # The next record can reuse a deleted final slot. The scan can
    # resume at that position, so cursor distance and slot count differ.
    for field, minimum in (("limit", "slot"), ("width", plus("slot", 1))):
        put("a", plus(field, "tail"))
        put(field, minimum)
        test("a", "<", plus("length", field), "clamped " + field)
        put(field, sub("a", "length"))
        mark("clamped " + field)
    put("length", "tail")
    test("width", ">", 64, "sequence complete")
    mark("next record")
    put("record", plus("record", 2))
    put("left", sub("left", 1))
    go("more records")
    mark("sequence complete")
    # Contextual substitutions always scan forward.
    put("kind", 5)
    put("width", "limit")

    mark("success")
    emit("offer", "span candidate", "span again")
    mark("ordinary success")
    emit("success")
    mark("return lookup")
    test("base", "=", SIZE, "outer")
    # Only the direct child of a scanning parent has base SIZE + SAVED.
    # All other parents resume exactly eight cells higher on the stack.
    test("base", "=", SIZE + SAVED, "scan return")
    emit("drop8")
    put("base", sub(FIELDS[FIELDS.index("base") - INNER], INNER))
    go("resume")
    mark("scan return")
    emit("drop8")
    for _ in range(SAVED - INNER):
        emit("drop")
    put("tail", FIELDS[FIELDS.index("length") - SAVED])
    go("resume")
    mark("outer")
    zero("mode", "finished")
    emit("repeat", "run")
    test("kind", "=", 8, "scan left")
    put("pos", plus("pos", "width"))
    test("pos", "<", "length", "advance scan")
    go("pass complete")
    mark("scan left")
    zero("pos", "pass complete")
    put("pos", sub("pos", 1))
    mark("advance scan")
    emit("revisit", "decoded", "covered position")
    go("lookup")
    from history import finish, PREVIOUS
    finish(c)

    # DFLT and ccmp have stable entry points in the layout. Resolve the
    # actual language system, required feature, table and root IDs at runtime.
    mark("feature")
    put("page", 0)
    put("a", plus(SCRIPT, half(mem(SCRIPT, 3))))
    put("a", plus("a", half(mem("a"))))
    put("a", mem("a", 1))
    put("a", plus(FEATURE, half(mem(FEATURE, 3, "a", "a", "a"))))
    # The end pointer lives immediately beyond the tape. Insertions and
    # deletions move it with the tape. Mode 3 selects [id, id + pos).
    put("b", mem("a", 1))
    test("mode", "=", 3, "interval")
    put("id", 0)
    put("pos", "b")
    mark("interval")
    test("id", "<", "b", "in bounds")
    go("finished")
    mark("in bounds")
    zero("pos", "finished")
    put("mode", plus("a", 2, "id"))
    test(plus("id", "pos"), ">", "b", "clip")
    go("set end")
    mark("clip")
    put("pos", sub("b", "id"))
    mark("set end")
    c.write(plus("base", "length"), plus("mode", "pos"))
    put("item", 0)
    mark("feature next")
    put("pos", ("load", plus("base", "length")))
    put("pos", sub("pos", "mode"))
    emit("sweep")
    put("page", 0)
    put("id", mem("mode"))
    zero("item", "new pass")
    put("mode", plus("mode", PREVIOUS))
    mark("new pass")
    zero("length", "empty pass")
    put("pos", 32760)
    go("lookup")

    mark("empty pass")
    put("width", 0)
    put("match", 0)
    go("pass complete")

    # Write the four returned fields into the tail of the current frame.
    mark("finished")
    c.expr("match")
    emit("put", SIZE - 3)
    c.expr("width")
    emit("put", SIZE - 4)
    for _ in range(3):
        emit("drop8")
    for _ in range(4):
        emit("drop")
    emit("halt")

    # Both Coverage and ClassDef use a binary search. Coverage format 1
    # compares points. Format 2 uses the range's startCoverageIndex.
    mark("coverage")
    put("match", 0)
    put("rank", 0)
    put("hi", mem("key", 1))
    put("lo", 0)
    test(mem("key"), "=", 2, "range search")
    mark("point search")
    test("lo", "=", "hi", "return")
    put("mid", half(plus("lo", "hi")))
    put("rank", "mid")
    put("a", mem("key", 2, "mid"))
    test("target", "<", "a", "point lower")
    test("target", ">", "a", "point higher")
    go("found")
    mark("point lower")
    put("hi", "mid")
    go("point search")
    mark("point higher")
    put("lo", plus("mid", 1))
    go("point search")

    mark("class")
    put("rank", 0)
    put("match", 2)
    put("lo", 0)
    put("hi", mem("key", 1))
    test(mem("key"), "=", 2, "range search")
    test("target", "<", "hi", "return")
    put("a", sub("target", "hi"))
    test("a", "<", mem("key", 2), "class hit")
    go("return")
    mark("class hit")
    put("rank", mem("key", 3, "a"))
    go("return")

    mark("range search")
    test("lo", "=", "hi", "return")
    put("mid", half(plus("lo", "hi")))
    put("item", plus("key", 2, "mid", "mid", "mid"))
    put("a", mem("item"))
    test("target", "<", "a", "range lower")
    test("target", ">", mem("item", 1), "range higher")
    put("rank", mem("item", 2))
    test("match", "=", 2, "return")
    put("rank", plus("rank", sub("target", "a")))
    mark("found")
    put("match", 1)
    mark("return")
    c.ret()
    mark("range lower")
    put("hi", "mid")
    go("range search")
    mark("range higher")
    put("lo", plus("mid", 1))
    go("range search")
    from mask import compile_mask
    compile_mask(c)
    from blocks import compile_filter
    compile_filter(c)
    from runs import compile_runs
    compile_runs(c)
    from distinct import compile_distinct
    compile_distinct(c)
    from ordered import search
    search(c)
    return c.link(), c.labels
