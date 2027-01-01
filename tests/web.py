"""Check the public gzip and run the website's actual edits in Node.

Use Node.js 20+ and Python with fontTools and system HarfBuzz. Pass
--pillow to repeat with the HarfBuzz symbols in Pillow's Linux wheel.
This checks font data and output glyphs, independently of the browser UI.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from ctypes.util import find_library
from hashlib import sha256
from pathlib import Path
import gzip
import subprocess

from fontTools.ttLib.sfnt import calcChecksum

from crosscheck import Library
from shared_calculator import output
from glyphs import EDITOR, E_CARET, edit

ROOT = Path(__file__).resolve().parents[1]
DIGEST = "d5c2844e26c6175eb42e629d0cab22c47d2f938882dd8f2d931900a53a3f310e"
LINE = "BOOT6*7=;@FontComputer:BOOT6*7="
NODE = """
const app = require('./web/font.js');
const fs = require('node:fs');
const bytes = fs.readFileSync('FontComputer.ttf.gz');
const compressed = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length);
async function check() {
  const original = await app.decode(compressed);
  const raw = await app.decode(original);
  const mode = process.argv[1];
  const data = mode === 'original' ? raw : app.experiment(raw, mode).buffer;
  process.stdout.write(Buffer.from(data));
}
check().catch(e => { console.error(e); process.exitCode = 1; });
"""


def check(pillow):
    subprocess.run(["node", "--check", "web/editor.js"], check=True, cwd=ROOT)
    original = gzip.decompress((ROOT / "FontComputer.ttf.gz").read_bytes())
    assert sha256(original).hexdigest() == DIGEST
    engines = [Library(find_library("harfbuzz"))]
    if pillow:
        from PIL import _imagingft
        engines.append(Library(_imagingft.__file__))
    normal = output("6*7", "42", "6*7", "42")
    literal = (EDITOR + 5, *(edit(2, c) for c in "BOOT6*7="), E_CARET + 8)
    states = {
        "original": normal,
        "call": normal[:9] + literal,
        "product": output("6*7", "48", "6*7", "48"),
    }
    for mode, expected in states.items():
        data = subprocess.check_output(["node", "-e", NODE, mode], cwd=ROOT)
        assert (data == original) == (mode == "original")
        assert len(data) == len(original) and calcChecksum(data) == 0xB1B0AFBA
        for engine in engines:
            with ExitStack() as stack:
                shape = engine.load(data, stack)
                assert shape(LINE) == expected
                if mode == "original":
                    assert shape("BOO") == (100, 101, 101)
                    assert shape("BOOT") == (100, 101, 101, 3001)
                    assert shape("BOOT;@FontComputer:BOOT") == (5002, 5004)
                if mode == "product":
                    assert shape(LINE.replace("6*7", "7*6")) == output("7*6", "42", "7*6", "42")
            print(f"HarfBuzz {engine.version}  {mode}  {len(expected)} glyphs matched")


if __name__ == "__main__":
    args = ArgumentParser(description=__doc__)
    args.add_argument("--pillow", action="store_true")
    check(args.parse_args().pillow)
