"""Measure the limits of the controller with real shape calls."""
from pathlib import Path
import context
import formats
from shaper import EDIT, SUM, Layout, sample, write


def first_record(data):
    # Exit immediately after rewriting the second input. Both machines
    # must leave the same evidence on the tape, with no further countdown.
    for fmt in (1, 3):
        test = context.repack(data, context=fmt, counter=8626, first_index=True,
                              continuation=5511)
        layout = Layout(test)
        table, = layout.subtables(context.REMAP, 1)
        for value in (8626, 8611):
            write(test, table + 6, value)
            result = sample(test, [EDIT])[0][EDIT]
            remaining = [v for v in result if v in context.COUNTERS]
            assert remaining == [value, value]
            print("Context format", fmt, "first record at index 1 leaves", remaining)


def sequences(data):
    # Check every count through three groups, on two actual documents.
    # A mere length check would miss a repeated or reversed output.
    cases = (SUM, EDIT)
    baseline = sample(data, cases)[0]
    for count in range(2, 146):
        tail = tuple(range(20000, 20000 + count - 2))
        test = formats.repack(data, tail=tail)
        result = sample(test, cases)[0]
        for text in cases:
            expected = tuple(v for gid in baseline[text] for v in
                             ((gid, *tail) if gid in (5020, 5021, 5022) else (gid,)))
            assert len(expected) == len(baseline[text]) + 2 * len(tail)
            if count <= 144:
                assert result[text] == expected, (text, count)
            else:
                print(f"Beyond three groups, {count} words, {text}",
                      "matched" if result[text] == expected else "DIFFERS")
    print("Output counts 2 to 144 in order on both inputs. 286 matches.")


if __name__ == "__main__":
    data = Path("FontComputer.ttf").read_bytes()
    first_record(data)
    sequences(data)

