"""Rule-independent negative test for a run of scheduled lookups.

A sorted Coverage starts with its smallest glyph in both supported formats.
When *every* input is below a bound, and *all* subtables start at or above
that bound, no positions can match. Resolve the offsets on the live GSUB,
without storing a single ID-to-coverage map. On doubt use the scalar reader.
"""
from interpreter import ANY, BANK
from tables import ctx

BOUNDS = (5120,)


def install(vm, *, hole=None):
    plus = vm.inc
    dup, drop, zero = map(vm.call, ("duplicate", "pop", "zero"))
    halve, add = map(vm.call, ("call half", "call sum"))
    dec = vm.call("decrement 1")
    directory = vm.p.first["directory"]
    read = vm.call("call read")

    def op(label, *rows):
        slots = [ctx(guard, calls) for guard, calls in rows]
        return vm.new("scan " + label, 5, slots, auxiliary=True)

    def loop(name, child, guard, counts):
        for i, count in enumerate(counts):
            child = op(f"{name} {i}", (guard, [(0, child)] * count))
        return child

    # A page crossing carries bit 15 into the bank selector.
    normalize = op("carry", ([ANY, range(32768, 65534)],
                             [(0, plus(1)), (1, plus(-32768))]))

    if hole is not None:
        # Study only. Selectors for the following optional reads occupy
        # two spare directory entries. Keep #52 at its normal address.
        assert 0 <= hole < min(BOUNDS) and max(BOUNDS) <= 8192
        # Optional prototype. Recognize any singleton Coverage in the
        # hole of the alphabet, without using the guest lookup number.
        vm.ids["scan certify"] = 16
        vm.ids["scan read interval"] = 17
        certify = op("certify",
             ([1, 1, hole], [(0, drop), (0, drop), (0, plus(8192))]),
             ([ANY] * 3, [(0, drop), (0, drop)]))
        # [type, bank, address]. Read three consecutive words on one page.
        trial = op("read interval",
             ([ANY, ANY, range(13, 32766)], [
                (2, dup), (2, dup), (3, plus(1)), (4, plus(2)),
                (1, read), (0, zero), (0, vm.ids["left 2"]), (2, drop),
                (1, read), (1, dup), (1, zero), (1, vm.ids["left 2"]), (3, drop),
                (2, read), (2, drop), (0, certify)]),
             ([ANY] * 3, [(0, drop), (0, drop), (0, zero)]))

    # At entry [type, bank, subtable]. The first input of Context format
    # 3 has its CoverageOffset at +6. For other simple types it is at +2.
    def minimum(distance):
        prefix = [(2, dup), (2, plus(distance)), (1, read), (2, halve),
                  (2, add), (2, drop)]
        if hole is not None:
            return prefix + [(1, normalize), (0, trial)]
        return prefix + [(2, plus(2)), (1, normalize), (1, read), (0, drop), (0, drop)]

    reject = [(0, drop), (0, drop), (0, zero)]
    context = op("context",
                 ([ANY, ANY, 3, ANY], [(2, drop)] + minimum(3)),
                 ([ANY] * 4, [(2, drop)] + reject))
    coverage = op("coverage",
                  ([[1, 2, 4, 8], ANY, ANY], minimum(1)),
                  ([5, ANY, ANY], [(2, dup), (1, read), (0, context)]),
                  ([ANY] * 3, reject))

    # A Type 7 wrapper lives on page zero or one. Expand its pointer to
    # [kind, bank, word address] then read the first input's Coverage.
    def extension(second):
        actions = [(0, dup)] * 3
        for j in range(3):
            if second:
                # Reader for page one is indexed by 32766 + word offset.
                if j == 0:
                    actions.extend([(j, plus(2)), (j, plus(-3))])
                if j == 2:
                    actions.append((j, plus(1)))
                actions.append((j, vm.p.first["memory 1"]))
            else:
                actions.extend([(j, plus(j + 1)), (j, directory)])
        if second:
            actions.append((3, plus(-32768)))
        return actions + [(1, plus(BANK + int(second))), (2, halve),
                          (2, add), (2, drop), (1, normalize), (0, coverage)]

    # At ordinary table selection, return the full decoded address to
    # the interpreter. Keep the high bit as the page carry at every step.
    def follow(second):
        return [(0, drop)] + extension(second)[:-1] + [(1, plus(-BANK))]

    deref = op("address", ([7, range(13, 32765)], follow(False)),
               ([7, range(32768, 65533)], follow(True)),
               ([ANY, ANY], [(1, dup), (1, zero), (1, normalize)]))
    # [opcode, next, header, subtable index]. Read Offset16 from
    # header + 3 + index, then add the offset to the original header.
    word = vm.call("word")
    transfer = vm.call("shift 8")
    opcode = vm.codes.setdefault("resolve", len(vm.codes) + 1)
    vm.dispatch.append(ctx([opcode, ANY, ANY, ANY], [
        (2, dup), (2, plus(3)), (2, transfer), (2, drop),
        (3, word), (3, halve), (2, dup), (2, transfer), (2, drop),
        (2, word), (2, deref), (0, drop)]))

    resolve = op("extension",
                 ([range(13, 32765)], extension(False)),
                 ([range(32768, 65533)], extension(True)),
                 ([ANY], [(0, zero)]))

    # Select the tightest bound that contains every current glyph.
    code = vm.codes.setdefault("sweep", len(vm.codes) + 1)
    for bound in BOUNDS:
        # [remaining, offset cursor, lower bound, base]. The first low
        # Coverage key forces a scalar retry of this lookup, in original order.
        decide = op(f"decide {bound}",
                    ([ANY, ANY, range(bound, 65534), ANY],
                     [(2, drop), (1, plus(1)), (0, dec)]),
                    ([ANY] * 4, [(2, drop), (1, zero), (0, zero)]))
        nonempty = [range(1, 513), ANY, ANY]
        visit = op(f"subtable {bound}", (nonempty, [
            (2, dup), (1, dup), (1, directory), (1, halve),
            (1, vm.call("shift 8")), (1, drop), (2, resolve), (0, decide)]))
        scan = loop(f"subtables {bound}", visit, nonempty, (8, 8, 8))
        check = op(f"count {bound}",
                   ([1, ANY, ANY], [(0, visit)]),
                   (nonempty, [(0, scan)]),
                   ([ANY]*3, [(1, zero)]))
        # [kind, header]. A zero result requests full decoding.
        header = op(f"header {bound}",
                    ([7, range(13, 32765)],
                     [(0, drop), (0, dup), (0, dup), (0, plus(2)),
                      (0, directory), (1, plus(3)), (0, check), (2, drop), (0, drop)]),
                    ([ANY, ANY], [(0, drop), (0, zero)]))

        # [passes left, length, cursor]. Fetch the next index from the
        # actual feature and follow its directory entry. Always leave the
        # last pass to the scalar reader to preserve its status and advance.
        advance = op(f"advance {bound}",
                     ([ANY, ANY, 0, ANY], [(2, drop), (0, zero)]),
                     ([ANY] * 4, [(2, drop), (2, plus(1)), (0, dec)]))
        pending = [range(2, 8192), ANY, ANY]
        step = op(f"pass {bound}", (pending, [
            (2, dup), (2, directory), (2, plus(1)), (2, directory),
            (2, halve), (2, dup), (2, directory), (2, header), (0, advance)]))
        repeat = loop(f"passes {bound}", step, pending, (8, 8, 8, 9))
        alphabet = range(bound) if hole is None else [n for n in range(bound) if n != hole]
        for length in range(1, 14):
            guard = [code] + [ANY] * 30 + [range(2, 8192), length, ANY] + [alphabet] * length
            vm.dispatch.append(ctx(guard, [(31, repeat), (0, drop)]))
    vm.dispatch.append(ctx([code, ANY], [(0, drop)]))
