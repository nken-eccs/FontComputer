"""A short rolling paper tape. Copy real operand cells before the next
arithmetic operation consumes them. No expression is evaluated a second time.
"""

from arithmetic import (
    DIGIT,
    FRACTION_PLACES,
    PLACES,
    SIGN,
    close_paren,
    digit_bank,
    minus,
    neg,
    open_paren,
    over,
    plus,
    pos,
    power,
    ready,
    root,
    sign,
    span,
    start,
    times,
)
from machine import BUS, Code, packet_step, row_step, run
from tables import ctx

COLD, BLANK, HEAD, TAIL, SKIP, VALID = range(14200, 14206)
HOT, SHOT = 14280, 14284
ZERO = 14210
TEMP = 14240
COPY_SIGN, COPY_DIGIT = 14300, 14302
SPACE = 14312
SHOW = 14340
HIST = 14400
ROWS = 4
WIDTH = 30
BIG = 11
ALPHABET = "0123456789.+-*/^()~"
ALPHABET_SIZE = len(ALPHABET)
STRIDE = ALPHABET_SIZE + 2
OPEN, CLOSE = HIST + ALPHABET_SIZE, HIST + ALPHABET_SIZE + 1


def states(row):
    return range(HIST + row * STRIDE, HIST + (row + 1) * STRIDE)


def capture(linker):
    """Read the live expression between consecutive arithmetic reductions."""
    # Group deletion, unary signs and idle cycles aren't new calculation
    # steps. A binary/sqrt dispatch arms the next row on this same tape.
    ops = {
        plus: "+",
        minus: "-",
        times: "*",
        over: "/",
        power: "^",
        open_paren: "(",
        close_paren: ")",
        pos: "+",
        neg: "-",
        root: "~",
    }
    ops.update({ready + i: c for i, c in enumerate("+-*/^+-~")})
    operands = [*sign, *digit_bank, *ops]
    code = Code()
    code.label("next arithmetic operation")
    code.fan(
        {
            **{v: v for v in [*operands, start]},
            COLD: HOT,
            **{HOT + j: SHOT + j for j in range(4)},
        },
        [*span(ready, 5), ready + 7],
    )
    # Pack runs of leading and trailing zeros temporarily. Their true
    # lengths travel on the tape and are restored before any ALU access.
    runs = {}
    for s in sign:
        for k in range(5, 0, -1):
            runs[ZERO + len(runs)] = [s] + [DIGIT] * k
    for k in range(4, 1, -1):
        runs[ZERO + len(runs)] = [DIGIT] * k
    for v, seq in runs.items():
        code.key(seq, v)
    run(linker, "paper pulse", code)

    code = Code()
    capacity = 60
    src = [*operands, *runs]
    code.guard([], {SHOT + j: HOT + j for j in range(4)}, [start] + [src] * (capacity + 1))
    for j in range(4):
        code.put(SHOT + j, [HEAD] + [BLANK] * capacity + [TAIL, HOT + min(j + 1, 3)])
    run(linker, "paper margin", code)
    # The gap and the live expression have the same stride. Neither the
    # second computer nor an earlier row may be used for an overrun.
    code = Code()
    code.label("limit to this expression")
    code.guard(
        [],
        {BLANK: VALID},
        [[*src, BLANK, TAIL, *span(HOT, 4), start, BUS + 3, BUS + 4]] * (capacity + 2) + [src],
    )
    code.change({BLANK: SPACE})
    run(linker, "paper span", code)

    code = Code()
    code.label("read operand")
    base = {
        SIGN: COPY_SIGN,
        SIGN + 1: COPY_SIGN + 1,
        **{DIGIT + i: COPY_DIGIT + i for i in range(10)},
        **{v: SHOW + ALPHABET.index(c) for v, c in ops.items()},
    }
    for g, seq in runs.items():
        base[g] = code.put(TEMP + g - ZERO, [base[v] for v in seq])
        code.put(g, seq)
    read = Code()
    read.label("read operand")
    for g in src:
        read.guard([], {VALID: base[g]}, [range(65534)] * (capacity + 2) + [g])
    fetch = row_step(linker, "read operand", read)
    end = Code()
    end.put(HEAD, [HEAD])
    packet_step(
        linker,
        "paper scan",
        [HEAD] + [[SPACE, VALID]] * capacity,
        fetch(range(1, capacity + 1)),
        end,
        [0],
    )
    # All lookup and load operations are identities on SPACE. Test the
    # suffix before skipping it and keep the head action in both cases.
    # The full packet still handles any longer or noncontiguous run.
    prefix = 16
    mask = [HEAD] + [[SPACE, VALID]] * prefix + [SPACE] * (capacity - prefix)
    consume = [(0, linker.first["paper scan/sequence index 0"])]
    short = ctx(mask, fetch(range(1, prefix + 1)) + consume)
    linker.ops["paper scan/packet"][1].insert(0, short)
    code.put(SPACE, [])
    run(linker, "paper copy", code)

    code = Code()
    code.label("decimal places")
    # Keep parentheses around a negative power base. A prefix minus
    # that hasn't been applied yet is a different token on the live tape.
    for j in range(PLACES):
        code.guard(
            [span(COPY_DIGIT)] * j + [span(COPY_SIGN, 2)],
            {
                COPY_DIGIT + i: TEMP + 10 * (j >= PLACES - FRACTION_PLACES) + i + 20
                for i in range(10)
            },
            [],
        )
    run(linker, "paper places", code)
    # The decimal point is inserted only if at least one fractional
    # digit survives. Keep all four places in the paper record.
    code = Code()
    whole = TEMP + 20
    frac = TEMP + 30
    code.guard([span(whole, 20)] * PLACES + [COPY_SIGN + 1], {SHOW + 15: 14386}, [])
    code.guard([], {COPY_SIGN + 1: 14385}, [range(65534)] * PLACES + [BUS + 3])
    code.put(14385, [SHOW + 16, SHOW + 12])
    code.put(14386, [SHOW + 17, SHOW + 15])
    for j in range(5):
        code.guard([whole] * j + [span(COPY_SIGN, 2)], {whole: SPACE}, [])
    stop = [TAIL, *span(SHOW, ALPHABET_SIZE), BUS + 3]
    code.guard([], {frac: SPACE}, [[*stop, BUS + 3 + 7]])
    code.guard(
        [],
        {COPY_SIGN + 1: SPACE},
        [[BUS + 3 + j] for j in (2, 3, 4, 5, 6)] + [whole] + [BUS + 3 + 7] * 4,
    )
    code.change({COPY_SIGN: SPACE, COPY_SIGN + 1: SHOW + ALPHABET.index("-")})
    code.put(SPACE, [])
    run(linker, "paper trim", code)

    code = Code()
    for i in range(10):
        code.guard([span(whole)], {frac + i: code.put(SPACE + i, [SHOW + 10, SHOW + i])}, [])
    code.change(
        {**{whole + i: SHOW + i for i in range(10)}, **{frac + i: SHOW + i for i in range(10)}}
    )
    run(linker, "paper point", code)

    code = Code()
    # Drop overlong intermediate strings as a whole, never a partial equation.
    code.guard([], {HEAD: SKIP}, [span(SHOW, ALPHABET_SIZE)] * (WIDTH + 1))
    code.guard([span(SHOW, ALPHABET_SIZE)] * (WIDTH + 1), {TAIL: SKIP + 2}, [])
    run(linker, "paper bounds", code)

    code = Code()
    # Slip an older row one line up only in a window receiving a new one.
    code.fan(
        {
            v: (v + STRIDE if row + 1 < ROWS else SPACE)
            for row in range(ROWS)
            for v in states(row)
        },
        [HEAD],
    )
    code.fan({v: SPACE for v in [SKIP, *span(SHOW, ALPHABET_SIZE)]}, [SKIP + 2])
    code.put(SKIP + 2, [])
    code.put(SPACE, [])
    run(linker, "paper scroll", code)

    code = Code()
    code.change({HEAD: OPEN, TAIL: CLOSE, **{SHOW + i: HIST + i for i in range(ALPHABET_SIZE)}})
    run(linker, "paper file", code)
    return [
        "paper " + x
        for x in (
            "pulse",
            "margin",
            "span",
            "scan",
            "copy",
            "places",
            "trim",
            "point",
            "bounds",
            "scroll",
            "file",
        )
    ]


# Intermediate data and outlines share the finite GID space. Print these
# only in the final numeral pass, behind a non-register answer.
BOOK = 5095


def bank(*intervals):
    return tuple(gid for first, stop in intervals for gid in range(first, stop))


PAPER = bank(
    (9200, 12800),
    (13160, 15000),
    (17850, 18600),
    (18900, 19000),
    (19618, 19800),
    (20016, 20100),
    (20610, 21000),
    (21132, 21200),
    (21332, 22000),
    (22332, 22400),
    (22532, 22600),
    (22900, 23000),
    (2140, 2349),
    (2550, 3000),
    (3010, 3100),
    (4240, 4700),
    (5101, 5150),
    (5180, 5260),
    (5404, 5500),
    (5630, 5700),
    (8653, 8700),
    (8858, 9000),
)
NUMBERS = bank((110, 430), (530, 699), (710, 900))


def trace(screen, row, width, col, c):
    return PAPER[
        ((screen * ROWS + row) * (WIDTH + BIG) + (0 if width == BIG else BIG) + col)
        * ALPHABET_SIZE
        + ALPHABET.index(c)
    ]


def equals(screen, row):
    return 5167 + screen * ROWS + row


def total(screen, width, col, c):
    from glyphs import DIGITS

    return NUMBERS[(screen * 16 + (0 if width == 6 else 6) + col) * 12 + DIGITS.index(c)]


REQUEST = 14490
FINAL = 14501
ENDSTEP = 9130
LETTER = 14540
STAMP = 14570


def seal(screen, wide):
    return FINAL + 2 * screen + int(wide)


def edge(screen, row, wide):
    return ENDSTEP + 2 * (screen * ROWS + row) + int(wide)


def linechar(screen, row, wide, k):
    return 9600 + ((screen * ROWS + row) * 2 + wide) * ALPHABET_SIZE + k


def header(screen, row):
    return STAMP + screen * ROWS + row


def prepare(linker):
    """Discard incomplete rows and lay out the last four steps of a valid expression."""
    from arithmetic import out
    from glyphs import ACTIVE, ANSWER, END_CAP

    code = Code()
    code.label("only a completed calculation can release the paper")
    code.guard([CLOSE], {HOT + j: REQUEST + int(j <= 2) for j in range(4)}, [span(out, 12)])
    for i in range(1, 11):
        code.guard(
            [span(out, 12)] * i + [span(HOT, 4), CLOSE],
            {
                (12700 if i > 6 else END_CAP) + screen: seal(screen, i > 6)
                for screen in range(3)
            },
            [],
        )
    code.put(COLD, [])
    for g in span(HOT, 4):
        code.put(g, [])
    run(linker, "paper accept", code)

    code = Code()
    code.label("center one or two intermediate expressions")
    code.fan({v: v + STRIDE for row in range(2) for v in states(row)}, [REQUEST + 1])
    code.change({REQUEST + 1: REQUEST})
    run(linker, "paper center", code)

    code = Code()
    code.label("line width")
    for row in range(ROWS):
        code.guard(
            [span(HIST + row * STRIDE, ALPHABET_SIZE)] * (BIG + 1),
            {CLOSE + row * STRIDE: 14600 + row},
            [],
        )
    run(linker, "paper widths", code)

    code = Code()
    code.label("associate the steps with their window")
    for screen in range(3):
        m = {v: v for v in span(out, 12)}
        m[REQUEST] = SPACE
        for row in range(ROWS):
            m[OPEN + row * STRIDE] = header(screen, row)
            m[CLOSE + row * STRIDE] = edge(screen, row, False)
            m[14600 + row] = edge(screen, row, True)
            for i in range(ALPHABET_SIZE):
                m[HIST + row * STRIDE + i] = LETTER + i
        code.fan(m, [seal(screen, False), seal(screen, True)])
    for g in [SPACE, *span(HIST, ROWS * STRIDE), *span(14600, ROWS)]:
        code.put(g, [])
    run(linker, "paper release", code)

    code = Code()
    code.label("keep input, replace calculator frame")
    lettering = [
        *range(1000, 4240),
        *range(5700, 8550),
        *range(15000, 17850),
        *range(23000, 27285),
    ]
    for j in range(1, 31):
        code.guard(
            [],
            {ACTIVE + 2 * screen: BOOK + screen for screen in range(3)},
            [lettering] * j + [span(ANSWER, 3), span(STAMP, ROWS * 3)],
        )
    run(linker, "paper frame", code)

    code = Code()
    code.label("choose character set for each line")
    for screen in range(3):
        for row in range(ROWS):
            for wide in range(2):
                code.fan(
                    {LETTER + k: linechar(screen, row, wide, k) for k in range(ALPHABET_SIZE)},
                    [edge(screen, row, wide)],
                )
    run(linker, "paper alphabet", code)
    return [
        "paper accept",
        "paper center",
        "paper widths",
        "paper release",
        "paper frame",
        "paper alphabet",
    ]


def typeset(code):
    """Map the right-aligned columns to visible glyph IDs in one of three windows."""
    from arithmetic import out
    from glyphs import DIGITS

    code.label("calculator paper")
    code.change(
        {header(screen, row): equals(screen, row) for screen in range(3) for row in range(ROWS)}
    )
    for screen in range(3):
        for size in (6, 10):
            for i in range(size):
                code.guard(
                    [],
                    {
                        out + k: total(screen, size, size - 1 - i, c)
                        for k, c in enumerate(DIGITS)
                    },
                    [range(BUS, 65534)] * i + [seal(screen, size == 10)],
                )
    # Use a single position rule per column, shared by all windows.
    for width in (BIG, WIDTH):
        wide = width == WIDTH
        ends = [edge(screen, row, wide) for screen in range(3) for row in range(ROWS)]
        for i in range(width):
            code.guard(
                [],
                {
                    linechar(screen, row, wide, k): trace(screen, row, width, width - 1 - i, c)
                    for screen in range(3)
                    for row in range(ROWS)
                    for k, c in enumerate(ALPHABET)
                },
                [range(BUS, 65534)] * i + [ends],
            )
        for g in ends:
            code.put(g, [])
