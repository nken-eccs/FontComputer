"""Stable ordering and run-time search for large GSUB ligature sets.

Rows which disagree on component two cannot both match. A stable ordering
on that component preserves all ties, including prefix conflicts. Only
the original Offset16 vector is permuted. No index of answers is stored.
"""
from reader import cell, plus, half, mem
from tables import w

THRESHOLD = 96


def order(stream):
    read = stream.read
    visited = set()
    for h in sorted({stream.header(i) for i in range(read(0))}):
        kind = read(h)
        if kind not in (4, 7):
            continue
        for j in range(read(h+4)):
            table = h + read(h+6+2*j)
            if kind == 7:
                if read(table+2) != 4:
                    continue
                table += 65536*read(table+4) + read(table+6)
            assert read(table) == 1
            for k in range(read(table+4)):
                start = table + read(table+6+2*k)
                if start in visited or read(start) < THRESHOLD:
                    continue
                visited.add(start)
                offsets = [read(start+2+2*i) for i in range(read(start))]
                # A one-component ligature can also match all other keys.
                # This reader profile therefore excludes it in long sets.
                assert all(read(start+d+2) >= 2 for d in offsets)
                offsets.sort(key=lambda d: read(start+d+4))
                stream.write(start+2, w(*offsets))
    assert visited


def search(c):
    mark, put, test, go = c.mark, c.set, c.test, c.go
    # The first component selected a LigatureSet. Find the lower bound
    # of the second input by following each live LigatureOffset.
    mark("ordered candidates")
    test("limit", "<", THRESHOLD, "next rule")
    test(plus("pos", 1), "=", "length", "next table")
    put("target", cell(1))
    put("hi", "limit")
    mark("seek candidate")
    test("cursor", "=", "hi", "inspect candidate")
    put("mid", half(plus("cursor", "hi")))
    put("row", plus("sets", half(mem("sets", 1, "mid"))))
    test(mem("row", 2), "<", "target", "skip left")
    put("hi", "mid")
    go("seek candidate")
    mark("skip left")
    put("cursor", plus("mid", 1))
    go("seek candidate")
    mark("inspect candidate")
    test("cursor", "=", "limit", "next table")
    put("cursor", plus("cursor", 1))
    put("row", plus("sets", half(mem("sets", "cursor"))))
    # Re-read the tapped cell after a partial match. Later components
    # and ClassDef lookups may have used the scratch register.
    put("target", cell(1))
    test("target", "=", mem("row", 2), "same second")
    go("next table")
    mark("same second")
    put("width", mem("row", 1))
    test(plus("pos", "width"), ">", "length", "inspect candidate")
    put("slot", 2)
    go("component")
