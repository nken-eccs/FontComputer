"""Check the legacy three-word shortcut and its interpreted Four actions."""

from pathlib import Path

from prefix import checksums
from shaper import Layout, sample, write

ROOT = Path(__file__).resolve().parents[1]


def verify(data, run=sample):
    word = "BOOTBOOTBOOT"
    inputs = [f"{word}{x}*{y}=" for x in range(10) for y in range(10)]
    out = run(data, [word, *inputs])[0]
    registers = (0,) * 43
    packet = (3, 4, 1, 100, 101, 101, 102, 3, 1, 101, 101, 102, 100, 101, 101)
    assert out[word] == (*registers, *packet, 3003)
    for k, line in enumerate(inputs):
        x, y = divmod(k, 10)
        tens, units = divmod(x * y, 10)
        expected = (5403, 13958 + x, 13984, 13990 + y, 14017, 14022 + tens, 14038 + units)
        assert out[line] == (*registers, *packet, *expected), line
    print("Checked the legacy triple boot and 100 single-digit products.")

    t = Layout(data)
    twelve, eight, four = t.subtables(132, 5)
    load, = t.subtables(134, 2)
    assert load + t.word(load + 6) + 2 == four
    assert t.word(twelve + 2) == 12 and t.word(eight + 2) == 8
    action = four + 6 + 2 * t.word(four + 2)
    assert (t.word(action), t.word(action + 2)) == (3, 133)
    for offset, value, suffix in (
        (action + 2, 134, (100, 101, 101, 102)),
        (action, 1, (100, 3006, 101, 102)),
    ):
        other = bytearray(data)
        write(other, offset, value)
        checksums(other)
        result = run(bytes(other), [word])[0][word]
        assert result[-4:] == suffix
    print("Editing Four's live action moved or suppressed the legacy inner substitution.")


if __name__ == "__main__":
    verify((ROOT / "FontComputer.ttf").read_bytes())
