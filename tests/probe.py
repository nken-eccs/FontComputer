"""Probe the in-font interpreter with one positive input per reachable leaf.

This is a diagnostic. A private feature runs the real interpreter on a
prepared frame. The source lookup and the interpreter share the original
LookupList. These inputs are separate shaping calls, not a normal BOOT.
"""

from collections import Counter
from pathlib import Path
from struct import pack, pack_into, unpack_from

from census import Census
from run import assemble
from shaper import Layout, sample, version, write
from interpreter import TAG
from machine import PC_CAPACITY


PRIVATE = 0xF0000
FRAME = TAG + PC_CAPACITY - 1
ENTER, DONE = 1, 12


def fixture(data, stages):
    t = Layout(data)
    entries = {data[p:p + 4]: p for p in range(12, 12 + 16 * t.word(4), 16)}
    entry = entries[b"GSUB"]
    base = t.long(entry + 8)
    assert t.list == base + 10 and base + t.long(entry + 12) + 3 >= len(data)
    assert list(stages) == sorted(stages)
    feature = pack(">8H", 1, 0x6363, 0x6D70, 8, 0, len(stages), *stages,
                   *([0] * (2 - len(stages))))
    trial = bytearray(data)
    trial[t.list:t.list] = feature
    pack_into(">I", trial, entry + 12, t.long(entry + 12) + len(feature))
    write(trial, base + 4, t.word(base + 4) + len(feature))
    write(trial, base + 6, 10)
    write(trial, base + 8, 10 + len(feature))

    # A format 12 cmap gives each glyph ID its own private-use character.
    cmap = t.long(entries[b"cmap"] + 8)
    count = t.word(t.long(entries[b"maxp"] + 8) + 4)
    record = pack(">HHHHIHHIIIIII", 0, 1, 3, 10, 12, 12, 0, 28, 0, 1,
                  PRIVATE, PRIVATE + count - 1, 0)
    assert len(record) <= t.long(entries[b"cmap"] + 12)
    trial[cmap:cmap + len(record)] = record
    assert trial[t.list + len(feature):] == data[t.list:]
    return trial


def first_case(t, index, kind):
    """Decode the first covered glyph and the first applicable rule."""
    body = next(t.subtables(index, kind))
    cov = body + t.word(body + 2)
    key = t.word(cov + 4)  # First list entry or start of the first range.
    if kind == 1:
        result = (key + t.word(body + 4)) & 0xFFFF if t.word(body) == 1 else t.word(body + 6)
        return (key,), (result,)
    row = body + t.word(body + 6)
    if kind == 2:
        return (key,), unpack_from(f">{t.word(row)}H", t.data, row + 2)
    assert kind == 4
    ligature = row + t.word(row + 2)
    tail = unpack_from(f">{t.word(ligature + 2) - 1}H", t.data, ligature + 4)
    return (key, *tail), (t.word(ligature),)


def verify(data, program):
    t = Layout(data)
    scan = Census(data)
    # Headers can have multiple names. Count an implementation only once.
    own = {t.header(i) for name, i in program.first.items() if name.startswith("vm ")}
    seen = set()
    skipped = Counter()
    cases = {}
    for index in sorted(scan.reachable):
        header = scan.headers[index]
        if header in seen:
            continue
        seen.add(header)
        kind = next(iter(scan.lookups[header].formats))[0]
        if kind not in (1, 2, 4):
            skipped[kind] += 1
            continue
        inputs, expected = first_case(t, index, kind)
        frame = (FRAME, ENTER, inputs[0], 0, index, 0, 0, 0, 0, *inputs)
        text = "".join(chr(PRIVATE + x) for x in frame)
        cases[text] = (index, kind, t.header(index) in own, expected)

    # A separate top-level continuation gives long sequences a second
    # emission chunk. Avoid retiring finished control records on short cases.
    execute = program.first["vm execute"]
    stages = [execute, program.first["vm continue"]]
    results = sample(fixture(data, [execute]), cases)[0]
    pending = [line for line in cases if results[line][:2] == (FRAME, 11)]
    if pending:
        results.update(sample(fixture(data, stages), pending)[0])

    totals, passed = Counter(), Counter()
    for line, (index, kind, vm, expected) in cases.items():
        out = results[line]
        totals[kind] += 1
        totals["vm"] += vm
        if out[:2] == (FRAME, DONE) and out[4:] == expected:
            passed[kind] += 1
            passed["vm"] += vm
        else:
            print("Gap at lookup", index, "type", kind, "expected", expected[:8],
                  "frame and output", out[:12])
    for kind in (1, 2, 4, "vm"):
        label = "Interpreter subset" if kind == "vm" else f"Type {kind}"
        print(label, passed[kind], "of", totals[kind])
    hits = sum(passed[k] for k in (1, 2, 4))
    print("First-case matches", hits, "of", len(cases), "including", len(pending),
          "cases with a separate continuation.")
    print("Unprobed headers by type", dict(sorted(skipped.items())))
    assert len(seen) == len(cases) + sum(skipped.values())


if __name__ == "__main__":
    print("HarfBuzz", version().decode())
    font = Path("FontComputer.ttf").read_bytes()
    program = assemble()
    start = Layout(font).list - 10
    raw = program.image()
    assert raw == font[start:start + len(raw)]
    verify(font, program)
