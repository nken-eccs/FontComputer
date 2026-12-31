"""Check exactly when a Format 3 countdown must be examined again."""

from pathlib import Path
from context import COUNTERS, repack
from shaper import EDIT, SUM, sample


def verify(data):
    original = sample(data, [SUM])[0][SUM]
    minimum, maximum = COUNTERS[0], COUNTERS[-1]
    total = 0
    for lo in COUNTERS:
        for hi in range(lo, maximum + 1):
            seen = []
            interval = range(lo, hi + 1)

            def record(message, glyphs):
                if not message.startswith(b"end lookup "):
                    return
                for i, x in enumerate(glyphs):
                    if (44000 <= x < 46112 and (x - 44000) % 64 == 9
                            and glyphs[i+1:i+3] == (12, 5269)):
                        seen.append(glyphs[i+6])

            fixture = repack(data, counter=interval)
            actual = sample(fixture, [SUM], observer=record)[0][SUM]
            assert actual == original, (lo, hi)
            expected = sorted({maximum, hi, max(minimum, lo - 1)}, reverse=True)
            if lo == minimum and hi > minimum:
                expected = sorted({maximum, hi}, reverse=True)
            assert seen == expected, (lo, hi, seen, expected)

            # The alternative action exits immediately upon entering the
            # interval. An overextended cache would skip that exit.
            edited = repack(data, counter=interval, continuation=5511)
            result = sample(edited, [EDIT])[0][EDIT]
            remaining = [g for g in result if g in COUNTERS]
            assert remaining == [hi, hi], (lo, hi, remaining)
            total += 1
    print(total, "intervals. Both re-evaluation boundaries and the alternate exits matched.")


if __name__ == "__main__":
    verify(Path("FontComputer.ttf").read_bytes())
