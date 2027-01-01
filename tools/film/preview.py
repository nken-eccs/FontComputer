"""Make a short, loopable README excerpt from the Qt editor captures."""
from pathlib import Path
from PIL import Image

# A loop starts on the two curves, reveals the text and types it again.
# Durations are in milliseconds. The MP4 keeps all the intervening frames.
cuts = [
    (83, 1300), (86, 580), (88, 1480),
    (0, 180), (3, 500), (5, 190), (6, 170), (7, 160), (8, 240), (9, 850),
    *[(i, 60) for i in range(10, 22)], (22, 760), (24, 680), (26, 220),
    *[(i, 60) for i in range(27, 37)], (37, 560), (39, 100), (40, 90), (41, 660),
    (43, 660), (44, 500), (45, 560), (46, 450),
    (47, 180), (48, 180), (49, 240), (50, 890),
    *[(i, 60) for i in range(51, 63)], (63, 730), (65, 820), (67, 250),
    *[(i, 60) for i in range(68, 79)], (79, 740), (81, 920),
]


def load(n):
    with Image.open(Path('recording') / f'step{n:03d}.png') as shot:
        return shot.convert('RGB').resize((864, 486), Image.Resampling.LANCZOS)


def main():
    # A single palette stabilizes the chrome between adjacent frames.
    swatches = Image.new('RGB', (864, 486 * 5))
    for j, n in enumerate((83, 86, 88, 50, 65)):
        swatches.paste(load(n), (0, j * 486))
    palette = swatches.quantize(colors=236)
    # Reserve rare saturated colors for the selector, caret, and badges.
    accent = bytes.fromhex(
        'f16a5e f6bd49 53bc68 2946db 96acff cb5148 80a752 f6ce3d '
        'df9841 c25e40 b24a3b 657fc6 84a2dd 6c75a9 7982cc 4056c8 '
        'eb9f81 90be82 eab75f 9d905d'
    )
    palette.putpalette(bytes(palette.getpalette()[:236 * 3]) + accent)
    frames = [load(n).quantize(palette=palette, dither=Image.Dither.NONE) for n, _ in cuts]
    frames[0].save('demo.gif', save_all=True, append_images=frames[1:], loop=0,
                   duration=[t for _, t in cuts], disposal=1, optimize=False)


if __name__ == '__main__':
    main()
