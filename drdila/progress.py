"""Read progress from MrBayes screen output (its log file).

MrBayes 3.2.10 prints a line every `printfreq` generations, such as

      42000 -- [-5723.982] (-5729.008) (-5731.441) (-5730.120) * [-5724.551] ... -- 0:05:30

where the number is the generation, values in [] are the cold chains' log
likelihoods, and the last field is the estimated time left (h:mm:ss). Every
`diagnfreq` generations it prints

      Average standard deviation of split frequencies: 0.012345

(see MrBayes src/mcmc.c). This module turns those lines into a Progress record
for the Running screen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_GEN = re.compile(r"^\s*(\d+)\s+--\s+[\[(]")
_COLD = re.compile(r"\[(-?\d+(?:\.\d+)?)\]")
_LEFT = re.compile(r"--\s+(\d+):(\d{2}):(\d{2})\s*$")
_ASDSF = re.compile(r"Average standard deviation of split frequencies:\s+(NA|\d+(?:\.\d+)?)")
_REQ = re.compile(r"Chain results \((?:continued from previous run; )?(\d+) generations requested\)")
_STOPPED = re.compile(r"Analysis stopped because convergence diagnostic hit stop value")
_DONE = re.compile(r"Analysis completed in")


@dataclass
class Progress:
    generation: int = 0
    total: int | None = None
    cold_lnl: list[float] = field(default_factory=list)
    seconds_left: int | None = None
    asdsf: float | None = None
    asdsf_history: list[tuple[int, float]] = field(default_factory=list)
    finished: bool = False
    stopped_early: bool = False

    @property
    def fraction(self) -> float | None:
        if not self.total:
            return None
        return min(1.0, self.generation / self.total)


def feed(p: Progress, line: str) -> Progress:
    """Update `p` with one line of MrBayes output. Returns `p`."""
    if m := _REQ.search(line):
        p.total = int(m.group(1))
    elif m := _GEN.match(line):
        p.generation = int(m.group(1))
        p.cold_lnl = [float(x) for x in _COLD.findall(line)]
        if t := _LEFT.search(line):
            h, mi, s = (int(x) for x in t.groups())
            p.seconds_left = h * 3600 + mi * 60 + s
    elif m := _ASDSF.search(line):
        if m.group(1) != "NA":
            p.asdsf = float(m.group(1))
            p.asdsf_history.append((p.generation, p.asdsf))
    elif _STOPPED.search(line):
        p.stopped_early = True
        p.finished = True
    elif _DONE.search(line):
        p.finished = True
    return p


def parse_text(text: str) -> Progress:
    p = Progress()
    for line in text.splitlines():
        feed(p, line)
    return p
