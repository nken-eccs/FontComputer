"""Send glyphs outside the program-counter range through real subtables."""

from pathlib import Path

from formats import CALC, EXTRA, action, repack
from move import BASE, WINDOW, w
from shaper import Layout, SUM, EDIT, sample, write


def change(data, key, kind):
    trial = repack(data, records=2)
    t = Layout(trial)
    first, = t.subtables(EXTRA, 2)
    write(trial, first + t.word(first + 6) + 2, key)
    block = w(2, 0, 1, 8) + action(key, (5609, 5509), kind)
    offset = WINDOW + 3400
    pos = t.list + offset
    assert not any(trial[pos:pos+len(block)])
    write(trial, t.entry(BASE + CALC), offset)
    trial[pos:pos+len(block)] = block
    return trial


def verify(data):
    cases = (SUM, EDIT, "BOOT;@F:BOOT")
    baseline = sample(data, cases)[0]
    keys = [0, 1, 2, 145, 5261, 8100, 8191, 8192, 11999, 12001, 16383, 16384,
            16385, 24576, 32767, 32768, 40960, 49152, 57344, 60002, 63820, 65533]
    total = 0
    for kind in ("single", "list", "range", "ranges"):
        for key in keys:
            if kind in ("list", "ranges") and key < 5:
                continue
            if kind == "ranges" and key > 65531:
                continue
            trial = change(data, key, kind)
            results = sample(trial, cases)[0]
            for case in cases:
                if results[case] != baseline[case]:
                    print(key, kind, case, results[case][-20:])
                else:
                    total += 1
    assert total == 243
    print("Coverage matches", total)


if __name__ == "__main__":
    verify(Path("FontComputer.ttf").read_bytes())

