"""Compare static GSUB paths, native requests, and interpreted lookup entries.

A request need not match a rule. An ENTER frame is evidence of attempted
interpretation, not evidence that every row of that lookup was evaluated.
"""
from collections import Counter
from pathlib import Path

from census import Census
from run import assemble
from interpreter import FRAME_TAGS, MAX_INPUT, TAG
from machine import HOST, PC
from shaper import Layout, PLOT, SUM, sample, version


def category(scan, header):
    return next(iter(scan.lookups[header].formats))[0]


def children(scan, header):
    """Collapse aliases only after reading each child lookup number."""
    return {scan.headers[i] for _, i in scan.lookups[header].calls}


def descendants(scan, start):
    seen = {start}
    pending = [start]
    while pending:
        for child in children(scan, pending.pop()):
            if child not in seen:
                seen.add(child)
                pending.append(child)
    return seen - {start}


def structural(scan, label, headers):
    counts = Counter(category(scan, h) for h in headers)
    contexts = [scan.lookups[h].maxima for h in headers if category(scan, h) == 5]
    wide = sum(c["inputs"] > 2 for c in contexts)
    late = sum(c["sequence_index"] > 1 for c in contexts)
    either = sum(c["inputs"] > 2 or c["sequence_index"] > 1 for c in contexts)
    oversized = sum(c["inputs"] > MAX_INPUT or c["sequence_index"] >= MAX_INPUT
                    for c in contexts)
    print(label, len(headers), "headers by type", dict(sorted(counts.items())))
    print("  Type 5:", len(contexts), "headers,", wide, "with width > 2,",
          late, "with SequenceIndex > 1,", either, "with either condition.")
    print("  At least", oversized, "Type 5 headers exceed the", MAX_INPUT,
          "position window. Fitting this window does not prove executable semantics.")


def audit(data, program):
    scan = Census(data)
    names = program.first
    tick = names["vm tick"]
    head = scan.headers[tick]
    direct = children(scan, head)
    closure = descendants(scan, head)
    assert head in direct and direct - {head} <= closure
    print("Structural paths, counting aliases once. A wide row can coexist with shorter rows.")
    structural(scan, "From ccmp", {scan.headers[i] for i in scan.reachable})
    print("Directory reader", names["directory"], "header at GSUB +", scan.headers[names["directory"]])
    print("Interpreter tick", tick, "calls itself. Its own limits", dict(scan.lookups[head].maxima))
    structural(scan, "Direct children excluding tick", direct - {head})
    structural(scan, "All descendants excluding tick", closure)

    print("Observed GSUB requests and ENTER frames. Neither count implies successful return.")
    for text in ("BOOT;@F:BOOT", SUM, PLOT):
        native, entries = Counter(), Counter()
        calls = []
        active = False

        def observe(message, ids):
            nonlocal active
            if message.startswith((b"start table ", b"end table ")):
                active = message.startswith(b"start table GSUB")
                return
            if not active:
                return
            words = message.split()
            index = int(words[3])
            native[scan.headers[index]] += 1
            if index == tick:
                at = int(words[-1])
                # Only the addressed frame enters here. A saved caller may
                # also contain an ENTER tag elsewhere in the same buffer.
                if at + 4 < len(ids) and ids[at] in FRAME_TAGS and ids[at + 1] == 1:
                    calls.append((ids[at + 4], ids[at + 2]))

        observe.events = (b"start table ", b"end table ", b"recursing to lookup ")
        output = sample(data, [text], observer=observe)[0]
        assert output == sample(data, [text])[0]
        entries.update(scan.headers[index] for index, _ in calls)

        # The guest's first tick decodes its PC, then invokes tick again.
        # The second tick asks the shared frame lookup to enter the controller.
        start = calls.index((tick, PC))
        path = calls[start:start + 5]
        assert path == [(tick, PC), (names["vm start"], PC), (tick, TAG),
                        (names["vm frame"], HOST), (names["controller"], HOST)], path
        print(text)
        print("  Guest (lookup, input) sequence", path)
        for label, visited in (("HarfBuzz nested requests", native),
                               ("Interpreter ENTER frames", entries)):
            counts = Counter(category(scan, h) for h in visited)
            print(" ", label, sum(visited.values()), "distinct headers", len(visited),
                  "by kind", dict(sorted(counts.items())))
            print("   ", len(closure.intersection(visited)), "of", len(closure),
                  "static tick descendants observed")
        for key in ("vm tick", "vm start", "vm frame", "vm stack", "vm fetch 4",
                    "directory", "zip/load predicate", "segments/cell 1"):
            h = scan.headers[names[key]]
            print(" ", key, "nested requests", native[h], "interpreter entries", entries[h])


def active_step(data, program):
    """Try the third dispatch rule on the actual frame returned at boot."""
    from dispatch import encoded
    from probe import DONE, ENTER, FRAME, fixture

    names = program.first
    tick = names["vm tick"]
    frame = (TAG, ENTER, HOST, 0, names["controller"], 2, 0, 0, HOST)
    direct = fixture(data, [tick])
    guest = fixture(data, [names["vm execute"]])
    key = encoded(*frame)
    line = encoded(FRAME, ENTER, TAG, 0, tick, 2, 0, 0, *frame)
    expected = sample(direct, [key])[0][key]
    actual = sample(guest, [line])[0][line]
    print("Separate probe of tick rule 3 on the returned controller frame", frame)
    print("  One native application", expected)
    print("  Guest prefix at the end of one execute pass", actual[:12])
    print("  Guest reached DONE and returned the same tape:",
          actual[:2] == (FRAME, DONE) and actual[4:] == expected)


if __name__ == "__main__":
    print("HarfBuzz", version().decode())
    font = Path("FontComputer.ttf").read_bytes()
    program = assemble()
    start = Layout(font).list - 10
    raw = program.image()
    assert raw == font[start:start + len(raw)]
    audit(font, program)
    active_step(font, program)
