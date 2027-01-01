"""Bring two actual document heads together before the recursive guest runs.

Adjacent exchanges carry the inner selector and its four letters to the
left, preserving both expressions. A temporary boundary glyph marks where
the exchange has to stop on the return trip.
"""
from struct import pack_into, unpack_from
from boot import BOOT
from document import chain, DOCUMENT
from glyphs import EDITOR, START, STOP, ascii_gids, raw
from machine import HOST
from tables import ctx, ligatures, multiple, single, w


def extend(p, data, read, place, *, headers=30700, body=142*65536):
    """Install after the existing short-document adapter."""
    def emit(index, kind, tables):
        nonlocal headers, body
        h = headers
        n = len(tables)
        records = 6 + 2*n
        offsets = []
        for i, table in enumerate(tables):
            if isinstance(table, int):
                # Reuse the existing extension's actual subtable.
                assert read(table) == 1 and read(table+2) == kind
                at = table + unpack_from(">I", data, table + 4)[0]
            else:
                if body % 65536 + len(table) > 65512:
                    body = ((body // 65536)+1)*65536
                at = body
                body += len(table)
                assert len(table) <= 65512 and body <= len(data)
                place(at, table)
            off = records + 8*i
            place(h + off, w(1, kind) + (at - h - off).to_bytes(4, "big"))
            offsets.append(off)
        place(h, w(7, 0, n, *offsets))
        headers += records + 8*n
        assert headers <= 31698
        assert index == 24 or read(2 + 2*index) == 32716
        pack_into(">H", data, 2 + 2*index, h)
        return index

    selected, port, launch = EDITOR+2, START+2, 3001
    text = ascii_gids
    marker = 24999
    faces = [port, selected, START + 1]
    # Each pair has the same reversible swap regardless of its meaning.
    pairs = {(x,y) for x in text for y in text + [selected]}
    pairs.update((x,y) for x in [*faces, launch] for y in text)
    slot = {k: 26000 + i for i,k in enumerate(sorted(pairs))}
    pair = emit(426, 4, list(ligatures(slot.items())))
    rows = list(slot.items())
    expand = emit(427, 2, [
        multiple({i: [y,x] for (x,y),i in rows[j:j+5000]})
        for j in range(0,len(rows),5000)
    ])
    swap = emit(429, 5, [ctx([range(65534)]*2, [(0, pair), (0, expand)])])
    finish = emit(441, 2, [multiple({x:[x,marker] for x in text})])

    # Stop at the inner selector. Unwind from the right in two-cell groups.
    move = emit(430, 5, [ctx([text, selected] + [text]*4,
                            [(i, swap) for i in range(5)])])
    gather = 432
    emit(gather, 5, [
        ctx([text]*3, [(2, gather), (1, move), (0, move)]),
        ctx([text]*2 + [selected] + [text]*4, [(6, finish), (1, move), (0, move)]),
        ctx([text, selected] + [text]*4, [(5, finish), (0, move)]),
    ])
    run = emit(433, 5, [
        ctx(BOOT + [selected] + [text]*4, [(0, 22), (0, DOCUMENT), (0, 23)]),
        ctx(BOOT*2, []),
        ctx(BOOT + [text], [(0, 21), (0, DOCUMENT), (0, 23)]),
    ])

    wire = p.first["wire"]
    end = emit(435, 2, [multiple({g: [raw(chr(i+32)), STOP, HOST]
                                 for i,g in enumerate(text)})])
    initial = emit(436, 1, [single({port: selected,
                                   START+1: EDITOR+1})])
    send = 438
    emit(send, 5, [
        ctx([text]*3, [(0, wire), (1, wire), (2, send)]),
        ctx([text]*2, [(0, wire), (1, end)]),
        ctx([text], [(0, end)]),
    ])

    # The application interface takes a canonical launch packet. Construct
    # it from the returned token only after the guest has accepted the head.
    application = emit(442, 2, [multiple({launch: BOOT})])
    restore = 439
    drop = p.first["vm pop"]
    # The returned token, not the spelling of the inner letters, decides
    # whether the editor displays a literal or starts the application.
    packet = [faces] + [text]*3 + [[*text, launch]]
    shift = [(i, swap) for i in reversed(range(5))]
    emit(restore, 5, [
        ctx(packet + [text]*2, shift + [(i+1, op) for i,op in shift] + [(2, restore)]),
        ctx(packet + [text], shift + [(1, restore)]),
        ctx([port] + [text]*3 + [launch, marker], [(5, drop), (4, application)] + [(1, drop)]*3 + [(1, send)]),
        ctx([faces] + [text]*4 + [marker], [(5, drop), (0, initial), (0,p.first["set document"])]),
    ])

    first = read(2 + 2*24)
    entries = [first+read(first + 6 + 2*i) for i in range(read(first+4))]
    emit(24, 6, [
        entries[0],
        chain([], BOOT + [selected] + [text]*4, [text], [(8, finish), (0, run), (4, restore)]),
        chain([], BOOT + [text], [], [(4, gather), (0, run), (4, restore)]),
        *entries[1:],
    ])
    return headers, body
