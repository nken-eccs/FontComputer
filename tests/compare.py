"""Optional ordinary-input comparison with an earlier desktop font."""
from argparse import ArgumentParser
from pathlib import Path
from random import Random
from harfbuzz import Font

ROOT = Path(__file__).resolve().parents[1]


def corpus():
    cases = {}

    def register(label, text):
        cases.setdefault(text, label)

    calc = ["3+4", "6*7", "(37+13)*20-1", "(37+14)*20-1", "(3+4)*2",
            "2^3^2", "1/(2-2)", "1/3*3+1", "(2-5)*4+1/2", "SQRT(144)",
            "999999+1", "1+2+3+4+5+6+7", "1.3*5", "12*34+", "17-32", "0/0"]
    rng = Random(2027)
    for _ in range(125):
        a, b, d, e = (rng.randrange(1, 50) for _ in range(4))
        calc.append(rng.choice([f"({a}+{b})*{d}-{e}", f"{a}-{b}+{d}*{e}",
                                f"{a}*{b}", f"{a}/{b}+{d}", f"{a}.{b}+{d}"]))
    plot = ["X", "-X", "1/X", "X*X", "X^2", "X^3-X", "SIN(X*X)", "COS(X*X)",
            "SIN(X)", "COS(X)", "SIN(3X)", "SIN(5X)", "X/2", "X+X+X", "X/X",
            "ABS(X)", "EXP(X)", "1-X", "X+1", "(X-1)*(X+1)", "X^2+1", "0.5X",
            "1/2", "-X*X", "3.14*X", "2-X*X", "X*X*X", "SIN(X)/X", "SIN(SIN(X))",
            "SIN(X)+COS(2X)", "SIN(3X)*COS(2X)", "FLOOR(X)", "X-2", "2.1", "SIN(X)+X"]
    for j in range(1, 10):
        plot.extend((f"{j}X", f"SIN({j}X)", f"COS({j}X)", f"X/{j}", f"{j}-X*X",
                     f"{j}*X+1", f"X*{j}", f"SIN(X*{j})", f"X+{j}"))
    for start in ("BOOT", "BOOT;@F:BOOT", "BOOT;@FontComputer:BOOT"):
        for expr in calc:
            register("calculator", start + expr + "=")
        for expr in plot:
            register("plot", start + "PLOT " + expr)
    for menu in (";@F:BOOT", ";@FontComputer:BOOT"):
        for left in ("3+4=", "(37+13)*20-1=", "PLOT SIN(X*X)", "PLOT SIN(X)"):
            for right in [x + "=" for x in calc[:18]] + ["PLOT " + x for x in plot[:20]]:
                register("two screens", "BOOT" + left + menu + right)
    for start in ("BOOT", "BOOT;@F:BOOT", "BOOT;@FontComputer:BOOT"):
        for tail in [x + "=" for x in calc[:16]] + ["PLOT " + x for x in plot[:35]]:
            for i in range(1, len(start + tail)):
                register("prefix", (start + tail)[:i])
    for text in ("boot", "Boot", "Hello, world!", "BOOTBOOT", "BOOTBOOTBOOT",
                 "BOOT;@F:BOOt", "BOOT;@F:TEST", "BOOT;@FontComputer:WORD"):
        register("literal", text)
    return cases


def supplementary():
    """Exercise unary operators, long formulas, partial input and nested text."""
    known = corpus()
    extra = {}

    def emit(group, text):
        if text not in known:
            extra.setdefault(text, group)

    functions = ("SIN", "COS", "TAN", "ABS", "SQRT", "EXP", "LOG", "LN",
                 "FLOOR", "CEIL", "ASIN", "ACOS", "ATAN", "SIGN", "ROUND", "LOG10")
    for name in functions:
        for operand in ("X", "-X", "2X", "X*X", "1/X"):
            for start in ("BOOTPLOT ", "BOOT;@F:BOOTPLOT "):
                emit("functions", f"{start}{name}({operand})")
    expressions = (
        "-1/X", "X+-1", "-X^2", "X^-1", "-X-X", "X*-X", "X/(-X)", "-X/2",
        "-X+1", "X-X-X", "X+1+1", "X+1/X", "SQRT(X*X+1)", "SIN(2X)-COS(X)",
        "1+SIN(2X)", "SIN(X)+1", "SIN(X*X)+1", "X^2-2X+1", "SIN(3.5X)",
        "1/(1+X*X)", "-X*-X", "COS(-X)", "-COS(X)", "X*SIN(X)", "SIN(X)*X",
        "1-X^2", "X+X+X+X", "X*X*X*X", "1+X-X+X", "(X+1)^2",
    )
    for expression in expressions:
        for start in ("BOOTPLOT ", "BOOT;@F:BOOTPLOT ", "BOOT;@FontComputer:BOOTPLOT "):
            emit("expressions", start + expression)
    for n in range(13, 31):
        for left in (("1+" * n)[:n] + "=", "PLOT " + ("X+" * n)[:n]):
            for right in ("BOOT", "BOOT3+4="):
                emit("boundary", "BOOT" + left + ";@F:" + right)
    for tail in ("B00T", "BOOT", "BOLT", "Boat", "boot", "ABC", "ABCD", "ABCD1",
                 "BOOT ", "", "BOOT7=", "BOOT1+2=", "BOOTPLOT X"):
        for prefix in ("BOOT1=", "BOOTPLOT X", "BOOT-8=", "BOOT3+4=", "BOOTSQRT(36)="):
            emit("literal", prefix + ";@F:" + tail)
    return extra


PAD = 64


def compare(path):
    before = Font(path.read_bytes())
    after = Font((ROOT / "FontComputer.ttf").read_bytes())
    cases = corpus() | supplementary()
    changed = 0
    try:
        for line, group in cases.items():
            a, b = before.shape(line), after.shape(line)
            if a != b:
                changed += 1
                full = line.replace("@F:", "@FontComputer:")
                agree = before.shape(full) == after.shape(full) == b
                print(group, line, "glyph counts", len(a), len(b), "full selector agrees", agree)
        print(len(cases), "cases,", len(cases) - changed, "identical,", changed, "changed")
    finally:
        before.close()
        after.close()


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("baseline", type=Path)
    compare(ap.parse_args().baseline)
