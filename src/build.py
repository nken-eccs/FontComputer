"""Build FontComputer.ttf. Only the resulting font is needed by an editor."""

from argparse import ArgumentParser
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.scaleUpem import scale_upem
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from desktop import assemble
from display import add_cursor_positioning, draw_glyphs
from glyphs import letter


def share_outlines(font):
    """Store translated copies of a contour set as TrueType components.

    For example, the same digit appears in many columns of the display.
    Compare final integer coordinates so even a one-unit rounding difference
    keeps a separate outline. The glyph IDs and screen positions stay fixed.
    """
    glyf = font["glyf"].glyphs
    shapes = {}
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if glyph.numberOfContours <= 0 or glyph.program.getBytecode():
            continue
        x, y = glyph.coordinates[0]
        shape = (
            tuple(glyph.endPtsOfContours),
            bytes(glyph.flags),
            tuple((u - x, v - y) for u, v in glyph.coordinates),
        )
        if shape not in shapes:
            shapes[shape] = (name, x, y)
            continue
        base, left, bottom = shapes[shape]
        pen = TTGlyphPen(glyf)
        pen.addComponent(base, (1, 0, 0, 1, x - left, y - bottom))
        glyf[name] = pen.glyph()


def write_font(path: Path, raw: bytes) -> None:
    """Build a TrueType file from the compiled GSUB and the desktop outlines."""
    title = "FontComputer"
    cmap = {i: letter(chr(i)) for i in range(32, 127)}
    glyph_count = 65534
    builder = FontBuilder(128, isTTF=True)
    names = [".notdef"] + ["g" + str(i) for i in range(1, glyph_count)]
    builder.setupGlyphOrder(names)
    builder.setupCharacterMap({k: names[v] for k, v in cmap.items()})
    blank = TTGlyphPen(None).glyph()
    glyphs = {s: blank for s in names}
    metrics = {s: (0, 0) for s in names}
    draw_glyphs(builder, names, glyphs, metrics)
    builder.setupGlyf(glyphs)
    for name, glyph in glyphs.items():
        metrics[name] = (metrics[name][0], getattr(glyph, "xMin", 0))
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=440, descent=-8)
    builder.setupNameTable(
        {
            "familyName": title,
            "styleName": "Regular",
            "psName": title.replace(" ", "") + "-Regular",
            "fullName": title,
            "uniqueFontIdentifier": title.replace(" ", "") + " Regular",
        }
    )
    builder.setupOS2(
        sTypoAscender=440,
        sTypoDescender=-8,
        sTypoLineGap=0,
        usWinAscent=440,
        usWinDescent=8,
        fsSelection=0xC0,
        version=4,
    )
    builder.setupPost(keepGlyphNames=False)
    add_cursor_positioning(builder)

    scale_upem(builder.font, 512)
    share_outlines(builder.font)
    gsub = DefaultTable("GSUB")
    gsub.data = raw
    builder.font["GSUB"] = gsub
    # A fixed timestamp keeps independent builds byte-for-byte comparable.
    builder.font.recalcTimestamp = False
    builder.font["head"].created = builder.font["head"].modified = 3881433600
    builder.save(path)


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "output",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[1] / "FontComputer.ttf",
        help="Output path (defaults to FontComputer.ttf in the repository root)",
    )
    import native
    parser.add_argument(
        "--pages", default=native.PAGES, type=int,
        help="Number of 64 KiB pages. The compiler checks if the image fits.",
    )
    args = parser.parse_args()
    if not 4 <= args.pages <= 256:
        parser.error("The page register has eight bits. Four pages are reserved.")
    native.PAGES = args.pages
    output = args.output
    program = assemble()
    gsub = program.image()
    write_font(output, gsub)
    print(f"{output.name}  {output.stat().st_size:,} bytes")
    print(f"GSUB  {len(gsub):,} bytes  {program.count + len(program.order):,} lookups")


if __name__ == "__main__":
    main()
