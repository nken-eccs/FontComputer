"""Original pixel art in TrueType units. Build COLR v0 layers and an ink-only cut."""

from itertools import groupby, pairwise
from math import sqrt

from fontTools.pens.ttGlyphPen import TTGlyphPen

# Each character is a 5 x 7 bitmap. A hexadecimal byte represents a row.
BITS = {
    "A": "0E11111F111111",
    "B": "1E11111E11111E",
    "C": "0F10101010100F",
    "D": "1E11111111111E",
    "E": "1F10101E10101F",
    "F": "1F10101E101010",
    "G": "0F10101711110F",
    "H": "1111111F111111",
    "I": "1F04040404041F",
    "J": "0702020212120C",
    "K": "11121418141211",
    "L": "1010101010101F",
    "M": "111B1515111111",
    "N": "11191915131311",
    "O": "0E11111111110E",
    "P": "1E11111E101010",
    "Q": "0E11111115120D",
    "R": "1E11111E141211",
    "S": "0F10100E01011E",
    "T": "1F040404040404",
    "U": "1111111111110E",
    "V": "11111111110A04",
    "W": "1111111515150A",
    "X": "11110A040A1111",
    "Y": "11110A04040404",
    "Z": "1F01020408101F",
    "0": "0E11131519110E",
    "1": "040C040404040E",
    "2": "0E11010204081F",
    "3": "1E01010E01011E",
    "4": "02060A121F0202",
    "5": "1F10101E01011E",
    "6": "0E10101E11110E",
    "7": "1F010204080808",
    "8": "0E11110E11110E",
    "9": "0E11110F01010E",
    "a": "00000E010F110F",
    "b": "10101E1111111E",
    "c": "00000F1010100F",
    "d": "01010F1111110F",
    "e": "00000E111F100F",
    "f": "0304081E080808",
    "g": "000F11110F010E",
    "h": "10101E11111111",
    "i": "04000C0404040E",
    "j": "0200060202120C",
    "k": "101011121C1211",
    "l": "0C04040404040E",
    "m": "00001A15151515",
    "n": "00001E11111111",
    "o": "00000E1111110E",
    "p": "001E11111E1010",
    "q": "000F11110F0101",
    "r": "00001619101010",
    "s": "00000F100E011E",
    "t": "08081E08080906",
    "u": "0000111111110F",
    "v": "00001111110A04",
    "w": "0000111115150A",
    "x": "0000110A040A11",
    "y": "001111110F010E",
    "z": "00001F0204081F",
    " ": "00" * 7,
    ":": "00040000000400",
    ";": "00040000000408",
    "+": "0004041F040400",
    "-": "0000001F000000",
    "=": "00001F001F0000",
    ".": "00000000000606",
    ",": "00000000000408",
    "/": "01010204081010",
    "!": "04040404040004",
    "?": "0E110102040004",
    "(": "02040808080402",
    ")": "08040202020408",
    "[": "0E08080808080E",
    "]": "0E02020202020E",
    "<": "01020408040201",
    ">": "10080402040810",
    "@": "0E11171716100F",
    "#": "0A0A1F0A1F0A0A",
    "*": "0004150E150400",
    "|": "04040404040404",
    "_": "0000000000001F",
    "~": "00000815020000",
    "%": "19190204081313",
    "&": "0C120C0815120D",
    "^": "040A1100000000",
    "$": "040F140E051E04",
    "{": "02040408040402",
    "}": "08040402040408",
    chr(34): "0A0A0000000000",
    chr(39): "04040000000000",
    chr(92): "10100804020101",
    chr(96): "08040000000000",
}
assert len(BITS) == 95 and all(len(bits) == 14 for bits in BITS.values())

BITS.update({"×": "00110A040A1100", "÷": "0004001F000400", "√": "01010202140C04"})
W, H, BASE, EM = 448, 448, 440, 128
# Override with the cabinet palette before compiling outlines.
INK = 1
DARK = [0, 16, 0]


class Art:
    """A small indexed-color canvas used only when the TTF is built."""

    def __init__(self, w=W, h=H):
        self.w, self.h = w, h
        self.pix = [bytearray(w) for _ in range(h)]

    def put(self, x, y, c):
        if 0 <= y < self.h and 0 <= x < self.w:
            self.pix[y][x] = c

    def rect(self, x, y, w, h, c):
        a, b = max(x, 0), min(x + w, self.w)
        if b <= a:
            return
        bits = bytes([c]) * (b - a)
        for j in range(max(0, y), min(y + h, self.h)):
            self.pix[j][a:b] = bits

    def round(self, x, y, w, h, r, c):
        r = min(w // 2, h // 2, r)
        self.rect(x, y + r, w, h - r * 2, c)
        for i in range(r):
            d = round(r - sqrt(max(0, r * r - (r - i - 0.5) ** 2)))
            self.rect(x + d, y + i, w - 2 * d, 1, c)
            self.rect(x + d, y + h - 1 - i, w - 2 * d, 1, c)

    def line(self, x, y, u, v, c, w=1):
        n = max(abs(u - x), abs(v - y), 1)
        for i in range(n + 1):
            self.rect(round(x + (u - x) * i / n), round(y + (v - y) * i / n), w, w, c)

    def polyline(self, points, c, w=1):
        for a, b in pairwise(points):
            self.line(*a, *b, c, w)

    def text(self, x, y, s, color=INK, scale=1):
        for ch in s:
            for j, v in enumerate(bytes.fromhex(BITS[ch])):
                for i in range(5):
                    if v & (16 >> i):
                        self.rect(x + i * scale, y + j * scale, scale, scale, color)
            x += 6 * scale


# Three by five engravings, ordered by keyboard position below.
KEYS = {
    "1": "26227",
    "2": "71747",
    "3": "71717",
    "4": "55711",
    "5": "74717",
    "6": "74757",
    "7": "71122",
    "8": "75757",
    "9": "75717",
    "0": "75557",
    "-": "00700",
    "=": "07070",
    "Q": "25532",
    "W": "55575",
    "E": "74647",
    "R": "65655",
    "T": "72222",
    "Y": "55222",
    "U": "55557",
    "I": "72227",
    "O": "25552",
    "P": "65644",
    "[": "64446",
    "]": "31113",
    "A": "25755",
    "S": "34716",
    "D": "65556",
    "F": "74644",
    "G": "34553",
    "H": "55755",
    "J": "31152",
    "K": "55655",
    "L": "44447",
    ";": "02024",
    "'": "22000",
    "Z": "71247",
    "X": "55255",
    "C": "34443",
    "V": "55552",
    "B": "65656",
    "N": "57555",
    "M": "57555",
    ",": "00024",
    ".": "00002",
    "/": "11244",
}
KEYROWS = (" 1234567890-=  ", " QWERTYUIOP[] ", " ASDFGHJKL;' ", " ZXCVBNM,./ ", "        ")


def runs(a, mono=False):
    # Merge stacked, equal scanline spans into closed contours.
    active = {}
    for y in range(a.h + 1):
        row = a.pix[y] if y < a.h else []
        if mono:
            row = [1 if DARK[c] >= 9 else 0 for x, c in enumerate(row)]
        nxt = {}
        x = 0
        for color, g in groupby(row):
            end = x + sum(1 for _ in g)
            if color:
                k = (color, x, end)
                nxt[k] = active.pop(k, y)
            x = end
        for (color, x, u), top in active.items():
            yield color, x, top, u, y
        active = nxt


def addbox(p, x, y, r, b):
    p.moveTo((x, BASE - y))
    p.lineTo((r, BASE - y))
    p.lineTo((r, BASE - b))
    p.lineTo((x, BASE - b))
    p.closePath()


def layers(a):
    pens = {}
    for c, x, y, r, b in runs(a):
        if c not in pens:
            pens[c] = TTGlyphPen(None)
        addbox(pens[c], x, y, r, b)
    mono = TTGlyphPen(None)
    for _, x, y, r, b in runs(a, True):
        addbox(mono, x, y, r, b)
    return mono.glyph(), [(p.glyph(), c) for c, p in pens.items()]


def word(s, x, y, scale=1, step=None):
    p = TTGlyphPen(None)
    for ch in s:
        for j, v in enumerate(bytes.fromhex(BITS[ch])):
            left = None
            for i in range(6):
                on = i < 5 and v & (16 >> i)
                if on and left is None:
                    left = i
                if not on and left is not None:
                    addbox(
                        p, x + left * scale, y + j * scale, x + i * scale, y + (j + 1) * scale
                    )
                    left = None
        x += step or 6 * scale
    return p.glyph()
