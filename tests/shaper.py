"""Minimal system HarfBuzz interface and regression inputs."""
import ctypes as c
from ctypes.util import find_library
from statistics import median
import struct
from time import perf_counter_ns

hb = c.CDLL(find_library("harfbuzz") or "libharfbuzz.so.0")
P, U, I, S = c.c_void_p, c.c_uint, c.c_int, c.c_char_p


def bind(name, result, *params):
    fn = getattr(hb, "hb_" + name)
    fn.argtypes, fn.restype = params, result
    return fn


class Info(c.Structure):
    _fields_ = [(s, c.c_uint32) for s in ("gid", "mask", "cluster", "var1", "var2")]


version = bind("version_string", S)
blob = bind("blob_create", P, S, U, I, P, P)
face = bind("face_create", P, P, U)
font = bind("font_create", P, P)
setup = bind("ot_font_set_funcs", None, P)
buffer = bind("buffer_create", P)
add = bind("buffer_add_utf8", None, P, S, I, U, I)
guess = bind("buffer_guess_segment_properties", None, P)
shape = bind("shape", None, P, P, P, U)
success = bind("buffer_allocation_successful", I, P)
infos = bind("buffer_get_glyph_infos", c.POINTER(Info), P, c.POINTER(U))
drop = {s: bind(s + "_destroy", None, P) for s in ("blob", "face", "font", "buffer")}


def enable_trace(buf, observer):
    """Attach a read-only observer and return the callback to keep it alive."""
    callback = c.CFUNCTYPE(I, P, P, S, P)

    @callback
    def visit(buf, _font, message, _data):
        if message.startswith(getattr(observer, "events", (b"start lookup ", b"end lookup "))):
            n = U()
            info = infos(buf, c.byref(n))
            observer(message, tuple(info[j].gid for j in range(n.value)))
        return 1

    bind("buffer_set_message_func", None, P, callback, P, P)(buf, visit, None, None)
    return visit


def sample(data, cases, rounds=0, observer=None):
    """Return final glyph IDs and optional warm medians, timing hb_shape alone."""
    b = blob(bytes(data), len(data), 0, None, None)
    f = face(b, 0)
    obj = font(f)
    setup(obj)
    drop["face"](f)
    drop["blob"](b)
    outputs, times = {}, {}
    try:
        for line in cases:
            elapsed = []
            for _ in range(rounds + 1):
                buf = buffer()
                try:
                    add(buf, line.encode(), -1, 0, -1)
                    guess(buf)
                    if observer is not None:
                        callback = enable_trace(buf, observer)
                    start = perf_counter_ns()
                    shape(obj, buf, None, 0)
                    elapsed.append((perf_counter_ns() - start) / 1e6)
                    if not success(buf):
                        raise RuntimeError(f"Buffer failure for {line}")
                    n = U()
                    info = infos(buf, c.byref(n))
                    result = tuple(info[j].gid for j in range(n.value))
                    if result != outputs.setdefault(line, result):
                        raise RuntimeError(f"Unstable result for {line}")
                finally:
                    drop["buffer"](buf)
            if rounds:
                times[line] = median(elapsed[1:])
    finally:
        drop["font"](obj)
    return outputs, times


def write(copy, pos, word):
    struct.pack_into(">H", copy, pos, word)


class Layout:
    """Read GSUB directly. Handle both native and extension lookups."""

    def __init__(self, data):
        self.data = data
        records = range(12, 12 + 16 * self.word(4), 16)
        base = next(self.long(p + 8) for p in records if data[p:p+4] == b"GSUB")
        self.list = base + self.word(base + 8)

    def word(self, p):
        return struct.unpack_from(">H", self.data, p)[0]

    def long(self, p):
        return struct.unpack_from(">I", self.data, p)[0]

    def entry(self, lookup):
        assert lookup < self.word(self.list)
        return self.list + 2 + 2 * lookup

    def header(self, lookup):
        return self.list + self.word(self.entry(lookup))

    def subtables(self, lookup, kind):
        h = self.header(lookup)
        for i in range(self.word(h + 4)):
            e = h + self.word(h + 6 + 2 * i)
            if self.word(h) == 7:
                assert self.word(e) == 1 and self.word(e + 2) == kind
                yield e + self.long(e + 4)
            else:
                assert self.word(h) == kind
                yield e


SUM = "BOOT3+4=;@F:BOOT3+4="
EDIT = "BOOT(37+13)*20-1=;@F:BOOT(37+14)*20-1="
PLOT = "BOOTPLOT SIN(X*X);@F:BOOTPLOT SIN(3X)"
MIX = "BOOTPLOT SIN(X);@F:BOOT6*7="
CASES = (
    SUM, EDIT, MIX, PLOT, "BOOT;@F:BOOT", "BOOT;@FontComputer:BOOT",
    "BOOT6*7=;@F:BOOT6*7=", "BOOT;@F:BOOT(3+4)*2=",
    "BOOT3+4=;@F:BOOTPLOT COS(X)", "BOOT;@F:BOOT1/(2-2)=",
    "BOOTPLOT SIN(X*X);@FontComputer:BOOTPLOT SIN(5X)",
    "B", "BO", "BOO", "boot", "Hello, world!", "BOOT", "BOOT;@", "BOOT;@F",
    "BOOT;BOOT", "BOOTBOOT", "BOOTBOOTBOOT", "BOOT3+4=", "BOOT1/3*3+1=",
    "BOOT(2-5)*4+1/2=", "BOOTSQRT(144)=", "BOOT2^3^2=", "BOOT(37+13)*20-1",
    "BOOT12*34+=", "BOOT1/(2-2)=", "BOOT999999+1=", "BOOTPLOT COS(X)",
    "BOOTPLOT 1/X", "BOOT1+2+3+4+5+6+7=",
)


