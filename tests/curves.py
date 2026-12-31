"""Check both plots from the editor at every supported step of the displayed example."""

from math import sin
from pathlib import Path
from run import INNER, LEFT, graph, quantize
from shaper import sample, version


def verify(data):
    left = graph(LEFT, "SIN(X*X)", lambda x: quantize(sin(quantize(x * x))))
    for factor in (3, 5):
        expr = f"SIN({factor}X)"
        inner = graph(INNER, expr, lambda x: quantize(sin(quantize(factor * x))))
        line = f"BOOTPLOT SIN(X*X);@FontComputer:BOOTPLOT {expr}"
        lines = [line, line.replace(" ", "")]
        result = sample(data, lines)[0]
        assert result == dict.fromkeys(lines, tuple(left + inner))
        print(line, len(left), "outer and", len(inner), "inner glyphs matched in both spellings.")


if __name__ == "__main__":
    print("HarfBuzz", version().decode())
    verify(Path("FontComputer.ttf").read_bytes())
