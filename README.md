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

A text shaper such as HarfBuzz runs the outer computer by applying the font’s glyph substitution rules (GSUB). For the inner computer, some of those rules act as an interpreter. **The font reads the very instructions that started the outer computer.**

[Read the reader ↗](https://nken-eccs.github.io/FontComputer/?doc=reader) · [Follow an offset ↗](https://nken-eccs.github.io/FontComputer/?doc=lookup)

<details>
<summary><strong>What happens during the second boot?</strong></summary>

Type `BOOT;@F:BOOT`. On the smaller computer, the interpreter reaches instruction 2 and calls the same set of rules, lookup 1304, for instruction 1. That call makes another for instruction 0. The interpreter keeps both return addresses in the line as temporary glyphs.

On the way back, each caller combines the two glyphs returned by its child. It uses the same ligature rules that advance the outer computer. You can [trace the calls and both returns](tests/normal.py) in a single shaping operation with the original TTF.

</details>

<details>
<summary><strong>How can a rule read itself?</strong></summary>

A substitution can use an input glyph’s position in a list called *Coverage* to select a replacement glyph. We placed Coverage inside the very array of replacements it indexes. Each highlighted pair of bytes below is both a field of Coverage and a glyph ID.

![Lookup 1442 reads its own Coverage. At index 32756 the format is 2. At the next index the range count is 1.](media/gsub-trace.svg)

In [Read the reader](https://nken-eccs.github.io/FontComputer/?doc=reader), select `32757` to start the inner computer. Step back one word to `32756` and the characters `BOOT3+4=` reappear. The outer graph stays put.

The [experiment](tests/readers.py) adds a test instruction to two temporary copies of the TTF. The copies differ in one 16-bit word. The [browser](web/lookup.js) typesets the same text in each. The editor uses the original font.

[Follow an offset](https://nken-eccs.github.io/FontComputer/?doc=lookup) changes a different word, the address of a rule in the font’s lookup directory. The inner computer follows that address to one of two rules used by the interpreter itself. [See the test](tests/split.py).

</details>

<details>
<summary><strong>How text becomes pixels</strong></summary>

HarfBuzz turns the 27 characters above into 147 glyphs in one pass. The diagram uses the 127 resulting curve segments and the outlines of glyphs `19996` and `20006` for **42**.

![The cmap maps input characters to glyph IDs. GSUB evaluates both expressions. Metrics, outlines and color layers place the graph and the answer on screen.](media/font-tables.svg)

[Table layout](src/tables.py) · [Plot samples](src/desktop.py) · [Decimal multiplication](src/arithmetic.py) · [Glyph outlines](src/display.py)

</details>

<details>
<summary><strong>What can the font interpret?</strong></summary>

The [interpreter](src/interpreter.py) follows offsets at shaping time. Its [128 readers](src/native.py) expose every aligned word of GSUB after the first 114 bytes. [One test](tests/words.py) checks all 4,194,252 words. [Another](tests/readers.py) asks the interpreter to read two words of each reader’s own Coverage on pages 1 through 127. Page 0 contains the first reader’s header outside the readable area.

The interpreter handles selected forms of single, multiple, ligature, contextual, and extension substitution. It shares a [control program](src/machine.py) of 28 operations with the outer computer. HarfBuzz still applies the underlying arithmetic, drawing, and interpreter rules directly. The program counter has 40 values, and the schedule, stack, and output lengths are bounded.

</details>

<details>
<summary>Build and test FontComputer</summary>

Use Python 3.12 and the HarfBuzz shared library (`libharfbuzz0b` on Debian).

```sh
python -m pip install fonttools==4.61.1
python src/build.py Rebuilt.ttf
cmp FontComputer.ttf Rebuilt.ttf
python tests/run.py
python tests/normal.py
python tests/evidence.py
python tests/web.py
```

The tests use unmodified HarfBuzz 10.2.0. [Relocate a rule](tests/trace.py), [rearrange the program](tests/check.py), or [test recursive calls](tests/recurse.py). After a compatible rebuild, `python tests/web.py --write` regenerates the browser experiments.

Use an editor that shapes the entire line together. If your browser splits a line at spaces, try `BOOTPLOTSIN(X);@FontComputer:BOOT6*7=`. For display, the web editor expands `;@F:` to `;@FontComputer:` and removes the space after `PLOT` if needed. Copy and Save keep the original text. Some versions of Chrome omit curves when both computers plot at once. The [nested example](https://nken-eccs.github.io/FontComputer/?doc=nested) pairs a plot with a calculator.

The calculator accepts up to 30 characters after `BOOT` and runs up to 16 reduction rounds. The plotter samples 128 points.

</details>

[MIT License](LICENSE)
