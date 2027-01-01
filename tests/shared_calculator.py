"""Show that decimal operands use the same SingleSubst body by two routes.

The outer window issues the substitution itself. The inner window opens
its LookupList entry, then reads the selected words through a page view.
Each test edits the linked GSUB in a temporary copy of the same font.
"""

from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from boot_trace import aliases
from glyphs import ANSWER
from prefix import checksums
from run import FULL, INNER, LEFT, calculator
from storage import CALC
from shaper import Layout, sample, version, write

OPEN = 605
ZIP, CARRY, PRODUCT = 607, 623, 668
TARGETS = CALC


def word_address(table, target, glyph):
    (body,) = table.subtables(target, 1)
    get = table.word
    assert get(body) == 2
    cov = body + get(body + 2)
    assert (get(cov), get(cov + 2), get(cov + 8)) == (2, 1, 0)
    lo, hi = get(cov + 4), get(cov + 6)
    assert hi - lo + 1 == get(body + 4) and lo <= glyph <= hi
    return body + 6 + 2 * (glyph - lo)


def two(left, right):
    return f"BOOT{left}=;@FontComputer:BOOT{right}="


def output(left, a, right, b):
    return tuple(calculator(LEFT, left + "=", a) + calculator(INNER, right + "=", b))


def product_coverage(data):
    """The next slot is dormant unless both readers follow Coverage."""
    t = Layout(data)
    (body,) = t.subtables(PRODUCT, 1)
    cov = body + t.word(body + 2)
    first, last = t.word(cov + 4), t.word(cov + 6)
    slot = word_address(t, PRODUCT, 56763)
    adjacent = word_address(t, PRODUCT, 56764)
    replacement = t.word(word_address(t, PRODUCT, 56863))
    assert t.word(slot) == t.word(adjacent) != replacement
    pair = two("6*7", "6*7")
    for plant, shift in ((False, False), (True, False), (False, True), (True, True)):
        edited = bytearray(data)
        if plant:
            write(edited, adjacent, replacement)
        if shift:
            # Shift both ends to keep the length and first index valid.
            write(edited, cov + 4, first - 1)
            write(edited, cov + 6, last - 1)
        checksums(edited)
        answer = "48" if plant and shift else "42"
        assert sample(bytes(edited), [pair])[0][pair] == output("6*7", answer, "6*7", answer)
    print(
        f"Lookup {PRODUCT}, Coverage start {first} -> {first - 1}. "
        "Changing the next slot or shifting Coverage alone leaves both answers at 42. "
        "Together they produce 48 in both windows."
    )


def verify(data):
    table = Layout(data)
    # A call through an alias that shares a target body is a direct call
    # as well. Track each physical instance, not only the nominal index.
    owner = {}
    for index in TARGETS:
        body = next(table.subtables(index, 1))
        related = [index]
        if body + 6 in table.subtables(index - 1, 1):
            related.append(index - 1)
        for other in aliases(data, related):
            owner[other] = index
    native_events = tuple(
        event
        for i in owner
        for event in (f"recursing to lookup {i} ".encode(), f"start lookup {i} ".encode())
    )

    def inspect(text):
        normal = sample(data, [text])[0][text]
        events = []

        def record(message, tape):
            events.append((message, tape))

        record.events = (*native_events, f"recursing to lookup {OPEN} ".encode())
        assert sample(data, [text], observer=record)[0][text] == normal
        direct, openings = [], []
        for message, tape in events:
            assert not message.startswith(b"start lookup "), message
            fields = message.split()
            index, pos = int(fields[3]), int(fields[-1])
            if index == OPEN:
                index = tape[pos + 2] - 1
                if index not in TARGETS:
                    continue
                assert tape[pos : pos + 4] == (35, 0, index + 1, 0)
                assert ANSWER + INNER in tape[:pos]
                openings.append(index)
            else:
                assert ANSWER + INNER not in tape[:pos]
                direct.append((owner[index], tape[pos]))
        return normal, direct, Counter(openings)

    # Exercise every calculator table in both roles. Even the short and
    # long dividers have distinct paths, depending on their operands.
    used = set()
    for expression in ("(37+13)*20-1=", "8/2=", "37/13="):
        outer, native, reads = inspect("BOOT" + expression)
        inner, calls, decoded = inspect("BOOT;@F:BOOT" + expression)
        assert outer and inner and not calls and not reads
        same = {index for index, _ in native}
        assert same == set(decoded) and same
        used.update(same)
        print(expression, "outer direct only, inner interpreted only", sorted(same))
    assert used == set(TARGETS)

    def intervention(target, glyph, replacement, expr, reverse, old, new):
        # The alternate argument selects another real output from the same
        # table. It never changes the original expression or its caption.
        cell = word_address(table, target, glyph)
        other = word_address(table, target, replacement)
        before, after = table.word(cell), table.word(other)
        assert before != after
        edited = bytearray(data)
        write(edited, cell, after)
        checksums(edited)

        pair = two(expr, expr)
        left, right = two(expr, reverse), two(reverse, expr)
        neither = two(reverse, reverse)
        outer = "BOOT" + expr + "="
        inner = f"BOOT;@FontComputer:BOOT{expr}="
        plain, direct, reads = inspect(pair)
        assert plain == output(expr, old, expr, old)
        assert (target, glyph) in direct and reads[target]
        shown, native, decoded = inspect(outer)
        assert shown == tuple(calculator(FULL, expr + "=", old))
        assert (target, glyph) in native and not decoded
        shown, native, decoded = inspect(inner)
        assert shown[1:] == tuple(calculator(INNER, expr + "=", old))
        assert not native and decoded[target]

        actual = sample(bytes(edited), [pair, left, right, neither, outer, inner])[0]
        assert actual[pair] == output(expr, new, expr, new)
        assert actual[left] == output(expr, new, reverse, old)
        assert actual[right] == output(reverse, old, expr, new)
        assert actual[neither] == output(reverse, old, reverse, old)
        assert actual[outer] == tuple(calculator(FULL, expr + "=", new))
        assert actual[inner][1:] == tuple(calculator(INNER, expr + "=", new))
        print(
            f"Lookup {target}, operand {glyph}, GSUB byte {cell-table.list+10}, "
            f"word {before} -> {after}, {expr} shows {old} -> {new} in either window. "
            f"{reverse} still shows {old}. Direct calls {sum(k==target for k,_ in direct)}, "
            f"inner opens {reads[target]}."
        )

    # Column 3+4 to column 3+5. Reversing the operands reaches a different slot.
    intervention(ZIP, 38067, 38068, "3+4", "4+3", "7", "8")
    # The units column in 12 - 5 adds 2 and the nine's complement of 5.
    # Substituting the complement of 4 changes the result after borrowing.
    intervention(ZIP, 38058, 38057, "12-5", "13-6", "7", "8")
    # An identical final sum reached entirely through the multiplication path
    # is a control for decimal carry and digit emission.
    intervention(CARRY, 38029, 38030, "3+4", "1*7", "7", "8")
    # Replace a 6 times 7 column with the 6 times 8 column. Both have carry 4.
    intervention(PRODUCT, 56763, 56863, "6*7", "7*6", "42", "48")
    intervention(599, 38021, 38019, "8/2", "12/3", "4", "3")
    intervention(718, 38903, 38904, "104/13", "16/2", "8", "9")

    product_coverage(data)

    text = two("12*34", "76+47")
    shown, direct, reads = inspect(text)
    assert shown == output("12*34", "408", "76+47", "123")
    assert PRODUCT in {k for k, _ in direct} and not reads[PRODUCT] and reads[CARRY]
    print("Mixed operations: outer 12*34=408 and inner 76+47=123, including decimal carries.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("font", nargs="?", type=Path, default=ROOT / "FontComputer.ttf")
    print("HarfBuzz", version().decode())
    verify(parser.parse_args().font.read_bytes())
