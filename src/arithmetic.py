"""Bounded decimal arithmetic expressed in FontComputer tape instructions.
Both windows use these rules. A number occupies a sign and ten decimal cells.
The lowest four cells hold fractional digits. Each reduction writes its result
back into the same format so that the next operation can read it.
"""

from decimal import Decimal

from machine import BUS, Code, bundle, packet_step, row_step, run, scan, select_row

FRACTION_PLACES = 4
PLACES = 6 + FRACTION_PLACES
digits = range(10)


def span(first, n=10):
    return range(first, first + n)


def codes(s):
    return tuple(9200 + ord(c) for c in s)


open_paren, close_paren, eq, point = codes("()=.")
plus, minus, times, over, power = codes("+-*/^")
start, last, accept, root, error = 9400, 9401, 9402, 9403, 9404
pos, neg = 9405, 9406
ready = 9410
out = 9420
SIGN, DIGIT = 9500, 9510
sign = span(SIGN, 2)
digit_bank = span(DIGIT)
operand_digits = [digit_bank] * PLACES
anycell = range(65534)
DROP = 9520


def packet(x):
    fixed = round(abs(x) * 10**FRACTION_PLACES)
    assert fixed < 10**PLACES
    return [SIGN + (x < 0), *(DIGIT + int(c) for c in str(fixed).zfill(PLACES))]


def lexer(linker):
    """Recognize the equals sign, operators and signed fixed-point literals."""
    from glyphs import TOKEN
    from paper import COLD

    code = Code()
    code.label("blanks")
    code.put(9200 + 32, [])
    code.put(TOKEN + 32, [])
    run(linker, "space", code)

    code = Code()
    code.label("calculator lexer")
    code.key((eq, last), accept)
    code.key((point, point), error)
    code.key(codes("SQRT"), root)
    code.key((times, times), power)

    code.put(start, [COLD, start])
    run(linker, "tokens", code)

    code = Code()
    code.label("prefix signs")
    ops = [plus, minus, times, over, power]
    code.guard([[start, open_paren] + ops], {minus: neg, plus: pos}, [])
    run(linker, "parse", code)

    code = Code()
    code.label("whole digits")
    head = [start, open_paren, pos, neg] + ops
    tail = [accept, close_paren] + ops
    raw = codes("0123456789")
    for k in range(1, PLACES - FRACTION_PLACES + 1):
        code.guard(
            [head],
            {
                v: code.put(
                    9550 + 10 * k + i, [SIGN] + [DIGIT] * (PLACES - FRACTION_PLACES - k) + [v]
                )
                for i, v in enumerate(raw)
            },
            [raw] * (k - 1) + [tail + [point]],
        )
    code.guard(
        [head],
        {point: code.put(9550, [SIGN] + [DIGIT] * (PLACES - FRACTION_PLACES) + [point])},
        [raw],
    )
    run(linker, "integer", code)

    code = Code()
    code.label("fraction digits")
    for n in range(1, FRACTION_PLACES + 1):
        code.guard(
            [raw] * (n - 1) + [point],
            {
                v: code.put(9650 + n * 10 + i, [DIGIT + i] + [DIGIT] * (FRACTION_PLACES - n))
                for i, v in enumerate(raw)
            },
            [tail],
        )
    code.guard(
        [],
        {
            v: code.put(9650 + i, [DIGIT + i] + [DIGIT] * FRACTION_PLACES)
            for i, v in enumerate(raw)
        },
        [tail],
    )
    code.change({**{v: DIGIT + i for i, v in enumerate(raw)}, point: DROP})
    code.put(DROP, [])
    run(linker, "fractional", code)
    bundle(linker, "parse", ["parse", "integer", "fractional"])


def priority(linker):
    """Select independent operations that are ready in this pass."""
    code = Code()
    code.label("precedence")
    low = [plus, minus]
    mid = [times, over]
    heads = [start, open_paren]
    tails = [accept, close_paren]
    lhs = operand_digits + [sign]
    rhs = [sign] + operand_digits
    code.guard(lhs, {power: ready + 4}, rhs + [tails + low + mid])
    code.guard([], {pos: ready + 5, neg: ready + 6}, rhs + [tails + low + mid])
    code.guard(
        lhs + [heads + low], {times: ready + 2, over: ready + 3}, rhs + [tails + low + mid]
    )
    code.guard(lhs + [heads], {plus: ready, minus: ready + 1}, rhs + [tails + low])
    code.guard([], {root: ready + 7}, [open_paren] + rhs + [close_paren])
    code.label("group")
    before = [start, open_paren, pos, neg, power] + low + mid
    address = BUS + 3 + sum(len(m) for _, m, _, _ in code.tests)
    code.guard(lhs + [open_paren, before], {close_paren: DROP}, [])
    code.guard([before], {open_paren: DROP}, rhs + [address])
    code.put(DROP, [])
    run(linker, "calculate", code)

    code = Code()
    code.label("sign")
    for s in range(2):
        code.key((ready + 5, SIGN + s), SIGN + s)
        code.key((ready + 6, SIGN + s), SIGN + 1 - s)
    code.label("square root and integer powers")
    data = {}

    def literal(x):
        t = tuple(packet(x))
        if t not in data:
            data[t] = code.put(20010 + len(data), t)
        return data[t]

    for i in range(1000):
        code.key(
            [ready + 7, open_paren] + packet(i) + [close_paren], literal(Decimal(i).sqrt())
        )
    for i in range(-199, 200):
        for j in range(20):
            if j < 2 and abs(i) >= 100:
                continue
            y = i**j
            if abs(y) >= 10 ** (PLACES - FRACTION_PLACES):
                break
            code.key(packet(i) + [ready + 4] + packet(j), literal(y))
    run(linker, "unary powers", code)


# LHS and RHS tags for the three operations. For subtraction, the right operand uses
# nine's complement, and the first column receives one extra carry.
ADD_LEFT, ADD_RIGHT, COMPLEMENT = 9700, 9710, 9720
MULTIPLICAND, MULTIPLIER = 9730, 9740
DIVIDEND, DIVISOR = 9750, 9760
SUM = 9770
SUM_DIGIT, INVERT = 9800, 9810
ADD_SIGN, MUL_SIGN, DIV_SIGN = 9820, 9830, 9840
OPERATION = 9850
FACTOR = 9900
ACCUMULATOR = 10000
PRODUCT = 10100
NEXT_DIGIT = 11100
REMAINDER = 11200
TRIAL = 11300
QUOTIENT = 12300
LOSE = 12310
RESULT = 12330
LEADING_ZERO = 12350


def setup(linker):
    """Align the digits of both operands and select a signed operation."""
    code = Code()
    code.label("choose signs")
    for i in range(2):
        for j in range(2):
            code.guard(
                operand_digits + [SIGN + i],
                {
                    ready: OPERATION + 2 * (i ^ j) + i,
                    ready + 1: OPERATION + 2 * (1 ^ i ^ j) + i,
                    ready + 2: OPERATION + 4 + (i ^ j),
                    ready + 3: OPERATION + 6 + (i ^ j),
                },
                [SIGN + j],
            )
    for k in range(8):
        for s in sign:
            code.key((OPERATION + k, s), OPERATION + k)
    run(linker, "operation", code)

    code = Code()
    code.label("short divisors")
    # When the divisor is small, the remainder fits in one cell.
    # The digit/remainder transition is exact, including the fourth
    # fractional place. Large and non-integer divisors use the long sweep.
    divisors = range(1, 13)
    for d in divisors:
        for i in range(2):
            code.key([OPERATION + 6 + i] + packet(d)[1:], 13200 + d * 2 + i)
    run(linker, "short divisor", code)

    code = Code()
    code.label("operand lanes")
    for d in divisors:
        for i in range(2):
            tag = 13200 + d * 2 + i
            code.guard([], {SIGN: tag + 50, SIGN + 1: tag + 50}, operand_digits + [tag])
            code.put(tag + 50, [SIGN + i, 13300 + d * (d - 1) // 2])
            code.put(tag, [])
    for k, op in enumerate(
        [
            span(OPERATION, 2),
            span(OPERATION + 2, 2),
            span(OPERATION + 4, 2),
            span(OPERATION + 6, 2),
        ]
    ):
        for i in range(PLACES):
            code.guard(
                [digit_bank] * i + [op],
                {
                    DIGIT + d: [ADD_RIGHT, COMPLEMENT, MULTIPLIER, DIVISOR][k] + d
                    for d in digits
                },
                [],
            )
    for left, ops in [
        (ADD_LEFT, span(OPERATION, 4)),
        (MULTIPLICAND, span(OPERATION + 4, 2)),
        (DIVIDEND, span(OPERATION + 6, 2)),
    ]:
        first = BUS + 3 + sum(len(m) for _, m, _, _ in code.tests)
        arrived = span(first)
        code.guard([], {DIGIT + d: left + d for d in digits}, [[*ops, *arrived]])
        code.guard([], {SIGN: DROP, SIGN + 1: DROP}, [arrived])
    code.put(DROP, [])
    run(linker, "lanes", code)

    code = Code()
    code.label("short division")
    for d in divisors:
        rem = 13300 + d * (d - 1) // 2
        for r in range(d):
            for n in digits:
                q, t = divmod(r * 10 + n, d)
                # Pack the remainder and quotient, independently of the input.
                key = 13400 + (rem + t - 13300) * 10 + q
                code.key((rem + r, DIGIT + n), code.put(key, [DIGIT + q, rem + t]))
    run(linker, "short column", code)

    code = Code()
    code.label("zip columns")
    for r in range(78):
        code.put(13300 + r, [])
    # Same-place digits are always N+1 slots apart. During the reverse
    # pass a dividend digit takes the place of a divisor digit and vice versa.
    for x in digits:
        code.guard(
            [anycell] * PLACES + [ADD_LEFT + x],
            {
                **{ADD_RIGHT + y: SUM + x + y for y in digits},
                **{COMPLEMENT + y: SUM + 20 + x + 9 - y for y in digits},
            },
            [],
        )
    address = BUS + 3 + sum(len(m) for _, m, _, _ in code.tests)
    for x in digits:
        code.guard(
            [anycell] * PLACES + [DIVIDEND + x],
            {DIVISOR + y: NEXT_DIGIT + x for y in digits},
            [],
        )
    for y in digits:
        code.guard(
            [],
            {DIVIDEND + x: REMAINDER + 10 * y for x in digits},
            [anycell] * PLACES + [[address + 10 * x + y for x in digits]],
        )
    code.change(
        {
            **{ADD_LEFT + x: DROP for x in digits},
            **{MULTIPLICAND + x: ACCUMULATOR + 10 * x for x in digits},
            **{MULTIPLIER + x: FACTOR + x for x in digits},
            **{OPERATION + k: ADD_SIGN + k for k in range(4)},
        }
    )
    # Delimiters between operands are removed after the signed operation
    # has been moved to the leading edge of the accumulator.
    code.put(DROP, [])
    run(linker, "zip", code)

    code = Code()
    code.label("accumulator")
    # No quotient exists when all divisor digits are zero. Mark the
    # expression before allocating a quotient register. The ordinary
    # error path discards its unfinished digits at the end of the line.
    code.guard([], {REMAINDER: error},
               [[REMAINDER]] * (PLACES - 1) + [span(OPERATION + 6, 2)])
    for s in range(2):
        code.guard(
            [],
            {
                ACCUMULATOR + 10 * x: code.put(
                    12400 + s * 10 + x,
                    [MUL_SIGN + s] + [ACCUMULATOR] * PLACES + [ACCUMULATOR + 10 * x],
                )
                for x in digits
            },
            [[*span(ACCUMULATOR, 100)]] * (PLACES - 1) + [OPERATION + 4 + s],
        )
        code.guard(
            [],
            {
                REMAINDER + 10 * x: code.put(
                    12420 + s * 10 + x, [DIV_SIGN + s, QUOTIENT, REMAINDER, REMAINDER + 10 * x]
                )
                for x in digits
            },
            [span(REMAINDER, 100)] * (PLACES - 1) + [OPERATION + 6 + s],
        )
    for k in range(4, 8):
        code.put(OPERATION + k, [])
    code.put(DROP, [])
    # Append F fractional dividend digits, once, at the last position.
    code.guard(
        [span(NEXT_DIGIT)] * (PLACES - 1),
        {
            NEXT_DIGIT + x: code.put(
                12440 + x, [NEXT_DIGIT + x] + [NEXT_DIGIT] * FRACTION_PLACES
            )
            for x in digits
        },
        [],
    )
    run(linker, "accumulators", code)


def addition(linker):
    """Propagate decimal carries from right to left, then restore the sign."""
    code = Code()
    code.label("sum and difference")
    for block, carry0 in [(0, 0), (20, 1)]:

        def digit(cell, carry, block=block):
            c, d = divmod(cell - SUM - block + carry, 10)
            return c, SUM_DIGIT + d

        def finish(groups, block=block):
            for c in range(2):
                if block == 0:
                    code.guard(
                        [],
                        {ADD_SIGN + i: SIGN + i if not c else error for i in range(2)},
                        [groups[c]],
                    )
                else:
                    code.guard(
                        [],
                        {ADD_SIGN + 2 + i: SIGN + i if c else INVERT + 1 - i for i in range(2)},
                        [groups[c]],
                    )

        scan(code, [0, 1], span(SUM + block, 19), digit, finish, initial=carry0)
    run(linker, "add", code)

    code = Code()
    code.label("absolute value")
    for i in range(PLACES):
        code.guard(
            [span(SUM_DIGIT)] * i + [span(INVERT, 2)],
            {SUM_DIGIT + d: 12500 + 9 - d for d in digits},
            [],
        )
    code.change(
        {
            **{INVERT + i: SIGN + i for i in range(2)},
            **{SUM_DIGIT + d: DIGIT + d for d in digits},
        }
    )
    run(linker, "absolute", code)

    code = Code()
    code.label("restore complement")
    scan(
        code,
        [0, 1],
        span(12500),
        lambda g, c: (int(g - 12500 + c >= 10), DIGIT + (g - 12500 + c) % 10),
        initial=1,
    )
    run(linker, "complement", code)


def product(linker):
    """Accumulate a shifted partial product for each digit of the multiplier."""
    # Horner multiplication. Each Z cell stores one multiplicand digit
    # and one accumulator digit. A scan shifts the accumulator one place,
    # adds the partial product, and transports the carry, right to left.
    code = Code()
    code.label("distribute multiplier digit")

    for x in digits:
        i = BUS + 3 + 100 * x
        code.guard(
            [],
            {ACCUMULATOR + k: PRODUCT + 100 * x + k for k in range(100)},
            [[FACTOR + x, *span(i, 100)]],
        )
    broadcast = row_step(linker, "multiplier", code)

    code = Code()
    code.label("product column")

    def step(cell, carry):
        x, k = divmod(cell - PRODUCT, 100)
        d, r = divmod(k, 10)
        c, y = divmod(x * d + carry, 10)
        return c + r, ACCUMULATOR + 10 * d + y

    scan(code, range(19), span(PRODUCT, 1000), step)
    carry = row_step(linker, "product", code)

    code = Code()
    for x in digits:
        code.put(FACTOR + x, [])
    positions = range(2 * PLACES)

    def zero_rows(consume):
        from tables import ctx, multiple, single

        # Horner's update A <- 10 A + x D needs no carry sweep when
        # A and x are zero. Inspect only the units of each (D, A) pair.
        width = len(positions)
        empty = range(ACCUMULATOR, ACCUMULATOR + 100, 10)
        skip = ctx([empty] * width + [FACTOR], consume)

        # With only zero fractional digits left, D is dead. Shifting
        # whole pairs gives the desired A digits. Require a delimiter
        # after the zeroes so an internal run cannot discard D early.
        n = FRACTION_PLACES
        cells = span(ACCUMULATOR, 100)
        drop = linker.op("multiply/trim", 2, multiple({g: [] for g in cells}), False)
        pad = linker.op("multiply/pad", 1, single({FACTOR: ACCUMULATOR}), False)
        # Test the ending from the first factor. Padding its last cell
        # marks a complete suffix without a 25-position context.
        mark = ctx([FACTOR] * n + [range(FACTOR)], [(n - 1, pad)])
        tail = linker.op("multiply/end", 5, mark, False)
        row = [cells] * width + [FACTOR] * (n - 1) + [ACCUMULATOR]
        shift = [(width + i, pad) for i in range(n - 1)] + [(0, drop)] * n
        return [(width, tail)], [ctx(row, shift), skip]

    packet_step(
        linker,
        "multiply",
        [span(ACCUMULATOR, 100)] * (2 * PLACES) + [span(FACTOR)],
        broadcast(positions) + carry(positions),
        code,
        [2 * PLACES],
        alternatives=zero_rows,
    )
    code = Code()
    code.label("align fixed point")
    for s in range(2):
        code.key([MUL_SIGN + s] + [LEADING_ZERO] * (PLACES - FRACTION_PLACES), SIGN + s)
    # Tag the first N-F high cells only if their accumulated values are 0.
    for i in range(PLACES - FRACTION_PLACES):
        code.guard(
            [span(ACCUMULATOR, 100)] * i + [span(MUL_SIGN, 2)],
            {ACCUMULATOR + 10 * x: LEADING_ZERO for x in digits},
            [],
        )
    for i in range(PLACES - FRACTION_PLACES + PLACES, 2 * PLACES):
        code.guard(
            [span(ACCUMULATOR, 100)] * i + [span(MUL_SIGN, 2)],
            {ACCUMULATOR + k: DROP for k in range(100)},
            [],
        )
    code.change({ACCUMULATOR + k: DIGIT + k % 10 for k in range(100)})
    code.put(DROP, [])
    run(linker, "align", code)


def division(linker):
    """Compute each quotient digit by trying multiples of 8, 4, 2 and 1."""
    # Long division. Bring down one dividend digit, then test 8, 4, 2, 1
    # times the divisor. Every successful subtraction sets a quotient bit.
    # Store the tentative remainder next to the original until the borrow
    # out of the most significant column is known.
    code = Code()
    code.label("bring down")

    for x in digits:
        after = [NEXT_DIGIT + x] + [BUS + 3 + i * 10 + x for i in range(100)]
        code.guard(
            [], {REMAINDER + j: REMAINDER + 10 * (j // 10) + x for j in range(100)}, [after]
        )
    bring = row_step(linker, "shift dividend", code)
    trials = []
    for k in [8, 4, 2, 1]:
        code = Code()
        code.label("trial subtraction")

        def test(cell, borrow, k=k):
            d, r = divmod(cell - REMAINDER, 10)
            c, y = divmod(r - k * d - borrow, 10)
            return -c, TRIAL + 100 * d + 10 * r + y

        def header(groups, code=code, k=k):
            code.guard(
                [], {QUOTIENT + i: QUOTIENT + min(9, i + k) for i in digits}, [groups[0]]
            )
            code.change({QUOTIENT + i: LOSE + i for i in digits})

        scan(code, range(k + 1), span(REMAINDER, 100), test, header)
        trials.append(row_step(linker, "trial " + str(k), code))
    # The trial has already propagated the borrow. Its leading glyph
    # chooses between the old and new remainder for all columns at once.
    # A trial cell packs the divisor, previous digit and tentative digit.
    undo = {TRIAL + j: REMAINDER + j // 10 for j in range(1000)}
    undo.update({LOSE + j: QUOTIENT + j for j in digits})
    keep = {TRIAL + j: REMAINDER + j // 100 * 10 + j % 10 for j in range(1000)}
    commit = select_row(linker, "commit remainder", PLACES + 1, [
        ("restore", span(LOSE), undo),
        ("accept", span(QUOTIENT), keep),
    ])

    code = Code()
    code.label("quotient digit")
    for i in digits:
        code.put(QUOTIENT + i, [RESULT + i, QUOTIENT])
    for i in digits:
        code.put(NEXT_DIGIT + i, [])
    positions = range(PLACES + 2)
    actions = bring(range(1, PLACES + 2))
    for trial in trials:
        actions += trial(positions) + commit
    def zero_column(consume):
        from tables import ctx

        # Bringing a zero into a zero remainder leaves the remainder
        # unchanged and emits a zero quotient digit.
        empty = range(REMAINDER, REMAINDER + 100, 10)
        return [], [ctx([QUOTIENT] + [empty] * (PLACES + 1) + [NEXT_DIGIT], consume)]

    packet_step(
        linker,
        "divide",
        [span(QUOTIENT)] + [span(REMAINDER, 100)] * (PLACES + 1) + [span(NEXT_DIGIT)],
        actions,
        code,
        [PLACES + 2, 0],
        alternatives=zero_column,
    )
    code = Code()
    code.label("discard remainder")
    # A printable quotient must have zeroes in all excess high positions.
    for i in range(2):
        code.key([DIV_SIGN + i] + [RESULT] * FRACTION_PLACES, SIGN + i)
    for x in range(100):
        code.put(REMAINDER + x, [])
    code.put(QUOTIENT, [])
    run(linker, "remainder", code)

    code = Code()
    code.label("restore quotient")
    # A rejected division still has unconsumed dividend digits. Invalidate
    # them now so a later arithmetic round cannot append fractional places.
    code.change({NEXT_DIGIT + x: error for x in digits})
    code.change({RESULT + i: DIGIT + i for i in digits})
    run(linker, "restore quotient", code)


def printer(linker):
    """Accept a single result, round it for display and print the recorded steps."""
    from glyphs import DIGITS, END_CAP, digit, narrow
    from paper import FINAL, prepare, typeset

    code = Code()
    code.label("accept")
    code.guard([start], {SIGN: 12600, SIGN + 1: 12601}, operand_digits + [accept])
    run(linker, "accepted", code)

    code = Code()
    code.label("round to hundredths")
    code.guard(operand_digits + [span(12600, 2)], {accept: DROP}, [])
    code.guard([], {start: DROP}, [span(12600, 2)])
    for i in range(PLACES):
        base = 12610 if i < PLACES - 2 else (12620 if i == PLACES - 2 else 12630)
        code.guard(
            [digit_bank] * i + [span(12600, 2)], {DIGIT + d: base + d for d in digits}, []
        )
    code.put(DROP, [])
    run(linker, "round input", code)

    code = Code()
    code.label("round carry")
    for i in digits:
        code.put(12630 + i, [])
    code.change({12620 + i: DROP for i in digits})
    code.put(DROP, [])
    # The first discarded digit determines the carry into the hundredths.
    more = [*span(BUS + 3 + 5, 5), BUS + 13 + 9]
    code.guard([], {12610 + i: 12640 + (i + 1) % 10 for i in digits}, [more])
    code.change({12610 + i: 12640 + i for i in digits})
    code.guard([], {12600: error, 12601: error}, [BUS + 13 + 9])
    run(linker, "round", code)

    code = Code()
    code.label("round overflow")
    code.key([error] + [12640] * 8, error)
    run(linker, "check round", code)

    code = Code()
    code.label("write decimal")
    printed = span(12640)
    # Eliminate leading integral zeroes and trailing fractional zeroes.
    for i in range(5):
        code.guard([12640] * i + [span(12600, 2)], {12640: DROP}, [])
    code.guard([printed] * 7 + [span(12600, 2)], {12640: DROP}, [])
    code.guard([printed] * 6 + [span(12600, 2)], {12640: DROP}, [BUS + 3 + 5])
    code.guard(
        [printed] * 6 + [span(12600, 2)],
        {12640 + i: code.put(12660 + i, [out + 10, out + i]) for i in digits},
        [],
    )
    code.change({12640 + i: out + i for i in digits})
    code.guard([], {12601: DROP}, [[BUS + 3 + j] for j in (0, 1, 2, 3, 4, 17, 6, 5)])
    code.change({12601: out + 11, 12600: DROP})
    code.put(DROP, [])
    run(linker, "decimal", code)

    code = Code()
    code.label("answer size")
    for d in range(3):
        code.guard([span(out, 12)] * 7, {END_CAP + d: 12700 + d}, [])
    run(linker, "answer width", code)

    bundle(
        linker,
        "decimal",
        [
            "accepted",
            "round input",
            "round",
            "check round",
            "decimal",
            "answer width",
            *prepare(linker),
        ],
    )
    code = Code()
    code.label("numerals")
    for d in range(3):
        for i in range(6):
            code.guard(
                [],
                {out + k: digit(d, 5 - i, ch) for k, ch in enumerate(DIGITS)},
                [range(BUS, BUS + 240)] * i + [END_CAP + d],
            )

    for d in range(3):
        for i in range(10):
            code.guard(
                [],
                {out + k: narrow(d, 9 - i, ch) for k, ch in enumerate(DIGITS)},
                [range(BUS, BUS + 600)] * i + [12700 + d],
            )
    typeset(code)
    run(linker, "numerals", code)

    code = Code()
    code.label("discard")
    code.change({12700 + d: END_CAP + d for d in range(3)})
    code.change({FINAL + i: END_CAP + i // 2 for i in range(6)})
    code.change({i: 700 for i in range(9200, 15000) if not 12800 <= i < 13160})
    run(linker, "reset", code)


def calculator(linker):
    """Build the calculator and reserve sixteen rounds of expression reduction."""
    from paper import capture

    lexer(linker)
    priority(linker)
    setup(linker)
    addition(linker)
    product(linker)
    division(linker)

    pipeline = (
        ["calculate", *capture(linker), "unary powers", "operation", "short divisor", "lanes"]
        + ["short column"] * PLACES
        + ["zip", "accumulators", "add", "absolute", "complement"]
        + ["multiply"] * PLACES
        + ["align"]
        + ["divide"] * (PLACES + FRACTION_PLACES)
        + ["remainder", "restore quotient"]
    )
    bundle(linker, "calculate", pipeline, 16)
    printer(linker)
