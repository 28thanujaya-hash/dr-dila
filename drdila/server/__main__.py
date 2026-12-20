"""Start the Dr. Dila run service: python -m drdila.server --jobs ~/drdila-jobs"""

import argparse
from pathlib import Path

from .runner import serve


def main() -> None:
    ap = argparse.ArgumentParser(prog="drdila.server", description="Run Dr. Dila jobs with MrBayes on this GPU computer.")
    ap.add_argument("--jobs", type=Path, default=Path.home() / "drdila-jobs", help="folder that holds job folders")
    ap.add_argument("--mb", default="mb", help="MrBayes program (built with BEAGLE)")
    ap.add_argument("--iqtree", default="iqtree2", help="IQ-TREE program, for ModelFinder")
    ap.add_argument("--once", action="store_true", help="run waiting jobs, then exit")
    a = ap.parse_args()
    serve(a.jobs.expanduser(), a.mb, a.iqtree, once=a.once)


if __name__ == "__main__":
    main()
