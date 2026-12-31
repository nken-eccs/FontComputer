"""Feed a pair to the same ligature that advances the real controller."""
from pathlib import Path

from extend import NEW_ACTION, NEW_PC
from formats import HOST, action
from move import BASE, ROOT, WINDOW, w
from run import INNER, LEFT, assemble, calculator, screen_glyphs as glyphs
from shaper import CASES, SUM, Layout, sample, version, write
from split import prepare
from readers import Startup, reset


def active_commit(t):
    """Find the actual commit-entry ligature in the active feature list."""
    gsub = t.list - 10
    features = gsub + t.word(gsub + 6)
    assert t.word(features) == 1
    feature = features + t.word(features + 6)
    for i in range(t.word(feature + 2)):
        number = t.word(feature + 4 + 2 * i)
        h = t.header(number)
        if t.word(h) != 7 or t.word(h + 4) != 1:
            continue
        extension = h + t.word(h + 6)
        if t.word(extension + 2) != 4:
            continue
        body, = t.subtables(number, 4)
        cov = body + t.word(body + 2)
        if t.data[cov:cov + 6] != w(1, 1, 5600):
            continue
        group = body + t.word(body + 6)
        for j in (1, 2):
            lig = group + t.word(group + 2 + 2 * j)
            assert t.data[lig:lig + 6] == w(5260 + j, 2, 5500 + j)
        return number, body
    raise AssertionError("Missing active commit-entry lookup")


def install(data, program):
    out = prepare(data, program)
    t = Layout(out)
    number, body = active_commit(t)
    assert t.header(number) == t.header(program.first["commit entry"])
    assert next(Layout(data).subtables(number, 4)) == body

    # Only the guest starts at PC 35. First expand the PC into a pair,
    # then collapse it with the host scheduler's own ligature, and finally
    # pass that glyph to the unmodified lookup used by the entry point.
    root, = t.subtables(ROOT, 5)
    group = root + t.word(root + 6 + 2 * NEW_PC)
    rule = t.list + WINDOW + 3000
    write(out, group + 2, rule - group)
    out[rule:rule + 16] = w(1, 3, 0, NEW_ACTION, 0, number, 0, BASE)
    seed, = t.subtables(NEW_ACTION, 2)
    block = action(HOST + NEW_PC, (5600, 5501))
    out[seed:seed + len(block)] = block
    print("Active Type 4 lookup", number, "at LookupList +", body - t.list)
    return out, seed + 12, number


def verify_normal(data, program):
    """Observe two real return addresses without changing the TTF."""
    t = Layout(data)
    number, body = active_commit(t)
    root, = t.subtables(ROOT, 5)
    tick = program.first["vm tick"]
    decoder = program.first["vm decrement 1"]
    increment = program.first["vm plus 1"]
    assert program.image() == data[t.list - 10:t.list + 128 * 65536]
    returns = []
    clocks = []
    for pc in (1, 2):
        group = root + t.word(root + 6 + 2 * pc)
        rule = group + t.word(group + 2)
        commit = t.word(rule + 14)
        assert data[rule:rule + 20] == w(1, 4, 0, decoder, 0, ROOT, 0, commit, 0, BASE + pc)
        assert commit in program.roots
        assert program.order[commit - program.count] == "commit " + program.program_order[pc-1]
        returns.append((rule + 12 - t.list) // 2)
        clocks.append(commit)
    assert clocks[0] == number
    calls = []
    results = []
    saved = []
    commits = []

    def observe(message, ids):
        if message.startswith(startup.events):
            startup(message, ids)
        if message.startswith(f"end lookup {number} ".encode()):
            commits.append(ids)
        if not message.startswith(b"recursing ") or 44002 not in ids:
            return
        p = ids.index(44002)
        stack = []
        i = p
        while i >= 4 and ids[i-4] == 43200:
            stack.insert(0, ids[i-3])
            i -= 4
        # A tick recursively walks the stack. Count only its outer visit.
        if int(message.split()[-1]) != i:
            return
        if not saved or tuple(stack) != saved[-1]:
            saved.append(tuple(stack))
        if ids[p + 1] == 1:
            calls.append((len(stack), ids[p + 4], ids[p + 2]))
        if ids[p + 1] == 12:
            item = (len(stack), *ids[p+4:p+6])
            if not results or results[-1] != item:
                results.append(item)

    observe.events = (f"recursing to lookup {tick} ".encode(),
                      f"end lookup {number} ".encode())
    address, bank = reset(data, program)
    for text in ("BOOT;@F:BOOT", SUM):
        startup = Startup(program)
        calls.clear()
        saved.clear()
        results.clear()
        commits.clear()
        traced = sample(data, [text], observer=observe)[0]
        assert traced == sample(data, [text])[0]
        boot = startup.check(t.word(bank), program.first["memory 127"], t.word(address), 1)
        assert calls == [
            (0, ROOT, 5262), (0, decoder, 5262), (0, ROOT, 5261),
            (1, decoder, 5261), (1, ROOT, 5260),
            (2, increment, 5260), (2, BASE, 5261),
            (1, clocks[0], 5600), (1, BASE + 1, 5261),
            (0, clocks[1], 5601), (0, BASE + 2, 5262),
        ], calls
        a, b = returns
        assert saved == [(), (b,), (b, a), (b,), ()], saved
        assert results == [(2, 5600, 5501), (1, 5601, 5502), (0, 5602, 5503)]
        assert len(commits) == 1 and 5261 in commits[0]
        print(text, "interpreted startup (lookup, key, SequenceIndex)", boot)
        print(text, "unchanged font. Calls (depth, lookup, key)", calls)
        print("Return stack in word offsets", saved)
        print("Returned (depth, operation, continuation)", results)



def main():
    data = Path("FontComputer.ttf").read_bytes()
    program = assemble()
    verify_normal(data, program)
    trial, word, number = install(data, program)
    assert Layout(trial).word(word) == 5501
    baseline = sample(data, CASES)[0]
    computed = sample(trial, CASES)[0]
    failed = [s for s in CASES if baseline[s] != computed[s]]
    assert not failed, (failed, computed[failed[0]][:40])
    print("All", len(CASES), "original inputs matched.")

    expr = "3+4="
    text = [glyphs.edit(2, c) for c in "BOOT" + expr]
    literal = [glyphs.EDITOR + 5, *text, glyphs.E_CARET + len(text)]
    left = calculator(LEFT, expr, "7")
    for i, right in enumerate((calculator(INNER, expr, "7"), literal), 1):
        write(trial, word, 5500 + i)
        frames = []
        commits = []

        def trace(message, ids):
            if message.startswith(b"end lookup ") and 44035 in ids:
                p = ids.index(44035)
                if ids[p + 1] == 12:
                    frames.append(ids[p:p + 6])
            if message.startswith(f"end lookup {number} ".encode()):
                commits.append(ids)

        actual = sample(trial, [SUM], observer=trace)[0][SUM]
        assert actual == sample(trial, [SUM])[0][SUM] == tuple(left + right)
        assert frames == [(44035, 12, 5260 + i, 0, 5599 + i, 5500 + i)]
        assert len(commits) == 1 and 5261 in commits[0], commits
        print("Guest input", (5600, 5500 + i), "became", frames[0][2],
              "and the host reached 5261. Outer 7. Inner",
              "7." if i == 1 else "literal BOOT3+4=.")


if __name__ == "__main__":
    print("HarfBuzz", version().decode())
    main()
