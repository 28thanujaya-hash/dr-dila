"""Start the Dr. Dila run service: python -m drdila.server --jobs ~/drdila-jobs"""

import argparse
from pathlib import Path

from .courtesy import Policy
from ..reports import AutoReporter
from .runner import serve


def main() -> None:
    ap = argparse.ArgumentParser(prog="drdila.server", description="Run Dr. Dila jobs with MrBayes on this GPU computer.")
    ap.add_argument("--jobs", type=Path, default=Path.home() / "drdila-jobs", help="folder that holds job folders")
    ap.add_argument("--mb", default="mb", help="MrBayes program (built with BEAGLE)")
    ap.add_argument("--iqtree", default="iqtree2", help="IQ-TREE program, for ModelFinder")
    ap.add_argument("--idle-minutes", type=float, default=5.0,
                    help="no keyboard or mouse for this long means nobody is using the PC: use the GPU fully (default 5)")
    ap.add_argument("--busy-share", type=float, default=0.5,
                    help="share of time MrBayes runs while someone uses the PC, 0 to 1 (default 0.5 = half)")
    ap.add_argument("--no-sharing", action="store_true", help="use the whole GPU and never give way (not recommended)")
    ap.add_argument("--report-hours", type=float, default=6.0,
                    help="send warnings to the private reports repository this often (failed runs go at once)")
    ap.add_argument("--once", action="store_true", help="run waiting jobs, then exit")
    a = ap.parse_args()
    policy = None if a.no_sharing else Policy(idle_minutes=a.idle_minutes, busy_share=min(1.0, max(0.0, a.busy_share)))
    jobs = a.jobs.expanduser()
    jobs.mkdir(parents=True, exist_ok=True)
    reporter = AutoReporter(jobs, every=a.report_hours * 3600)
    serve(jobs, a.mb, a.iqtree, once=a.once, policy=policy, reporter=reporter)


if __name__ == "__main__":
    main()
