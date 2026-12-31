<h1 align="center">A Computer Inside a Font</h1>

<p align="center">
  <a href="https://nken-eccs.github.io/FontComputer/"><strong>Try it in your browser ↗</strong></a>
  &nbsp; · &nbsp;
  <a href="https://github.com/nken-eccs/FontComputer/raw/refs/heads/main/FontComputer.ttf">Download FontComputer.ttf</a>
</p>

<p align="center">
  <a href="https://nken-eccs.github.io/FontComputer/">
    <img src="media/demo.gif" width="532" alt="Typing BOOT opens a calculator. A second computer boots inside the first. Switching fonts reveals one line of text.">
  </a>
</p>

In a text editor, select **FontComputer** and paste this line with wrapping off.

```text
BOOTPLOT SIN(X);@F:BOOT6*7=
```

Switch fonts to reveal the text again.

## How it works

`BOOTPLOT SIN(X)` draws the sine wave. `;@F:` selects FontComputer in a second window, where `BOOT6*7=` calculates **42**.

![One line splits at the font selector. The text shaper runs the GSUB program for the outer graph. An interpreter in the font reads the same program for the inner calculator.](media/how-it-works.svg)

HarfBuzz, the text shaper, follows instructions in the font’s OpenType glyph substitution table (GSUB) to run the outer computer. To run the inner one, **the font reads those same instructions as data**.

[Change two bytes in the font ↗](https://nken-eccs.github.io/FontComputer/?doc=lookup) and watch what happens to the inner computer.

<details>
<summary><strong>How text becomes pixels</strong></summary>

HarfBuzz turns the 27 characters above into 147 glyphs in one pass. The diagram uses the 127 resulting curve segments and the outlines of glyphs `19996` and `20006` for **42**.

![The cmap maps input characters to glyph IDs. GSUB evaluates both expressions. Metrics, outlines and color layers place the graph and the answer on screen.](media/font-tables.svg)

[Table layout](src/tables.py#L173) · [Plot samples](src/desktop.py#L327) · [Decimal multiplication](src/arithmetic.py#L412) · [Glyph outlines](src/display.py#L69)

</details>

<details>
<summary><strong>How the font reads its own instructions</strong></summary>

#### What happens when an instruction moves?

Both calculators show **7** for `BOOT3+4=;@F:BOOT3+4=`. At instruction 9, both need lookup 1285. HarfBuzz finds it by reading two bytes in the font’s `LookupList`. The font reads those very bytes as the replacement for glyph 43009.

![Entry 1285 and glyph 43009 read the same two bytes. The offset 16348 leads to a lookup, then two more offsets lead to the commands.](media/gsub-trace.svg)

The two bytes `3F DC` mean 16348. The interpreter follows two more offsets of eight bytes each to find the output at 16364. Each address glyph covers two bytes, so each step advances four glyphs. The three words it reads are a count (`2`), a command to calculate (`5609`), and a request to repeat (`5509`).

We [moved the instruction](tests/trace.py) to offset 17102, leaving the original in place. Both calculators still showed **7**. Editing the old instruction had no effect. Editing the new one to skip formatting hid **both** answers.

[Shared bytes](src/native.py) · [Offset arithmetic](src/machine.py#L456) · [Instruction fetch](src/machine.py#L483) · [Loop counter](src/machine.py#L337)

#### Can we change just one computer?

The two [experimental copies](tests/split.py) give the inner computer its own starting point. They differ only in `LookupList[1315]`. Switch between the offsets to see the smaller computer give way to the very letters that started it. The outer curve stays put.

The editor uses the original TTF. The experiment [prepares both copies in memory](web/lookup.js) and asks the browser to typeset the same line in each.

</details>

<details>
<summary>Build and test FontComputer</summary>

Use Python 3.12 and the HarfBuzz shared library (`libharfbuzz0b` on Debian).

```sh
python -m pip install fonttools==4.61.1
python src/build.py
python tests/run.py
python tests/alias.py
python tests/evidence.py
python tests/extend.py
python tests/check.py
python tests/web.py
```

The [tests](tests/check.py) compare 34 inputs across 20 layouts. A [separate test](tests/extend.py) adds a rule at instruction 35 without rebuilding the interpreter. Run `python tests/web.py --write` to regenerate the browser fixture after a compatible build.

**What the font can read.** The interpreter follows the control program shared by the two computers. Its two read windows cover 256 entries of the lookup list and 1,824 bytes of control data. It supports a specific rule format, 40 program counter values, and 28 operations. HarfBuzz directly applies the underlying arithmetic, drawing, and interpreter lookups. The schedule and loop bounds are fixed.

The editor must shape a line as one run. Tests use unmodified HarfBuzz 10.2.0. The calculator allows 30 characters after `BOOT` and 16 reduction rounds. The plotter samples 128 points.

</details>

[MIT License](LICENSE)
