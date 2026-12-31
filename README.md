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

![One line splits at the font selector. The text shaper runs the GSUB program for the outer graph. An interpreter in the font reads the same program for the inner calculator.](https://raw.githubusercontent.com/nken-eccs/FontComputer/f596fd74d2d78f553cdaf75a5e4136c9f5951395/media/how-it-works.svg)

Both computers use the same OpenType glyph substitution table (GSUB). HarfBuzz follows the outer control instructions directly. For the inner computer, **the font reads those same instructions as data**.

<details>
<summary><strong>How text becomes pixels</strong></summary>

HarfBuzz turns the 27 characters above into 147 glyphs in one pass. The diagram uses the 127 resulting curve segments and the outlines of glyphs `19996` and `20006` for **42**.

![The cmap maps input characters to glyph IDs. GSUB evaluates both expressions. Metrics, outlines and color layers place the graph and the answer on screen.](https://raw.githubusercontent.com/nken-eccs/FontComputer/f596fd74d2d78f553cdaf75a5e4136c9f5951395/media/font-tables.svg)

[Table layout](src/tables.py#L173) · [Plot samples](src/desktop.py#L321) · [Decimal multiplication](src/arithmetic.py#L412) · [Glyph outlines](src/display.py#L69)

</details>

<details>
<summary><strong>How the font reads its own instructions</strong></summary>

#### How does each computer find lookup 1120?

Try `BOOT6*7=;@F:BOOT6*7=`. Both windows show **42**. When the program counter (PC) reaches 9, both computers read the same two bytes at file offset `0xA71250`. Those bytes encode **1120** (`04 60` in hex).

- In the **outer computer**, HarfBuzz follows `LookupList[1120]` and applies the lookup to glyph `5269`.
- In the **inner computer**, the same bytes occupy a slot in a `SingleSubst` array. Glyph `41446` becomes glyph `1120`. Once the conditions match, a ligature rule combines the lookup number and the PC to produce glyph `38261`.

The font builder creates an index for 28 possible targets. At runtime, glyph `38261` expands into addresses that read the header, Coverage and sequence offset from **lookup 1120 itself**. Glyph `5269` falls at index `5269 − 5260 = 9`. Its output sequence starts 116 bytes into the subtable.

![The outer path follows the lookup list. The inner path uses glyph 38261 to address the same subtable. Glyph 39092 reads the offset, 116 bytes. Glyphs 39138 through 39140 read the count and both output glyphs.](https://raw.githubusercontent.com/nken-eccs/FontComputer/f596fd74d2d78f553cdaf75a5e4136c9f5951395/media/gsub-trace.svg)

**Where does the multiplication happen?** The three words `2, 5609, 5509` give a count and two control glyphs. `5609` enables the [calculation rules](src/arithmetic.py#L665-L685). `5509` requests another round. HarfBuzz runs the underlying arithmetic and drawing rules for both windows.

#### What happens if you change one word?

Both edits leave `1120` intact and select the next row, skipping decimal formatting. The difference is which computer sees the change.

| Edit to a fresh copy of the TTF | File offset | Outer | Inner |
| --- | --- | --- | --- |
| Change the shared row offset from `116` to `122` | `0xA6FFEC` | blank | blank |
| Move the inner reader from glyph `39092` to `39093` | `0xA76F48` | **42** | blank |

[Shared bytes](src/machine.py#L426-L443) · [Address index](src/machine.py#L463-L515) · [Return values](src/machine.py#L516-L539) · [Loop counter](src/machine.py#L365-L411)

</details>

<details>
<summary>Build and test FontComputer</summary>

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
