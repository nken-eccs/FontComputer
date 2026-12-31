"""Compare one- and two-window inputs on a warm, unmodified system shaper."""

from pathlib import Path
from shaper import EDIT, MIX, PLOT, SUM, sample, version

if __name__ == "__main__":
    data = Path("FontComputer.ttf").read_bytes()
    inputs = ("BOOT", "BOOT;@F:BOOT", SUM, EDIT, MIX, PLOT, "BOOTBOOTBOOT")
    outputs, times = sample(data, inputs, rounds=21)
    print("HarfBuzz", version().decode(), "median of 21 warm hb_shape calls")
    for text in inputs:
        print(f"{times[text]:7.2f} ms  {len(outputs[text]):4d} glyphs  {text}")
