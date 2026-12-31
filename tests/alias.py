"""Check fontTools' decoding of every distinct lookup and every reader."""

from argparse import ArgumentParser
from io import BytesIO
from pathlib import Path
from struct import unpack_from

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.otBase import OTTableReader
from fontTools.ttLib.tables.otTables import Lookup

from shaper import Layout


def verify(data):
    """Decode one lookup at a time. Many directory entries share a header."""
    layout = Layout(data)
    with TTFont(BytesIO(data), lazy=True) as font:
        raw = font.getTableData("GSUB")
        base = font.reader.tables["GSUB"].offset
        reader = OTTableReader(raw, tableTag="GSUB")
        assert raw == data[base : base + len(raw)]
        names = font.getGlyphOrder()
        directory = layout.list - base
        assert directory == 10
        pages, remainder = divmod(len(raw) - directory, 65536)
        assert remainder == 0

        # The control reader covers a suffix of the directory reader's
        # page. Check both views, counting the underlying bytes only once.
        start = layout.entry(12)
        windows = {1307: start, 1306: layout.list + 14350}
        for page in range(1, pages):
            windows[1315 + page] = layout.list + page * 65536

        seen = set()
        count = layout.word(layout.list)
        for number in range(count):
            header = layout.header(number)
            if header in seen and number not in windows:
                continue
            seen.add(header)
            lookup = Lookup()
            lookup.decompile(reader.getSubReader(header - base), font)
            assert lookup.LookupType == layout.word(header)
            assert len(lookup.SubTable) == layout.word(header + 4)
            if number not in windows:
                continue

            (subtable,) = lookup.SubTable
            if lookup.LookupType == 7:
                assert subtable.ExtensionLookupType == 1
                subtable = subtable.ExtSubTable
            else:
                assert lookup.LookupType == 1

            (body,) = layout.subtables(number, 1)
            first = windows[number]
            assert layout.word(body) == 2 and body + 6 == first
            page, offset = divmod(first - layout.list, 65536)
            end = layout.list + (page + 1) * 65536
            size = (end - first) // 2
            assert len(subtable.mapping) == layout.word(body + 4) == size
            cov = body + layout.word(body + 2)
            assert first <= cov and cov + 10 <= end and (cov - first) % 2 == 0
            # Each reader maps five of its own inputs to the five words
            # of its Coverage, including the range that selects them.
            address = 32766 if page == 1 else offset // 2
            assert unpack_from(">5H", data, cov) == (2, 1, address, address + size - 1, 0)
            words = unpack_from(f">{size}H", data, first)
            for glyph, word in enumerate(words, address):
                assert subtable.mapping[names[glyph]] == names[word], (number, glyph)

        assert max(windows) < count
        total = (base + len(raw) - start) // 2
        print(f"Decoded {len(seen)} distinct headers for {count} directory entries.")
        print(f"Checked {total} unique words across {len(windows)} readers.")
        print(f"The first word is at GSUB + {start - base} (LookupList entry 12).")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, default=Path("FontComputer.ttf"))
    verify(parser.parse_args().font.read_bytes())
