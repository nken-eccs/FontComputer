"""Cross-check the static graph against a real run, excluding GPOS."""
from pathlib import Path

from census import Census
from shaper import SUM, sample


def verify(data):
    scan = Census(data)
    assert scan.features["ccmp"] == scan.roots
    reachable_headers = {scan.headers[i] for i in scan.reachable}
    assert len(scan.roots) < len(scan.reachable) < len(scan.headers)
    assert len(reachable_headers) < len(scan.lookups) < len(scan.headers)
    assert all({target for _, target in item.calls} <= scan.reachable
               for h, item in scan.lookups.items() if h in reachable_headers)
    assert any(1304 in group for group in scan.cycles())
    assert {kind for h in reachable_headers for kind, fmt in scan.lookups[h].formats} == {
        1, 2, 4, 5, 6, 8
    }
    print(len(scan.reachable), "structurally reachable lookup IDs,",
          len(reachable_headers), "distinct headers.")

    for line in ("BOOT;@F:BOOT", SUM):
        active = False
        visits, calls = [], []

        def observe(message, ids):
            nonlocal active
            if message.startswith(b"start table GSUB"):
                active = True
            elif message.startswith(b"end table GSUB"):
                active = False
            elif active and message.startswith(b"start lookup "):
                visits.append(int(message.split()[2]))
            elif active and message.startswith(b"recursing to lookup "):
                calls.append(int(message.split()[3]))

        observe.events = (b"start table ", b"end table ", b"start lookup ", b"recursing to lookup ")
        result = sample(data, [line], observer=observe)[0]
        assert result == sample(data, [line])[0]
        assert tuple(visits) == scan.roots and calls
        assert set(calls) <= scan.reachable
        print(line, len(visits), "roots visited,", len(calls), "nested calls,",
              len(set(calls)), "different nested targets.")


if __name__ == "__main__":
    verify(Path("FontComputer.ttf").read_bytes())
