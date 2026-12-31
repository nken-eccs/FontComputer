"""Exhaustively verify the SingleSubst read primitive in unmodified HarfBuzz."""

from pathlib import Path
from struct import pack, pack_into, unpack_from
from argparse import ArgumentParser
from shaper import Layout, sample, version, write


def verify(data, ident=1307):
    t = Layout(data)
    body, = t.subtables(ident, 1)
    assert t.word(body) == 2
    first = body + 6 - t.list
    count = t.word(body + 4)
    page = first // 65536
    assert first + 2 * count == 65536 * (page + 1)
    cov = body + t.word(body + 2)
    assert t.word(cov) == 2 and t.word(cov + 2) == 1
    addr = t.word(cov + 4)
    assert addr == (32766 if page == 1 else (first % 65536) // 2)
    assert t.word(cov + 6) == addr+count-1 and t.word(cov + 8) == 0

    # Test fixture: map consecutive private-use characters to all address
    # glyphs, and apply just the reader. Neither table under test is changed.
    trial = bytearray(data)
    def table(tag):
        return next(t.long(i + 8) for i in range(12, 12 + 16 * t.word(4), 16)
                    if data[i:i + 4] == tag)
    cmap = table(b'cmap')
    gsub = table(b'GSUB')
    # Insert a private feature before the original LookupList. Move its
    # base in the header so every byte of the read image remains intact.
    entry = next(i for i in range(12, 12 + 16 * t.word(4), 16)
                 if data[i:i + 4] == b"GSUB")
    assert t.list == gsub + 10 and t.long(entry + 12) + gsub + 3 >= len(data)
    fixture = pack(">8H", 1, 0x6363, 0x6D70, 8, 0, 1, ident, 0)
    trial[t.list:t.list] = fixture
    pack_into(">I", trial, entry + 12, t.long(entry + 12) + len(fixture))
    write(trial, gsub + 4, t.word(gsub + 4) + len(fixture))
    write(trial, gsub + 6, 10)
    write(trial, gsub + 8, 10 + len(fixture))
    private = 0xF0000
    record = pack(">HHHHIHHIIIIII", 0, 1, 3, 10, 12, 12, 0, 28, 0, 1,
                  private, private + count - 1, addr)
    trial[cmap:cmap + len(record)] = record
    assert trial[t.list + len(fixture):] == data[t.list:]
    text = ''.join(chr(private + i) for i in range(count))
    found = sample(trial, [text])[0][text]
    expected = unpack_from(f">{count}H", data, body + 6)
    assert found == expected, f"Reader mismatch on page {page}"
    return first, count


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=128)
    parser.add_argument("--font", type=Path, default=Path("FontComputer.ttf"))
    args = parser.parse_args()
    data = args.font.read_bytes()
    t = Layout(data)
    start = 104
    cursor = start
    for i in range(args.pages):
        first, count = verify(data, 1307 if not i else 1315 + i)
        assert first == cursor
        cursor += 2 * count
    assert cursor == 65536 * args.pages
    entry = next(i for i in range(12, 12 + 16 * t.word(4), 16)
                 if data[i:i + 4] == b"GSUB")
    assert t.long(entry + 12) == cursor + 10
    for field in (4, 6):
        assert start <= t.word(t.list - 10 + field) - 10 < cursor
    for i in range(51, t.word(t.list)):
        hdr = t.header(i)
        if hdr < t.list + start:
            assert hdr - t.list in (2, 39)
            continue
        for j in range(t.word(hdr + 4)):
            pos = hdr + t.word(hdr + 6 + 2 * j)
            if t.word(hdr) == 7:
                pos += t.long(pos + 4)
            assert t.list + start <= pos < t.list + cursor, (i, pos)
    print("ScriptList, FeatureList and all checked subtable starts are in range.")
    assert t.entry(51) == t.list + start
    assert t.entry(t.word(t.list) - 1) < t.list + cursor
    print("HarfBuzz", version().decode(), "read", (cursor - start) // 2,
          "consecutive words in", args.pages, "pages through the individual readers.")
    print("LookupList byte range", start, "to", cursor - 1,
          "includes entries 51 to", t.word(t.list) - 1)
