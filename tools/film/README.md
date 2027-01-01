# Recording A Computer Inside a Font

The film follows one line from an empty editor to a nested pair of plots and back to plain text. The final line is

```text
BOOTPLOT SIN(X*X);@FontComputer:BOOTPLOT SIN(5X)
```

The small Qt editor uses a real `QLineEdit` for the text buffer, cursor, keyboard input, and selections. Its font menu changes the typeface applied to the line. Pango and Cairo render the entire line as one layout to preserve color layers. The computer, menus inside it, intermediate values, and graphs are all glyphs in the supplied TrueType font. The editor contains no calculator, plotter, or command parser.

The recording script drives that editor offscreen with Qt keyboard and mouse events. It controls the pace, draws the pointer, and magnifies the document during the inner boot. A pause in the film is a chosen hold time. Rendering speed measurements are separate. The GIF is a shorter loop of selected frames.

## Reproduce the recording

On Linux install Python 3, PyQt5 with QtTest, Pango, Cairo, Fontconfig, FFmpeg with libx264, and Pillow. Install the Inter and DM Mono families for matching editor typography. The capture used the system version of HarfBuzz 10.2.0. The TTF is the same one tested separately on HarfBuzz 14.5.0.

Run these commands in a directory containing the four Python files. Set the path in the first line to your local TTF.

```sh
FONT=../../FontComputer.ttf
python3 record.py "$FONT"
python3 preview.py
```

The first command writes `FontComputer.mp4`, `cover.png`, `timeline.txt`, and a temporary `recording/` directory. The second uses those stills to make `demo.gif`. Run `python3 editor.py "$FONT"` in a graphical session to operate the one-line editor yourself. The font is registered only for that process.

## Verify

- The TTF SHA-256 is `d5c2844e26c6175eb42e629d0cab22c47d2f938882dd8f2d931900a53a3f310e`.
- The silent master has 1,199 frames at 30 fps, with a resolution of 1920 × 1080.
- The text in `timeline.txt` includes the two font choices and each keystroke that adds text. The expression edits use keyboard selections. The final switch preserves the full line.
