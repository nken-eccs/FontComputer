"""Use standard Linux Pango and Cairo to render a text line in one layout."""
import ctypes as c
from ctypes.util import find_library
from pathlib import Path

from PyQt5.QtGui import QImage

P, I, S, D = c.c_void_p, c.c_int, c.c_char_p, c.c_double


def bind(name):
    lib = c.CDLL(find_library(name))

    def get(op, ret, *args):
        func = getattr(lib, op)
        func.restype, func.argtypes = ret, args
        return func

    return get


fc = bind('fontconfig')
cc = bind('cairo')
pg = bind('pangocairo-1.0')
gobj = bind('gobject-2.0')

surface_create = cc('cairo_image_surface_create', P, I, I, I)
context_create = cc('cairo_create', P, P)
rgb = cc('cairo_set_source_rgb', None, P, D, D, D)
flush = cc('cairo_surface_flush', None, P)
getdata = cc('cairo_image_surface_get_data', P, P)
context_destroy = cc('cairo_destroy', None, P)
surface_destroy = cc('cairo_surface_destroy', None, P)

layout_create = pg('pango_cairo_create_layout', P, P)
description = pg('pango_font_description_from_string', P, S)
font = pg('pango_layout_set_font_description', None, P, P)
set_text = pg('pango_layout_set_text', None, P, S, I)
extents = pg('pango_layout_get_pixel_extents', None, P, P, P)
paint = pg('pango_cairo_show_layout', None, P, P)
font_free = pg('pango_font_description_free', None, P)
unref = gobj('g_object_unref', None, P)


def add_font(path):
    """Register the TTF only for this process."""
    config = fc('FcConfigGetCurrent', P)()
    result = fc('FcConfigAppFontAddFile', I, P, S)(config, bytes(Path(path)))
    if not result:
        raise ValueError(path)


def line_image(text, family, size, max_width):
    """Render a complete string as one Pango layout, supersampled 2x."""
    probe = surface_create(0, 1, 1)
    context = context_create(probe)
    layout = layout_create(context)
    set_text(layout, text.encode(), -1)
    ink, box = (I * 4)(), (I * 4)()
    for _ in range(3):
        desc = description(f'{family} {size * 2}px'.encode())
        font(layout, desc)
        font_free(desc)
        extents(layout, ink, box)
        if box[2] <= max_width * 2 or size <= 1:
            break
        size = max(1, int(size * max_width * 2 / box[2]))
    w = max(1, min(box[2], max_width * 2))
    h = max(1, min(box[3], 4096))
    surface = surface_create(0, w, h)
    cr = context_create(surface)
    rgb(cr, 1, .99, .96)
    paint(cr, layout)
    flush(surface)
    pixels = c.string_at(getdata(surface), w * h * 4)
    image = QImage(pixels, w, h, w * 4, QImage.Format_ARGB32_Premultiplied).copy()
    unref(layout)
    context_destroy(context)
    context_destroy(cr)
    surface_destroy(probe)
    surface_destroy(surface)
    return image, list(ink), list(box)
