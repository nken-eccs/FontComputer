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

Switch fonts to reveal the text again. You can also [plot two curves](https://nken-eccs.github.io/FontComputer/?doc=curves) and edit the one inside.

## How it works

`BOOTPLOT SIN(X)` draws the sine wave. `;@F:` selects FontComputer in a second window, where `BOOT6*7=` calculates **42**.

![One line splits at the font selector. The text shaper runs the GSUB program for the outer graph. An interpreter in the font reads the same program for the inner calculator.](media/how-it-works.svg)

A text shaper such as HarfBuzz runs the outer computer by applying the font’s glyph substitution rules (GSUB). For the inner computer, some of those rules act as an interpreter. **The font reads the very instructions that started the outer computer.**

[Read the reader ↗](https://nken-eccs.github.io/FontComputer/?doc=reader) · [Follow an offset ↗](https://nken-eccs.github.io/FontComputer/?doc=lookup)

<details>
<summary><strong>What happens during the second boot?</strong></summary>

Type `BOOT;@F:BOOT`. To choose the first instruction, the interpreter reads one of its own rules. A few steps later, at instruction 2, it calls the same lookup it is running (1304) with instruction 1 as input. That call makes another for instruction 0. The interpreter keeps both return addresses in the line as temporary glyphs.

On the way back, each caller combines the two glyphs returned by its child. It uses the same ligature rules that advance the outer computer. You can [trace the calls and both returns](tests/normal.py) in a single shaping operation with the original TTF.

</details>

<details>
<summary><strong>How can a rule read itself?</strong></summary>

A substitution can use an input glyph’s position in a list called *Coverage* to select a replacement glyph. We placed Coverage inside the very array of replacements it indexes. Each highlighted pair of bytes below is both a field of Coverage and a glyph ID.

![Lookup 1442 reads its own Coverage. At index 32756 the format is 2. At the next index the range count is 1.](media/gsub-trace.svg)

The original font starts the inner computer at address `32757`. The reader returns `1`, the number of ranges in Coverage. The startup rule uses this value to select instruction 0, which recognizes `BOOT`.

In [Read the reader](https://nken-eccs.github.io/FontComputer/?doc=reader), step back one word to `32756`. Now the reader returns `2`, the format of Coverage. This selects instruction 1 and the characters `BOOT3+4=` reappear. All 138 glyphs of the outer screen stay the same.

How does the interpreter find lookup 1442? It interprets the page selection rule that it uses to fetch data. The rule’s class definition (`ClassDef`) puts the glyph for page 127 in class 126. That class calls lookup 1442 on the next glyph, the address. [Changing only the class](tests/self_class.py) to 125 sends the same address to lookup 1441.

[Follow an offset](https://nken-eccs.github.io/FontComputer/?doc=lookup) changes the address of a shared increment rule in `LookupList`. Both [experiments](tests/web.py) compare the original TTF with a copy that differs by one 16-bit word. The [browser](web/lookup.js) typesets the same line in each.

</details>

<details>
<summary><strong>How text becomes pixels</strong></summary>

HarfBuzz turns the 27 characters above into 147 glyphs in one pass. The diagram uses the 127 resulting curve segments and the outlines of glyphs `19996` and `20006` for **42**.

![The cmap maps input characters to glyph IDs. GSUB evaluates both expressions. Metrics, outlines and color layers place the graph and the answer on screen.](media/font-tables.svg)

[Table layout](src/tables.py) · [Plot samples](src/desktop.py) · [Decimal multiplication](src/arithmetic.py) · [Glyph outlines](src/display.py)

</details>

<details>
<summary><strong>What can the font interpret?</strong></summary>

The [interpreter](src/interpreter.py) reads the actual `LookupList` and follows offsets during shaping. The [directory reader and 128 page readers](src/native.py) expose every aligned word of GSUB after the first 36 bytes. [One test](tests/words.py) checks all 4,194,291 distinct words. [Another](tests/readers.py) runs the inner computer twice per page to read the format and range count of each reader’s own Coverage, including page 0.

Self-interpretation is partial. The directory reader’s own header comes before its replacement array. The interpreter handles selected forms of single, multiple, ligature, contextual, and extension substitution, including [both ClassDef formats](tests/classes.py). The two computers share a [28-instruction program](src/machine.py). HarfBuzz still applies the underlying arithmetic, drawing, and interpreter rules directly. The program counter has 40 values, and the schedule, stack, and output lengths are bounded.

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
python tests/self_class.py
python tests/readers.py
python tests/curves.py
python tests/web.py
```

The tests use unmodified HarfBuzz 10.2.0. [Relocate a rule](tests/trace.py), [rearrange the program](tests/check.py), or [test recursive calls](tests/recurse.py). After a compatible rebuild, `python tests/web.py --write` regenerates the browser experiments.

Use an editor that shapes the entire line together. If your browser splits a line at spaces, try `BOOTPLOTSIN(X);@FontComputer:BOOT6*7=`. For display, the web editor expands `;@F:` to `;@FontComputer:` and removes the space after `PLOT` if needed. Copy and Save keep the original text. The [two-curve example](https://nken-eccs.github.io/FontComputer/?doc=curves) uses the full name to give the shaper more room to complete the calculations.

The calculator accepts up to 30 characters after `BOOT` and runs up to 16 reduction rounds. The plotter samples 128 points.

</details>

[MIT License](LICENSE)
