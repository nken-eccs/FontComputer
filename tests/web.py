"""Export only the differing words needed for the browser experiment."""

from hashlib import sha256
import json
from pathlib import Path
from struct import unpack
import sys

from shaper import Layout
from split import NEW_ACTION, prepare


def fixture(data):
    normal, alternate = prepare(data)
    table = Layout(normal)
    position = table.entry(NEW_ACTION)
    # Keep the changes to the regular TTF separate from the single switch.
    spans = []
    for i, (a, b) in enumerate(zip(data, normal, strict=True)):
        if a == b:
            continue
        start = i & ~1
        if not spans or start > spans[-1][1] + 12:
            spans.append([start, start + 2])
        else:
            spans[-1][1] = start + 2
    patches = []
    restored = bytearray(data)
    for start, end in spans:
        words = unpack(f">{(end - start) // 2}H", normal[start:end])
        patches.append([start, *words])
        restored[start:end] = normal[start:end]
    assert restored == normal
    return {
        "sha256": sha256(data).hexdigest(),
        "patches": patches,
        "lookup": NEW_ACTION,
        "position": position,
        "offsets": [table.word(position), alternate],
    }


if __name__ == "__main__":
    path = Path("web/lookup.json")
    patch = fixture(Path("FontComputer.ttf").read_bytes())
    if sys.argv[1:] == ["--write"]:
        path.write_text(json.dumps(patch, indent=2) + "\n")
    assert json.loads(path.read_text()) == patch
    print("The browser uses the same LookupList variants as tests/split.py.")
