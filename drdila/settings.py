"""Analysis settings for one DILAS run.

Every field maps to a MrBayes 3.2.10 or BEAGLE setting. Defaults follow MrBayes
(src/bayes.c) unless the field says otherwise. The six-step screens read and
write these objects, and saved settings are these objects as JSON.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any

DATA_TYPES = ("dna", "protein", "standard")  # format datatype=
GENETIC_CODES = (
    "universal", "vertmt", "invermt", "metmt", "yeast",
    "mycoplasma", "ciliate", "echinoderm", "euplotid",
)  # lset code=
RATES = ("equal", "gamma", "propinv", "invgamma")  # lset rates= (GPU-safe subset)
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
    # Which program does the analysis: "bayesian" (MrBayes) or "ml" (IQ-TREE, built separately).
    method: str = "bayesian"

    # Data
    data_type: str = "dna"
    genetic_code: str = "universal"
    outgroup: str | None = None
    exclude_sites: str = ""  # charset syntax, empty = none
    delete_taxa: list[str] = field(default_factory=list)

    # Model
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

    # Run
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

    # Maximum likelihood (IQ-TREE). The run path itself is built in another branch.
    ml_bootstrap: str = "ultrafast"  # "ultrafast" (-B), "standard" (-b) or "none"
    ml_replicates: int = 1000
    ml_alrt: bool = False  # --alrt 1000
    ml_runs: int = 1  # --runs
    ml_nstop: int = 100  # --nstop

    # Results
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

    def changed_from_default(self) -> list[str]:
        """Names of top-level fields that differ from a fresh AnalysisSettings()."""
        base = AnalysisSettings().to_dict()
        mine = self.to_dict()
        return [k for k in mine if mine[k] != base[k]]
