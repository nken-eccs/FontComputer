"""Run regressions or measure the remaining gaps in the interpreter."""

from argparse import ArgumentParser
from pathlib import Path
from subprocess import run
from sys import executable

ROOT = Path(__file__).resolve().parent
REGRESSIONS = (
    "run", "normal", "trace", "words", "prefix", "readers", "self_class",
    "batches", "test_census", "test_reference", "context", "coverage", "classes",
    "formats", "ligatures", "recurse", "limits", "bounds", "curves", "alias",
    "evidence", "web", "check", "extend", "intervals", "split", "positions", "dispatch", "helpers",
)
DIAGNOSTICS = ("census", "audit", "probe", "replay")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--diagnostics", action="store_true",
                        help="Print coverage and failures of individual replays.")
    args = parser.parse_args()
    scripts = DIAGNOSTICS if args.diagnostics else REGRESSIONS
    for name in scripts:
        path = Path("tests", name + ".py")
        print(f"\n--- {path} ---", flush=True)
        run([executable, str(path)], cwd=ROOT, check=True)
    if args.diagnostics:
        print("Diagnostics complete. Review the reported gaps and omitted types.")
    else:
        print(f"Passed {len(scripts)} regression programs.")


if __name__ == "__main__":
    main()
