"""Layered TrueType outlines. All window geometry is stored inside the font."""

from math import hypot

from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.pens.ttGlyphPen import TTGlyphPen

import pixels
from glyphs import (
    ACTIVE,
    DIGITS,
    E_CARET,
    EDITOR,
    END_CAP,
    FULL,
    HEIGHT_COUNT,
    HOME,
    LEAD,
    MAXLEN,
    MENU,
    MINI,
    SEG,
    SHORT,
    digit,
    edit,
    ink,
    narrow,
)
from housing import COLORS, DARK, INK, SHELL, housing
from pixels import BASE, Art, W, layers, word
from windows import CY, END, LEFT, OX, OY, SCALE, application, editor, welcome

pixels.DARK = DARK


def stroke(u, v, screen):
    p = TTGlyphPen(None)
    if 66 in (u, v) or min(u, v) >= 65 or max(u, v) <= -65 or abs(u - v) > 90:
        return p.glyph()
    s = 1 if not screen else 0.5
    start = BASE - CY[screen] + s * min(64, max(-64, u))
    end = BASE - CY[screen] + s * min(64, max(-64, v))
    dx = 2 * s
    length = hypot(dx, end - start)
    radius = 1.18 if not screen else 0.8
    x = radius * dx / length
    y = radius * (end - start) / length
    p.moveTo((-y, start + x))
    p.lineTo((dx - y, end + x))
    p.qCurveTo((dx - y + x, end + x + y), (dx + x, end + y))
    p.qCurveTo((dx + y + x, end - x + y), (dx + y, end - x))
    p.lineTo((y, start - x))
    p.qCurveTo((y - x, start - x - y), (-x, start - y))
    p.qCurveTo((-x - y, start - y + x), (-y, start + x))
    p.closePath()
    return p.glyph(round=lambda v: v)


def text(c, px, py, sx, sy, bold=0):
    p = word(c, 0, 0)
    for j, (x, y) in enumerate(p.coordinates):
        p.coordinates[j] = (
            px + x * sx + (bold if j % 4 in (1, 2) else 0),
            BASE - py - (BASE - y) * sy,
        )
    return p


def draw_glyphs(builder, names, glyf, metrics):
    """Draw the desktop and assign its monochrome and color outlines to glyphs."""
    colr = {}
    counter = iter(range(27800, 29999))

    def install(gid, g, advance=0):
        name = names[gid]
        glyf[name] = g
        metrics[name] = (advance, 0)
        return name

    def mark(gid, g, w=0):
        name = install(gid, g, w)
        if g.numberOfContours:
            colr[name] = [(name, INK - 1)]
        return name

    def art(a):
        mono, parts = layers(a)
        tag = install(next(counter), mono)
        colr[tag] = [(install(next(counter), g), c - 1) for g, c in parts]
        return tag

    def composite(gid, items, width=0):
        p = TTGlyphPen(glyf)
        colors = []
        for item in items:
            p.addComponent(item, (1, 0, 0, 1, 0, 0))
            colors.extend(colr[item])
        name = install(gid, p.glyph(), width)
        colr[name] = colors
        return name

    def shrink(item, x, y, s):
        def one(key):
            p = TTGlyphPen(glyf)
            p.addComponent(key, (s, 0, 0, s, x, round(BASE - y - s * BASE)))
            return install(next(counter), p.glyph())

        small = one(item)
        colr[small] = [(one(k), index) for k, index in colr[item]]
        return small

    cabinet = art(housing())
    card = art(welcome())
    app = {(screen, m): art(application(screen, m)) for screen in range(3) for m in (0, 1)}
    doc = art(editor(child=True))
    mini = [doc, shrink(cabinet, OX, OY, SCALE)]
    childwelcome = shrink(card, OX, OY, SCALE)
    composite(3001, [cabinet, card], W)
    # Three consecutive boot commands still lead to the legacy VM calculator.
    empty = art(editor(2, True))
    nested = shrink(cabinet, 135, 61, 0.41)
    composite(
        3002,
        [cabinet, app[1, 0]]
        + [
            shrink(doc, 204, 0, 1),
            shrink(cabinet, 204 + OX, OY, SCALE),
            shrink(card, 204 + OX, OY, SCALE),
        ],
        W,
    )
    tiny = shrink(cabinet, 181, 92, 0.205)
    layers3 = [cabinet, card, nested, shrink(card, 135, 61, 0.41), tiny]
    composite(3003, layers3 + [shrink(card, 181, 92, 0.205)], W)
    composite(5403, layers3)
    for n, group in enumerate(
        ["0123456789", "*", "0123456789", "=", "0123456789", "0123456789"]
    ):
        for c in group:
            gid = 8768 + 16 * n + "0123456789*=".index(c)
            py = 110 if n < 4 else 126
            px = 198 + n * 12 if n < 4 else 208 + 16 * (n - 4)
            mark(
                gid,
                text(c, px, py, 1.6 if n < 4 else 2.65, 1.6 if n < 4 else 2.65),
                W if n == 5 else 0,
            )
    maths = {"*": "×", "/": "÷", "~": "√"}
    for screen in range(3):
        for m in [0, 1]:
            items = (mini if screen == 2 else [cabinet]) + [app[screen, m]]
            k = 2 * screen + m
            composite(HOME + k, mini + [childwelcome] if k == 4 else items, END[screen])
            composite(ACTIVE + k, items)
        metrics[names[LEAD + screen]] = (LEFT[screen], 0)
        metrics[names[END_CAP + screen]] = (END[screen], 0)
        metrics[names[FULL + screen]] = (
            END[screen] - LEFT[screen] - 127 * (1 if screen else 2),
            0,
        )
        for big in range(2):
            n = SHORT if big else MAXLEN
            x0 = (108, 60, 26)[screen]
            y0 = (86, 97, 112)[screen]
            dx = ((211, 120, 117) if big else (256, 131, 130))[screen] / n
            height = ((15, 10, 8) if big else (13, 9, 8))[screen]
            for j in range(n):
                for code in range(32, 127):
                    ch = chr(code)
                    mark(
                        ink(screen, big, j, ch),
                        text(
                            maths[ch] if ch in "*/" else ch,
                            x0 + j * dx,
                            y0,
                            0.156 * dx,
                            height / 7,
                        ),
                    )
        for col in range(10):
            for ch in DIGITS:
                px = (127, 75, 43)[screen] + col * (21, 11, 10)[screen]
                py = (144, 143, 146)[screen]
                sx = (3.45, 1.72, 1.53)[screen]
                mark(narrow(screen, col, ch), text(ch, px, py, sx, sx * 1.23))
        for col in range(6):
            for ch in DIGITS:
                px = (130, 74, 41)[screen] + col * (36, 18, 18)[screen]
                py = (139, 140, 143)[screen]
                scale = (5.5, 2.65, 2.65)[screen]
                mark(digit(screen, col, ch), text(ch, px, py, scale, scale))
    # The paper has fixed glyph positions, exactly as in the main calculator.
    # The alternate frame is chosen in the same pass as the real answers.
    from paper import ALPHABET, BIG, BOOK, ROWS, WIDTH, equals, total, trace
    from windows import paper_window

    used = set()

    def print_symbol(gid, c, x, y, sx, sy):
        assert (
            gid not in used
            and metrics[names[gid]][0] == 0
            and not glyf[names[gid]].numberOfContours
        ), gid
        used.add(gid)
        mark(gid, text(maths.get(c, c), x, y, sx, sy))

    for screen in range(3):
        composite(
            BOOK + screen, (mini if screen == 2 else [cabinet]) + [art(paper_window(screen))]
        )
        for r in range(ROWS):
            y = (177, 169, 155)[screen] - r * (22, 18, 10.5)[screen]
            large = (16, 12, 8)[screen]
            print_symbol(
                equals(screen, r),
                "=",
                (85, 62, 30)[screen],
                y,
                (2.1, 1.35, 1)[screen],
                large / 7,
            )
            for width in (BIG, WIDTH):
                advance = ((18, 9.3, 9.5) if width == BIG else (8.22, 3.78, 3.78))[screen]
                height = large if width == BIG else (13, 9, 8)[screen]
                for i in range(width):
                    x = (355, 189, 152)[screen] - advance * (width - i)
                    for c in ALPHABET:
                        print_symbol(
                            trace(screen, r, width, i, c),
                            c,
                            x,
                            y + (large - height) / 2,
                            advance * 0.15,
                            height / 7,
                        )
        for width in (6, 10):
            advance = ((34, 17, 17) if width == 6 else (21, 10.7, 10.4))[screen]
            height = ((33, 21, 15) if width == 6 else (25, 15, 12))[screen]
            for i in range(width):
                x = (355, 189, 152)[screen] - advance * (width - i)
                for c in DIGITS:
                    print_symbol(
                        total(screen, width, i, c),
                        c,
                        x,
                        (227, 210, 179)[screen] - height / 2,
                        advance * 0.15,
                        height / 7,
                    )
    for style in range(3):
        composite(EDITOR + style, [empty if style == 2 else art(editor(style, True))], END[2])
        composite(EDITOR + 3 + style, [art(editor(style))])
        for i in range(32, 127):
            c = chr(i)
            mark(
                edit(style, c),
                text(
                    c,
                    11,
                    110,
                    1.58 if style != 1 else 1.4,
                    2 if style != 1 else 1.7,
                    0.44 if style == 2 else 0,
                ),
                10,
            )
    for n in range(1, 17):
        a = Art()
        a.rect(11, 109, 1, 16, INK)
        composite(E_CARET + n, [art(a)], END[2] - n * 10)
    for j in range(4):
        composite(MENU + j, [art(editor(menu=j))], END[2])
    for i in range(32, 127):
        install(400 + i, word(chr(i), 4, 193, 5), 34)
    for j, c in enumerate("BOT"):
        key = install(100 + j, word(c, 4, 193, 5), 34)
        colr[key] = [(key, SHELL - 1)]
    for screen, bank in enumerate([SEG, MINI]):
        for i in range(HEIGHT_COUNT):
            for j in range(HEIGHT_COUNT):
                mark(bank + i * HEIGHT_COUNT + j, stroke(i - 65, j - 65, screen), 2 - screen)
    builder.font["COLR"] = buildCOLR(
        colr, version=0, glyphMap=builder.font.getReverseGlyphMap()
    )
    builder.font["CPAL"] = buildCPAL(
        [[tuple(c / 255 for c in bytes.fromhex(s + "ff")) for s in COLORS[1:]]]
    )


def add_cursor_positioning(builder):
    """Position typed BOOT prefixes so the caret stays inside the display."""
    from fontTools.feaLib.builder import addOpenTypeFeaturesFromString

    code = [
        "languagesystem DFLT dflt;",
        "languagesystem latn dflt;",
        "feature kern {",
        "@term = [g3001 g3002 g3003 g5403];",
    ]
    for n, seq in enumerate(
        [
            [100, 101, 101],
            [101, 101, 102, 100, 101, 101],
            [100, 101, 101, 102, 3, 1, 101, 101, 102, 100, 101, 101],
        ]
    ):
        for j in range(4 if n == 2 else 3):
            t = ["g" + str(i) for i in seq] + ["@term"]
            t[j] += "' <125 -106 -34 0>"
            name = f"Move{n}_{j}"
            code.append("lookup " + name + " { pos " + " ".join(t) + "; } " + name + ";")
    for screen in (1, 2):
        ctx = ["g" + str(3000 + screen)]
        for j, c in enumerate("BOO"):
            name = "g100" if c == "B" else "g101"
            code.append(
                "  pos " + " ".join(ctx) + f" {name}' <{165 + 34 * j - 4 - W} -22 -34 0>;"
            )
            ctx.append(name)
    code += ["} kern;"]
    addOpenTypeFeaturesFromString(builder.font, "\n".join(code))
