"""Checks shown on the Review step.

Only rules that the engine itself enforces, or that make a setting have no effect, are errors. The
limits come from the MrBayes 3.2.10 source, or from IQ-TREE 2.4.0 for a maximum likelihood run, as
noted next to each rule. Passing these checks does not mean the analysis is scientifically right.
"""

from __future__ import annotations

import re

from dataclasses import dataclass

from .settings import (
    BOOTSTRAPS, CLOCK_MODELS, DATA_TYPES, DNA_MODELS, GENETIC_CODES, METHODS, PROTEIN_MODELS, RATES,
    AnalysisSettings, SiteModel,
)

ERROR, WARNING, NOTE = "error", "warning", "note"
MIN_UFBOOT, MIN_BOOT = 1000, 100  # IQ-TREE's own smallest replicate counts for -B and -b
# Bootstrap percentages and posterior probabilities are different measures and must never be read
# as the same number (IQ-TREE's FAQ: trust an ultrafast bootstrap from 95%, SH-aLRT from 80%).
SUPPORT_NOTE = ("Maximum likelihood gives bootstrap percentages, not the posterior probabilities of a "
                "Bayesian run. The two aren't on the same scale, so don't compare them with each other: "
                "a group is well supported from about 95% for the ultrafast bootstrap, or 80% for SH-aLRT.")
SS_MIN_SAMPLES = 51 * 4  # (nsteps 50 + burn-in step) x a few samples each
STEP_DATA, STEP_MODEL, STEP_RUN, STEP_RESULTS = 1, 2, 3, 6


@dataclass(frozen=True)
class Issue:
    level: str  # ERROR blocks the run; WARNING and NOTE do not
    step: int  # screen that holds the setting
    field: str  # AnalysisSettings field name, for "Go to setting"
    message: str


def _check_ml_site_model(m: SiteModel, data_type: str, where: str, out: list[Issue]) -> None:
    """A hand-picked model for a maximum likelihood run: it must be one IQ-TREE has."""
    from .iqtree_block import InvalidSettings, model_name  # here: iqtree_block imports nothing from this file

    if data_type == "protein" and m.protein_model not in PROTEIN_MODELS and m.protein_model != "mixed":
        out.append(Issue(ERROR, STEP_MODEL, "model", f"{where}: unknown protein model '{m.protein_model}'."))
        return
    if data_type != "protein" and m.dna_model not in DNA_MODELS:
        out.append(Issue(ERROR, STEP_MODEL, "model", f"{where}: unknown DNA model '{m.dna_model}'."))
        return
    try:
        model_name(m, data_type)
    except InvalidSettings as e:
        out.append(Issue(ERROR, STEP_MODEL, "model", f"{where}: {e}"))
        return
    # model.c in IQ-TREE: the number of rate categories must be at least 2.
    if not 2 <= m.ngammacat <= 19:
        out.append(Issue(ERROR, STEP_MODEL, "model", f"{where}: rate categories must be between 2 and 19."))


def _check_ml(s: AnalysisSettings, out: list[Issue]) -> None:
    """Checks for a maximum likelihood (IQ-TREE) run. The Bayesian settings are not used by it."""
    add = lambda *a: out.append(Issue(*a))  # noqa: E731
    if s.use_gpu:
        # IQ-TREE has no GPU version, so Connect GPU belongs to the Bayesian method alone.
        add(ERROR, STEP_RUN, "use_gpu", "Maximum likelihood runs on this computer's processor, so Connect GPU "
            "can't be used with it. Turn Connect GPU off, or choose the Bayesian method.")
    if s.ml_bootstrap not in BOOTSTRAPS:
        add(ERROR, STEP_RUN, "ml_bootstrap", f"Unknown bootstrap setting '{s.ml_bootstrap}'.")
    elif s.ml_bootstrap == "ultrafast" and s.ml_replicates < MIN_UFBOOT:
        # IQ-TREE: "-B, --ufboot NUM  Replicates for ultrafast bootstrap (>=1000)"
        add(ERROR, STEP_RUN, "ml_replicates", f"The ultrafast bootstrap needs at least {MIN_UFBOOT:,} replicates.")
    elif s.ml_bootstrap == "standard" and s.ml_replicates < MIN_BOOT:
        add(ERROR, STEP_RUN, "ml_replicates", f"The standard bootstrap needs at least {MIN_BOOT} replicates.")
    if s.ml_alrt and s.ml_replicates < MIN_UFBOOT:
        add(ERROR, STEP_RUN, "ml_replicates", f"The SH-aLRT test needs at least {MIN_UFBOOT:,} replicates.")
    if s.ml_replicates > 1_000_000:
        add(ERROR, STEP_RUN, "ml_replicates", "That is far more replicates than IQ-TREE can run. Use 1,000 to 10,000.")
    if s.ml_runs < 1:
        add(ERROR, STEP_RUN, "ml_runs", "Tree searches must be at least 1.")
    if s.ml_nstop < 1:
        add(ERROR, STEP_RUN, "ml_nstop", "Rounds without improvement must be at least 1.")
    if s.ml_bootstrap == "none" and not s.ml_alrt:
        add(WARNING, STEP_RUN, "ml_bootstrap", "Without a bootstrap or the SH-aLRT test the tree has no support "
            "values, so there is nothing to say how well each group is supported.")
    if s.clock:
        add(WARNING, STEP_MODEL, "clock", "Dated tree is a Bayesian setting, so a maximum likelihood run ignores it "
            "and its calibrations. The branch lengths will be expected changes per site.")
    if s.stepping_stone:
        add(WARNING, STEP_MODEL, "stepping_stone", "Estimating the marginal likelihood is a Bayesian setting, so a "
            "maximum likelihood run ignores it.")
    if s.use_modelfinder:
        add(NOTE, STEP_MODEL, "use_modelfinder", "The best model is chosen at the start of the run, from IQ-TREE's "
            "whole model set." + (" Each partition gets its own." if s.partitions else ""))
    # The warning the person asked for, shown beside Method and with the results.
    add(NOTE, 1, "method", SUPPORT_NOTE)


def _check_site_model(m: SiteModel, data_type: str, where: str, out: list[Issue]) -> None:
    if data_type == "protein":
        if m.protein_model != "mixed" and m.protein_model not in PROTEIN_MODELS:
            out.append(Issue(ERROR, STEP_MODEL, "model", f"{where}: unknown protein model '{m.protein_model}'."))
    elif m.dna_model not in DNA_MODELS:
        out.append(Issue(ERROR, STEP_MODEL, "model", f"{where}: unknown DNA model '{m.dna_model}'."))
    if m.rates not in RATES:
        out.append(Issue(ERROR, STEP_MODEL, "model", f"{where}: rate variation '{m.rates}' isn't offered, because DILAS only uses GPU-supported options."))
    # model.c: lset ngammacat accepts 2 <= n < MAX_RATE_CATS (20)
    if not 2 <= m.ngammacat <= 19:
        out.append(Issue(ERROR, STEP_MODEL, "model", f"{where}: gamma categories must be between 2 and 19."))


def check(s: AnalysisSettings) -> list[Issue]:
    out: list[Issue] = []
    add = lambda *a: out.append(Issue(*a))  # noqa: E731

    # ---- method ----
    if s.method not in METHODS:
        add(ERROR, 1, "method", f"Unknown method '{s.method}'.")

    # ---- data ----
    if s.data_type == "standard":
        # mcmc.c: BEAGLE is never used for standard (morphology) data
        add(ERROR, STEP_DATA, "data_type", "Morphology data can't use the GPU, so DILAS can't run it there. Choose DNA or protein data."
            if s.use_gpu and not s.is_ml else "DILAS doesn't offer morphology models yet. Choose DNA or protein data.")
    elif s.data_type not in DATA_TYPES:
        add(ERROR, STEP_DATA, "data_type", f"Unknown data type '{s.data_type}'.")
    if s.genetic_code not in GENETIC_CODES:
        add(ERROR, STEP_DATA, "genetic_code", f"Unknown genetic code '{s.genetic_code}'.")
    if s.outgroup and s.outgroup in s.delete_taxa:
        add(ERROR, STEP_DATA, "outgroup", "The outgroup is in the list of sequences to leave out. Choose another outgroup or keep it in.")

    # ---- model ----
    # A Bayesian run with partitions always needs each partition's model picked by hand (ModelFinder
    # is not offered then); IQ-TREE's ModelFinder does choose a model for each partition.
    picked = _check_ml_site_model if s.is_ml else _check_site_model
    if not s.use_modelfinder or (s.partitions and not s.is_ml):
        if s.partitions:
            names = [p.name for p in s.partitions]
            if len(set(names)) != len(names):
                add(ERROR, STEP_MODEL, "partitions", "Two partitions have the same name. Give each a different name.")
            for p in s.partitions:
                if not p.sites.strip():
                    add(ERROR, STEP_MODEL, "partitions", f"Partition '{p.name}' has no sites.")
                picked(p.model, s.data_type, f"Partition '{p.name}'", out)
        else:
            picked(s.model, s.data_type, "Model", out)
    elif s.partitions:  # maximum likelihood with ModelFinder: the sites still have to make sense
        if len({p.name for p in s.partitions}) != len(s.partitions):
            add(ERROR, STEP_MODEL, "partitions", "Two partitions have the same name. Give each a different name.")
        for p in s.partitions:
            if not p.sites.strip():
                add(ERROR, STEP_MODEL, "partitions", f"Partition '{p.name}' has no sites.")
    if s.is_ml:
        _check_ml(s, out)
        return out
    if s.clock:
        if s.clock_model not in CLOCK_MODELS:
            add(ERROR, STEP_MODEL, "clock_model", f"Unknown clock model '{s.clock_model}'.")
        if s.clock_tree_prior not in ("uniform", "birthdeath"):
            add(ERROR, STEP_MODEL, "clock_tree_prior", "Tree prior for a dated tree must be uniform or birth-death.")
        if not s.calibrations:
            add(WARNING, STEP_MODEL, "calibrations", "No calibrations: the tree will be dated in relative units, not millions of years. Add a calibration for ages in time.")
        m = re.fullmatch(r"(fixed|normal|lognormal|exponential|gamma)\(([^()]*)\)", s.clock_rate_prior.replace(" ", ""))
        auto = s.clock_rate_prior == "auto"  # chosen from the data and calibrations (clockrate.py)
        nargs = {"fixed": 1, "normal": 2, "lognormal": 2, "exponential": 1, "gamma": 2}
        try:
            vals = [float(x) for x in m.group(2).split(",")] if m else []
        except ValueError:
            vals = []
        if auto:
            pass
        elif not m or len(vals) != nargs[m.group(1)]:
            add(ERROR, STEP_MODEL, "clock_rate_prior", "Clock rate: give " + ("one number" if m and nargs[m.group(1)] == 1
                else "two numbers separated by a comma") + ", for example 0.2 or 0.2, 0.02.")
        elif m.group(1) != "lognormal" and any(v <= 0 for v in vals):
            add(ERROR, STEP_MODEL, "clock_rate_prior", "Clock rate values must be above 0 (only a lognormal's mean, on the log scale, can be negative).")
        elif s.calibrations and m.group(1) == "fixed" and vals[0] == 1.0:
            # MrBayes warns: the clock rate stays fixed at 1.0 although nodes are calibrated.
            add(WARNING, STEP_MODEL, "clock_rate_prior", "The clock rate is fixed at 1 (the standard default), so ages are "
                "in expected changes per site, not in your calibrations' units. Choose a clock rate that suits your data.")
        # command.c DoCalibrateParm: the target must be a taxon or a defined constraint.
        if any(not c.target.strip() for c in s.calibrations):
            add(ERROR, STEP_MODEL, "calibrations", "Each calibration needs a group: a sequence name, or group1 "
                "(the group under 'Keep these sequences together').")
    elif s.calibrations:
        add(WARNING, STEP_MODEL, "calibrations", "Calibrations are set but Dated tree is off, so they will be ignored.")
    if s.use_modelfinder and not s.partitions:
        add(NOTE, STEP_MODEL, "use_modelfinder", "The best model is chosen first, before the analysis starts.")

    # ---- run ----
    if s.ngen < 1:
        add(ERROR, STEP_RUN, "ngen", "Run length must be at least 1 step.")
    elif s.ngen < s.samplefreq:
        add(ERROR, STEP_RUN, "ngen", "Run length is shorter than the gap between saved trees, so no trees would be saved. Use more steps.")
    if s.nruns < 1 or s.nchains < 1:
        add(ERROR, STEP_RUN, "nruns", "Runs and chains must each be at least 1.")
    if s.stepping_stone and s.samplefreq > 0 and s.ngen // s.samplefreq < SS_MIN_SAMPLES:
        # mcmc.c: the run is split into 50 steps (nsteps) plus a burn-in step, each needing several samples.
        add(ERROR, STEP_RUN, "ngen", f"Model comparison splits the run into 50 steps, so it needs at least "
            f"{SS_MIN_SAMPLES} saved samples. With a tree saved every {s.samplefreq:,} steps, use a run length of at "
            f"least {SS_MIN_SAMPLES * s.samplefreq:,}, or save trees more often.")
    if s.stoprule and s.stepping_stone:
        add(NOTE, STEP_RUN, "stoprule", "Model comparison (stepping-stone) runs its full length: Stop early doesn't apply to it.")
    if s.stoprule and s.nruns < 2 and not s.stepping_stone:
        # mcmc.c: split-frequency agreement is only computed between 2 or more runs
        add(ERROR, STEP_RUN, "stoprule", "Stopping early compares independent runs, so it needs at least 2 runs. Set runs to 2 or more, or turn it off.")
    if s.stoprule and not s.stepping_stone and not 0 < s.stopval < 1:
        add(ERROR, STEP_RUN, "stopval", "The agreement target must be between 0 and 1.")
    if s.temp <= 0:
        add(ERROR, STEP_RUN, "temp", "Chain heating must be a number above 0.")
    for name in ("samplefreq", "printfreq", "diagnfreq", "checkfreq"):
        if getattr(s, name) < 1:
            add(ERROR, STEP_RUN, name, f"{name} must be at least 1.")
    if s.beagle_precision not in ("single", "double"):
        add(ERROR, STEP_RUN, "beagle_precision", "GPU precision must be single or double.")
    if s.beagle_scaling not in ("dynamic", "always"):
        add(ERROR, STEP_RUN, "beagle_scaling", "Rescaling must be dynamic or always.")
    if s.nchains == 1:
        add(NOTE, STEP_RUN, "nchains", "With 1 chain per run there are no heated chains, so no swap rate is shown.")

    # ---- results ----
    # sumpt.c: burninfrac must be between 0.01 and 0.50
    if not 0.01 <= s.burninfrac <= 0.5:
        add(ERROR, STEP_RESULTS, "burninfrac", "Burn-in must be between 1% and 50%.")
    if s.contype not in ("halfcompat", "allcompat"):
        add(ERROR, STEP_RESULTS, "contype", "Consensus type must be majority rule or all compatible.")
    if s.conformat not in ("figtree", "simple"):
        add(ERROR, STEP_RESULTS, "conformat", "Tree file format must be with support values or simple.")
    return out


def blocking(issues: list[Issue]) -> bool:
    return any(i.level == ERROR for i in issues)
