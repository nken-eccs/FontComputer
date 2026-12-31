"""Check every GSUB word exposed as a replacement in fontTools' decoder."""

from io import BytesIO
from pathlib import Path
from struct import unpack_from

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.otBase import OTTableReader
from fontTools.ttLib.tables.otTables import Lookup

from shaper import Layout


def verify(data):
    """Decode one lookup at a time and compare it with the original bytes."""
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

        start = layout.entry(51)
        cursor = start
        for page in range(pages):
            number = 1307 if page == 0 else 1315 + page
            lookup = Lookup()
            offset = layout.header(number) - base
            lookup.decompile(reader.getSubReader(offset), font)
            (subtable,) = lookup.SubTable
            if lookup.LookupType == 7:
                assert subtable.ExtensionLookupType == 1
                subtable = subtable.ExtSubTable
            else:
                assert lookup.LookupType == 1

            # Glyph IDs select consecutive words. The first two pages
            # use different starting IDs to fit in a single register.
            (body,) = layout.subtables(number, 1)
            assert layout.word(body) == 2 and body + 6 == cursor
            first = (52, 32766)[page] if page < 2 else 0
            end = layout.list + (page + 1) * 65536
            count = (end - cursor) // 2
            assert len(subtable.mapping) == layout.word(body + 4) == count
            words = unpack_from(f">{count}H", data, cursor)
            for glyph, word in enumerate(words, first):
                assert subtable.mapping[names[glyph]] == names[word], (page, glyph)
            cursor = end

        assert cursor == base + len(raw)
        print(f"Checked {(cursor - start) // 2} words across {pages} readers.")
        print(f"The first word is at GSUB + {start - base} (LookupList entry 51).")


if __name__ == "__main__":
    verify(Path("FontComputer.ttf").read_bytes())
