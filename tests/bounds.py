"""Compare the single guest's finite tick schedule with native shaping work.

Run from the repository root. The bound concerns this compiled program and
a literal replay of the trace, not all possible fonts or all interpreters.
"""
from collections import Counter
from functools import lru_cache
from pathlib import Path
import sys

sys.path.insert(0, "tests")
from run import assemble
from interpreter import FRAME_TAGS
from shaper import Layout, MIX, PLOT, SUM, sample, version


def capacity(layout, program):
    """Count the maximum possible outer ticks, assuming every gate opens.

    An outer tick descends to at most one active frame. Re-entering the
    tick lookup to walk past a saved frame does not start a second dispatch.
    Count all alternatives of a gate by taking their maximum, not their sum.
    """
    names = program.first
    tick = names["vm tick"]

    # Only these wrappers schedule ticks. The other nested lookups
    # implement individual operations inside a tick.
    wrappers = {names["vm " + name] for name in ("execute", "continue", "retire", "next", "four ticks")}

    @lru_cache(None)
    def ticks(number):
        if number == tick:
            return 1
        if number not in wrappers:
            return 0
        alternatives = []
        for table in layout.subtables(number, 5):
            assert layout.word(table) == 3
            fields, count = layout.word(table + 2), layout.word(table + 4)
            start = table + 6 + 2 * fields
            children = [layout.word(start + 4 * i + 2) for i in range(count)]
            alternatives.append(sum(ticks(index) for index in children))
        return max(alternatives, default=0)

    counts = Counter(program.order[i - program.count] for i in program.roots)
    total = 0
    for name in ("vm execute", "vm continue", "vm retire"):
        limit = ticks(names[name])
        print(name, counts[name], "passes of at most", limit, "ticks")
        total += counts[name] * limit
    return total


def trace(font, line, program):
    """Count actual leaf actions and nested requests, checking output untraced."""
    names = program.first
    gate = f"recursing to lookup {names['vm tick']} ".encode()
    entered = []
    actions = Counter()
    requests = Counter()
    starts = []
    ends = []
    in_gsub = False

    def observe(message, ids):
        nonlocal in_gsub
        if message.startswith((b"start table ", b"end table ")):
            in_gsub = message.startswith(b"start table GSUB")
        elif not in_gsub:
            return
        elif message.startswith(b"start lookup "):
            starts.append(int(message.split()[2]))
        elif message.startswith(b"end lookup "):
            ends.append(int(message.split()[2]))
        elif message.startswith(b"recursing to lookup "):
            requests[int(message.split()[3])] += 1
            if message.startswith(gate):
                i = int(message.split()[-1])
                if i + 4 < len(ids) and ids[i] in FRAME_TAGS and ids[i + 1] == 1:
                    entered.append(ids[i + 4])
        else:
            actions[message.split()[0].decode()] += 1

    observe.events = (b"start table ", b"end table ",
                      b"start lookup ", b"end lookup ", b"recursing to lookup ",
                      b"replaced glyph ", b"multiplied glyph", b"ligated glyph ", b"deleted glyph ")
    result = sample(font, [line], observer=observe)[0]
    assert result == sample(font, [line])[0] and starts == ends
    assert starts == program.roots and actions and entered
    print(line, len(result[line]), "output glyphs,", requests.total(), "nested requests,",
          actions.total(), "leaf actions,", len(entered), "guest entries,",
          len(set(entered)), "distinct guest lookup IDs")
    print(dict(actions))
    # Every entry reads the header offset, type, subtable count and
    # first subtable offset. Other reads may hit this reader too.
    assert requests[names["directory"]] >= 4 * len(entered)
    return actions.total()


if __name__ == "__main__":
    font = Path("FontComputer.ttf").read_bytes()
    table = Layout(font)
    compiled = assemble()
    image = compiled.image()
    assert image == font[table.list - 10:table.list - 10 + len(image)]
    print("HarfBuzz", version().decode(), "lookup count", table.word(table.list),
          "scheduled feature lookups", len(compiled.roots))
    bound = capacity(table, compiled)
    print("Per-tape tick ceiling for the controller only (excludes array batches)", bound)
    for line in ("BOOT;@F:BOOT", SUM, MIX, PLOT):
        count = trace(font, line, compiled)
        print("Would all leaf actions fit in that controller schedule, one per tick?", count <= bound)
