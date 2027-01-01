"""Run the desktop and physical sharing tests using the installed HarfBuzz."""

from argparse import ArgumentParser
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
SUITES = ("storage", "run", "boot_trace", "long_trace", "shared_calculator",
          "shared_plot", "plot_offsets", "legacy_triple")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--dual", action="store_true", help="Also test Pillow's Linux libraries")
    args = parser.parse_args()
    for name in SUITES + (("dual", "raster") if args.dual else ()):
        print(f"\n[{name}]", flush=True)
        subprocess.run([sys.executable, ROOT / "tests" / (name + ".py")],
                       cwd=ROOT, check=True)
    print("All suites passed.")


if __name__ == "__main__":
    main()
