"""Locate the two words that the site can change in the published font."""

from hashlib import sha256
import json
from math import sin
from pathlib import Path
import sys

from readers import reset
from run import INNER, LEFT, assemble, calculator, graph, quantize, screen_glyphs as glyphs
from shaper import Layout, sample, write
from native import ADVANCE
from interpreter import BANK


def verify(data, fixture):
    """Replay the browser's writes and check every glyph on both screens."""
    cmd = "BOOTPLOT SIN(X);@F:BOOT3+4="
    full = cmd.replace("@F:", "@FontComputer:")
    lines = [cmd, cmd.replace(" ", ""), full, full.replace(" ", "")]
    left = graph(LEFT, "SIN(X)", lambda x: quantize(sin(x)))
    text = [glyphs.edit(2, c) for c in "BOOT3+4="]
    literal = [glyphs.EDITOR + 5, *text, glyphs.E_CARET + len(text)]
    answer = calculator(INNER, "3+4=", "7")
    assert sample(data, lines)[0] == dict.fromkeys(lines, tuple(left + answer))
    for name, outputs in (("lookup", (answer, literal)), ("reader", (literal, answer))):
        test = fixture[name]
        for value, right in zip(test["values"], outputs, strict=True):
            trial = bytearray(data)
            write(trial, test["position"], value)
            assert (trial == data) == (right == answer)
            result = sample(trial, lines)[0]
            assert result == dict.fromkeys(lines, tuple(left + right)), (name, value)
            print(name, value, "matched all glyphs in all four spellings.")


def fixture(data):
    program = assemble()
    t = Layout(data)
    image = program.image()
    assert image == data[t.list - 10:t.list - 10 + len(image)]

    address, pointer = reset(data, program)
    offsets = [t.word(t.entry(program.first[f"vm plus {i}"])) for i in (1, 2)]
    assert t.word(t.entry(ADVANCE)) == offsets[0]
    reader = program.first[f"memory {t.word(pointer) - BANK}"]
    body, = t.subtables(reader, 1)
    cov = body + t.word(body + 2)
    assert (t.word(cov), t.word(cov + 2)) == (2, 1)
    first = t.word(cov + 4) + (cov - body - 6) // 2
    assert t.word(address) == first + 1
    return {
        "sha256": sha256(data).hexdigest(),
        "lookup": {
            "lookup": ADVANCE,
            "position": t.entry(ADVANCE),
            "values": offsets,
        },
        "reader": {
            "lookup": reader,
            "position": address,
            "values": [first, first + 1],
        },
    }


if __name__ == "__main__":
    path = Path("web/lookup.json")
    font = Path("FontComputer.ttf").read_bytes()
    patch = fixture(font)
    verify(font, patch)
    if sys.argv[1:] == ["--write"]:
        path.write_text(json.dumps(patch, indent=2) + "\n")
    assert json.loads(path.read_text()) == patch
    print("The browser experiments match the current font.")
