"""Issue pairs of register operands in one clock cycle.

A code row now specifies two register numbers and both initial accumulator
values. The page, address, input, and branch data all come from the live
frame. An address increment can use the initial value of the accumulator.
The compiler only examines the reader's code, never a guest table.
"""
from interpreter import ANY, BANK
from processor import BASE, WINDOW
from tables import ctx


def lower(vm, program, rows):
    pop = vm.call("pop")
    # For a packed read the address may cross a bank, or select a word
    # before the native SingleSubst window. Retain both cases.
    vm.ids["indirect"] = 487
    indirect = vm.new("indirect", 5, [
        ctx([0, range(1, 13)], [(1, vm.call("word"))]),
        ctx([ANY, ANY], [(0, vm.inc(BANK)), (0, vm.ids["scan carry"]),
                         (0, vm.call("call read"))]),
    ])
    # Starting from [opcode, next, y, x, x-index, y-index, registers...],
    # move x first and pop its alignment field. Now y is also exactly
    # one extra word away from the register file. Both alignment fields
    # therefore use a register bias of one.
    def pick(slot):
        return [(4, vm.ids["align"]), (slot, vm.ids["aligned get"]),
                (4, vm.ids["collapse"]), (4, pop)]

    codes = {}
    for operation, action in (("read", indirect), ("cmp", vm.ids["compare"]),
                              ("add", vm.call("call sum"))):
        name = "pair " + operation
        codes[operation] = vm.codes.setdefault(name, len(vm.codes)+1)
        actions = pick(3) + pick(2) + [(2, action), (2, pop), (0, pop)]
        vm.dispatch.append(ctx([codes[operation]] + [ANY]*6, actions))

    def source(i):
        row = program[i]
        if row[0] != "load" or len(row) != 2:
            return None
        index = row[1]
        initial = 0
        i += 1
        # inc is defined modulo 65536. Do not change the meaning of
        # subtraction or of the noncommutative compare instruction.
        if program[i] == ("inc",):
            initial = 1
            i += 1
        elif program[i][0] == "add" and len(program[i]) == 2:
            initial = program[i][1]
            i += 1
        return index, initial, i

    for i in range(len(program) - 2):
        first = source(i)
        if not first:
            continue
        x, ax, j = first
        second = source(j)
        if not second:
            continue
        y, ay, end = second
        # At the second load the first operand would have been on the
        # stack. Convert this index back to the original register file.
        y -= 1
        if not (0 <= x < WINDOW-1 and 0 <= y < WINDOW-1):
            continue
        if len(program[end]) != 1 or program[end][0] not in codes:
            continue
        op = program[end][0]
        # The entry for every intermediate PC survives. A jump into
        # the interior of this packet still executes the original suffix.
        rows[BASE+i] = [codes[op], BASE+end+1, ay, ax, x+1, y+1]
