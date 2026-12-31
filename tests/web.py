"""Export the two experiments as small patches against the published font."""

from hashlib import sha256
import json
from math import sin
from pathlib import Path
from struct import unpack
import sys

from readers import install
from run import INNER, LEFT, assemble, calculator, graph, quantize, screen_glyphs as glyphs
from shaper import Layout, sample, write
from split import POINTER, prepare


def changes(before, after):
    """Coalesce nearby changes into short arrays of big-endian words."""
    spans = []
    for i, (a, b) in enumerate(zip(before, after, strict=True)):
        if a == b:
            continue
        start = i & ~1
        if not spans or start > spans[-1][1] + 12:
            spans.append([start, start + 2])
        else:
            spans[-1][1] = start + 2
    patches = []
    restored = bytearray(before)
    for start, end in spans:
        words = unpack(f">{(end - start) // 2}H", after[start:end])
        patches.append([start, *words])
        restored[start:end] = after[start:end]
    assert restored == after
    return patches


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
        trial = bytearray(data)
        for position, *words in fixture["common"] + test["patches"]:
            for i, word in enumerate(words):
                write(trial, position + 2 * i, word)
        for value, right in zip(test["values"], outputs, strict=True):
            write(trial, test["position"], value)
            result = sample(trial, lines)[0]
            assert result == dict.fromkeys(lines, tuple(left + right)), (name, value)
            print(name, value, "matched all glyphs in all four spellings.")


def fixture(data):
    program = assemble()
    t = Layout(data)
    image = program.image()
    assert image == data[t.list - 10:t.list - 10 + len(image)]

    # The shared fixture routes only the inner machine through PC 35.
    base = prepare(data, program)
    offsets = [t.word(t.entry(program.first[f"vm plus {i}"])) for i in (1, 2)]

    # Read the actual format and range count from the last reader's Coverage.
    trial = bytearray(base)
    address, pointer = install(trial)
    reader = program.first["memory 127"]
    write(trial, pointer, reader)
    body, = t.subtables(reader, 1)
    cov = body + t.word(body + 2)
    assert (t.word(cov), t.word(cov + 2)) == (2, 1)
    first = t.word(cov + 4) + (cov - body - 6) // 2
    return {
        "sha256": sha256(data).hexdigest(),
        "common": changes(data, base),
        "lookup": {
            "patches": [],
            "lookup": POINTER,
            "position": t.entry(POINTER),
            "values": offsets,
        },
        "reader": {
            "patches": changes(base, trial),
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
