"""Test finished fonts by calling the unmodified HarfBuzz shared library."""

from hashlib import sha256
from pathlib import Path
import struct

from move import BASE, COUNT, ROOT, repack
from shaper import CASES, SUM, Layout, sample, version
from trace import prove


# Recorded with HarfBuzz 10.2.0 on the earlier FontComputer.ttf
# (SHA-256 b6d3d0ac61649ff2d41012b86429e9f53ce19e2745366f809f1921cfe36940ad).
REFERENCE = "399e7db0eeec0cd2939e54a338ba07370b451eddc56e875c3bdf4d72c9e7775a"


def digest(outputs):
    """Hash each input, its glyph count, and all glyph IDs in case order."""
    h = sha256()
    for case in CASES:
        h.update(case.encode() + b"\0")
        ids = outputs[case]
        h.update(struct.pack(f">{1 + len(ids)}H", len(ids), *ids))
    return h.hexdigest()


def main():
    data = Path("FontComputer.ttf").read_bytes()
    original = sample(data, CASES)[0]
    print(f"HarfBuzz {version().decode()}. {len(CASES)} inputs.")
    assert digest(original) == REFERENCE, digest(original)
    print("Glyph sequences match the reference digest.")
    reached = set()
    counts = set()
    for seed in range(20):
        variant = repack(data, seed)
        t = Layout(variant)
        sub, = t.subtables(ROOT, 5)
        rows = t.word(sub + 4)
        counts.add(rows)
        keys = []
        for ordinal in range(rows-COUNT, rows):
            rule_set = sub + t.word(sub + 6 + 2*ordinal)
            rule = rule_set + t.word(rule_set + 2)
            keys.append(t.word(rule + 6))
        assert len(set(keys)) == COUNT
        reached.update(keys)
        result = sample(variant, CASES)[0]
        failed = [line for line in CASES if result[line] != original[line]]
        assert not failed, (seed, failed)
        print(f"Seed {seed:2d}, {rows} offsets, last active row {rows-1}, "
              f"lookup {keys[9]} for PC 9. All {len(CASES)} outputs matched.")
        if seed == 8:
            prove(variant, "Repacked control block", original[SUM])
    assert len(counts) == 9 and len(reached) == 36
    print(f"{len(reached)} distinct child IDs selected across the 20 layouts.")


if __name__ == "__main__":
    main()
