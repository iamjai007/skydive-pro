"""Package module entry point (`python -m skydive_pro`)."""

import sys

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
