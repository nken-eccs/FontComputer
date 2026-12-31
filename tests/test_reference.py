"""Compare the independent GSUB model with HarfBuzz on the shipped font."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from shaper import CASES, sample, version


def verify(model, font):
    data = font.read_bytes()
    expected = sample(data, CASES)[0]
    run = subprocess.run([model, font], input="\n".join(CASES) + "\n",
                         capture_output=True, text=True, check=True)
    for line, row in zip(CASES, run.stdout.splitlines(), strict=True):
        assert tuple(map(int, row.split())) == expected[line], line
    print("All", len(CASES), "final glyph streams agree with HarfBuzz", version().decode())

    # Compare the entire tape immediately before each nested lookup.
    calls = []
    active = False

    def observe(message, ids):
        nonlocal active
        if message.startswith(b"start table GSUB"):
            active = True
        elif message.startswith(b"end table GSUB"):
            active = False
        elif active and message.startswith(b"recursing to lookup "):
            words = message.split()
            calls.append((int(words[3]), int(words[-1]), *ids))

    observe.events = (b"start table ", b"end table ", b"recursing to lookup ")
    line = "BOOT;@F:BOOT"
    result = sample(data, [line], observer=observe)[0]
    assert result[line] == expected[line] and calls
    trace = subprocess.run([model, font, "--trace"], input=line + "\n",
                           capture_output=True, text=True, check=True)
    assert tuple(map(int, trace.stdout.split())) == expected[line]
    for index, (call, row) in enumerate(zip(calls, trace.stderr.splitlines(), strict=True)):
        assert call == tuple(map(int, row.split())), index
    print(line, len(calls), "nested calls agree on lookup ID, position, and every glyph.")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        binary = Path(tmp) / "reference"
        source = Path(__file__).with_name("reference.cpp")
        subprocess.run(["c++", "-O2", "-std=c++17", str(source), "-o", str(binary)], check=True)
        verify(binary, Path("FontComputer.ttf"))
