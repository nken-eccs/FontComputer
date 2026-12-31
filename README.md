<h1 align="center">A Computer Inside a Font</h1>

<p align="center">
  <a href="https://nken-eccs.github.io/FontComputer/"><strong>Try it in your browser ↗</strong></a>
  &nbsp; · &nbsp;
  <a href="https://github.com/nken-eccs/FontComputer/raw/refs/heads/main/FontComputer.ttf">Download the font</a>
  &nbsp; · &nbsp;
  <a href="https://nken-eccs.github.io/FontComputer/media/FontComputer.mp4">Watch the demo</a>
</p>

<p align="center">
  <a href="https://nken-eccs.github.io/FontComputer/">
    <img src="media/demo.gif" width="650" alt="After the first calculation, a second font menu opens inside the text. The inner computer draws a second graph. Changing fonts reveals the original line.">
  </a>
</p>

Select **FontComputer** in a text editor, turn off wrapping, and paste this line.

```text
BOOTPLOT SIN(X);@F:BOOT6*7=
```

Switch fonts to see what you typed. The first time you chose FontComputer, you used the editor’s menu. The second choice is still there in the middle of the line.

## How it works

`BOOTPLOT SIN(X)` draws the sine wave. The semicolon opens an editor, `@F:` selects FontComputer in it, and `BOOT6*7=` starts a second computer and calculates **42**.

![One line supplies a graph and an inner calculator. The text shaper applies the outer control program. An interpreter in the font reads the same program for the inner computer.](media/how-it-works.svg)

A text shaper such as HarfBuzz applies the font’s glyph substitution rules (GSUB). Some of those rules form an interpreter. **During the second boot the interpreter reads one of the very rules that runs it.**

[Move a rule and edit it ↗](https://nken-eccs.github.io/FontComputer/?doc=dispatch) · [Read the reader ↗](https://nken-eccs.github.io/FontComputer/?doc=reader) · [Edit two curves ↗](https://nken-eccs.github.io/FontComputer/?doc=curves)

<details>
<summary><strong>What happens during the second boot?</strong></summary>

HarfBuzz starts the interpreter by applying lookup 2017 to glyph 5349. Later, the interpreter follows the font’s directory to read that same lookup with a different input, 5350. It finds two calls. The first expands one glyph into two. The next calls 2017 again on the pair.

![The return to lookup 2017 selects another rule. Only the second glyph expands. The resulting nine glyphs start the controller at lookup 1304.](media/dispatch.svg)

In [Boot twice](https://nken-eccs.github.io/FontComputer/?doc=dispatch), both calculators start at 7. Move lookup 1447 to a new address and edit the copy’s output for glyph 5350. Only the inner answer turns back into the letters `BOOT3+4=`. Restore the pointer and the smaller computer returns, even though the edited copy is still there.

[Trace the calls](tests/dispatch.py) · [Compare direct and interpreted execution](tests/helpers.py)

</details>

<details>
<summary><strong>How can a rule read itself?</strong></summary>

A substitution can use an input glyph’s position in a list called *Coverage* to select a replacement glyph. We placed Coverage inside the array it indexes. Each highlighted pair of bytes below is both a field of Coverage and a replacement glyph ID.

![Lookup 1442 reads its own Coverage. At index 32756 the format is 2. At the next index the range count is 1.](media/gsub-trace.svg)

The interpreter usually reads the range count and adds 5349 to obtain 5350. Step back one word and it reads the format instead. The resulting 5351 leaves the letters in the editor. The [two interventions](tests/dispatch.py) produce the same picture on the same line, even though they change different parts of the font.

[Follow an offset](https://nken-eccs.github.io/FontComputer/?doc=lookup) · [Test the page selector](tests/self_class.py) · [Inspect the browser experiments](tests/web.py)

</details>

<details>
<summary><strong>How does text become a picture?</strong></summary>

HarfBuzz turns the 27 characters above into 147 glyphs in one shaping call. The diagram uses the 127 curve segments and the outlines of glyphs `19996` and `20006` for **42**.

![The cmap maps characters to glyphs. GSUB evaluates the expressions. Metrics, outlines, and color layers place the graph and the answer on screen.](media/font-tables.svg)

[Table layout](src/tables.py) · [Plot samples](src/desktop.py) · [Decimal multiplication](src/arithmetic.py) · [Glyph outlines](src/display.py)

</details>

<details>
<summary><strong>How far does self-interpretation go?</strong></summary>

The [interpreter](src/interpreter.py) follows offsets from the actual LookupList. The [readers](src/native.py) expose [every aligned word](tests/words.py) after the first 36 bytes of GSUB. The interpreter also reads [arrays of sums and graph strokes](tests/batches.py) and can match up to 24 input positions in contextual substitution format 3.

Self-interpretation is partial. The font reads the first two rules of lookup 2017 during nested boot. A separate test exercises the fourth through a saved caller. The third advances a running interpreter. [Replaying that step](tests/audit.py) on the returned instruction does not finish within one interpreter pass. HarfBuzz still runs the outer loop and parts of parsing, arithmetic, and drawing.

</details>

<details>
<summary>Build and test FontComputer</summary>

The tested environment used Python 3.12, unmodified HarfBuzz 10.2.0 on Linux, and a C++17 compiler for the independent reference test.

```sh
python -m pip install fonttools==4.61.1
python src/build.py Rebuilt.ttf
cmp FontComputer.ttf Rebuilt.ttf
python verify.py
python verify.py --diagnostics
```

The diagnostics report unresolved cases separately. After a compatible rebuild, `python tests/web.py --write` regenerates the browser experiments.

Use an editor that shapes the whole line together. The web editor can expand `;@F:` to `;@FontComputer:` and remove the space after `PLOT` for display. Copy and Save keep the original text. Try the full spelling in other editors if you see an incomplete result.

The [demo](media/FontComputer.mp4) shows a Qt text editor using the same TTF. The edits are timed, with a camera move into the inner window. All computer screens, calculations, and curves come from the font.

</details>

[MIT License](LICENSE)
