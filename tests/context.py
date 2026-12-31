"""Test contextual and single-substitution formats on the same control program."""
from argparse import ArgumentParser
from pathlib import Path

from formats import CALC, END, HOST, MARKER, action, array, coverage, table
from move import BASE, COUNT, ROOT, SIZE, WINDOW, w
from shaper import CASES, EDIT, PLOT, Layout, sample, version, write

FALLBACK = 1313
REMAP = 1314
LATE = 1315
COUNTERS = range(8611, 8627)


def records(steps):
    return w(*(v for pair in steps for v in pair))


def single_table(fmt, source, dest, kind):
    """SingleSubst formats 1 (signed delta) and 2 (indexed destinations)."""
    cov, index, total = coverage(kind, source)
    if fmt == 1:
        return w(1, 6, (dest - source) % 65536) + cov
    assert fmt == 2
    outputs = [HOST - 1] * total
    outputs[index] = dest
    return w(2, 6 + 2 * total, total, *outputs) + cov


def format1(program):
    sets = []
    for choices in program:
        rules = []
        for counters, steps in choices:
            if counters:
                rules.extend(w(2, len(steps), n) + records(steps) for n in counters)
            else:
                rules.append(w(1, len(steps)) + records(steps))
        sets.append(array(w(len(rules)), rules))
    return [table(w(2, 1, HOST, HOST + COUNT - 1, 0), sets)]


def format3(program, kind):
    """Use separate format 3 matches for the customized records.

    All ordinary PCs share one final coverage which calls a common indexed
    MultipleSubst. The scheduler can still branch on the countdown at PC 9.
    """
    tabs = []
    for pc, choices in enumerate(program):
        if pc != CALC:
            continue
        for counters, steps in choices:
            covs = [coverage(kind, HOST + pc)[0]]
            if counters:
                if len(counters) == 1:
                    covs.append(w(1, 1, counters[0]))
                else:
                    covs.append(w(2, 1, counters[0], counters[-1], 0))
            # Offset16 array precedes the records, but each Coverage follows them.
            offset = 6 + 2 * len(covs) + 4 * len(steps)
            offsets = []
            for item in covs:
                offsets.append(offset)
                offset += len(item)
            tabs.append(w(3, len(covs), len(steps), *offsets)
                        + records(steps) + b"".join(covs))
    tabs.append(w(3, 1, 1, 12, 0, 1312, 2, 1, HOST, HOST + COUNT - 1, 0))
    return tabs


def repack(data, *, context=3, single=0, remap=False, counter=None,
           sequence_index=0, tail=(), continuation=5509, start=WINDOW, size=3600,
           root_coverage="single", single_coverage="single", finish=0, first_index=False):
    """Build a native controller in the available bytes of an existing font.

    All regular instructions take one input. A second input at PC 9 can be
    one specific countdown value or a contiguous range. A singleton rule
    following that test always uses the unmodified continuation.
    """
    assert context in (1, 3) and single in (0, 1, 2) and finish in (0, 1, 2)
    assert sequence_index in (0, 1) and (sequence_index or not finish)
    assert not remap or single
    assert root_coverage in ("single", "range")
    assert start % 2 == 0
    if isinstance(counter, int):
        counter = range(counter, counter + 1)
    if counter is not None:
        assert isinstance(counter, range) and counter.step == 1 and counter
    original = Layout(data)
    out = bytearray(data)
    pos = start

    def install(number, lookup_type, tabs):
        nonlocal pos
        block = array(w(lookup_type, 0, len(tabs)), tabs)
        assert pos + len(block) <= start + size, (pos + len(block) - start, size)
        write(out, original.entry(number), pos)
        off = original.list + pos
        out[off:off + len(block)] = block
        pos += len(block)

    pc = HOST + CALC
    key = pc + int(remap)
    steps = [(0, BASE + CALC)]
    if first_index:
        assert counter and not single
        steps.insert(0, (1, REMAP))
    if single:
        steps.insert(0, (0, REMAP))
    if sequence_index:
        steps.append((1, LATE))

    program = [[(None, [(0, BASE + i)])] for i in range(COUNT)]
    program[CALC] = [(counter, steps)]
    if counter is not None:
        program[CALC].append((None, [(0, FALLBACK)]))
    install(ROOT, 5, format1(program) if context == 1 else format3(program, root_coverage))

    results = []
    for i in range(COUNT):
        source, = original.subtables(BASE + i, 2)
        output = source + original.word(source + 6)
        assert original.word(output) == 2
        values = (original.word(output + 2), original.word(output + 4))
        if i == CALC:
            # Make the second record necessary. Without it, PC 9 skips
            # formatting and the calculator cannot display the answer.
            values = (5609, 5514 if sequence_index else continuation)
        if i == COUNT - 1:
            values += tuple(tail)
        results.append(w(len(values), *values))
        install(BASE + i, 2, [action(key if i == CALC else HOST + i, values)])
    if context == 3:
        install(1312, 2, [table(w(2, 1, HOST, HOST + COUNT - 1, 0), results)])
    if counter is not None:
        install(FALLBACK, 2, [action(pc, (5609, 5509))])
    if first_index:
        install(REMAP, 1, [single_table(2, counter[0], counter[0], "single")])
    if single:
        install(REMAP, 1, [single_table(single, pc, key, single_coverage)])
    if sequence_index:
        if finish:
            install(LATE, 1, [single_table(finish, 5514, continuation, single_coverage)])
        else:
            install(LATE, 2, [action(5514, (continuation,))])
    return out


VARIANTS = {
    "format3": {},
    "format3-range": dict(root_coverage="range"),
    "single1": dict(context=1, single=1),
    "single2": dict(context=1, single=2),
    "remap1": dict(context=1, single=1, remap=True),
    "remap2": dict(context=1, single=2, remap=True),
    "remap-list": dict(context=1, single=2, remap=True, single_coverage="list"),
    "remap-ranges": dict(context=1, single=2, remap=True, single_coverage="ranges"),
    "format3-remap1": dict(single=1, remap=True),
    "format3-remap2": dict(single=2, remap=True),
    "format1-first": dict(context=1, counter=8626),
    "format1-last": dict(context=1, counter=8611),
    "format1-all": dict(context=1, counter=COUNTERS),
    "format3-first": dict(counter=8626),
    "format3-last": dict(counter=8611),
    "format3-all": dict(counter=COUNTERS),
    "format3-index": dict(sequence_index=1),
    "format3-tail": dict(tail=(END,)),
    "format1-negative-delta": dict(context=1, sequence_index=1, finish=1),
    "format3-second-single": dict(sequence_index=1, finish=2),
    "mixed": dict(counter=COUNTERS, single=2, remap=True, tail=(END,),
                  sequence_index=1, finish=1, single_coverage="list"),
}


def verify(data, names):
    cases = CASES
    required = {EDIT, PLOT, "BOOTPLOT SIN(X*X);@FontComputer:BOOTPLOT SIN(5X)"}
    assert required.issubset(cases)
    rejected = 0
    baseline = sample(data, cases)[0]
    example = EDIT
    skipped = sample(repack(data, context=1, continuation=5511), [example])[0][example]
    assert skipped != baseline[example]
    for name in names:
        options = VARIANTS[name]
        font = repack(data, **options)
        actual = sample(font, cases)[0]
        failed = [line for line in cases if actual[line] != baseline[line]]
        assert not required.intersection(failed), (name, failed)
        rejected += len(failed)
        if failed:
            print(name, "different glyph streams for", failed)

        # The edited continuation exits the loop without consuming its counter.
        # The remaining counter reveals exactly when the longer rule matched.
        alternate = repack(data, continuation=5511, **options)
        result = sample(alternate, [example])[0][example]
        counter = options.get("counter", 8626)
        at = counter if isinstance(counter, int) else counter[-1]
        wanted = tuple(at if g == 8626 else g for g in skipped)
        assert [g for g in result if 8611 <= g <= 8626] == [at, at]
        if at == 8626:
            assert result == wanted
        print(name, "matched", len(cases) - len(failed), "inputs. Edited continuation took effect at", at)
    total = len(names) * len(cases)
    print("Stress tests matched", total - rejected, "of", total)
    assert rejected == 0
    if "format3-tail" in names:
        result = sample(repack(data, tail=(MARKER,)), [example])[0][example]
        wanted = tuple(v for gid in baseline[example] for v in
                       ((gid, MARKER) if gid in (5020, 5021, 5022) else (gid,)))
        assert result == wanted, (result, wanted)
        print("The third output was preserved.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("variants", nargs="*", metavar="variant", help=", ".join(VARIANTS))
    parser.add_argument("--font", type=Path, default=Path("FontComputer.ttf"))
    args = parser.parse_args()
    print("HarfBuzz", version().decode())
    verify(args.font.read_bytes(), args.variants or VARIANTS)
