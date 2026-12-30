"""Sculpted warm-plastic cabinet and peripherals for the 448-pixel desktop.
One palette, run-length friendly bevels, and an ink-and-paper fallback.
Coordinates and dimensions are in the design grid, y increasing downwards.
"""

from pixels import KEYROWS, KEYS, Art

COLORS = [
    "",
    "211f1d",
    "fffef7",
    "34302e",
    "49433d",
    "60584d",
    "756c60",
    "877e70",
    "9f9582",
    "b3a994",
    "c5bba5",
    "d2c9b5",
    "e0d8c5",
    "eae3d1",
    "f8f3e4",
    "fffdf3",
    "191818",
    "4c4945",
    "363533",
    "a3bc4e",
    "f0b932",
    "e68634",
    "d74836",
    "974b86",
    "3d91b8",
    "e5ddcb",
    "cbc2af",
    "aca28e",
]
DARK = [
    0,
    16,
    0,
    16,
    14,
    13,
    12,
    10,
    7,
    6,
    5,
    4,
    3,
    2,
    1,
    0,
    16,
    11,
    15,
    10,
    10,
    10,
    12,
    13,
    11,
    2,
    4,
    6,
]
(
    INK,
    PAPER,
    COAL,
    HOLLOW,
    DEEP,
    SEAM,
    EDGE,
    SHADE,
    SIDE,
    DULL,
    CAST,
    FACE,
    LIGHT,
    HI,
    GLINT,
    SHADOW,
    RUBBER,
    BLACK,
    LEAF,
    GOLD,
    AMBER,
    RED,
    PLUM,
    BLUE,
    SHELL,
    KEYSHELL,
    MIDSIDE,
) = range(1, len(COLORS))


def _cord(canvas, points):
    for i, width, c in [(0, 6, INK), (1, 4, SHADE), (1, 3, DULL), (1, 1, LIGHT)]:
        canvas.polyline([(x + i, y + i) for x, y in points], c, width)


def _emblem(canvas, x, y):
    # An inset manufacturer's badge with an original six-band F monogram.
    canvas.round(x, y + 1, 30, 30, 3, HI)
    canvas.round(x, y, 30, 30, 3, EDGE)
    canvas.round(x + 1, y + 1, 29, 29, 2, CAST)
    canvas.rect(x + 2, y + 2, 27, 27, FACE)
    for j, (c, w) in enumerate(
        zip((LEAF, GOLD, AMBER, RED, PLUM, BLUE), (18, 18, 7, 15, 7, 7))
    ):
        canvas.rect(x + 6, y + 6 + 3 * j, w, 3, c)


def _cabinet(canvas):
    rounded, rect = canvas.round, canvas.rect
    # Bottom lip, plinth and floating shadow.
    rounded(21, 347, 409, 13, 6, SHADOW)
    rounded(26, 345, 397, 13, 4, INK)
    rounded(28, 344, 394, 12, 3, DEEP)
    rect(33, 346, 381, 9, SHADE)
    rect(38, 346, 372, 7, MIDSIDE)
    rect(34, 347, 381, 2, SEAM)
    for x in (54, 347):
        rect(x, 356, 45, 2, COAL)
    # Stepped back shell, with seam and a hard highlight on the left lip.
    rounded(15, 4, 418, 346, 15, INK)
    rounded(17, 5, 414, 343, 14, SEAM)
    rounded(17, 5, 411, 342, 13, SIDE)
    rounded(17, 5, 408, 338, 12, LIGHT)
    rounded(18, 6, 408, 339, 12, DEEP)
    rounded(19, 7, 405, 337, 11, HI)
    rounded(20, 8, 404, 336, 10, GLINT)
    rounded(21, 9, 403, 336, 10, DULL)
    rounded(21, 9, 401, 334, 10, LIGHT)
    rounded(22, 10, 398, 331, 9, SHELL)
    rect(28, 9, 384, 1, HI)
    rect(23, 17, 1, 315, LIGHT)
    rect(420, 17, 1, 318, FACE)
    rect(423, 15, 1, 322, SIDE)
    rect(425, 16, 1, 320, SEAM)
    rect(427, 16, 1, 317, EDGE)
    rect(430, 17, 1, 316, DEEP)
    # Vents on the narrow right reveal.
    for y in range(45, 138, 6):
        rect(427, y, 3, 3, COAL)
        rect(427, y + 3, 3, 1, SIDE)
    # An asymmetric well. The lower scoop catches light, the top casts
    # a shadow over the CRT. Each contour is shared across long scanlines.
    rounded(29, 18, 386, 277, 21, HI)
    rounded(29, 17, 386, 277, 21, CAST)
    rounded(30, 17, 384, 276, 20, EDGE)
    rounded(31, 18, 382, 275, 19, MIDSIDE)
    rounded(32, 19, 380, 273, 19, LIGHT)
    rounded(32, 19, 380, 271, 19, HI)
    rounded(32, 19, 380, 268, 19, CAST)
    rounded(32, 19, 379, 267, 18, SHADE)
    rounded(33, 19, 377, 265, 17, EDGE)
    rounded(34, 20, 375, 263, 16, SEAM)
    rounded(35, 22, 372, 260, 16, DEEP)
    rounded(36, 24, 369, 257, 15, HOLLOW)
    rounded(37, 26, 368, 255, 14, INK)
    rounded(39, 27, 366, 254, 13, RUBBER)
    rounded(39, 27, 365, 253, 13, BLACK)
    rounded(39, 28, 364, 251, 12, SHADOW)
    rounded(41, 30, 362, 249, 11, INK)
    rounded(42, 31, 360, 247, 10, BLACK)
    rounded(44, 34, 356, 242, 8, INK)
    rect(46, 37, 352, 238, PAPER)
    # Front drive. The slightly raised top edge and broad pale lower
    # chamfer give the slot a cut in the face without extra lettering.
    _emblem(canvas, 44, 303)
    rounded(214, 312, 185, 14, 5, HI)
    rounded(214, 311, 185, 13, 5, CAST)
    rounded(215, 311, 184, 12, 4, SHADE)
    rounded(216, 311, 181, 11, 3, DULL)
    rounded(217, 311, 179, 10, 3, SEAM)
    rounded(218, 312, 177, 8, 2, HOLLOW)
    rect(219, 313, 175, 6, SHADOW)
    rect(222, 318, 169, 1, BLACK)
    rect(376, 314, 11, 1, HOLLOW)
    rounded(390, 328, 5, 5, 2, HI)
    rounded(390, 327, 5, 5, 2, SHADE)
    rect(391, 328, 3, 3, COAL)
    rect(392, 329, 1, 1, SHADOW)
    # Lower edge and grille in the recessed strip under the front shell.
    for x in range(105, 166, 5):
        rect(x, 350, 2, 5, HOLLOW)
        rect(x + 2, 350, 1, 5, CAST)


def _keyboard(canvas):
    rounded, rect = canvas.round, canvas.rect
    rounded(9, 433, 350, 11, 5, SHADOW)
    for row in range(65):
        dx = (row * 12) // 64
        x = 21 - dx
        for inset, c in ((0, INK), (2, SIDE), (3, HI), (5, FACE)):
            if row >= inset:
                rect(x + inset, 362 + row, 338 - 2 * x + 28 - 2 * inset, 1, c)
    rounded(8, 424, 350, 16, 4, INK)
    rounded(10, 424, 346, 14, 3, EDGE)
    rounded(10, 424, 345, 11, 3, DULL)
    rounded(10, 423, 344, 9, 2, LIGHT)
    rect(11, 422, 344, 7, FACE)
    rect(12, 431, 341, 1, HI)
    rect(14, 435, 337, 1, SIDE)

    # Key wells drawn at a shallow angle. Most keycaps have a small
    # permanently engraved three-by-five glyph at upper left.
    def key(x, y, w, symbol, kind):
        rect(x, y, w, 12, COAL)
        rect(x + 1, y, w - 1, 11, SEAM)
        rect(x + 1, y, w - 2, 11, SHADE if kind else MIDSIDE)
        rect(x + 1, y, w - 2, 9, DULL if kind else HI)
        rect(x + 2, y, w - 4, 8, CAST if kind else LIGHT)
        rect(x + 2, y, w - 4, 1, FACE if kind else GLINT)
        if symbol in KEYS:
            for j, mask in enumerate(KEYS[symbol]):
                for i in range(3):
                    if int(mask) & (4 >> i):
                        canvas.put(x + 4 + i, y + j + 2, HOLLOW)
        elif kind == "return":
            rect(x + w - 9, y + 2, 1, 4, HOLLOW)
            rect(x + w - 18, y + 5, 9, 1, HOLLOW)
            rect(x + w - 17, y + 4, 1, 3, HOLLOW)
        elif kind == "shift":
            rect(x + 6, y + 2, 1, 5, HOLLOW)
            rect(x + 5, y + 3, 3, 1, HOLLOW)
            rect(x + 4, y + 4, 5, 1, HOLLOW)
        elif kind:
            rect(x + 4, y + 4, 5, 1, SEAM)

    rows = (
        [1] * 14 + [2],
        [1.5] + [1] * 12 + [2.5],
        [2] + [1] * 11 + [3],
        [2.5] + [1] * 10 + [3.5],
        [1.5, 1.5, 1, 7, 1, 1, 1.5, 1.5],
    )
    for j, row in enumerate(rows):
        x = 30 - 2 * j
        y = 368 + j * 12
        rect(x - 2, y - 1, 370 - 2 * x, 14, COAL)
        for i, u in enumerate(row):
            left = x
            x = 30 - 2 * j + round((306 + 4 * j) * sum(row[: i + 1]) / 16)
            special = KEYROWS[j][i] == " " and not (j == 4 and i == 3)
            if special and j == 2 and i > 0:
                special = "return"
            if special and j == 3:
                special = "shift"
            key(left, y, x - left, KEYROWS[j][i], special)


def _mouse(canvas):
    rounded, rect = canvas.round, canvas.rect
    rounded(369, 428, 69, 15, 7, SHADOW)
    rounded(372, 364, 62, 77, 9, INK)
    rounded(374, 365, 59, 74, 8, SEAM)
    rounded(374, 365, 58, 72, 7, SIDE)
    rounded(374, 365, 56, 70, 7, HI)
    rounded(375, 366, 55, 69, 6, FACE)
    rounded(376, 367, 53, 67, 5, SHELL)
    rect(375, 388, 54, 1, CAST)
    rect(376, 389, 53, 1, HI)
    rounded(379, 368, 46, 19, 3, EDGE)
    rounded(380, 369, 44, 17, 2, SEAM)
    rounded(380, 369, 43, 15, 2, FACE)
    rect(381, 370, 41, 13, SIDE)
    rect(381, 382, 41, 1, SHADE)
    rect(381, 383, 41, 1, DULL)
    rect(383, 433, 38, 1, FACE)


def housing():
    canvas = Art(448, 448)
    _cord(
        canvas,
        [
            (419, 285),
            (430, 285),
            (436, 287),
            (440, 292),
            (441, 300),
            (441, 337),
            (439, 344),
            (434, 348),
            (411, 348),
            (404, 350),
            (400, 355),
            (400, 367),
        ],
    )
    _cord(canvas, [(98, 346), (98, 369)])
    _cabinet(canvas)
    _keyboard(canvas)
    _mouse(canvas)
    return canvas
