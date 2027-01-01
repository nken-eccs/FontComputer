"""Check default Linux libraqm rasterization of the actual desktop font."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageDraw, ImageFont, features


def check(path, directory=None):
    for name in ("harfbuzz", "raqm", "freetype2"):
        print(name, features.version(name))
    font = ImageFont.truetype(path, size=128, layout_engine=ImageFont.Layout.RAQM)
    outer = "BOOTPLOT SIN(X*X);@FontComputer:BOOT"
    prefix = "(37+"
    suffix = ")*20-1="
    lines = ["BOOT", "BOOT;@F:BOOT6*7=", outer + prefix + "13" + suffix,
             outer + prefix + "14" + suffix, outer + "PLOT SIN(3X)"]
    results = []
    for line in lines:
        start = perf_counter()
        mask = font.getmask(line, mode="L")
        elapsed = 1000 * (perf_counter() - start)
        pixels = bytes(mask)
        print(f"{line}  {mask.size}  {sha256(pixels).hexdigest()[:12]}  {elapsed:.1f} ms")
        assert mask.size[0] == 448 and any(pixels)
        results.append(pixels)
    assert len(set(results)) == len(lines)
    a, b = results[2:4]
    assert len(a) == len(b)
    xs = [i % 448 for i, (x, y) in enumerate(zip(a, b)) if x != y]
    assert min(xs) > 200
    print("Changing 13 to 14 altered only the inner display:",
          len(xs), "pixels in columns", min(xs), "through", max(xs))


    if directory is not None:
        directory.mkdir(parents=True, exist_ok=True)
        large = ImageFont.truetype(path, size=384, layout_engine=ImageFont.Layout.RAQM)
        for i, name in [(2, "preview"), (4, "plots")]:
            canvas = Image.new("RGB", (1344, 1344), "white")
            ImageDraw.Draw(canvas).text((0, 0), lines[i], font=large, fill="black", embedded_color=True)
            canvas.save(directory / (name + ".png"))
            print("Rendered", name, "from", lines[i])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path, nargs="?",
                   default=Path(__file__).resolve().parents[1] / "FontComputer.ttf")
    p.add_argument("--save", type=Path, help="Write the two example images here")
    args = p.parse_args()
    check(args.font, args.save)
