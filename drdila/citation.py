"""The Citation button on the Results screen: a methods paragraph and the references for one run.

Only what the run really used is cited: BEAGLE only if the run used it, and IQ-TREE/ModelFinder
only if ModelFinder chose the model. `beagle` says where BEAGLE ran: "gpu", "cpu", or None for
MrBayes's own calculations without BEAGLE. beagle_used() reads it from the run's own commands.
"""

from __future__ import annotations

import re

from . import __version__
from .credits import (BEAGLE3_REF, BEAGLE_REF, DILAS_REF, DOI, IQTREE_REF, MODELFINDER_REF, MRBAYES_REF,
                      apa_sorted, html_ref, plain)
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


def engine_sentence(beagle: str | None) -> str:
    """The opening sentence: the engine that did the analysis first, DILAS last."""
    # BEAGLE is a likelihood library for CPUs and GPUs, so the hardware is named separately.
    lib = f" with the BEAGLE library (Ayres et al., 2012, 2019), using its {beagle.upper()} implementation" if beagle else ""
    return (f"Bayesian analyses were performed in MrBayes 3.2.10 (Ronquist et al., 2012){lib}, "
            f"run via DILAS v{__version__} (Dayananda, 2026{'; ' + DOI if DOI else ''}).")


def methods(s: AnalysisSettings, beagle: str | None, generations: int | None = None, asdsf: float | None = None) -> str:
    """A methods paragraph for this run, in plain words, matching its real settings."""
    used_mf = s.use_modelfinder and not s.partitions
    out = [engine_sentence(beagle)]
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


def references(s: AnalysisSettings, beagle: str | None) -> list[str]:
    """The run's reference list, APA 7th edition, alphabetical; *...* marks italics."""
    refs = [DILAS_REF, MRBAYES_REF]
    if s.use_modelfinder and not s.partitions:
        refs += [MODELFINDER_REF, IQTREE_REF]
    if beagle:
        refs += [BEAGLE3_REF, BEAGLE_REF]
    return apa_sorted(refs)


def citation_text(s: AnalysisSettings, beagle: str | None, generations: int | None = None, asdsf: float | None = None) -> str:
    return ("Methods\n\n" + methods(s, beagle, generations, asdsf) + "\n\nReferences\n\n"
            + "\n\n".join(plain(r) for r in references(s, beagle)))


def citation_html(s: AnalysisSettings, beagle: str | None, generations: int | None = None, asdsf: float | None = None) -> str:
    """The same, with italics, for pasting into Word."""
    import html
    return (f"<h3>Methods</h3><p>{html.escape(methods(s, beagle, generations, asdsf), quote=False)}</p><h3>References</h3>"
            + "".join(f"<p>{html_ref(r)}</p>" for r in references(s, beagle)))
