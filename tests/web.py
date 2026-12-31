"""Derive the browser experiments from the current font and check both screens."""

from hashlib import sha256
import json
from math import sin
from pathlib import Path
import sys

from readers import reset
from run import INNER, LEFT, assemble, calculator, graph, quantize, screen_glyphs as glyphs
from machine import HOST, PC
from prefix import checksums
from shaper import Layout, SUM, sample, write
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

    # Reproduce the relocation experiment with both spellings of the selector.
    test = fixture["dispatch"]
    start, dest = test["positions"]
    size = test["length"]
    moved = bytearray(data)
    assert not any(moved[dest:dest + size])
    moved[dest:dest + size] = data[start:start + size]
    write(moved, test["entry"], test["offsets"][1])
    edited = moved.copy()
    write(edited, dest + test["field"], test["values"][1])
    restored = edited.copy()
    write(restored, test["entry"], test["offsets"][0])
    variants = (data, moved, edited, restored)

    lines = [SUM, SUM.replace("@F:", "@FontComputer:")]
    left = calculator(LEFT, "3+4=", "7")
    for i, variant in enumerate(variants):
        if i:
            checksums(variant)
        right = literal if i == 2 else answer
        assert sample(variant, lines)[0] == dict.fromkeys(lines, tuple(left + right))
    print("All four dispatch states matched every glyph in both spellings.")


def decoder(t, index):
    """Find the start key in the decoder's output for the first program counter."""
    header = t.header(index)
    body, = t.subtables(index, 2)
    coverage = body + t.word(body + 2)
    assert t.word(header) == 2 and t.word(body) == 1
    assert (t.word(coverage), t.word(coverage + 2)) == (2, 1)
    assert t.word(coverage + 4) <= PC <= t.word(coverage + 6)
    row = PC - t.word(coverage + 4) + t.word(coverage + 8)
    sequence = body + t.word(body + 6 + 2 * row)
    assert t.word(sequence) == 2 and t.word(sequence + 4) == HOST
    return {
        "lookup": index,
        "entry": t.entry(index),
        "positions": [header, t.list + 21000],
        "offsets": [header - t.list, 21000],
        "length": coverage + 10 - header,
        "field": sequence + 4 - header,
        "values": [HOST, HOST + 1],
    }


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
        "dispatch": decoder(t, program.first["vm start"]),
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
