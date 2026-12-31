"""Check the two physical aliases using raw addresses and fontTools' decoder."""
import struct
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.otBase import OTTableReader
from fontTools.ttLib.tables.otTables import Lookup


def verify(font):
    data = font.getTableData("GSUB")
    reader = OTTableReader(data, tableTag="GSUB")

    def word(address):
        return struct.unpack_from(">H", data, address)[0]

    base = word(8)

    def header(n):
        assert n < word(base)
        return base + word(base + 2 + 2 * n)

    def parse(n):
        obj = Lookup()
        obj.decompile(reader.getSubReader(header(n)), font)
        return obj

    def check(n, first_gid, start, length):
        lookup = parse(n)
        assert lookup.LookupType == 1 and len(lookup.SubTable) == 1
        table = header(n) + word(header(n) + 6)
        assert word(table) == 2 and word(table + 4) == length
        assert table + 6 == base + start
        mapping = lookup.SubTable[0].mapping
        assert len(mapping) == length
        for i in range(length):
            dst = mapping[font.getGlyphName(first_gid + i)]
            assert font.getGlyphID(dst) == word(base + start + 2 * i)
        print(f"Lookup {n}: checked {length} words at LookupList + {start}.")

    print(f"LookupList has {word(base)} entries.")
    check(1307, 43000, 2 + 2 * 1276, 256)
    check(1306, 38000, 15680, 912)
    for n in (0, 3, 127, 1244):
        assert all(st.mapping for st in parse(n).SubTable)
    for n in range(1276, 1304):
        a = parse(n)
        assert a.LookupType == 2 and len(a.SubTable) == 1
        (key, result), = a.SubTable[0].mapping.items()
        assert font.getGlyphID(key) == 5260 + n - 1276
        assert len(result) == 2
    print("Each initial child has one input and two output glyphs.")


if __name__ == "__main__":
    with TTFont("FontComputer.ttf", lazy=True) as f:
        verify(f)
