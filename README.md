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

Both computers use the same OpenType glyph substitution table (GSUB). HarfBuzz follows the outer control instructions directly. For the inner computer, **the font reads those same instructions as data**.

<details>
<summary><strong>From text to pixels</strong> · Inside FontComputer.ttf</summary>

HarfBuzz turns the 27 characters above into 147 glyphs in one pass. The diagram uses the 127 resulting curve segments and the outlines of glyphs `19996` and `20006` for **42**.

![The cmap maps input characters to glyph IDs. GSUB evaluates both expressions. Metrics, outlines and color layers place the graph and the answer on screen.](media/font-tables.svg)

[Table layout](src/tables.py#L173) · [Plot samples](src/desktop.py#L321) · [Decimal multiplication](src/arithmetic.py#L412) · [Glyph outlines](src/display.py#L69)

</details>

<details>
<summary><strong>How the font reads itself</strong> · Trace one calculator instruction</summary>

#### Two paths to lookup 1120

Try `BOOT6*7=;@F:BOOT6*7=`. Both windows show **42**. At program counter (PC) 9, both computers read the same two bytes at file offset `0xA71250`. In hex, `04 60` means **1120**.

- **Outer computer** — HarfBuzz follows `LookupList[1120]` and applies it to glyph `5269`.
- **Inner computer** — The same bytes occupy a slot in a `SingleSubst` array. Glyph `41446` becomes glyph `1120`. A ligature rule combines the lookup number and PC with the matching conditions to produce a key, glyph `38261`.

The font builder creates the index for 28 possible targets. At runtime, the key expands into address glyphs that read the **actual header, Coverage and sequence offset** of lookup 1120. Glyph `5269` falls at index `5269 − 5260 = 9`. Its output sequence starts 116 bytes into the subtable.

![The outer path follows the lookup list. The inner path uses glyph 38261 to address the same subtable. Glyph 39092 reads the offset, 116 bytes. Glyphs 39138 through 39140 read the count and both output glyphs.](media/gsub-trace.svg)

**Where does the multiplication happen?** The three words `2, 5609, 5509` give a count and two control glyphs. `5609` enables the [calculation rules](src/arithmetic.py#L665-L685). `5509` requests another round. HarfBuzz runs the underlying arithmetic and drawing rules for both windows.

#### Change one word

Leave `1120` untouched. Each edit below selects the next row and skips decimal formatting. Changing the shared offset affects both windows.

| Edit to a fresh copy of the TTF | Outer | Inner |
| --- | --- | --- |
| Shared row offset at `0xA6FFEC` · `116 → 122` | blank | blank |
| Inner reader’s address at `0xA76F48` · `39092 → 39093` | **42** | blank |

[Shared bytes](src/machine.py#L426-L443) · [Address index](src/machine.py#L463-L515) · [Return values](src/machine.py#L516-L539) · [Loop counter](src/machine.py#L365-L411)

</details>

<details>
<summary>Build, tests and limits</summary>

[Change one multiplication rule](tests/run.py#L197) and both answers change. [Skip a calculation](tests/run.py#L217) in the inner interpreter and only its answer disappears.

Use Python 3.12 and the HarfBuzz shared library (`libharfbuzz0b` on Debian).

```sh
python -m pip install fonttools==4.61.1
python src/build.py
python tests/run.py
```

- The editor must shape the line as one run. Tests use unmodified HarfBuzz 10.2.0.
- The calculator allows 30 characters after `BOOT` and 16 reduction rounds. The plotter samples 128 points.
- The [interpreter](src/machine.py#L415) reads FontComputer's control records. The lookup schedule and loop bounds are fixed at build time.

</details>

[MIT License](LICENSE)
