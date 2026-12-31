"""Probe wide ContextSubst format 3 rules on a private interpreter frame."""
from pathlib import Path

from probe import DONE, ENTER, FRAME, PRIVATE, fixture
from run import assemble
from shaper import Layout, sample, version, write
from tables import ctx, multiple, storage, w


def verify(data, program):
    # Two inactive directory entries hold the context and an optional child.
    root, child = 12, 13
    inc = program.first["vm plus 1"]
    trial = fixture(data, [program.first["vm execute"]])
    layout = Layout(trial)
    for index, offset in ((root, 20000), (child, 21500)):
        write(trial, layout.entry(index), offset)
    base, target = layout.header(root), layout.header(child)
    assert not any(trial[base:target + 64])
    total = 0

    def check(label, inputs, position, expected, *subtables):
        nonlocal total
        block = storage(w(5, 0, len(subtables)), subtables)
        assert base + len(block) <= target
        trial[base:base + len(block)] = block
        frame = (FRAME, ENTER, inputs[0], 0, root, 2, 0, 0, *inputs)
        line = "".join(chr(PRIVATE + x) for x in frame)
        out = sample(trial, [line])[0][line]
        case = label, len(inputs), position
        assert out[:2] == (FRAME, DONE), (case, out)
        assert out[4:] == expected, (case, out[4:], expected)
        total += 1

    for width in range(3, 25):
        xs = tuple(range(5000, 5000 + width))
        for i in sorted({2, width - 1}):
            # Give the alternatives different effects. A miss on the last
            # input must restore the original key before the next subtable.
            changed = (*xs[:i], xs[i] + 1, *xs[i + 1:])
            hit = ctx(xs, [(i, inc)])
            check("first", xs, i, changed, hit, ctx(xs, [(0, inc)]))
            miss = ctx([*xs[:-1], 1], [(0, inc)])
            check("retry", xs, i, changed, miss, hit)

            # After changing the selected input, resume at the first cell.
            expected = (xs[0] + 1, *changed[1:])
            check("resume", xs, i, expected, ctx(xs, [(i, inc), (0, inc)]))
            for label, replacement in (("expand", [23, 33, 66]), ("delete", [])):
                block = w(2, 0, 1, 8) + multiple({xs[i]: replacement})
                trial[target:target + len(block)] = block
                expected = (xs[0] + 1, *xs[1:i], *replacement, *xs[i + 1:])
                check(label, xs, i, expected, ctx(xs, [(i, child), (0, inc)]))
    print(total, "context checks at widths 3 through 24 reached DONE with exact tapes.")


if __name__ == "__main__":
    print("HarfBuzz", version().decode())
    font = Path("FontComputer.ttf").read_bytes()
    program = assemble()
    start = Layout(font).list - 10
    image = program.image()
    assert image == font[start:start + len(image)]
    verify(font, program)
