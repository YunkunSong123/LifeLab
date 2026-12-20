"""Separate registration and receipts for 0.49a. Default invocation only verifies."""

import sys

from .. import admit21
from ..v48 import __main__ as runner
from .study import candidate, version


def main():
    # Rebuild the independent old-vs-new test before entering any new simulation hooks.
    reporting = any(arg in ("--help", "-h", "--analyze") for arg in sys.argv[1:])
    spec = None if reporting else candidate(admit21.plan21())
    with version(spec):
        runner.main()


if __name__ == "__main__":
    main()
