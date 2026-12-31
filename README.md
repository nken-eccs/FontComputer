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

FontComputer uses OpenType glyph substitutions (GSUB) to calculate and draw as the editor shapes a line of text.

![One line splits at the font selector. The text shaper runs the GSUB program for the outer graph. An interpreter in the font reads the same program for the inner calculator.](media/how-it-works.svg)

`;@F:` opens a document and selects FontComputer inside it. The two computers have separate program counters and share the same [arithmetic](src/arithmetic.py) and [drawing rules](src/desktop.py).

<details>
<summary><strong>Inside FontComputer.ttf</strong> · OpenType tables and a GSUB instruction trace</summary>

#### From text to pixels

HarfBuzz turns the 27 characters above into 147 glyphs in one pass. The diagram uses the 127 resulting curve segments and the outlines of glyphs `19996` and `20006` for **42**.

![The cmap maps input characters to glyph IDs. GSUB evaluates both expressions. Metrics, outlines and color layers place the graph and the answer on screen.](media/font-tables.svg)

[Table layout](src/tables.py#L173) · [Plot samples](src/desktop.py#L321) · [Decimal multiplication](src/arithmetic.py#L412) · [Glyph outlines](src/display.py#L69)

#### How the inner computer reads an instruction

The font stores its control records inside the replacement array of a `SingleSubst` lookup. Glyph `38000` reads the first 16-bit word. At program counter 9, glyph `41446` reads the child lookup index, `1120`.

![The outer computer calls lookup 1120 directly. The inner interpreter reads its index through lookup 1141. Both paths select the same calculation and advance to decimal formatting after 16 rounds.](media/gsub-trace.svg)

The interpreter decodes 28 control records. HarfBuzz runs the underlying arithmetic and drawing lookups for both computers. The diagram labels each lookup by the type inside its Type 7 extension wrapper.

[Shared bytes](src/tables.py#L141) · [Instruction fetch](src/machine.py#L415) · [Loop counter](src/machine.py#L337) · [Inner branch test](tests/run.py#L217)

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
