"""Reuse Main's real Eight program for a literal third BOOT.

The outer command zeroes its register glyphs and recursively invokes Main
at its second word. Eight expands its first glyph into nine, including the
actual Four Context, and dispatches its live action through the boot page.
Rise advances its returned launch token and the existing calculator still
handles any suffix. The third boot no longer simulates all eight letters
one interpreter instruction at a time.
"""
from boot import RESERVED
from tables import ctx, w


def install(s):
    twelve, eight, four = s.bodies(RESERVED)
    init, = s.bodies(RESERVED + 7)
    assert [s.read(twelve + 2 * j) for j in range(3)] == [3, 12, 7]
    assert s.read(eight + 2) == 8 and s.read(four + 2) == 4
    seq = init + s.read(init + 6)
    assert s.read(seq) == 40
    s.write(seq + 2, bytes(80))
    records = twelve + 6 + 12 * 2
    assert s.read(records + 14) == RESERVED + 7
    # A second context starts at the expanded Eight packet. Its terminal
    # occupies slot 15. Using a new context keeps all indices in bounds
    # even for renderers that check them against the original input size.
    drive = s.read(records + 18)
    old, = s.bodies(drive)
    assert s.read(old) == 3 and s.read(old + 4) == 144
    finish = ctx([range(65534)] * 15 + [3002], [(15, RESERVED + 6), (15, RESERVED + 8)])
    assert len(finish) <= 6 + 2 * s.read(old + 2) + 4 * s.read(old + 4)
    s.write(old, finish)
    s.write(twelve + 4, w(6))
    s.write(records + 12, w(4, RESERVED, 4, drive, 3, RESERVED + 7))
