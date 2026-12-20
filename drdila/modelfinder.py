"""Turn a ModelFinder (IQ-TREE) model name into Dr. Dila model settings.

PhyloSuite runs ModelFinder restricted to the models MrBayes has
(`-mset mrbayes`). This maps the names it reports, such as "GTR+F+I+G4",
"HKY+F+G4", "K2P+I" or "WAG+G4", to a SiteModel. Anything MrBayes can't run on
the GPU, such as FreeRate (+R) models, raises ValueError.
"""

from __future__ import annotations

import re

from .settings import SiteModel

_DNA = {"JC": "JC", "JC69": "JC", "F81": "F81", "K2P": "K80", "K80": "K80",
        "HKY": "HKY", "HKY85": "HKY", "SYM": "SYM", "GTR": "GTR"}
_PROT = {"POISSON": "poisson", "JTT": "jones", "DAYHOFF": "dayhoff", "MTREV": "mtrev",
         "MTMAM": "mtmam", "WAG": "wag", "RTREV": "rtrev", "CPREV": "cprev",
         "VT": "vt", "BLOSUM62": "blosum", "LG": "lg"}


def parse(name: str) -> SiteModel:
    """Return the SiteModel for a ModelFinder model name."""
    parts = name.strip().split("+")
    base, mods = parts[0].upper(), [p.upper() for p in parts[1:]]
    m = SiteModel()
    if base in _DNA:
        m.dna_model = _DNA[base]
    elif base in _PROT:
        m.protein_model = _PROT[base]
    else:
        raise ValueError(f"ModelFinder model '{name}' has no MrBayes equivalent")
    inv = any(x == "I" for x in mods)
    gam = None
    for x in mods:
        g = re.fullmatch(r"G(\d*)", x)
        if g:
            gam = int(g.group(1) or 4)
        elif x not in ("I", "F", "FO", "FQ"):
            raise ValueError(f"'+{x}' in '{name}' isn't available in MrBayes on the GPU")
    m.rates = {(False, False): "equal", (True, False): "propinv",
               (False, True): "gamma", (True, True): "invgamma"}[(inv, gam is not None)]
    if gam:
        m.ngammacat = gam
    if base in _DNA and "FQ" in mods:  # +FQ = equal base frequencies
        m.dna_model = {"GTR": "SYM", "HKY": "K80", "F81": "JC"}.get(m.dna_model, m.dna_model)
    if base in _PROT and "F" in mods:  # +F = frequencies counted from the data
        m.protein_empirical_freqs = True
    return m
