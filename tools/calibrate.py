"""Abre KeyLume en la calibración: `uv run python tools/calibrate.py`."""

import sys

from keylume.__main__ import main

if __name__ == "__main__":
    sys.exit(main(["--calibrate"]))
