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

Open an example, choose **Show Text**, edit the line, then choose **Show Font**.

| Example | Edit | Result |
| --- | --- | --- |
| [Calculator](https://nken-eccs.github.io/FontComputer/?doc=calc) | `13` → `14` | The steps update and 999 becomes 1019. |
| [Plotter](https://nken-eccs.github.io/FontComputer/?doc=plot) | `SIN(X*X)` → `COS(X*X)` | The center of the curve rises to 1. |
| [Nested desktop](https://nken-eccs.github.io/FontComputer/?doc=nested) | `3X` → `5X` | Only the inner graph changes. |

Or install **FontComputer**, select it in a text editor at 120 pt and paste this line with wrapping off.

```text
BOOTPLOT SIN(X);@F:BOOT6*7=
```

Switch fonts to reveal the text again.

## How it works

FontComputer uses OpenType glyph substitutions (GSUB) to calculate and draw as the editor shapes a line of text.

![One line splits at the font selector. The text shaper runs the GSUB program for the outer graph. An interpreter in the font reads the same program for the inner calculator.](media/how-it-works.svg)

`;@F:` opens a document and selects FontComputer inside it. The two computers have separate program counters and share the same [arithmetic](src/arithmetic.py) and [drawing rules](src/desktop.py).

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
