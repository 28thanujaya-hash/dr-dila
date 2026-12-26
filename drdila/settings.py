"""Analysis settings for one DILAS run.

Every field maps to a MrBayes 3.2.10 or BEAGLE setting. Defaults follow MrBayes
(src/bayes.c) unless the field says otherwise. The six-step screens read and
write these objects, and saved settings are these objects as JSON.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any

METHODS = ("bayesian", "ml")  # Bayesian: MrBayes. Maximum likelihood: IQ-TREE.
BOOTSTRAPS = ("ultrafast", "standard", "none")  # maximum likelihood: -B, -b, neither
DATA_TYPES = ("dna", "protein", "standard")  # format datatype=
GENETIC_CODES = (
    "universal", "vertmt", "invermt", "metmt", "yeast",
    "mycoplasma", "ciliate", "echinoderm", "euplotid",
)  # lset code=
RATES = ("equal", "gamma", "propinv", "invgamma")  # lset rates= (GPU-safe subset)
# Maximum likelihood has one rate option MrBayes has not: free rates (+R), where each rate category
# is estimated instead of following a gamma distribution.
ML_RATES = RATES + ("freerate",)
PROTEIN_MODELS = (
    "poisson", "jones", "dayhoff", "mtrev", "mtmam", "wag",
    "rtrev", "cprev", "vt", "blosum", "lg",
)  # prset aamodelpr=fixed(...)
CLOCK_MODELS = ("strict", "cpp", "tk02", "wn", "igr", "iln", "mixed")  # prset clockvarpr=

# Named DNA models -> (lset nst, statefreqpr equal?)
DNA_MODELS: dict[str, tuple[str, bool]] = {
    "JC": ("1", True),
    "F81": ("1", False),
    "K80": ("2", True),
    "HKY": ("2", False),
    "SYM": ("6", True),
    "GTR": ("6", False),
    "MIXED": ("mixed", False),  # lset nst=mixed: average over all reversible models
}


@dataclass
class SiteModel:
    """Model for the whole alignment, or for one partition."""

    dna_model: str = "GTR"  # key of DNA_MODELS
    protein_model: str = "wag"  # used when data type is protein; "mixed" averages
    rates: str = "invgamma"
    ngammacat: int = 4
    protein_empirical_freqs: bool = False  # prset statefreqpr=fixed(empirical) for protein (ModelFinder "+F")


@dataclass
class Partition:
    name: str
    sites: str  # MrBayes charset syntax, for example "1-1540\\3"
    model: SiteModel = field(default_factory=SiteModel)


@dataclass
class Calibration:
    """One `calibrate` entry. `prior` is MrBayes syntax, e.g. 'offsetexponential(55,60)'."""

    target: str  # a taxon name, or a taxset/constraint name for an interior node
    prior: str


@dataclass
class Constraint:
    """One `constraint` (a group kept monophyletic)."""

    name: str
    taxa: list[str]


@dataclass
class AnalysisSettings:
    # Which method does the analysis. The data, outgroup, sites and sequences left out, the model
    # and the partitions are shared; everything named ml_* belongs to maximum likelihood alone, and
    # the MCMC, prior, clock and GPU settings belong to the Bayesian method alone.
    method: str = "bayesian"

    # Step 1: data
    data_type: str = "dna"
    genetic_code: str = "universal"
    outgroup: str | None = None
    exclude_sites: str = ""  # charset syntax, empty = none
    delete_taxa: list[str] = field(default_factory=list)

    # Step 2: model
    use_modelfinder: bool = True
    model: SiteModel = field(default_factory=SiteModel)
    partitions: list[Partition] = field(default_factory=list)
    partition_rates_vary: bool = True  # prset ratepr=variable
    brlens_prior: str = "unconstrained:exp(10.0)"  # MrBayes default
    constraints: list[Constraint] = field(default_factory=list)
    clock: bool = False
    clock_model: str = "strict"
    clock_tree_prior: str = "uniform"  # brlenspr=clock:uniform | clock:birthdeath
    clock_rate_prior: str = "auto"  # prset clockratepr=; "auto" = from data and calibrations (clockrate.py)
    calibrations: list[Calibration] = field(default_factory=list)
    stepping_stone: bool = False

    # Step 3: run
    ngen: int = 1_000_000
    stoprule: bool = True  # DILAS default; MrBayes default is no
    stopval: float = 0.01  # DILAS default; MrBayes default is 0.05
    nruns: int = 2
    nchains: int = 4
    samplefreq: int = 1000  # DILAS default; MrBayes default is 500
    printfreq: int = 1000
    diagnfreq: int = 5000
    checkfreq: int = 1000
    temp: float = 0.1
    start_tree: str = "random"  # or "user": a Newick tree given at run time, set with startvals
    nperts: int = 0  # mcmc nperts: random changes applied to a user start tree (MrBayes default 0)
    seed: int | None = None
    swapseed: int | None = None

    # Where the run happens. Set by the app from the "Connect your GPU computer" switch, not by the user here.
    # False: this computer, MrBayes's own CPU code. True: the GPU computer, BEAGLE on the GPU.
    use_gpu: bool = False
    # GPU (BEAGLE), used only when use_gpu. usebeagle and beagledevice are then fixed to yes and gpu.
    beagle_precision: str = "single"
    beagle_scaling: str = "dynamic"

    # Maximum likelihood (IQ-TREE). A Bayesian run ignores all of these.
    ml_bootstrap: str = "ultrafast"  # "ultrafast" (-B), "standard" (-b), or "none"
    ml_replicates: int = 1000  # -B / -b / --alrt replicates (IQ-TREE asks for at least 1,000)
    ml_alrt: bool = False  # --alrt: the SH approximate likelihood ratio test, beside the bootstrap
    ml_runs: int = 1  # --runs: whole tree searches from different starting trees
    ml_nstop: int = 100  # --nstop: tree search rounds without improvement before it stops

    # Step 6: results
    burninfrac: float = 0.25
    contype: str = "halfcompat"
    conformat: str = "figtree"
    calctreeprobs: bool = False

    # ---- saving and loading ----
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AnalysisSettings":
        """Build settings from saved JSON. Unknown keys are ignored, missing keys get defaults."""
        known = {f.name for f in fields(cls)}
        kw = {k: v for k, v in d.items() if k in known}
        if isinstance(kw.get("model"), dict):
            kw["model"] = SiteModel(**kw["model"])
        kw["partitions"] = [
            Partition(p["name"], p["sites"], SiteModel(**p.get("model", {})))
            for p in kw.get("partitions", [])
        ]
        kw["calibrations"] = [Calibration(**c) for c in kw.get("calibrations", [])]
        kw["constraints"] = [Constraint(**c) for c in kw.get("constraints", [])]
        return cls(**kw)

    @property
    def is_ml(self) -> bool:
        return self.method == "ml"

    def changed_from_default(self) -> list[str]:
        """Names of top-level fields that differ from a fresh AnalysisSettings()."""
        base = AnalysisSettings().to_dict()
        mine = self.to_dict()
        return [k for k in mine if mine[k] != base[k]]


# ---- the two methods' model lists ----
# Each method offers the models its own engine has, so a manual pick may not exist in the other.
ML_DNA_MODELS = tuple(k for k in DNA_MODELS if k != "MIXED")  # IQ-TREE has no nst=mixed


def model_available(m: SiteModel, data_type: str, method: str) -> bool:
    """Is this hand-picked model offered by `method`?"""
    if data_type == "protein":
        if m.protein_model == "mixed" and method == "ml":  # MrBayes's aamodelpr=mixed only
            return False
    elif m.dna_model not in (ML_DNA_MODELS if method == "ml" else tuple(DNA_MODELS)):
        return False
    return m.rates in (ML_RATES if method == "ml" else RATES)


def switch_method(s: "AnalysisSettings", method: str) -> None:
    """Change the method, keeping the shared settings.

    A hand-picked model stays only if the new method has it; otherwise the model goes back to
    "Choose the best model for me", with no message (each method has its own model list).
    """
    s.method = method
    if not s.use_modelfinder and not model_available(s.model, s.data_type, method):
        s.use_modelfinder = True
        s.model = SiteModel()
    for p in s.partitions:
        if not model_available(p.model, s.data_type, method):
            p.model = SiteModel()
    if method == "ml":
        s.use_gpu = False  # Connect GPU is for MrBayes with BEAGLE; IQ-TREE has no GPU option
