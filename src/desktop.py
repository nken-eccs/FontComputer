"""Turn one line of text into two independent streams of desktop instructions.

Start at assemble(). The menu selects a font for the inner document, ingress()
keeps a copy of each expression for its label, and install() defines the order
of the shared calculator and plotter instructions.
"""

import math
from itertools import product

import glyphs
import machine
import plot as numbers
from arithmetic import calculator
from boot import CPU, RAM, RESERVED
from machine import Code, run
from tables import Linker, ctx, ligatures, multiple, rev, single


def menu(linker):
    """Send the inner document to its own program counter only after a font selection."""
    # Process the font selector before native Main sees input.
    op = linker.op
    # Reserve the semicolon only after an actual boot. Ordinary text
    # such as a line of source code must not open a window by itself.
    sep = 5290
    op(
        "open document",
        8,
        [
            rev([glyphs.ascii_gids] * n + [102, 101, 101, 100], {glyphs.letter(";"): sep}, [])
            for n in range(glyphs.MAXLEN + 6)
        ],
    )

    def k(text):
        return tuple(sep if c == ";" else glyphs.letter(c) for c in text)

    command = {k(";"): glyphs.EDITOR, k(";@"): glyphs.MENU}
    for j, name in enumerate(("Geneva", "Monaco", "FontComputer")):
        for word in (name, name.lower(), name.upper()):
            for n in range(1, len(word) + 1):
                stem = k(";@" + word[:n])
                command[stem] = glyphs.MENU + 1 + j
                if n in (1, len(word)):
                    command[stem + k(":")] = glyphs.EDITOR + j

    linker.lig("Font menu", command)
    # Only the selected face passes original characters to the virtual port.
    wire = linker.op(
        "wire",
        1,
        single({v: glyphs.raw(chr(i + 32)) for i, v in enumerate(glyphs.ascii_gids)}),
        False,
    )
    tail = linker.op(
        "trailer",
        2,
        multiple(
            {
                v: [glyphs.raw(chr(i + 32)), glyphs.STOP, machine.PC - 1]
                for i, v in enumerate(glyphs.ascii_gids)
            }
        ),
        False,
    )
    lock = linker.op("select port", 1, single({glyphs.EDITOR + 2: glyphs.START + 2}), False)
    op(
        "isolate",
        5,
        [
            ctx(
                [glyphs.EDITOR + 2] + [glyphs.ascii_gids] * n,
                [(0, lock)] + [(j, wire) for j in range(1, n)] + [(n, tail)],
            )
            for n in range(43, 3, -1)
        ],
    )
    linker.core("physical Main", RESERVED)
    # Unselected faces must show the literal letters BOOT.
    src = [*glyphs.ascii_gids, 3001]
    styles = range(glyphs.EDITOR, glyphs.EDITOR + 3)
    op(
        "verbatim",
        8,
        [rev([src] * n + [styles], {3001: glyphs.letter("T")}, []) for n in range(16)],
    )
    # Use real relative advances to set editor copy, then an end caret.
    actions = []
    for j in range(3):
        normal = op(
            f"face{j}",
            1,
            single({glyphs.letter(chr(i)): glyphs.edit(j, chr(i)) for i in glyphs.chars}),
            False,
        )
        final = op(
            f"last face{j}",
            2,
            multiple(
                {
                    glyphs.letter(chr(i)): [glyphs.edit(j, chr(i)), glyphs.E_END]
                    for i in glyphs.chars
                }
            ),
            False,
        )
        mark = op(f"select{j}", 1, single({glyphs.EDITOR + j: glyphs.EDITOR + 3 + j}), False)
        for n in range(16, 0, -1):
            actions.append(
                ctx(
                    [glyphs.EDITOR + j] + [glyphs.ascii_gids] * n,
                    [(0, mark)] + [(i, normal) for i in range(1, n)] + [(n, final)],
                )
            )
    op("set document", 5, actions)
    op(
        "caret",
        8,
        [
            rev(
                [range(glyphs.E_CHAR, glyphs.E_CHAR + 285)] * n
                + [range(glyphs.EDITOR + 3, glyphs.EDITOR + 6)],
                {glyphs.E_END: glyphs.E_CARET + n},
                [],
            )
            for n in range(1, 17)
        ],
    )


def assemble():
    """Combine the boot machine and both desktop windows in one GSUB table."""
    c = CPU()
    linker = Linker(c.emit(), RAM)
    op = linker.op
    linker.cpu = c
    menu(linker)
    # Retain the isolated BOOTBOOTBOOT experiment. Normal desktop commands
    # and the selected inner document use the same tape instruction set.
    both = [
        *range(glyphs.EDITOR, glyphs.EDITOR + 6),
        *range(glyphs.MENU, glyphs.MENU + 4),
        glyphs.START + 2,
    ]
    op(
        "window mode",
        8,
        [rev([], {3001: 5280}, [glyphs.ascii_gids] * n + [both]) for n in range(36)],
    )
    op("standalone", 8, [rev([], {3001: 5281, 3002: 5282}, [glyphs.ascii_gids])])
    pair = (3, 4, 1, 100, 101, 101, 102, 3, RESERVED + 1, 101, 101, 102, 100, 101, 101)
    linker.lig(
        "bind host",
        {(100, 101, 101, 5280): 5301, (100, 101, 101, 5281): 5300, pair + (5282,): 5302},
    )
    front = op(
        "front",
        2,
        multiple(
            {
                5300 + i: [
                    *([glyphs.HOME + 2] if i == 2 else []),
                    glyphs.START + i,
                    *glyphs.spell("BOOT"),
                ]
                for i in range(3)
            }
        ),
        False,
    )
    end = op(
        "host trailer",
        2,
        multiple(
            {
                v: [glyphs.raw(chr(i + 32)), glyphs.STOP, machine.HOST]
                for i, v in enumerate(glyphs.ascii_gids)
            }
        ),
        False,
    )
    actions = []
    for n in range(39, 0, -1):
        actions.append(
            ctx(
                [range(5300, 5303)] + [glyphs.ascii_gids] * n,
                [(j, linker.first["wire"]) for j in range(1, n)] + [(n, end), (0, front)],
            )
        )
    op("host packet", 5, actions)
    op(
        "empty host",
        2,
        multiple({5301: [glyphs.START + 1, *glyphs.spell("BOOT"), glyphs.STOP, machine.HOST]}),
    )
    install(linker)
    # The independent double/triple BOOT experiment leaves an internal
    # reference to Read on the tape. Restore the historical display ID
    # only there, after all program execution has finished.
    op("local boot ID", 8, rev([3, 102, 101, 101, 100, 1, 4, 3],
                              {RESERVED + 1: 1}, [[101], [101], [102]]))
    return linker


caption_cells = list(glyphs.block(glyphs.LEFT + 32, 95))
expression_cells = list(glyphs.block(glyphs.RIGHT + 32, 95))


def ingress(linker):
    """Separate each caption from the copy consumed by the evaluator."""
    code = Code()
    code.label("boot")
    for screen in range(3):
        code.key((glyphs.START + screen, *glyphs.spell("BOOT")), 9000 + screen)
    run(linker, "entry", code)

    code = Code()
    code.label("literal text")
    for j in range(44):
        before = [glyphs.RAWSET] * j + [glyphs.START + 2]
        code.guard(
            before, {glyphs.raw(chr(i)): glyphs.edit(2, chr(i)) for i in glyphs.chars}, []
        )
        code.guard(before, {glyphs.STOP: glyphs.E_CARET + min(j, 16)}, [])
    code.change({glyphs.START + 2: glyphs.EDITOR + 5})
    run(linker, "literal", code)

    code = Code()
    code.label("choose")
    for screen in range(3):
        for letters in product(*[(x, x.lower()) for x in "PLOT"]):
            cmd = (9000 + screen, *glyphs.spell("".join(letters)))
            code.key(cmd, 9011 + screen * 2)
            code.key(cmd + (glyphs.raw(" "),), 9011 + screen * 2)
    run(linker, "select", code)

    code = Code()
    code.label("default")
    code.change({9000 + screen: 9010 + 2 * screen for screen in range(3)})
    # An empty window is already a complete result. When the normal
    # continuation would send an empty line through the evaluator,
    # retire its issue and continuation glyphs with the window header.
    # Preserve any alternate continuation stored in the shared program.
    window = len(linker.regions)
    for k in range(6):
        empty = (9010 + k, glyphs.STOP)
        for bank in (machine.PENDING, machine.VP):
            code.key((*empty, machine.SELECT + window, bank + window + 1), glyphs.HOME + k)
        code.key(empty, glyphs.HOME + k)
    run(linker, "window", code)

    code = Code()
    code.label("size")
    for k in range(6):
        code.guard([], {9010 + k: 700}, [list(glyphs.block(9100, 95))] * (glyphs.MAXLEN + 1))
        code.guard(
            [], {9010 + k: 9020 + k}, [list(glyphs.block(9100, 95))] * (glyphs.SHORT + 1)
        )
        code.guard([], {9010 + k: 9026 + k}, [list(glyphs.block(9100, 95))])
    for k in range(12):
        # Emit a header for each of the two fields.
        code.put(9020 + k, [9050 + k, 9070 + k % 6])
    code.fan({x: 9100 + j for j, x in enumerate(glyphs.RAWSET)}, [glyphs.STOP])
    for j in range(95):
        code.put(9100 + j, [caption_cells[j], expression_cells[j]])
    code.exchange([*expression_cells, *glyphs.block(9070, 6)], caption_cells)
    run(linker, "duplicate", code)

    code = Code()
    code.label("echo")
    for screen in range(3):
        for sz in range(2):
            for j in range(glyphs.SHORT if sz else glyphs.MAXLEN):
                code.guard(
                    [caption_cells] * j
                    + [[9050 + 6 * sz + 2 * screen, 9051 + 6 * sz + 2 * screen]],
                    {glyphs.LEFT + i: glyphs.ink(screen, sz, j, chr(i)) for i in glyphs.chars},
                    [],
                )
    for mode in range(2):
        for j in range(glyphs.MAXLEN):
            code.guard(
                [expression_cells] * j + [[9070 + mode + 2 * screen for screen in range(3)]],
                {
                    glyphs.RIGHT + i: (
                        glyphs.TOKEN + ord(chr(i).upper())
                        if mode
                        else 9200 + ord(chr(i).upper())
                    )
                    for i in glyphs.chars
                },
                [],
            )
    for k in range(6):
        for j in range(1, glyphs.MAXLEN + 1):
            code.guard([expression_cells] * j + [9070 + k], {glyphs.STOP: 9080 + k}, [])
        code.put(
            9070 + k,
            [glyphs.MARGIN + k // 2, glyphs.BEGIN] if k % 2 else [glyphs.ANSWER + k // 2, 9400],
        )
        code.put(9080 + k, [glyphs.END if k % 2 else 9401, glyphs.END_CAP + k // 2])
    code.change({9050 + k: glyphs.ACTIVE + k % 6 for k in range(12)})
    run(linker, "echo", code)


def install(linker):
    """Program order determines which instruction runs at each clock tick."""
    ingress(linker)
    calculator(linker)
    replicate(linker)
    evaluate(linker)
    draw(linker)
    regs = [
        *range(8700, 8927),
        *range(9000, 15000),
        *range(18000, 18127),
        *range(18300, 18427),
        *range(18127, 18288),
        *range(18427, 18588),
        *range(18600, 18900),
        *range(19000, 19618),
        *range(20100, 20610),
        *range(21000, 21132),
        *range(21200, 21332),
        *range(22000, 22332),
        *range(22400, 22532),
        *range(22600, 22732),
        *range(5020, 5053),
    ]
    machine.clock(linker, regs)


def replicate(linker):
    """Double the expression seven times to get one copy for each of 128 samples."""
    fn = {name: glyphs.TOKEN + 130 + i for i, name in enumerate(glyphs.FUNCTIONS)}
    code = Code()
    code.label("keywords")
    # Carry a function and its opening parenthesis together while
    # doubling. The ungrouped form remains available during typing.
    grouped = {glyphs.TOKEN + 151 + i: name
               for i, name in enumerate(("SIN", "COS", "TAN"))}
    for v, name in grouped.items():
        code.key(glyphs.token(name + "("), v)
    for name, v in fn.items():
        code.key(glyphs.token(name), v)
    code.key(glyphs.token("PI"), glyphs.TOKEN + 127)
    code.key((glyphs.BEGIN, *glyphs.token("Y=")), glyphs.BEGIN)
    code.key(glyphs.token("**"), glyphs.token("^")[0])

    # The adjacent exchanges in each doubling round cost quadratically
    # in expression width. Carry [operator tag, X] for the three tokens
    # [X, operator, X]. The two Xs always acquire the same sample index.
    # Restore all three tokens before precedence or arithmetic is applied.
    first_tag = 130 + len(glyphs.FUNCTIONS)
    tags = {op: first_tag + i for i, op in enumerate(glyphs.OPS)}
    assert max(tags.values()) < min(grouped) - glyphs.TOKEN
    assert max(grouped) < glyphs.X
    for op, tag in tags.items():
        code.key(glyphs.token("X" + op + "X"), 20120 + tag)
    code.key(glyphs.token("X**X"), 20120 + tags["^"])
    run(linker, "words", code)
    # A counter resides immediately after the expression. The continuation
    # word chooses whether the next clock will fork the sequence again.
    ticker = 20110
    code = Code()
    code.label("begin vector")
    code.change({glyphs.token("X")[0]: glyphs.X, glyphs.END: 20109})
    code.put(20109, [glyphs.END, ticker + 7])
    for tag in tags.values():
        code.put(20120 + tag, [glyphs.TOKEN + tag, glyphs.X])
    run(linker, "vector", code)
    ordinary = {ord(chr(i).upper()) for i in glyphs.chars} | set(
        range(127, 130 + len(glyphs.FUNCTIONS))
    )
    ordinary.update(tags.values())
    ordinary.update(g - glyphs.TOKEN for g in grouped)
    fst = sorted(ordinary | set(range(160, 160 + glyphs.COLUMNS, 2)) - {128})
    snd = sorted(ordinary | set(range(161, 160 + glyphs.COLUMNS, 2)) - {129})
    caption_cells = [glyphs.LEFT + i for i in fst]
    expression_cells = [glyphs.RIGHT + i for i in snd]
    to_plain = {
        g: glyphs.TOKEN + (g - glyphs.LEFT if g < glyphs.RIGHT else g - glyphs.RIGHT)
        for g in caption_cells + expression_cells
    }
    code = Code()
    code.label("repeat")
    code.change({ticker + i: ticker + i - 1 for i in range(1, 8)})
    clone = {glyphs.TOKEN + i: [glyphs.LEFT + i, glyphs.RIGHT + i] for i in ordinary}
    clone[glyphs.BEGIN] = [glyphs.BEGIN, glyphs.RIGHT + 128]
    clone[glyphs.END] = [glyphs.LEFT + 129, glyphs.END]
    for j in range(glyphs.COLUMNS // 2):
        clone[glyphs.X + j] = [glyphs.LEFT + 160 + 2 * j, glyphs.RIGHT + 161 + 2 * j]
    enc = {k: 20200 + i for i, k in enumerate(clone)}
    src = {**enc, **{g: enc[t] for g, t in to_plain.items() if t in enc}}
    code.label("duplicate column")
    code.fan(src, glyphs.block(ticker + 1, 7))
    for k, v in clone.items():
        code.put(enc[k], v)

    # A sample boundary prevents exchanges across columns. Within one
    # column, X from the odd copy can only cross the corresponding even
    # X. Omitting the other combinations leaves space for the new tags.
    n = glyphs.COLUMNS // 2
    code.exchange(expression_cells[:-n], caption_cells)
    for j, var in enumerate(expression_cells[-n:]):
        code.exchange([var], [*caption_cells[:-n], caption_cells[-n + j]])
    run(linker, "copy", code, 8)

    code = Code()
    code.label("complete vector")
    code.change(to_plain)
    code.put(ticker, [])
    for g, name in grouped.items():
        code.put(g, [fn[name], *glyphs.token("(")])

    # Use the existing two join stages to form and expand a temporary
    # pair index. Neither stage stores any arithmetic result.
    rows = []
    for op, tag in tags.items():
        for j in range(glyphs.COLUMNS):
            var = glyphs.X + j
            out = machine.BUS + 3 + len(rows)
            code.put(out, [var, *glyphs.token(op), var])
            rows.append(((glyphs.TOKEN + tag, var), out))
    run(linker, "join", code)
    linker.ops["join/sequence index 0"] = (4, list(ligatures(rows)))


def evaluate(linker):
    """Resolve numeric literals and arithmetic across all the plot samples."""
    whole, decimal, part = 10400, 10600, 11800
    pi = glyphs.TOKEN + 127
    fn = [glyphs.TOKEN + 130 + i for i in range(len(glyphs.FUNCTIONS))]
    code = Code()
    code.label("literals")
    for places in range(1, 4):
        for i in range(10**places):
            digits = str(i).zfill(places)
            if places > 1:
                code.key(glyphs.token(digits), whole + min(i, 129))
            code.key(glyphs.token("." + digits), decimal + i * 10 ** (3 - places))
    run(linker, "literals", code)

    code = Code()
    code.label("ones")
    code.change({glyphs.TOKEN + 48 + i: whole + i for i in range(10)})
    run(linker, "ones", code)

    code = Code()
    code.label("decimal point")
    code.guard([], {whole + i: part + i for i in range(130)}, [glyphs.block(decimal, 1000)])
    code.block(
        glyphs.block(part, 130),
        glyphs.block(decimal, 1000),
        lambda i, j: glyphs.value((i * 1000 + j) / 1000),
    )
    run(linker, "fraction", code)

    code = Code()
    code.label("numbers")
    code.change(
        {
            **{whole + i: glyphs.value(i) for i in range(130)},
            **{decimal + j: glyphs.value(j / 1000) for j in range(1000)},
        }
    )
    run(linker, "numbers", code)
    lp, rp = glyphs.token("()")
    plus, minus, mul, div, power = glyphs.token(glyphs.OPS)
    pos, neg = 19610, 19611
    variables = [pi, *glyphs.token("E"), *glyphs.block(glyphs.X, glyphs.COLUMNS)]
    implicit = [*variables, lp, *fn]
    code = Code()
    code.label("implicit multiplication")
    code.guard(
        [[*glyphs.NUMBERS, *variables, rp]],
        {v: code.put(10400 + j, [mul, v]) for j, v in enumerate(implicit)},
        [],
    )
    run(linker, "implicit", code)

    code = Code()
    code.label("sign")
    code.guard([[glyphs.BEGIN, lp, *glyphs.token(glyphs.OPS)]], {minus: neg, plus: pos}, [])
    code.label("substitute X")
    code.change(
        {
            pi: glyphs.value(math.pi),
            glyphs.token("E")[0]: glyphs.value(math.e),
            **{
                glyphs.X + j: glyphs.value((j - glyphs.COLUMNS // 2) / 16)
                for j in range(glyphs.COLUMNS)
            },
        }
    )
    run(linker, "load", code)
    func = 11200
    row = 12000
    code = Code()
    code.label("functions")
    # Only consume a function when its operand is already reduced.
    for j, t in enumerate(fn):
        code.guard([], {t: func + j}, [lp, glyphs.NUMBERS, rp])
    for i in range(numbers.N):
        code.key((lp, glyphs.VALUE + i, rp), glyphs.VALUE + i)
    # Collapse completed samples immediately. Further rounds operate on
    # unresolved expressions only. Keep the final ordinate pass for samples
    # which complete on the last arithmetic round.
    for i in range(numbers.N):
        code.key(
            (glyphs.BEGIN, glyphs.VALUE + i, glyphs.END), glyphs.DOT + numbers.yrow(i) + 65
        )
    low = [plus, minus]
    mid = [mul, div]
    heads = [glyphs.BEGIN, lp]
    tails = [glyphs.END, rp]
    code.label("precedence")
    code.guard(
        [glyphs.NUMBERS], {power: glyphs.OPERATOR + 4}, [glyphs.NUMBERS, tails + low + mid]
    )
    code.guard(
        [],
        {neg: glyphs.OPERATOR + 5, pos: glyphs.OPERATOR + 6},
        [glyphs.NUMBERS, tails + low + mid],
    )
    code.guard(
        [glyphs.NUMBERS, heads + low],
        {mul: glyphs.OPERATOR + 2, div: glyphs.OPERATOR + 3},
        [glyphs.NUMBERS, tails + low + mid],
    )
    code.guard(
        [glyphs.NUMBERS, heads],
        {plus: glyphs.OPERATOR, minus: glyphs.OPERATOR + 1},
        [glyphs.NUMBERS, tails + low],
    )
    code.label("operands")
    for i in range(numbers.N):
        for j in range(len(glyphs.OPS)):
            code.key((glyphs.VALUE + i, glyphs.OPERATOR + j), row + j * numbers.N + i)
    code.block(
        glyphs.block(func, len(fn)),
        glyphs.NUMBERS,
        lambda i, j: glyphs.VALUE + numbers.unary(glyphs.FUNCTIONS[i], j),
    )
    code.block(
        glyphs.block(glyphs.OPERATOR + 5, 2),
        glyphs.NUMBERS,
        lambda i, j: glyphs.VALUE + (j if i else numbers.unary("NEG", j)),
    )
    code.block(
        glyphs.block(row, len(glyphs.OPS) * numbers.N),
        glyphs.NUMBERS,
        lambda i, j: (
            glyphs.VALUE + numbers.binary(glyphs.OPS[i // numbers.N], i % numbers.N, j)
        ),
    )
    run(linker, "evaluate", code, glyphs.MAXLEN + 1)


def draw(linker):
    """Quantize Y, then join consecutive samples into 127 visible segments."""
    code = Code()
    code.label("ordinate")
    for i in range(numbers.N):
        code.key(
            (glyphs.BEGIN, glyphs.VALUE + i, glyphs.END), glyphs.DOT + numbers.yrow(i) + 65
        )
    run(linker, "ordinate", code)

    code = Code()
    code.label("resize")
    code.fan(
        {glyphs.DOT + i: glyphs.SMALL_DOT + i for i in range(glyphs.HEIGHT_COUNT)},
        [glyphs.END_CAP + 1, glyphs.END_CAP + 2],
    )
    run(linker, "scale", code)

    code = Code()
    code.label("layout")
    points = [
        *glyphs.block(glyphs.DOT, glyphs.HEIGHT_COUNT),
        *glyphs.block(glyphs.SMALL_DOT, glyphs.HEIGHT_COUNT),
    ]
    code.guard(
        [], {glyphs.MARGIN + screen: glyphs.LEAD + screen for screen in range(3)}, [points]
    )
    code.guard(
        [points], {glyphs.END_CAP + screen: glyphs.FULL + screen for screen in range(3)}, []
    )
    for i in range(glyphs.HEIGHT_COUNT):
        code.put(glyphs.DOT + i, [glyphs.SECOND + i, glyphs.FIRST + i])
        code.put(glyphs.SMALL_DOT + i, [glyphs.MINI_SECOND + i, glyphs.MINI_FIRST + i])
    run(linker, "vertices", code)

    code = Code()
    code.label("line")
    code.block(
        glyphs.block(glyphs.FIRST, glyphs.HEIGHT_COUNT),
        glyphs.block(glyphs.SECOND, glyphs.HEIGHT_COUNT),
        lambda i, j: glyphs.SEG + i * glyphs.HEIGHT_COUNT + j,
    )
    code.block(
        glyphs.block(glyphs.MINI_FIRST, glyphs.HEIGHT_COUNT),
        glyphs.block(glyphs.MINI_SECOND, glyphs.HEIGHT_COUNT),
        lambda i, j: glyphs.MINI + i * glyphs.HEIGHT_COUNT + j,
    )
    run(linker, "segments", code)
