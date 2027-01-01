"""Repair sfnt checksums for GSUB changes in private test variants."""
from struct import pack_into

from fontTools.ttLib.sfnt import calcChecksum
from shaper import Layout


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
