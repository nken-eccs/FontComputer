"""Context format 2 with IgnoreBaseGlyphs.

A matched slot indexes the original physical position, even after a child
has changed its glyph class. Keep that position map beyond the guest tape,
where it moves with a resize. A recursive child pushes its own map in front.
"""
from machine import TAG


BASE_RANGES = [(100, 5039), (5063, TAG-1), (TAG+59, 36423), (36600, 37999)]


def compile_mask(c):
    from reader import plus, sub, mem, cell
    mark, test, put, go = c.mark, c.test, c.set, c.go
    end = plus("base", "length")

    def address(*args):
        return plus(end, *args)

    def load(*args):
        return ("load", address(*args))

    def erase(*args):
        c.expr(address(*args))
        c.emit("remove")

    def insert(value, *args):
        c.write(address(*args), value, "insert")

    def skip(prefix, register, advance):
        # GDEF has four class-1 ranges, shared with the font writer.
        # A blank class entry remains a visible component of the match.
        for i, (lo, hi) in enumerate(BASE_RANGES):
            test(register, "<", lo, prefix + " retained")
            test(register, "<", hi + 1, advance)
        mark(prefix + " retained")

    mark("flagged components")
    test(("word", plus("header", 1)), "=", 2, "skip bases")
    go("component")
    mark("skip bases")
    put("tail", 0)
    mark("walk visible")
    test(plus("pos", "tail"), "=", "length", "next rule")
    put("target", cell("tail"))
    skip("walk", "target", "walk past")
    c.zero("tail", "walk first")
    c.call("class")
    test("rank", "=", mem("row", 1, "slot"), "walk hit")
    go("next rule")
    mark("walk hit")
    put("slot", plus("slot", 1))
    mark("walk first")
    test("slot", "=", "width", "found span")
    mark("walk past")
    put("tail", plus("tail", 1))
    go("walk visible")
    mark("found span")
    put("limit", plus("tail", 1))
    test("width", "=", "limit", "row matched")
    put("left", mem("row", 1))
    put("record", plus("row", 1, "width"))
    mark("save map")
    put("target", cell("tail"))
    skip("map", "target", "previous")
    insert("tail")
    mark("previous")
    c.zero("tail", "saved")
    put("tail", sub("tail", 1))
    go("save map")
    mark("saved")
    insert("width")
    # Zero width designates an active map in a suspended context.
    put("width", 0)
    mark("mapped records")
    c.zero("left", "release map")
    put("a", mem("record"))
    test("a", "<", load(), "mapped call")
    go("mapped next")
    mark("mapped call")
    put("slot", load(1, "a"))
    test(plus("pos", "slot"), "<", "length", "child")
    go("mapped next")

    mark("mapped resume")
    test("tail", "=", "length", "mapped next")
    put("a", "length")
    put("length", "tail")
    put("b", plus(mem("record"), 1))
    put("hi", load())
    put("slot", load("b"))
    test("length", "<", "a", "map shrink")
    put("item", sub("length", "a"))
    put("limit", plus("limit", "item"))
    test(plus("hi", "item"), ">", 64, "release map")
    put("lo", "item")
    mark("map insert")
    insert(plus("slot", "lo"), 1, "b")
    put("lo", sub("lo", 1))
    c.zero("lo", "map increase")
    go("map insert")
    mark("map increase")
    put("hi", plus("hi", "item"))
    put("b", plus("b", "item"))
    go("map shift")

    mark("map shrink")
    put("item", sub("a", "length"))
    test("limit", "<", plus("slot", "item"), "limit end")
    put("limit", sub("limit", "item"))
    go("map erase")
    mark("limit end")
    put("limit", "slot")
    mark("map erase")
    put("lo", "item")
    mark("map delete")
    test("hi", "=", "b", "map shift")
    erase(1, "b")
    put("hi", sub("hi", 1))
    put("lo", sub("lo", 1))
    c.zero("lo", "map shift")
    go("map delete")
    mark("map shift")
    c.write(end, "hi")
    mark("adjust positions")
    test("b", "=", "hi", "mapped next")
    put("b", plus("b", 1))
    c.write(address("b"), sub(plus(load("b"), "length"), "a"))
    go("adjust positions")

    mark("mapped next")
    put("record", plus("record", 2))
    put("left", sub("left", 1))
    go("mapped records")
    mark("release map")
    put("a", plus(load(), 1))
    mark("free positions")
    erase()
    put("a", sub("a", 1))
    c.zero("a", "sequence complete")
    go("free positions")
