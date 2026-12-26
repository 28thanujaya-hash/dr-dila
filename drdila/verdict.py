"""Did the run sample well enough to use its tree?

The Results screen says so in one line instead of leaving the numbers to be read. The three
numbers are the ones MrBayes itself reports:

* the average standard deviation of split frequencies between the independent runs (the
  "agreement"), from the run's progress;
* the smallest effective sample size (minESS) and the largest PSRF, from the `.pstat` file
  MrBayes writes with `sump`.

The thresholds are MrBayes's own advice in its manual (3.2): ESS above 100 for every
parameter, PSRF close to 1.0, and the runs agreeing below the target set for the run.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ESS_MIN = 100.0
PSRF_MAX = 1.05


@dataclass
class Checks:
    asdsf: float | None = None
    ess: float | None = None  # the lowest of every parameter
    psrf: float | None = None  # the highest of every parameter

    def good(self, target: float) -> bool:
        """True when nothing known about this run says the tree should not be used."""
        if self.asdsf is not None and self.asdsf > target:
            return False
        if self.ess is not None and self.ess < ESS_MIN:
            return False
        if self.psrf is not None and self.psrf > PSRF_MAX:
            return False
        return True

    def headline(self, target: float) -> str:
        """Which check failed, in one line. It names the same check that `why` explains."""
        if self.asdsf is not None and self.asdsf > target:
            return "The runs did not agree yet. Do not use this tree."
        if self.ess is not None and self.ess < ESS_MIN:
            return "There are too few samples yet. Do not use this tree."
        if self.psrf is not None and self.psrf > PSRF_MAX:
            return "The runs have not settled on the same values yet. Do not use this tree."
        return "The runs agreed. The checks look good."

    def why(self, target: float) -> str:
        """The one thing to say about a run that did not sample well enough."""
        if self.asdsf is not None and self.asdsf > target:
            return (f"The two runs still differ by {self.asdsf:.4f}, and the target is {target:g}. "
                    "Continue this run, below, to give it more steps.")
        if self.ess is not None and self.ess < ESS_MIN:
            return (f"The samples are too few to trust: the lowest effective sample size is {self.ess:,.0f}, "
                    f"and {ESS_MIN:,.0f} is the least that is usually accepted. Continue this run, below.")
        if self.psrf is not None and self.psrf > PSRF_MAX:
            return (f"The runs ended on different values (PSRF {self.psrf:.3f}, and it should be close to 1). "
                    "Continue this run, below.")
        return ""


def read_pstat(path: Path) -> Checks:
    """The lowest ESS and highest PSRF in a MrBayes .pstat file (an empty Checks if unreadable)."""
    out = Checks()
    try:
        lines = [ln for ln in path.read_text(errors="replace").splitlines() if ln.strip()]
    except OSError:
        return out
    head: list[str] = []
    for ln in lines:
        if ln.lstrip().startswith("["):
            continue
        cells = ln.rstrip().split("\t")
        if not head:
            head = [c.strip() for c in cells]
            continue
        row = dict(zip(head, cells))
        for key, name, keep in (("minESS", "ess", min), ("PSRF", "psrf", max)):
            try:
                v = float(row.get(key, "").strip())
            except (TypeError, ValueError):
                continue
            if v != v:  # MrBayes writes NA as a word, but be safe about nan
                continue
            now = getattr(out, name)
            setattr(out, name, v if now is None else keep(now, v))
    return out


def checks_of(results_dir: str | None, asdsf: float | None, run_name: str = "DILAS") -> Checks:
    """The checks for a finished run, from its results folder and its last reported agreement."""
    c = Checks(asdsf=asdsf)
    if results_dir:
        folder = Path(results_dir)
        stat = folder / f"{run_name}.pstat"
        if not stat.exists():
            stat = next(iter(sorted(folder.glob("*.pstat"))), stat)
        found = read_pstat(stat)
        c.ess, c.psrf = found.ess, found.psrf
    return c
