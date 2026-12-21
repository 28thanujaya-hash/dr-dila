"""Choose a clock rate prior that puts a dated tree in the calibrations' time units.

MrBayes keeps the clock rate fixed at 1.0 unless told otherwise, so with
calibrations in millions of years it warns and the ages come out in expected
changes per site. "Automatic" (the default) instead centres a broad lognormal
prior on a rough rate taken from the data:

    rate ~ (root height in substitutions per site) / (oldest calibrated age)

The root height is half the largest corrected distance between two sequences
(Jukes-Cantor for DNA, Poisson for protein). The age is the mean age of the
oldest calibration on a group (on a tip only if no group is calibrated). The
prior's median is that rate and its standard deviation on the log scale is 1,
so the 95% range spans about seven times either way: wide enough for the data
and calibrations to decide, narrow enough to fix the time unit.
"""

from __future__ import annotations

import math
import re

from .nexus import Alignment
from .settings import Calibration

AUTO = "auto"
LOG_SD = 1.0
MAX_SEQS, MAX_SITES = 60, 3000  # distances on an even sample of sequences and sites: fast for big files
_DNA_OK = set("ACGTU")
_AA_OK = set("ACDEFGHIKLMNPQRSTVWY")


def cal_age(prior: str) -> float | None:
    """The mean (central) age of one MrBayes calibration prior, or None if it can't be read."""
    m = re.fullmatch(r"\s*([a-z]+)\s*\(([^()]*)\)\s*", prior.lower())
    if not m:
        return None
    try:
        v = [float(x) for x in m.group(2).split(",")]
    except ValueError:
        return None
    kind = m.group(1)
    pos = {"fixed": (0, 1), "lognormal": (0, 2), "gamma": (0, 2), "offsetexponential": (1, 2),
           "truncatednormal": (1, 3), "offsetlognormal": (1, 3), "offsetgamma": (1, 3)}
    if kind == "uniform" and len(v) == 2:
        age = (v[0] + v[1]) / 2
    elif kind in pos and len(v) == pos[kind][1]:
        age = v[pos[kind][0]]
    else:
        return None
    return age if age > 0 else None


_cache: dict[tuple[int, str], tuple[Alignment, float | None]] = {}


def root_height(a: Alignment, data_type: str) -> float | None:
    """Rough root height of a clock tree, in substitutions per site (remembered per alignment)."""
    hit = _cache.get((id(a), data_type))
    if hit and hit[0] is a:
        return hit[1]
    h = _root_height(a, data_type)
    _cache.clear()
    _cache[(id(a), data_type)] = (a, h)
    return h


def _root_height(a: Alignment, data_type: str) -> float | None:
    ok, states, cap = (_AA_OK, 20, 0.9) if data_type == "protein" else (_DNA_OK, 4, 0.7)
    seqs = [s.upper().replace("U", "T") for s in a.seqs]
    if len(seqs) > MAX_SEQS:
        step = len(seqs) / MAX_SEQS
        seqs = [seqs[int(i * step)] for i in range(MAX_SEQS)]
    if a.nchar > MAX_SITES:
        stride = -(-a.nchar // MAX_SITES)
        seqs = [s[::stride] for s in seqs]
    ok = {c.replace("U", "T") for c in ok}
    best = 0.0
    for i in range(len(seqs)):
        for j in range(i + 1, len(seqs)):
            n = diff = 0
            for x, y in zip(seqs[i], seqs[j]):
                if x in ok and y in ok:
                    n += 1
                    diff += x != y
            if n:
                p = min(diff / n, cap)
                b = (states - 1) / states
                best = max(best, -b * math.log(1 - p / b))
    return best / 2 if best > 0 else None


def auto_rate(a: Alignment | None, data_type: str, cals: list[Calibration]) -> float | None:
    """The rate the automatic prior is centred on, or None if there is nothing to go on."""
    if not a or not cals:
        return None
    groups = [c for c in cals if c.target not in a.names and c.target not in a.renamed.values()]
    ages = [x for x in (cal_age(c.prior) for c in (groups or cals)) if x]
    height = root_height(a, data_type)
    if not ages or not height:
        return None
    return height / max(ages)


def resolve(prior: str, a: Alignment | None, data_type: str, cals: list[Calibration]) -> str:
    """The clockratepr value to give MrBayes. Anything but "auto" is passed through."""
    if prior != AUTO:
        return prior
    r = auto_rate(a, data_type, cals)
    if r is None:
        return "fixed(1.0)"  # no calibrations: relative ages, as MrBayes does by default
    return f"lognormal({math.log(r):.2f},{LOG_SD:.2f})"
