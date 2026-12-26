"""The Citation button on the Results screen: a methods paragraph and the references for one run.

Only what the run really used is cited. For a Bayesian run that means BEAGLE only if the run used
it, and IQ-TREE/ModelFinder only if ModelFinder chose the model; `beagle` says where BEAGLE ran:
"gpu", "cpu", or None for MrBayes's own calculations without BEAGLE, and beagle_used() reads it
from the run's own commands. For a maximum likelihood run the engine is IQ-TREE itself, and the
bootstrap and SH-aLRT papers are cited only when the run asked for them. `parallel` says whether
MrBayes ran as several processes (MPI), for which MrBayes asks for its own paper.
"""

from __future__ import annotations

import re

from . import __version__
from .credits import (ALRT_REF, BEAGLE3_REF, BEAGLE_REF, DILAS_REF, DOI, IQTREE_REF, MODELFINDER_REF,
                      MRBAYES_REF, MPI_REF, UFBOOT_REF, apa_sorted, html_ref, plain)
from .settings import AnalysisSettings, SiteModel


RATE_SUFFIX = {"equal": "", "gamma": "+G", "propinv": "+I", "invgamma": "+I+G"}
CLOCKS = {
    "strict": "a strict clock",
    "cpp": "the compound Poisson relaxed clock",
    "tk02": "the autocorrelated lognormal (TK02) relaxed clock",
    "wn": "the white noise relaxed clock",
    "igr": "the independent gamma rates relaxed clock",
    "iln": "the independent lognormal rates relaxed clock",
    "mixed": "a mixture of relaxed clock models",
}
IQTREE_VERSION = "2.4.0"  # the build DILAS installs (see the installer and credits.NOTICES)
NUMBERS = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight"}


def model_name(m: SiteModel, data_type: str) -> str:
    rates = RATE_SUFFIX.get(m.rates, f" with {m.rates} rates")
    if data_type == "protein":
        if m.protein_model == "mixed":
            return "a mixed amino acid model prior" + (f" ({rates[1:]})" if rates else "")
        return m.protein_model.upper() + ("+F" if m.protein_empirical_freqs else "") + rates
    if m.dna_model == "MIXED":
        return "reversible-jump averaging over all time-reversible models (nst=mixed)" + (f" with {rates[1:]}" if rates else "")
    return m.dna_model + rates


def _count(n: int) -> str:
    return NUMBERS.get(n, str(n))


def beagle_used(job_nex: str) -> str | None:
    """Where BEAGLE ran, from the commands the run was given (job.nex): "gpu", "cpu" or None."""
    commands = job_nex[job_nex.rfind("begin mrbayes;"):]
    line = re.search(r"^\s*set\b[^;]*\busebeagle=yes\b[^;]*;", commands, re.M)
    if not line:
        return None
    return "gpu" if "beagledevice=gpu" in line.group() else "cpu"


def engine_sentence(beagle: str | None, parallel: bool = False) -> str:
    """The opening sentence: the engine that did the analysis first, DILAS last."""
    # BEAGLE is a likelihood library for CPUs and GPUs, so the hardware is named separately.
    lib = f" with the BEAGLE library (Ayres et al., 2012, 2019), using its {beagle.upper()} implementation" if beagle else ""
    mpi = ", in its parallel (MPI) version (Altekar et al., 2004)" if parallel else ""
    return (f"Bayesian analyses were performed in MrBayes 3.2.10 (Ronquist et al., 2012){lib}{mpi}, "
            f"run via DILAS v{__version__} (Dayananda, 2026{'; ' + DOI if DOI else ''}).")


def ml_engine_sentence() -> str:
    """The opening sentence of a maximum likelihood run: the engine first, DILAS last."""
    return (f"Maximum likelihood analyses were performed in IQ-TREE {IQTREE_VERSION} (Minh et al., 2020), "
            f"run via DILAS v{__version__} (Dayananda, 2026{'; ' + DOI if DOI else ''}).")


def ml_methods(s: AnalysisSettings, model: str | None = None) -> str:
    """A methods paragraph for a maximum likelihood run.

    `model` is the model IQ-TREE reports (for example "TPM2u+F+G4"), from the run's own report or
    status; without it, only the model DILAS asked for can be named.
    """
    out = [ml_engine_sentence()]
    if s.use_modelfinder:
        chosen = f", {model}," if model else ""
        out.append(f"The substitution model{chosen} was chosen with ModelFinder (Kalyaanamoorthy et al., 2017) "
                   "from the full set of models available in IQ-TREE"
                   + (", separately for each partition." if s.partitions else "."))
    else:
        from .iqtree_block import model_name
        out.append(f"The substitution model was {model or model_name(s.model, s.data_type)}.")
    if s.partitions:
        shared = "with branch lengths in proportion between partitions" if s.partition_rates_vary else \
                 "with the same branch lengths for every partition"
        out.append(f"The alignment was divided into {len(s.partitions)} partitions ("
                   + "; ".join(f"{p.name}, sites {p.sites}" for p in s.partitions) + f"), {shared}.")
    out.append(f"{_count(s.ml_runs)} independent tree searches were run, each stopping after {s.ml_nstop} rounds "
               f"without a better tree." if s.ml_runs > 1 else
               f"The tree search stopped after {s.ml_nstop} rounds without a better tree.")
    support = []
    if s.ml_bootstrap == "ultrafast":
        support.append(f"{s.ml_replicates:,} ultrafast bootstrap replicates (Hoang et al., 2018)")
    elif s.ml_bootstrap == "standard":
        support.append(f"{s.ml_replicates:,} standard (non-parametric) bootstrap replicates")
    if s.ml_alrt:
        support.append(f"the SH approximate likelihood ratio test with {s.ml_replicates:,} replicates "
                       "(Guindon et al., 2010)")
    if support:
        out.append("Branch support was assessed with " + " and ".join(support) + ".")
    else:
        out.append("No branch support values were calculated.")
    if s.outgroup:
        out.append(f"The tree was rooted on {s.outgroup}.")
    return " ".join(out)


def ml_references(s: AnalysisSettings) -> list[str]:
    refs = [DILAS_REF, IQTREE_REF]
    if s.use_modelfinder:
        refs.append(MODELFINDER_REF)
    if s.ml_bootstrap == "ultrafast":
        refs.append(UFBOOT_REF)
    if s.ml_alrt:
        refs.append(ALRT_REF)
    return apa_sorted(refs)


def model_from_report(text: str) -> str | None:
    """The model IQ-TREE chose, from its own report file (<run>.iqtree)."""
    m = re.search(r"^Best-fit model according to BIC:\s*(\S+)", text, re.M)
    if not m:
        m = re.search(r"Model of substitution:\s*(\S+)", text)
    return m.group(1) if m else None


def methods(s: AnalysisSettings, beagle: str | None, generations: int | None = None, asdsf: float | None = None,
            model: str | None = None, parallel: bool = False) -> str:
    """A methods paragraph for this run, in plain words, matching its real settings."""
    if s.is_ml:
        return ml_methods(s, model)
    used_mf = s.use_modelfinder and not s.partitions
    out = [engine_sentence(beagle, parallel)]
    if s.partitions:
        out.append(f"The alignment was divided into {len(s.partitions)} partitions, each with its own model: "
                   + "; ".join(f"{p.name}, {model_name(p.model, s.data_type)}" for p in s.partitions) + ".")
    elif used_mf:
        out.append(f"The substitution model, {model_name(s.model, s.data_type)}, was chosen with ModelFinder "
                   "(Kalyaanamoorthy et al., 2017) in IQ-TREE 2 (Minh et al., 2020) from the models available in MrBayes.")
    else:
        out.append(f"The substitution model was {model_name(s.model, s.data_type)}.")
    if s.clock:
        out.append(f"Branch lengths followed {CLOCKS.get(s.clock_model, s.clock_model + ' clock')} with "
                   f"{len(s.calibrations)} calibration(s).")
    heated = s.nchains - 1
    chains = (f"{s.nchains} chains each (one cold and {heated} heated, temperature {s.temp:g})" if heated
              else "a single chain each")
    gens = generations or s.ngen
    out.append(f"{_count(s.nruns)} independent runs of {chains} were run for {gens:,} generations, "
               f"sampling every {s.samplefreq:,} generations.")
    if s.stoprule and generations and generations < s.ngen:
        out.append(f"The analysis stopped when the average standard deviation of split frequencies fell below {s.stopval:g}"
                   + (f" (final value {asdsf:.4f})." if asdsf is not None else "."))
    elif asdsf is not None:
        out.append(f"The final average standard deviation of split frequencies was {asdsf:.4f}.")
    if s.stepping_stone:
        out.append("The marginal likelihood was estimated by stepping-stone sampling.")
    else:
        kind = "50% majority-rule" if s.contype == "halfcompat" else "all-compatible"
        out.append(f"The first {round(s.burninfrac * 100)}% of samples were discarded as burn-in, and a {kind} "
                   "consensus tree with posterior probabilities was made from the remaining trees.")
    return " ".join(out)


def references(s: AnalysisSettings, beagle: str | None, parallel: bool = False) -> list[str]:
    """The run's reference list, APA 7th edition, alphabetical; *...* marks italics."""
    if s.is_ml:
        return ml_references(s)
    refs = [DILAS_REF, MRBAYES_REF]
    if s.use_modelfinder and not s.partitions:
        refs += [MODELFINDER_REF, IQTREE_REF]
    if beagle:
        refs += [BEAGLE3_REF, BEAGLE_REF]
    if parallel:
        refs.append(MPI_REF)
    return apa_sorted(refs)


def citation_text(s: AnalysisSettings, beagle: str | None, generations: int | None = None,
                  asdsf: float | None = None, model: str | None = None, parallel: bool = False) -> str:
    return ("Methods\n\n" + methods(s, beagle, generations, asdsf, model, parallel) + "\n\nReferences\n\n"
            + "\n\n".join(plain(r) for r in references(s, beagle, parallel)))


def citation_html(s: AnalysisSettings, beagle: str | None, generations: int | None = None,
                  asdsf: float | None = None, model: str | None = None, parallel: bool = False) -> str:
    """The same, with italics, for pasting into Word."""
    import html
    return (f"<h3>Methods</h3><p>{html.escape(methods(s, beagle, generations, asdsf, model, parallel), quote=False)}</p>"
            f"<h3>References</h3>"
            + "".join(f"<p>{html_ref(r)}</p>" for r in references(s, beagle, parallel)))
