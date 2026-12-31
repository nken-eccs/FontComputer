"""Repack only the native control tables of an already built TTF."""

from random import Random
import struct
from shaper import Layout, write

ROOT = 1304
BASE = 1276
WINDOW = 15680
SIZE = 6000  # Space for the random fixture, inside page zero.
COUNT = 28


def w(*xs):
    return struct.pack(f">{len(xs)}H", *xs)


def repack(data, seed):
    t = Layout(data)
    rng = Random(seed)
    out = bytearray(data)
    start = t.list + WINDOW
    out[start:start + SIZE] = bytes(SIZE)
    lo = start

    def append(block, gap=3):
        nonlocal lo
        lo += rng.randrange(gap + 1) * 2
        pos = lo
        out[pos:pos + len(block)] = block
        lo += len(block)
        return pos

    def shuffle():
        return rng.sample(range(COUNT), COUNT)

    # Exchange the identities independently of header and body locations.
    extra = seed % 9
    rule_ids = rng.sample([*range(BASE, BASE + COUNT), *range(1308, 1316)], COUNT)
    # Spare LookupList rows outside the original range get used by this
    # image. Redirect the unselected rows to a header that is still live.
    for i in set(range(BASE, BASE + COUNT)) - set(rule_ids):
        write(out, t.entry(i), 32716)
    header = append(w(5, 0, 1, 0), 10)
    write(out, t.entry(ROOT), header - t.list)
    body = append(w(1, 0, COUNT + extra) + bytes(2 * (COUNT + extra)))
    write(out, header + 6, body - header)
    sets = {}
    for i in shuffle():
        sets[i] = append(w(1, 0))
        write(out, body + 6 + 2 * (i + extra), sets[i] - body)
    for i in shuffle():
        p = append(w(1, 1, 0, rule_ids[i]))
        write(out, sets[i] + 2, p - sets[i])
    cov = append(w(2, 1, 5260 - extra, 5260 + COUNT - 1, 0))
    write(out, body + 2, cov - body)
    heads = {}
    for i in shuffle():
        heads[i] = append(w(2, 0, 1, 0))
        write(out, t.entry(rule_ids[i]), heads[i] - t.list)
    bodies = {}
    for i in shuffle():
        bodies[i] = append(w(1, 0, 1, 0))
        write(out, heads[i] + 6, bodies[i] - heads[i])
    for i in shuffle():
        old = next(t.subtables(BASE + i, 2))
        origin = old + t.word(old + 6)
        dest = append(data[origin:origin+6])
        write(out, bodies[i] + 6, dest - bodies[i])
    for i in shuffle():
        dest = append(w(1, 1, 5260 + i))
        write(out, bodies[i] + 2, dest - bodies[i])
    assert lo <= start + SIZE, lo - start
    return out


