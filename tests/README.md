# How to check the font

Run commands from the repository root after extracting the font as described in the [README](../README.md). The reference setup uses Linux, Python 3.12, fontTools, and a system HarfBuzz library. The website can be served from the repository root with `python -m http.server 8000`.

## Follow a boot

[The builder](../src/shared_boot.py) points both tests for `BOOT` at the same letter tables. The interpreter supports three context shapes. For a nested line it sets the expressions aside and keeps nine glyphs in view. The first four spell `BOOT`, the fifth stands for the font selection, and the last four spell `BOOT` again. Positions start at zero.

| Lookup | Position | Action |
| --- | ---: | --- |
| 20 | 0 | Match the first word and the selector. |
| 133 | 3 | Replace the final T with a launch glyph. |
| 365 | 4 | Turn the selector into the entry point for the second computer. |
| 20 | 4 | Match the entry point and the next word. |
| 133 | 8 | Launch the second computer. |

[The boot tests](boot_trace.py) track calls and change individual fields in a copy of the finished font. [The two-library tests](dual.py) relocate the inner rule and change the old location. The interpreter follows the new offsets.

## Follow an operand

The inner calculator reads the lookup directory, the subtable offset, the extension offset, and the start of the input range from Coverage. For a table at byte A with first glyph f, the output word for input g starts at A + 6 + 2 × (g − f). The header occupies six bytes. Each output takes two bytes.

For one column of `6*7`, lookup 668 starts at GSUB byte 7,929,866. The operand is glyph 56,763 and the range begins at 38,000. Both paths reach byte 7,967,398. Replacing glyph 10,062 there with 10,068 changes both answers to 48. The reverse input `7*6` still gives 42.

The [calculator tests](shared_calculator.py) cover 12 tables. The [plotter tests](shared_plot.py) cover 59 tables and check the segments from 23 expressions. [Moving tables and Coverage](plot_offsets.py) tests how the reader finds their contents. The 556 plot values include an undefined value. Results are quantized after each operation.

## Run the tests

```sh
python tests/replay.py
python verify.py
python -m pip install Pillow==13.0.0
python tests/replay.py --pillow
python tests/dual.py
python tests/raster.py
python tests/limits.py
python tests/web.py --pillow
```

The replay compares glyph IDs with 2,487 archived results from an earlier build on HarfBuzz 10.2.0. These include incomplete and invalid commands. Only the tests use [the reference digests](reference.txt). The arithmetic checks and table edits test behavior independently.

Detailed tracing in `verify.py` requires a build with child lookup messages, such as the tested system HarfBuzz 10.2.0. The second set of checks uses the HarfBuzz library exposed by Pillow’s Linux wheel, version 14.5.0 in the reference setup. The website check also requires Node.js 20 or newer. It runs the actual JavaScript edits and shapes the resulting fonts with both libraries.

Both libraries reproduced all 2,487 reference sequences. In a separate stress test, 44 of 44 longer lines matched with `;@FontComputer:` and 36 of 44 with the shorthand `;@F:`. The shaper limits work per run. The font also has finite numeric precision, expression lengths, and display space. The interpreter understands the layouts used here. Other font engines, arbitrary OpenType programs, and unlimited recursion are outside the test scope.
