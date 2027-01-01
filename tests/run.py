"""Run with python tests/run.py. Each test shapes ordinary text using the TTF."""

import math
import struct
import sys
import unittest
from io import BytesIO
from itertools import pairwise
from pathlib import Path

import harfbuzz
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import glyphs as screen_glyphs
import paper
from arithmetic import ACCUMULATOR, PRODUCT
from desktop import assemble
from flat import Stream
from plot import VALUES, enc

FULL, LEFT, INNER = range(3)


def caption(screen, expression):
    large = int(len(expression) <= screen_glyphs.SHORT)
    return [screen_glyphs.ink(screen, large, i, char) for i, char in enumerate(expression)]


def calculator(screen, expression, answer, *steps):
    """Map the expected text to the exact glyph at every screen position."""
    frame = paper.BOOK + screen if steps else screen_glyphs.ACTIVE + 2 * screen
    glyphs = [frame, *caption(screen, expression), screen_glyphs.ANSWER + screen]

    lines = steps[-paper.ROWS :]
    for index, line in enumerate(lines):
        # The paper is indexed from the bottom. Short traces are centered.
        row = len(lines) - index - 1 + int(len(lines) <= 2)
        width = paper.BIG if len(line) <= paper.BIG else paper.WIDTH
        glyphs.append(paper.equals(screen, row))
        for column, char in enumerate(line, width - len(line)):
            glyphs.append(paper.trace(screen, row, width, column, char))

    width = 6 if len(answer) <= 6 else 10
    for column, char in enumerate(answer, width - len(answer)):
        if steps:
            glyphs.append(paper.total(screen, width, column, char))
        else:
            digit = screen_glyphs.digit if width == 6 else screen_glyphs.narrow
            glyphs.append(digit(screen, column, char))
    return [*glyphs, screen_glyphs.END_CAP + screen]


def graph(screen, expression, function):
    """Sample a Python reference function and check both ends of every stroke."""
    heights = []
    for column in range(128):
        y = function((column - 64) / 16)
        # 66 breaks a curve. Heights outside the viewport clip at ±65.
        height = 66 if y is None else max(-65, min(65, round(y * 32)))
        heights.append(height)

    first, last = (
        (screen_glyphs.SECOND, screen_glyphs.FIRST)
        if screen == FULL
        else (screen_glyphs.MINI_SECOND, screen_glyphs.MINI_FIRST)
    )
    strokes = [screen_glyphs.segment(a, b, screen != FULL) for a, b in pairwise(heights)]
    return [
        screen_glyphs.ACTIVE + 2 * screen + 1,
        *caption(screen, expression),
        screen_glyphs.LEAD + screen,
        first + 65 + heights[0],
        *strokes,
        last + 65 + heights[-1],
        screen_glyphs.FULL + screen,
    ]


def quantize(value):
    """Use the plotter's finite numeric alphabet between arithmetic operations."""
    return VALUES[enc(value)]


class FontComputer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = (ROOT / "FontComputer.ttf").read_bytes()
        cls.font = harfbuzz.Font(cls.data)
        cls.addClassCleanup(cls.font.close)

        # Use the assembler's address map only after checking it against the TTF.
        cls.program = assemble()
        with TTFont(BytesIO(cls.data), lazy=True) as font:
            cls.gsub = font.reader.tables["GSUB"].offset
            if font.getTableData("GSUB") != Stream(cls.program, cls.program.image()).build():
                raise AssertionError("Rebuild FontComputer.ttf")

    def shape_with_edit(self, text, address, value):
        """Change one 16-bit word on a private copy of the font."""
        modified = bytearray(self.data)
        struct.pack_into(">H", modified, address, value)
        altered = harfbuzz.Font(bytes(modified))
        self.addCleanup(altered.close)
        return altered.shape(text)

    def assert_blank(self, glyphs, screen, expression):
        prefix = [
            screen_glyphs.ACTIVE + 2 * screen,
            *caption(screen, expression),
            screen_glyphs.ANSWER + screen,
        ]
        self.assertEqual(glyphs[: len(prefix)], prefix)
        self.assertEqual(glyphs[-1], screen_glyphs.END_CAP + screen)
        # Only blank work cells may remain in the answer field.
        self.assertTrue(all(g == 700 for g in glyphs[len(prefix) : -1]))

    def test_boot_and_font_menu(self):
        left = screen_glyphs.HOME + 2
        for text in ("B", "BO", "BOO", "BOOX", "boot", "Hello, world!"):
            self.assertEqual(self.font.shape(text), [screen_glyphs.letter(c) for c in text])
        self.assertEqual(self.font.shape("BOOT"), [100, 101, 101, 3001])
        self.assertEqual(self.font.shape("BOOT;@"), [left, screen_glyphs.MENU])
        self.assertEqual(self.font.shape("BOOT;@F"), [left, screen_glyphs.MENU + 3])
        literal = [screen_glyphs.edit(0, c) for c in "BOOT"]
        self.assertEqual(
            self.font.shape("BOOT;BOOT"),
            [left, screen_glyphs.EDITOR + 3, *literal, screen_glyphs.E_CARET + 4],
        )
        for face in ("F", "FontComputer"):
            self.assertEqual(
                self.font.shape(f"BOOT;@{face}:BOOT"), [left, screen_glyphs.HOME + 4]
            )

    def test_calculator(self):
        cases = [
            ("12*34=", "408"),
            ("SQRT(144)=", "12"),
            ("2+3*4=", "14", "2+12"),
            ("(2+3)*4=", "20", "5*4"),
            ("2^3^2=", "512", "2^9"),
            ("(2-5)^2+1=", "10", "(-3)^2+1", "9+1"),
            ("1/3*3+1=", "2", "0.3333*3+1", "0.9999+1"),
            ("(2-5)*4+1/2=", "-11.5", "-3*4+0.5", "-12+0.5"),
            ("12*34+56/7=", "416", "408+8"),
            ("99998+1+0.25=", "99999.25", "99999+0.25"),
            ("1+2+3+4+5+6+7=", "28", "6+4+5+6+7", "10+5+6+7", "15+6+7", "21+7"),
        ]
        for expression, answer, *steps in cases:
            with self.subTest(expression=expression):
                expected = calculator(FULL, expression, answer, *steps)
                self.assertEqual(self.font.shape("BOOT" + expression), expected)

    def test_short_nested_calculation(self):
        for expr, answer in (("1", "1"), ("1+1", "2"), ("6*7", "42")):
            self.assertEqual(self.font.shape("BOOT;@F:BOOT" + expr + "="),
                             [screen_glyphs.HOME + 2, *calculator(INNER, expr + "=", answer)])

    def test_inner_division(self):
        # Short commands have little spare shaping work. Exercise the full
        # digit-by-digit divider, including both borrow outcomes.
        prefix = "BOOT;@F:BOOT"
        home = screen_glyphs.HOME + 2
        for expression, answer in (("9/0.5=", "18"), ("1/0.3=", "3.33"),
                                   ("9/0.7=", "12.86"), ("9/0.01=", "900")):
            with self.subTest(expression=expression):
                self.assertEqual(self.font.shape(prefix + expression),
                                 [home, *calculator(INNER, expression, answer)])
        for expression in ("1/0=", "0/0=", "1/(2-2)=", "5/0.0="):
            with self.subTest(expression=expression):
                result = self.font.shape(prefix + expression)
                self.assertEqual(result[0], home)
                self.assert_blank(result[1:], INNER, expression)

    def test_edit_in_either_window(self):
        for left, right in [(13, 14), (14, 13), (22, 7)]:
            text = f"BOOT(37+{left})*20-1=;@F:BOOT(37+{right})*20-1="
            expected = []
            for screen, value in [(LEFT, left), (INNER, right)]:
                total = 37 + value
                expected.extend(
                    calculator(
                        screen,
                        f"(37+{value})*20-1=",
                        str(total * 20 - 1),
                        f"{total}*20-1",
                        f"{total * 20}-1",
                    )
                )
            self.assertEqual(self.font.shape(text), expected)

    def test_incomplete_and_invalid_expressions(self):
        for expression in ("(37+13)*20-1", "12*34+=", "1/(2-2)=", "999999+1="):
            text = "BOOT" + expression
            with self.subTest(expression=expression):
                self.assert_blank(self.font.shape(text), FULL, expression)

    def test_plots(self):
        for expression, function in [
            ("X", float),
            ("COS(X)", math.cos),
            ("1/X", lambda x: 1 / x if x else None),
        ]:
            self.assertEqual(
                self.font.shape("BOOTPLOT " + expression),
                graph(FULL, expression, function),
            )
        left = graph(LEFT, "SIN(X*X)", lambda x: quantize(math.sin(quantize(x * x))))
        right = graph(INNER, "SIN(3X)", lambda x: quantize(math.sin(quantize(3 * x))))
        text = "BOOTPLOT SIN(X*X);@FontComputer:BOOTPLOT SIN(3X)"
        self.assertEqual(self.font.shape(text), left + right)
        self.assertEqual(
            self.font.shape("BOOTPLOT SIN(X*X);@F:BOOT6*7="),
            left + calculator(INNER, "6*7=", "42"),
        )

    def test_shared_multiplication_rule(self):
        """Changing one GSUB word changes the intermediate step and both answers."""
        expression = "12*34+1="
        text = f"BOOT{expression};@F:BOOT{expression}"

        def both(step, answer):
            return calculator(LEFT, expression, answer, step) + calculator(
                INNER, expression, answer, step
            )

        self.assertEqual(self.font.shape(text), both("408+1", "409"))

        # Change the low digit of 2 × 4 with zero carry from 8 to 9.
        product = self.program.groups["product"][0]
        table, index, word = product.locations["product column", 18, PRODUCT + 426]
        address = self.gsub + self.program.pos["product/" + table, index] + 2 * word
        self.assertEqual(struct.unpack_from(">H", self.data, address)[0], ACCUMULATOR + 28)
        result = self.shape_with_edit(text, address, ACCUMULATOR + 29)
        self.assertEqual(result, both("409+1", "410"))


if __name__ == "__main__":
    print(f"HarfBuzz {harfbuzz.version}", flush=True)
    unittest.main(verbosity=2)
