"""Glyph addresses shared by the program, type outlines and tests.

The three screen indices are 0 (full width), 1 (left) and 2 (nested).
A visible glyph stores its own placement, so a whole screen can have the
advance of one character. Adjacent ranges also hold temporary operands.
"""

import plot as numbers

COLUMNS = 128
MAXLEN = 30
SHORT = 13
# Even / odd pair for each of large, left, nested. Even=calculator, odd=plot.
HOME = 5000
ACTIVE = 5010
END_CAP = 5020
FULL = 5030
MARGIN = 5040
LEAD = 5050
ANSWER = 5060
EDITOR = 5080
MENU = 5090
E_END = 5100
E_CARET = 5150
E_CHAR = 4700
LEFT, RIGHT, TOKEN = 18000, 18300, 18600
BEGIN, END = TOKEN + 128, TOKEN + 129
X = TOKEN + 160
VALUE = 19000
NUMBERS = range(VALUE, VALUE + numbers.N)
OPERATOR = 19600
DOT = 22200
SMALL_DOT = 22000
FIRST, SECOND = 22400, 22600
MINI_FIRST, MINI_SECOND = 21000, 21200
SEG = 30000
MINI = 47500
HEIGHT_COUNT = 132
OPS = "+-*/^"
FUNCTIONS = [
    "SIN",
    "COS",
    "TAN",
    "ABS",
    "SQRT",
    "EXP",
    "LOG",
    "LN",
    "FLOOR",
    "CEIL",
    "ASIN",
    "ACOS",
    "ATAN",
    "SIGN",
    "ROUND",
    "LOG10",
]
DIGITS = "0123456789.-"


def letter(ch):
    return {"B": 100, "O": 101, "T": 102}.get(ch, 400 + ord(ch))


def token(s):
    return tuple(TOKEN + ord(c) for c in s)


def ink(screen, large, i, ch):
    """Return the outline for a character in an input field. Column 13 has its own bank."""
    if large and i == 12:
        return 27000 + 95 * screen + ord(ch) - 32
    return (
        ((1000, 25860, 3100)[screen] if large else (15000, 5700, 23000)[screen])
        + 95 * i
        + ord(ch)
        - 32
    )


def narrow(screen, i, ch):
    return 12800 + (screen * 10 + i) * 12 + DIGITS.index(ch)


def digit(screen, i, ch):
    return 19800 + (screen * 6 + i) * 12 + DIGITS.index(ch)


def edit(style, ch):
    return E_CHAR + style * 95 + ord(ch) - 32


def segment(first, second, small=False):
    return (MINI if small else SEG) + (first + 65) * HEIGHT_COUNT + (second + 65)


def value(x):
    return VALUE + numbers.enc(x)


ascii_gids = [letter(chr(i)) for i in range(32, 127)]
chars = range(32, 127)
START = 8700
STOP = 8703


def raw(ch):
    return 8800 + ord(ch)


def spell(text):
    return tuple(map(raw, text))


RAWSET = list(map(raw, map(chr, chars)))


def block(a, n):
    return range(a, a + n)
