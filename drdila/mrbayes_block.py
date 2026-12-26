"""Write the MrBayes commands for one DILAS run.

`build(settings)` returns the text of a NEXUS `begin mrbayes; ... end;` block.
The run service appends it to the user's NEXUS alignment and runs `mb` on that
file. Every command and option used here is documented in MrBayes 3.2.10's
built-in help (`help <command>`).

The BEAGLE (GPU) lines are written only for runs on the GPU computer (use_gpu).
"""

from __future__ import annotations

from . import clockrate
from .nexus import Alignment
from .settings import DNA_MODELS, AnalysisSettings, SiteModel
from .validate import blocking, check


class InvalidSettings(ValueError):
    pass


def _site_model_cmds(m: SiteModel, data_type: str, applyto: str) -> list[str]:
    a = f" applyto=({applyto})" if applyto else ""
    rates = f"rates={m.rates}" + (f" ngammacat={m.ngammacat}" if m.rates in ("gamma", "invgamma") else "")
    if data_type == "protein":
        aa = "mixed" if m.protein_model == "mixed" else f"fixed({m.protein_model})"
        out = [f"lset{a} {rates};", f"prset{a} aamodelpr={aa};"]
        if m.protein_empirical_freqs:
            out.append(f"prset{a} statefreqpr=fixed(empirical);")
        return out
    nst, equal = DNA_MODELS[m.dna_model]
    freqs = "fixed(equal)" if equal else "dirichlet(1,1,1,1)"
    out = [f"lset{a} nst={nst} {rates};"]
    if nst != "mixed":
        out.append(f"prset{a} statefreqpr={freqs};")
    return out


def checkpoint_every(s: AnalysisSettings) -> int:
    """checkfreq rounded up to a whole number of samplefreq.

    MrBayes can only continue from a checkpoint (mcmc append=yes) when the checkpoint falls on a
    sampled generation: it checks generation / (samples - 1) == samplefreq and stops with
    "Error appending to previous run" otherwise (src/mcmc.c). For example checkfreq=1000 with
    samplefreq=5000 would make every resume fail.
    """
    sf = max(1, s.samplefreq)
    return max(sf, -(-max(1, s.checkfreq) // sf) * sf)


def generations(s: AnalysisSettings) -> int:
    """ngen rounded up to a whole number of samplefreq.

    The same check in src/mcmc.c (numPreviousGen / (samples - 1) == samplefreq) means a run whose
    last generation is not a sampled one cannot be continued later: MrBayes stops with
    "Error appending to previous run". Rounding up adds at most samplefreq - 1 generations.
    """
    sf = max(1, s.samplefreq)
    return max(sf, -(-max(1, s.ngen) // sf) * sf)


def build(s: AnalysisSettings, *, run_name: str = "run", start_tree_newick: str | None = None,
          append: bool = False, alignment: Alignment | None = None) -> str:
    """Return the MrBayes block. Raises InvalidSettings if a check blocks the run.

    With use_modelfinder, the caller first sets s.model from modelfinder.parse().
    append=True continues an interrupted run from its checkpoint (mcmc append=yes).
    alignment is needed for the automatic clock rate (clockrate.py).
    """
    issues = check(s)
    if blocking(issues):
        raise InvalidSettings("; ".join(i.message for i in issues if i.level == "error"))
    if s.start_tree == "user" and not start_tree_newick:
        raise InvalidSettings("A user start tree was chosen but no tree was given.")

    L: list[str] = []
    if start_tree_newick:
        L += ["begin trees;", f"  tree start = {start_tree_newick.strip().rstrip(';')};", "end;", ""]
    L.append("begin mrbayes;")
    c = L.append

    c("set autoclose=yes nowarnings=yes;")
    # On the GPU computer: BEAGLE on the GPU. On this computer: MrBayes's own CPU code, so no BEAGLE settings
    # (the Windows build of MrBayes has no BEAGLE).
    gpu = (f"set usebeagle=yes beagledevice=gpu beagleprecision={s.beagle_precision} beaglescaling={s.beagle_scaling}"
           if s.use_gpu else "set")
    if s.seed is not None:
        gpu += f" seed={s.seed}"
    if s.swapseed is not None:
        gpu += f" swapseed={s.swapseed}"
    if gpu != "set":
        c(gpu + ";")
    c(f"log start filename={run_name}.log {'append' if append else 'replace'};")

    if s.exclude_sites.strip():
        c(f"exclude {s.exclude_sites.strip()};")
    if s.delete_taxa:
        c(f"delete {' '.join(s.delete_taxa)};")
    if s.outgroup:
        c(f"outgroup {s.outgroup};")
    if s.genetic_code != "universal":
        c(f"lset code={s.genetic_code};")

    if s.partitions:
        for p in s.partitions:
            c(f"charset {p.name} = {p.sites};")
        c(f"partition {run_name} = {len(s.partitions)}: {', '.join(p.name for p in s.partitions)};")
        c(f"set partition = {run_name};")
        for i, p in enumerate(s.partitions, 1):
            L.extend(_site_model_cmds(p.model, s.data_type, str(i)))
        c("unlink statefreq=(all) revmat=(all) shape=(all) pinvar=(all) tratio=(all);")
        if s.partition_rates_vary:
            c("prset applyto=(all) ratepr=variable;")
    else:
        L.extend(_site_model_cmds(s.model, s.data_type, ""))

    if s.constraints:
        for k in s.constraints:
            c(f"constraint {k.name} = {' '.join(k.taxa)};")
        c(f"prset topologypr=constraints({', '.join(k.name for k in s.constraints)});")

    if s.clock:
        c(f"prset brlenspr=clock:{s.clock_tree_prior} clockvarpr={s.clock_model} "
          f"clockratepr={clockrate.resolve(s.clock_rate_prior, alignment, s.data_type, s.calibrations)};")
        if s.calibrations:
            for cal in s.calibrations:
                c(f"calibrate {cal.target} = {cal.prior};")
            c("prset nodeagepr=calibrated;")
    else:
        c(f"prset brlenspr={s.brlens_prior};")

    run = (f"ngen={generations(s)} nruns={s.nruns} nchains={s.nchains} temp={s.temp} "
           f"samplefreq={s.samplefreq} printfreq={s.printfreq} diagnfreq={s.diagnfreq} "
           f"checkpoint=yes checkfreq={checkpoint_every(s)} filename={run_name}")
    if append:
        run += " append=yes"
    elif start_tree_newick:
        c("startvals tau=start V=start;")
        run += f" starttree=current nperts={s.nperts}"
    if s.stepping_stone:
        c(f"ss {run};")
        c(f"sumss filename={run_name} askmore=no;")  # askmore=yes waits for keyboard input forever
    else:
        if s.stoprule:
            run += f" stoprule=yes stopval={s.stopval}"
        c(f"mcmc {run};")
        c(f"sump filename={run_name} burninfrac={s.burninfrac};")
        t = f"sumt filename={run_name} burninfrac={s.burninfrac} contype={s.contype} conformat={s.conformat}"
        if s.calctreeprobs:
            t += " calctreeprobs=yes"
        c(t + ";")
    c("log stop;")
    L.append("end;")
    return "\n".join(x if x.startswith(("begin", "end", "  tree")) or x == "" else "  " + x for x in L) + "\n"
