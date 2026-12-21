"""Carry out one run on this computer: python -m drdila.server.runjob <job folder>

Started in the background by the app (client/local.py), so the run carries on
when the app is closed.
"""

import sys
from pathlib import Path

from ..client.local import tool
from .runner import run_here


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        sys.exit("usage: python -m drdila.server.runjob <job folder>")
    run_here(Path(args[0]), tool("mb", "DRDILA_MB"), tool("iqtree2", "DRDILA_IQTREE"))


if __name__ == "__main__":
    main()
