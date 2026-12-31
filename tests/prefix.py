"""Show why native lookup execution cannot reveal arbitrary GSUB header addresses."""

from pathlib import Path
from struct import pack_into

from fontTools.ttLib.sfnt import calcChecksum
from shaper import CASES, Layout, sample, version, write


def checksums(data):
    """Repair the sfnt checksums on our in-memory variant."""
    table = Layout(data)
    entries = {data[p:p + 4].decode("ascii"): p for p in range(12, 12 + 16 * table.word(4), 16)}
    pos = entries["GSUB"]
    start, size = table.long(pos + 8), table.long(pos + 12)
    pack_into(">I", data, pos + 4, calcChecksum(data[start:start + size]))
    adjust = table.long(entries["head"] + 8) + 8
    pack_into(">I", data, adjust, 0)
    pack_into(">I", data, adjust, (0xB1B0AFBA - calcChecksum(data)) & 0xFFFFFFFF)
    assert calcChecksum(data) == 0xB1B0AFBA


def verify(data):
    table = Layout(data)
    base = table.list - 10
    assert data[base:base + 4] == b"\x00\x01\x00\x00"
    first = table.word(base + 4)
    # The sole DFLT record links to its Script and default LangSys through
    # offsets within this 18-byte block. Both locations are within page zero.
    assert table.word(base + 6) - first == 18
    script = data[base + first:base + first + 18]
    assert script == bytes.fromhex("0001 44464c54 0008 0004 0000 0000 0000 0000")
    second = first - len(script)
    assert data[base + second:base + first] == bytes(len(script))
    a = bytearray(data)
    a[base + second:base + first] = script
    b = a.copy()
    write(b, base + 4, second)
    assert a != b and a[:base + 4] == b[:base + 4] and a[base + 6:] == b[base + 6:]
    assert a[base + first:base + first + 18] == b[base + second:base + second + 18]
    checksums(a)
    checksums(b)
    reference = sample(data, CASES)[0]
    assert sample(a, CASES)[0] == sample(b, CASES)[0] == reference
    print("ScriptList offsets", first, "and", second,
          "differ only at GSUB + 4. Both copies matched all", len(CASES), "inputs.")
    # A positive control: changing one accessible word in the lookup
    # directory changes the inner result without touching ScriptList.
    c = b.copy()
    second_add = next(i for i in range(table.word(table.list))
                      if table.word(table.header(i)) == 7
                      and table.word(table.header(i) + 4) == 1
                      and table.word(table.header(i) + table.word(table.header(i) + 6) + 2) == 1
                      and any(data[sub:sub + 16] == bytes.fromhex("0001 0006 0002 0002 0001 0000 fffd 0000")
                              for sub in table.subtables(i, 1)))
    write(c, table.entry(56), table.word(table.entry(second_add)))
    checksums(c)
    line = "BOOTPLOT SIN(X);@F:BOOT3+4="
    original = sample(b, [line])[0][line]
    edited = sample(c, [line])[0][line]
    assert original[:138] == edited[:138] and original[138:] != edited[138:]
    print("Changing the offset at LookupList[56] changed only the inner window.")


if __name__ == "__main__":
    print("HarfBuzz", version().decode())
    verify(Path("FontComputer.ttf").read_bytes())
