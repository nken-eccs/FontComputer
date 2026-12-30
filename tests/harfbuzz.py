"""Minimal ctypes bindings for the system HarfBuzz library."""

import ctypes as ct
from ctypes.util import find_library

library = find_library("harfbuzz")
if not library:
    raise SystemExit("Install the HarfBuzz shared library to run these tests.")

hb = ct.CDLL(library)
pointer = ct.c_void_p
uint = ct.c_uint
string = ct.c_char_p


class GlyphInfo(ct.Structure):
    _fields_ = [
        (field, ct.c_uint32) for field in ("codepoint", "mask", "cluster", "var1", "var2")
    ]


def bind(name, result, *args):
    function = getattr(hb, name)
    function.restype = result
    function.argtypes = args
    return function


version = bind("hb_version_string", string)().decode()
blob_create = bind("hb_blob_create", pointer, string, uint, ct.c_int, pointer, pointer)
blob_destroy = bind("hb_blob_destroy", None, pointer)
face_create = bind("hb_face_create", pointer, pointer, uint)
face_destroy = bind("hb_face_destroy", None, pointer)
font_create = bind("hb_font_create", pointer, pointer)
font_destroy = bind("hb_font_destroy", None, pointer)
set_funcs = bind("hb_ot_font_set_funcs", None, pointer)
buffer_create = bind("hb_buffer_create", pointer)
buffer_destroy = bind("hb_buffer_destroy", None, pointer)
add_utf8 = bind("hb_buffer_add_utf8", None, pointer, string, ct.c_int, uint, ct.c_int)
guess_properties = bind("hb_buffer_guess_segment_properties", None, pointer)
shape = bind("hb_shape", None, pointer, pointer, pointer, uint)
success = bind("hb_buffer_allocation_successful", ct.c_int, pointer)
glyph_infos = bind(
    "hb_buffer_get_glyph_infos", ct.POINTER(GlyphInfo), pointer, ct.POINTER(uint)
)


class Font:
    """Own a single font and use a fresh buffer for every input."""

    def __init__(self, data):
        # HB_MEMORY_MODE_DUPLICATE copies the bytes. The face keeps the blob
        # alive, and the font in turn keeps the face alive.
        blob = blob_create(data, len(data), 0, None, None)
        face = face_create(blob, 0)
        self.font = font_create(face)
        set_funcs(self.font)
        face_destroy(face)
        blob_destroy(blob)

    def close(self):
        font_destroy(self.font)
        self.font = None

    def shape(self, text):
        """Return the glyph IDs from one ordinary call with default features."""
        buffer = buffer_create()
        try:
            data = text.encode("utf-8")
            add_utf8(buffer, data, len(data), 0, len(data))
            guess_properties(buffer)
            shape(self.font, buffer, None, 0)
            if not success(buffer):
                raise RuntimeError(f"HarfBuzz could not shape {text!r}")
            count = uint()
            info = glyph_infos(buffer, ct.byref(count))
            return [info[i].codepoint for i in range(count.value)]
        finally:
            buffer_destroy(buffer)
