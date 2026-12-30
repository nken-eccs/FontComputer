"""Scalar alphabet for the PLOT instruction tables.

Only the font builder and tests call these functions. Each operand, constant
and intermediate result is one glyph index relative to the numeric bank.
Every primitive rounds once to the nearest representable number. Outside
the finite alphabet, results become undefined instead of saturating.
"""

import itertools
import math
from bisect import bisect_left

# One dense signed core with extra samples near zero and three mathematical
# constants. The outer rings trade precision for intermediate dynamic range.
_positive = sorted(
    [
        *(i / 32 for i in range(1, 129)),  # through 4
        1 / 128,
        1 / 64,
        3 / 128,
        math.pi / 2,
        math.e,
        math.pi,
        *(i / 16 for i in range(65, 129)),  # through 8
        *(i / 8 for i in range(65, 129)),  # through 16
        *(float(i) for i in range(17, 21)),
        22.0,
        24.0,
        27.0,
        32.0,
        36.0,
        42.0,
        48.0,
        64.0,
        80.0,
        100.0,
        128.0,
    ]
)
VALUES = (*(-x for x in reversed(_positive)), 0.0, *_positive, math.nan)
N = len(VALUES)
BAD = N - 1
assert all(a < b for a, b in itertools.pairwise(VALUES[:BAD]))


# Pick the even multiple on a midpoint of an evenly spaced grid, with
# a symmetric tie break toward zero at the irregular gaps.
def _cut(a, b):
    m = (a + b) / 2
    ratio = a / (b - a)
    left = (int(ratio) % 2 == 0) if ratio.is_integer() else (abs(a) < abs(b))
    return m if left else math.nextafter(m, -math.inf)


_cuts = tuple(_cut(a, b) for a, b in itertools.pairwise(VALUES[:BAD]))


def enc(x):
    if VALUES[0] <= x <= VALUES[BAD - 1]:
        return bisect_left(_cuts, x)
    return BAD


def binary(op, i, j):
    if i == BAD or j == BAD:
        return BAD
    a, b = VALUES[i], VALUES[j]
    if op == "+":
        return enc(a + b)
    if op == "-":
        return enc(a - b)
    if op == "*":
        return enc(a * b)
    if op == "/":
        return enc(a / b) if b else BAD
    if op == "^":
        try:
            # Real powers, including x^0 = 1, undefined for 0^negative.
            return enc(math.pow(a, b))
        except (ValueError, OverflowError):
            return BAD
    raise KeyError(op)


_UNARY = {
    "NEG": lambda x: -x,
    "ABS": abs,
    "SIN": math.sin,
    "COS": math.cos,
    "TAN": math.tan,
    "ASIN": math.asin,
    "ACOS": math.acos,
    "ATAN": math.atan,
    "SQRT": math.sqrt,
    "EXP": math.exp,
    "LOG": math.log,
    "LN": math.log,
    "LOG10": math.log10,
    "FLOOR": math.floor,
    "CEIL": math.ceil,
    "ROUND": round,
    "SIGN": lambda x: (x > 0) - (x < 0),
}


def unary(name, i):
    if i == BAD:
        return BAD
    x = VALUES[i]
    if name == "TAN" and abs(x) == math.pi / 2:
        return BAD
    try:
        return enc(_UNARY[name](x))
    except (ValueError, OverflowError):
        return BAD


def yrow(i):
    """Signed plot ordinate. 65 and -65 clip, 66 breaks the curve."""
    if i == BAD:
        return 66
    y = VALUES[i] * 32
    return 65 if y > 64 else -65 if y < -64 else round(y)
