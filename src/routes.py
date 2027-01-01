"""Link the reader's opcode dispatcher as a contextual lookup tree.

The keys here are VM opcodes. No key identifies a guest lookup, input
string, expected result, or address in the guest. Rebuild the grouping
from the first input Coverage of each dispatch row.
"""
from collections import defaultdict
from tables import w, words, coverage, storage
from processor import BASE


def inputs(table):
    row = words(table)
    assert row[0] == 3
    pos = row[3] // 2
    fmt, n = row[pos:pos+2]
    if fmt == 1:
        return tuple(row[pos+2:pos+2+n])
    assert fmt == 2
    keys = []
    for j in range(pos+2, pos+2+3*n, 3):
        keys.extend(range(row[j], row[j+1]+1))
    return tuple(keys)


def index(vm):
    hot = {vm.codes[key] for key in ("load immediate", "add", "read", "cmp", "jmp")}
    keys = sorted(set(vm.codes.values()) - hot)
    ids = [*range(33, 24, -1), 19, 18, 486]
    groups = {key: min(len(ids) - 1, n*len(ids)//len(keys))
              for n, key in enumerate(keys)}
    sections = defaultdict(list)
    prefix = []
    for row in vm.dispatch:
        active = set(inputs(row))
        if active & hot:
            assert active <= hot
            prefix.append(row)
        else:
            for group in {groups[k] for k in active}:
                sections[group].append(row)

    # Each rule covers just the opcode. Its child evaluates complete,
    # unchanged format-3 rows, preserving priority inside the partition.
    for i, ident in enumerate(ids):
        name = "dispatch " + str(i)
        assert ident not in vm.ids.values() and sections[i]
        vm.ids[name] = ident
        vm.new(name, 5, sections[i])
    records = [w(1, 4, 1, 1, 0, ids[groups[key]]) for key in keys]
    body = storage(w(1, 6 + 2*len(keys) + sum(map(len, records)), len(keys)), records)
    return prefix + [body + coverage(keys)]


def thread(rows, program):
    # An unconditional jump changes only the PC. Link incoming fallthrough
    # edges directly. A conditional target and the original row stay valid.
    for row in rows.values():
        dest = row[1]
        visited = set()
        while dest in rows and program[dest-BASE][0] == "jmp" and dest not in visited:
            visited.add(dest)
            dest = rows[dest][1]
        row[1] = dest
