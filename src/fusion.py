"""Lower common *reader* instruction sequences to shorter GSUB actions.

This pass only sees the reader's own bytecode. All branch destinations
remain valid, including jumps into the middle of a fused sequence.
"""
from interpreter import ANY
from tables import ctx
from processor import BASE, WINDOW


def lower(vm, program):
    dup, pop, zero = map(vm.call, ("duplicate", "pop", "zero"))
    pad, fold = vm.ids["align"], vm.ids["collapse"]

    def declare(op, guards, ops):
        key = vm.codes.setdefault(op, len(vm.codes) + 1)
        vm.dispatch.append(ctx([key, ANY, *guards], ops))
        return key

    def offset(index):
        if index == 0:
            return []
        if "vm plus " + str(index) in vm.p.first:
            return [(3, vm.inc(index))]
        return [(3, vm.inc(1 << n)) for n in range(6) if index & (1 << n)]

    # Fuse load-and-test without copying the tested register. Store the
    # two continuation addresses explicitly, with a common false branch.
    branches, changes, writes = {}, {}, {}
    for i, ins in enumerate(program):
        if len(ins) != 2:
            continue
        kind, slot = ins
        if kind == "put" and slot < WINDOW:
            writes[slot] = None
        if kind != "load" or slot >= WINDOW:
            continue
        following = program[i + 1][0]
        if following.startswith("if ") or following == "jz":
            value = 0 if following == "jz" else int(following[3:])
            branches[slot, value] = None
        if following in ("inc", "dec") and program[i + 2] == ("put", slot):
            changes[slot, following] = None

    read = declare("load immediate", [0, ANY, ANY], [
        (3, pad), (2, vm.ids["aligned get"]), (3, fold), (3, pop), (0, pop)])
    literal = declare("store immediate", [ANY, ANY, ANY], [
        (3, pad), (2, vm.ids["aligned put"]), (3, fold),
        (3, pop), (2, pop), (0, pop)])
    # These two disjoint opcodes dominate the nested interpreter.
    # Keep each opcode's original row order intact.
    vm.dispatch[:] = vm.dispatch[-2:] + vm.dispatch[:-2]
    for slot, value in branches:
        branches[slot, value] = declare(f"if r{slot}={value}", [ANY] * (slot + 1) + [value],
                                         [(1, pop), (0, pop)])
    vm.dispatch.append(ctx([list(branches.values()), ANY, ANY], [(2, pop), (0, pop)]))
    for slot, action in changes:
        operation = vm.inc(1) if action == "inc" else vm.call("decrement 1")
        changes[slot, action] = declare(f"{action} r{slot}", [ANY] * (slot + 1),
                                        [(slot + 2, operation), (0, pop)])
    for slot in writes:
        # The value already heads the stack. Open the padding after it
        # and write once, avoiding the second 16-bit transfer.
        writes[slot] = declare(f"put r{slot}", [ANY, ANY],
            [(3, dup), (3, zero)] + offset(slot) + [(3, pad), (2, vm.ids["aligned put"]),
                (3, fold), (3, pop), (2, pop), (0, pop)])

    # Keep the current value on the operand stack if the next instruction
    # reads back exactly the register that we have just written.
    keep = {}
    for i, ins in enumerate(program[:-1]):
        if len(ins) == 2 and ins[0] == "put" and ins[1] + 1 < WINDOW:
            slot = ins[1]
            if program[i + 1] == ("load", slot) and slot not in keep:
                keep[slot] = declare(f"keep r{slot}", [ANY, ANY],
                    [(2, dup), (3, dup), (3, zero)] + offset(slot + 1) +
                    [(3, pad), (2, vm.ids["aligned put"]), (3, fold),
                     (3, pop), (2, pop), (0, pop)])

    # A small constant needs neither an alignment window nor a transfer.
    # The instruction addresses the destination register directly.
    stores = {}
    for ins in program:
        if len(ins) != 3 or ins[0] != "put" or ins[2] not in (0, 1) or ins in stores:
            continue
        _, slot, value = ins
        actions = [(slot + 2, zero)]
        if value:
            actions.append((slot + 2, vm.inc(1)))
        stores[ins] = declare(f"set r{slot}={value}", [ANY] * (slot + 1), actions + [(0, pop)])

    rows = {}
    for i, ins in enumerate(program):
        if len(ins) < 2 or ins[0] not in ("load", "put") or ins[1] >= WINDOW:
            continue
        pc = BASE + i
        slot = ins[1]
        if ins[0] == "put":
            if ins in stores:
                rows[pc] = [stores[ins], pc + 1]
                continue
            if len(ins) == 2 and slot in keep and program[i + 1] == ("load", slot):
                rows[pc] = [keep[slot], pc + 2]
                continue
            rows[pc] = ([literal, pc + 1, ins[2], slot] if len(ins) == 3
                        else [writes[slot], pc + 1])
            continue
        op = program[i + 1][0]
        if op == "jz" or op.startswith("if "):
            value = 0 if op == "jz" else int(op[3:])
            rows[pc] = [branches[slot, value], pc + 2, program[i + 1][1]]
        elif (slot, op) in changes and program[i + 2] == ("put", slot):
            rows[pc] = [changes[slot, op], pc + 3]
        else:
            rows[pc] = [read, pc + 1, 0, slot]
    return rows
