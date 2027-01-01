# A Computer Inside a Font

A small computer inside a TrueType font.

**[Try it in your browser](https://nken-eccs.github.io/FontComputer/)** · [Watch the film](https://nken-eccs.github.io/FontComputer/media/FontComputer.mp4) · [Download the font](https://nken-eccs.github.io/FontComputer/media/FontComputer.zip)

[![The typist selects FontComputer, boots a computer, plots a curve, and boots a second computer inside the first. Switching fonts reveals a single line of text.](media/demo.gif)](https://nken-eccs.github.io/FontComputer/)

Install `FontComputer.ttf`, select **FontComputer** in a text editor, and type `BOOT`. Keep typing to use the calculator, or paste this whole line into an empty document.

```text
BOOTPLOT SIN(X*X);@FontComputer:BOOT(37+13)*20-1=
```

Change `13` to `14`. The smaller computer works through the new calculation while the first keeps its graph. Switch back to your usual font to see the line again.

## How the font reads itself

The same OpenType table that lets a font replace two letters with a ligature can also hold a small interpreter. In FontComputer, the interpreter reads the boot instructions. One of them sends it back to the same group of rules at the second `BOOT`.

![One pair of bytes tells the first computer which rule to call and supplies the same number to the font’s interpreter.](media/how.svg)

[Change the rule in your browser.](https://nken-eccs.github.io/FontComputer/#inside) Redirect the call and the second `BOOT` remains plain text. Change a single multiplication entry instead and both calculators give the same wrong answer.

The first calculator uses ordinary glyph substitutions. For the second, the interpreter follows offsets into the very same arithmetic tables and reads the results one operation at a time. The plotter works this way too, evaluating the expression at 128 points. The text shaper runs the interpreter, parts of the parser, and the final layout directly.

## Running it locally

Use an editor that shapes the line as a single run. A change of style or a line break can split a command. The tested Linux builds used HarfBuzz 10.2.0 and 14.5.0. The [browser editor](index.html) hands the complete line to the browser’s text renderer on each edit.

```sh
gzip -dc FontComputer.ttf.gz > FontComputer.ttf
python -m pip install -r requirements.txt
python src/build.py rebuilt.ttf
cmp FontComputer.ttf rebuilt.ttf
python tests/replay.py
```

[More commands](examples.txt) · [Implementation and tests](tests/README.md) · [Making the film](tools/film/) · [MIT license](LICENSE) © Ken Nakamura
