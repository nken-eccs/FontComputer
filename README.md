<h1 align="center">A Computer Inside a Font</h1>

<p align="center">
  Type <code>BOOT</code> in a text editor. On the fourth letter, a computer appears.<br>
  Open its text editor and type <code>BOOT</code> again.
</p>

<p align="center">
  <img src="media/demo.gif" width="532" alt="In Mousepad, typing BOOT brings up a miniature desktop. Editing a calculation changes the intermediate steps. Two computers plot different curves. Switching fonts reveals one line of text.">
</p>

<p align="center">
  <a href="https://github.com/nken-eccs/FontComputer/raw/refs/heads/main/FontComputer.ttf"><strong>Download FontComputer.ttf</strong></a>
  &nbsp; · &nbsp; 11 MB &nbsp; · &nbsp; Recorded in Mousepad on Linux
</p>

## Try it in one line

Install the font, open a plain text document and select **FontComputer** at around **120 pt**.
Turn off line wrapping. In Mousepad, uncheck the default monospace font option.

Type `BOOT` in capitals. Keep typing on the same line, without pressing Enter.

```text
BOOT(37+13)*20-1=
```

Change **13** to **14**. Watch the first sum, the multiplication and the answer change together.

| Input | First step | Second step | Answer |
| --- | ---: | ---: | ---: |
| `(37+13)*20-1=` | 50 × 20 − 1 | 1000 − 1 | **999** |
| `(37+14)*20-1=` | 51 × 20 − 1 | 1020 − 1 | **1019** |

## Boot it inside itself

Replace the line with `BOOTPLOT SIN(X*X)`. Then type `;` to open a document,
`@FontComputer:` to select the font, and `BOOT` to start the second computer.
Finish with `PLOT SIN(3X)`.

```text
BOOTPLOT SIN(X*X);@FontComputer:BOOTPLOT SIN(3X)
```

Change the last `3X` to `5X`. The inner curve tightens. The outer curve stays put.

**Switch back to your usual font.** The entire desktop is still just that one line.

## How it works

The same OpenType table that can turn `f` and `i` into a ligature can also rewrite a sequence of digits.
FontComputer uses **6,727 glyph substitution lookups** in that table, called **GSUB**.
The editor's text shaper runs them again whenever you edit the line. The TTF contains the program and all the artwork.

- **Calculator** — Glyphs hold digits, operators and carries. Rules select the next operation by precedence, [multiply column by column](src/arithmetic.py#L412) and [save the intermediate expressions](src/paper.py) for display.
- **Plotter** — The font evaluates the expression at 128 values of `X`. Each pair of neighboring heights selects a short stroke. The 127 strokes form the curve.
- **Second boot** — The outer desktop runs its control program directly through the text shaper. An [interpreter inside the font](src/machine.py#L415) reads the **same GSUB bytes** as data for the inner desktop. Each has its own program counter. Both use the same arithmetic and drawing rules.

### Change one rule

One [test](tests/run.py#L197) changes a single 16-bit word in a copy of the font so that **2 × 4 gives 9**.
Now `12*34+1=` produces `409+1` and then **410** in both windows. The original gives `408+1` and **409**.

A [second test](tests/run.py#L217) redirects only the inner program counter past the calculation.
The outer calculator still shows **409**. The inner one keeps the expression and leaves the answer blank.

## Build and verify

You only need the TTF to try it. To rebuild, use Python 3.12 and fontTools.
The tests also need the HarfBuzz shared library (`libharfbuzz0b` on Debian).

```sh
python -m pip install fonttools==4.61.1
python src/build.py
python tests/run.py
```

Start with [`assemble()`](src/desktop.py#L132) to follow a line from the font menu to the calculator and plotter.
The [tests](tests/run.py) check the glyphs returned by a single call to an unmodified HarfBuzz for each input.

<details>
<summary>Compatibility and limits</summary>

- The recording uses Mousepad on Linux. The tests run on HarfBuzz 10.2.0. The editor must shape the whole line together with contextual substitutions enabled. Syntax highlighting and font changes within the line can split it. Color requires COLR/CPAL support.
- The calculator accepts up to 30 characters after `BOOT`, including `=`. It stores six whole and four fractional digits, displays up to two decimal places, and allows 16 reduction rounds. Square roots and integer powers use finite tables.
- The plotter samples from −4 to just below 4 in steps of 1/16. It uses [555 finite values](src/plot.py) and clips the display at ±2. Undefined values break the curve.
- The interpreter understands FontComputer's control records. Its instruction schedule and loop bounds are fixed when the font is built. It cannot interpret arbitrary OpenType fonts or recursively execute every underlying lookup.

</details>
