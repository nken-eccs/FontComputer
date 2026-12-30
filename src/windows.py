"""Original monochrome desktop art. Design grid: 448 units, 352 x 238 CRT."""

from housing import INK, PAPER
from pixels import BITS, Art

SPLIT = 204
LEFT = (94, 61, 29)
CY = (179, 157, 157)
END = (448, SPLIT, 448 - SPLIT)
SCALE = 0.383
OX, OY = 6, 86
TYPEFACES = ["Geneva", "Monaco", "FontComputer"]


def label(canvas, x, y, s, fg=INK, bold=False):
    # Variable side bearings for the desktop controls.
    start = x
    for ch in s:
        glyph = bytes.fromhex(BITS[ch])
        bits = [col for col in range(5) if any(b & (16 >> col) for b in glyph)]
        if not bits:
            x += 4
            continue
        for j, row in enumerate(glyph):
            for col in bits:
                if row & (16 >> col):
                    canvas.rect(x + col - min(bits), y + j, 1 + bold, 1, fg)
        x += max(bits) - min(bits) + 3 + bold
    return x - start


def title(canvas, x, y, w, s):
    for j in range(4, 14, 2):
        canvas.rect(x + 4, y + j, w - 8, 1, INK)
    canvas.rect(x + 7, y + 2, 13, 13, PAPER)
    canvas.rect(x + 9, y + 4, 9, 9, INK)
    canvas.rect(x + 10, y + 5, 7, 7, PAPER)
    size = label(Art(1, 1), 0, 0, s, bold=True)
    start = x + (w - size) // 2
    canvas.rect(start - 5, y + 2, size + 8, 13, PAPER)
    label(canvas, start, y + 5, s, INK, True)
    canvas.rect(x, y + 16, w, 1, INK)


def window(canvas, x, y, w, h, s):
    canvas.rect(x + 2, y + 2, w, h, INK)
    canvas.rect(x, y, w, h, INK)
    canvas.rect(x + 1, y + 1, w - 2, h - 2, PAPER)
    title(canvas, x, y, w, s)
    for j in range(3, 11, 3):
        canvas.line(x + w - j, y + h - 2, x + w - 2, y + h - j, INK)


def desk(canvas):
    canvas.rect(46, 37, 352, 238, PAPER)
    for j in range(55, 275, 3):
        for i in range(46 + (j % 2) * 3, 398, 6):
            canvas.put(i, j, INK)
    canvas.rect(46, 53, 352, 1, INK)
    canvas.round(53, 40, 12, 10, 2, INK)
    canvas.text(57, 41, "F", PAPER)
    for x, s in [(74, "File"), (110, "Edit"), (147, "Font"), (186, "Window"), (247, "Special")]:
        label(canvas, x, 42, s, INK, True)
    canvas.rect(371, 42, 14, 8, INK)
    canvas.rect(372, 43, 12, 6, PAPER)
    canvas.rect(373, 46, 10, 1, INK)
    canvas.rect(381, 44, 2, 1, INK)
    return canvas


def floppy(canvas, x, y):
    canvas.rect(x, y, 25, 24, INK)
    canvas.rect(x + 1, y + 1, 23, 22, PAPER)
    canvas.rect(x + 4, y, 16, 10, INK)
    canvas.rect(x + 13, y + 2, 4, 6, PAPER)
    canvas.rect(x + 4, y + 13, 17, 11, INK)
    canvas.rect(x + 5, y + 14, 15, 9, PAPER)
    for j in [16, 19]:
        canvas.rect(x + 7, y + j, 10, 1, INK)
    canvas.rect(x + 1, y + 1, 2, 2, INK)
    canvas.rect(x - 2, y + 26, 29, 11, PAPER)
    canvas.text(x - 1, y + 28, "Disk", INK)


def smile(canvas, x, y):
    rect = canvas.rect
    canvas.round(x, y, 42, 46, 4, INK)
    rect(x + 2, y + 2, 38, 41, PAPER)
    canvas.round(x + 5, y + 5, 32, 27, 3, INK)
    rect(x + 7, y + 7, 28, 23, PAPER)
    for i in [13, 26]:
        rect(x + i, y + 12, 3, 5, INK)
    canvas.polyline(
        [(x + 13, y + 20), (x + 16, y + 23), (x + 24, y + 23), (x + 27, y + 20)], INK, 2
    )
    rect(x + 5, y + 36, 3, 3, INK)
    rect(x + 22, y + 36, 15, 2, INK)
    rect(x + 5, y + 46, 32, 2, INK)


def greeting(canvas):
    # Hand-drawn lowercase script on the boot card.
    x = 192
    y = 130
    lines = [
        [
            (0, 28),
            (7, 22),
            (16, 11),
            (19, 4),
            (18, 1),
            (15, 1),
            (12, 4),
            (4, 32),
            (8, 24),
            (14, 19),
            (17, 19),
            (18, 21),
            (16, 29),
            (17, 32),
            (21, 32),
            (32, 25),
            (33, 21),
            (31, 19),
            (28, 19),
            (24, 22),
            (23, 28),
            (25, 32),
            (31, 32),
            (37, 28),
            (44, 21),
            (52, 9),
            (53, 3),
            (51, 1),
            (48, 2),
            (45, 6),
            (39, 23),
            (38, 29),
            (40, 32),
            (43, 32),
            (49, 27),
            (56, 18),
            (63, 7),
            (63, 2),
            (61, 1),
            (58, 3),
            (54, 11),
            (49, 27),
            (50, 31),
            (53, 32),
            (58, 30),
            (63, 24),
        ],
        [
            (70, 19),
            (66, 20),
            (62, 24),
            (61, 30),
            (64, 32),
            (68, 32),
            (73, 28),
            (75, 22),
            (73, 19),
            (70, 19),
            (69, 21),
            (71, 24),
            (77, 24),
            (82, 21),
        ],
    ]
    for line in lines:
        canvas.polyline([(x + i, y + j) for i, j in line], INK, 3)
    canvas.round(x + 83, y + 30, 5, 5, 2, INK)


def welcome():
    canvas = desk(Art())
    floppy(canvas, 353, 66)
    canvas.round(90, 108, 237, 83, 5, INK)
    canvas.round(88, 106, 237, 83, 5, INK)
    canvas.round(90, 108, 233, 79, 4, PAPER)
    smile(canvas, 127, 124)
    greeting(canvas)
    return canvas


def small_axes(canvas, screen):
    x, y = LEFT[screen], CY[screen]
    for i in range(0, 129, 8):
        for j in range(-32, 33, 8):
            canvas.put(x + i, y + j, INK)
    canvas.rect(x, y, 129, 1, INK)
    canvas.rect(x + 64, y - 32, 1, 65, INK)
    for i in range(16, 128, 16):
        canvas.rect(x + i, y - 1, 1, 3, INK)
    for j in [-16, 16]:
        canvas.rect(x + 63, y + j, 3, 1, INK)


def big_axes(canvas):
    x, y = LEFT[0], CY[0]
    for i in range(0, 257, 8):
        for j in range(-64, 65, 8):
            canvas.put(x + i, y + j, INK)
    canvas.rect(x, y, 257, 1, INK)
    canvas.rect(x + 128, y - 64, 1, 129, INK)
    for i in range(-3, 4):
        if i:
            at = x + 128 + i * 32
            canvas.rect(at, y - 2, 1, 5, INK)
            canvas.text(at - (7 if i < 0 else 2), y + 6, str(i), INK)
    for j in [-1, 1]:
        canvas.rect(x + 126, y + j * 32, 5, 1, INK)
        canvas.text(x + (112 if j > 0 else 119), y + j * 32 - 3, str(-j), INK)
    canvas.text(x + 264, y - 3, "x")


def application(screen, plot):
    if screen == 2:
        canvas = Art()
        canvas.rect(24, 101, 134, 90, PAPER)
        canvas.rect(24, 102, 134, 1, INK)
        for j in range(104, 110, 2):
            canvas.rect(26, j, 130, 1, INK)
        text = "Graph" if plot else "Calculator"
        canvas.rect(91 - len(text) * 3 - 3, 103, 6 * len(text) + 5, 8, PAPER)
        canvas.text(91 - len(text) * 3, 103, text)
        canvas.rect(24, 121, 134, 1, INK)
        if plot:
            small_axes(canvas, screen)
        else:
            canvas.rect(29, 133, 125, 42, INK)
            canvas.rect(30, 134, 123, 40, PAPER)
            canvas.text(35, 150, "=", INK, 1)
        return canvas
    canvas = desk(Art())
    if screen == 1:
        # The inactive graph retains the function and its own axes.
        canvas.rect(204, 56, 188, 215, PAPER)
        window(canvas, 52, 76, 146, 157, "Graph" if plot else "Calculator")
        canvas.rect(52, 109, 146, 1, INK)
        if plot:
            small_axes(canvas, screen)
            for i in [-3, -2, -1, 1, 2, 3]:
                canvas.text(125 + 16 * i - (7 if i < 0 else 2), 197, str(i))
        else:
            canvas.rect(58, 124, 134, 55, INK)
            canvas.rect(59, 125, 132, 53, PAPER)
            canvas.text(64, 146, "=", INK, 1)
        return canvas
    if plot:
        window(canvas, 61, 60, 321, 201, "Graph")
        canvas.rect(62, 105, 319, 1, INK)
        canvas.text(74, 86, "y=", INK, 2)
        big_axes(canvas)
        return canvas
    window(canvas, 69, 65, 303, 190, "Calculator")
    canvas.rect(82, 121, 277, 76, INK)
    canvas.rect(84, 123, 273, 72, PAPER)
    canvas.text(96, 149, "=", INK, 3)
    for j, s in enumerate(("+", "-", "*", "/", "^", "sqrt")):
        x = 84 + j * 46
        canvas.round(x, 209, 42, 30, 4, INK)
        canvas.round(x + 1, 210, 39, 27, 3, PAPER)
        canvas.text(
            x + (10 if j == 5 else 16), 220 if j == 5 else 216, s, INK, 1 if j == 5 else 2
        )
    return canvas


def editor(style=0, caret=False, menu=-1, child=False):
    # This art is drawn in the right-hand window's local coordinates.
    canvas = Art()
    window(canvas, 0, 59, 185, 207, "Untitled")
    if child:
        return canvas
    canvas.rect(1, 75, 183, 19, PAPER)
    canvas.rect(1, 94, 183, 1, INK)
    canvas.rect(7, 78, 123, 14, INK)
    canvas.rect(8, 79, 121, 12, PAPER)
    label(canvas, 13, 81, TYPEFACES[style], INK, True)
    canvas.rect(115, 79, 1, 12, INK)
    for j in range(4):
        canvas.rect(119 + j, 83 + j, 7 - 2 * j, 1, INK)
    canvas.rect(135, 78, 43, 14, INK)
    canvas.rect(136, 79, 41, 12, PAPER)
    canvas.text(140, 82, "12 pt")
    canvas.rect(173, 94, 1, 171, INK)
    for y in [95, 251]:
        canvas.rect(174, y, 10, 11, PAPER)
        for j in range(4):
            canvas.rect(175 + j, y + (7 - j if y == 95 else 3 + j), 7 - 2 * j, 1, INK)
    for j in range(107, 251, 2):
        for i in range(175 + (j % 4) // 2, 184, 2):
            canvas.put(i, j, INK)
    canvas.rect(173, 106, 11, 14, INK)
    canvas.rect(174, 107, 10, 12, PAPER)
    canvas.rect(174, 250, 10, 1, INK)
    if caret:
        canvas.rect(11, 109, 1, 16, INK)
    if menu >= 0:
        canvas.rect(9, 94, 155, 71, INK)
        canvas.rect(7, 92, 155, 71, INK)
        canvas.rect(8, 93, 153, 69, PAPER)
        for j, name in enumerate(TYPEFACES):
            y = 94 + j * 22
            fg = INK
            if j + 1 == menu:
                canvas.rect(8, y, 153, 22, INK)
                fg = PAPER
            if j == 0:
                canvas.polyline([(14, y + 11), (17, y + 14), (22, y + 6)], fg, 1)
            # Two-pixel-tall menu type, set with narrow horizontal stems.
            for i, ch in enumerate(name):
                for k, v in enumerate(bytes.fromhex(BITS[ch])):
                    for col in range(5):
                        if v & (16 >> col):
                            canvas.rect(
                                28 + i * 10 + round(1.55 * col), y + 4 + 2 * k, 2, 2, fg
                            )
    return canvas


def paper_window(screen):
    """The calculator's expanded paper view. Input and totals stay distinct."""
    if screen == 2:
        canvas = Art()
        canvas.rect(24, 101, 134, 90, PAPER)
        canvas.rect(24, 102, 134, 1, INK)
        for j in range(104, 110, 2):
            canvas.rect(26, j, 130, 1, INK)
        canvas.rect(58, 103, 65, 8, PAPER)
        canvas.text(61, 103, "Calculator")
        canvas.rect(24, 121, 134, 1, INK)
        canvas.rect(28, 167, 125, 1, INK)
        canvas.text(30, 175, "=", INK)
        return canvas
    canvas = desk(Art())
    if screen == 1:
        canvas.rect(204, 56, 188, 215, PAPER)
        window(canvas, 52, 76, 146, 157, "Calculator")
        canvas.rect(52, 109, 146, 1, INK)
        canvas.rect(59, 189, 132, 1, INK)
        canvas.rect(59, 191, 132, 1, INK)
        canvas.text(62, 202, "=", INK, 2)
        return canvas
    window(canvas, 69, 65, 303, 190, "Calculator")
    canvas.rect(70, 106, 301, 1, INK)
    canvas.rect(83, 198, 275, 1, INK)
    canvas.rect(83, 201, 275, 1, INK)
    canvas.text(85, 213, "=", INK, 3)
    return canvas
