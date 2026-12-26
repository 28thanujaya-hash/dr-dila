"""Write the IQ-TREE command for one maximum likelihood run.

The Bayesian method sends MrBayes a NEXUS block (mrbayes_block.py). IQ-TREE takes a command line
instead, so this module writes the command and the files it refers to:

    alignment.ml.fasta   the sequences, with the sites and sequences left out already removed
    <run>.parts.nex      the partitions, when the user set any
    <run>.constraint.nwk the group to keep together, when the user set one

IQ-TREE has no `exclude`, so DILAS removes those columns itself and moves the partitions'
site numbers to match. Every option used here is in IQ-TREE 2.4.0's own `--help`.
"""

from __future__ import annotations

import re
from pathlib import Path

from .nexus import Alignment
from .settings import AnalysisSettings, SiteModel

# DNA models: the same names IQ-TREE and ModelFinder use. The models with estimated base
# frequencies take "+F"; the rest have equal frequencies built in.
DNA_EQUAL_FREQS = {"JC", "K80", "SYM"}
PROTEIN_NAMES = {"poisson": "Poisson", "jones": "JTT", "dayhoff": "Dayhoff", "mtrev": "mtREV",
                 "mtmam": "mtMAM", "wag": "WAG", "rtrev": "rtREV", "cprev": "cpREV", "vt": "VT",
                 "blosum": "Blosum62", "lg": "LG"}
ALIGNMENT = "alignment.ml.fasta"
MIN_UFBOOT = 1000  # IQ-TREE: "-B, --ufboot NUM  Replicates for ultrafast bootstrap (>=1000)"
MIN_BOOT = 100


class InvalidSettings(ValueError):
    pass


# ---------------------------------------------------------------- sites

def parse_sites(spec: str, nchar: int) -> list[int]:
    """Site numbers (1-based) named by a charset such as "1-20 45 1-1540\\3" or "100-.".

    The same syntax MrBayes uses, so one setting serves both methods.
    """
    out: set[int] = set()
    for token in spec.replace(",", " ").split():
        m = re.fullmatch(r"(\d+|\.)(?:-(\d+|\.))?(?:\\(\d+))?", token)
        if not m:
            raise InvalidSettings(f"'{token}' isn't a site or a range of sites, such as 1-30 or 1-300\\3.")
        start = nchar if m.group(1) == "." else int(m.group(1))
        end = start if m.group(2) is None else (nchar if m.group(2) == "." else int(m.group(2)))
        step = int(m.group(3) or 1)
        if step < 1 or end < start:
            raise InvalidSettings(f"'{token}' isn't a site or a range of sites, such as 1-30 or 1-300\\3.")
        out.update(range(start, min(end, nchar) + 1, step))
    return sorted(p for p in out if 1 <= p <= nchar)


def site_ranges(positions: list[int]) -> str:
    """Site numbers written back as charset text, keeping even steps short ("1-1540\\3")."""
    left, out = sorted(set(positions)), []
    while left:
        start = left[0]
        if len(left) == 1:
            out.append(str(start))
            left = left[1:]
            continue
        step = left[1] - start
        n = 1
        while n < len(left) and left[n] - start == n * step:
            n += 1
        if n == 1:
            out.append(str(start))
        elif step == 1:
            out.append(f"{start}-{left[n - 1]}")
        else:
            out.append(f"{start}-{left[n - 1]}\\{step}")
        left = left[n:]
    return " ".join(out)


def kept_sites(s: AnalysisSettings, nchar: int) -> list[int]:
    """The sites (1-based) that go into the run, in order, after "Sites to leave out"."""
    out = parse_sites(s.exclude_sites, nchar) if s.exclude_sites.strip() else []
    left = set(out)
    return [i for i in range(1, nchar + 1) if i not in left]


def kept_taxa(a: Alignment, s: AnalysisSettings) -> list[tuple[str, str]]:
    """(name, sequence) for the sequences that go into the run, with safe names."""
    left = set(s.delete_taxa)
    return [(n, q) for n, q in zip(a.names, a.seqs) if n not in left and a.renamed.get(n, n) not in left]


def alignment_text(a: Alignment, s: AnalysisSettings) -> str:
    """The FASTA IQ-TREE reads: safe names, sequences left out removed, sites left out cut.

    DILAS writes its own copy rather than handing over the user's file, because IQ-TREE's NEXUS
    reader rejects files MrBayes reads (for example MrBayes's own primates.nex, "gap=-;").
    """
    keep = kept_sites(s, a.nchar)
    whole = len(keep) == a.nchar
    rows = []
    for name, seq in kept_taxa(a, s):
        rows.append(f">{name}\n{seq if whole else ''.join(seq[i - 1] for i in keep)}\n")
    if not rows:
        raise InvalidSettings("Every sequence is in the list of sequences to leave out.")
    if not keep:
        raise InvalidSettings("Every site is in the list of sites to leave out.")
    return "".join(rows)


def partition_text(s: AnalysisSettings, nchar: int) -> str:
    """The partitions as a NEXUS sets block, with the site numbers moved to the cut-down alignment.

    IQ-TREE reads MrBayes's own charset syntax, but after sites are left out the columns have
    shifted, so each partition's sites are mapped to their new positions.
    """
    keep = kept_sites(s, nchar)
    new_of = {old: i + 1 for i, old in enumerate(keep)}
    lines = ["#nexus", "begin sets;"]
    for p in s.partitions:
        sites = [new_of[i] for i in parse_sites(p.sites, nchar) if i in new_of]
        if not sites:
            raise InvalidSettings(f"Partition '{p.name}' has no sites left once the sites to leave out are removed.")
        lines.append(f"  charset {p.name} = {site_ranges(sites)};")
    models = ", ".join(("" if s.use_modelfinder else model_name(p.model, s.data_type) + ":") + p.name
                       for p in s.partitions)
    lines += [f"  charpartition dilas = {models};", "end;", ""]
    return "\n".join(lines)


def constraint_text(s: AnalysisSettings, a: Alignment) -> str | None:
    """"Keep these sequences together" as an IQ-TREE constraint tree (-g), or None."""
    group = [n for k in s.constraints for n in k.taxa]
    if not group:
        return None
    names = [n for n, _ in kept_taxa(a, s)]
    back = {a.renamed.get(n, n): n for n in names}
    inside = [back.get(n, n) for n in group if back.get(n, n) in names]
    outside = [n for n in names if n not in inside]
    if len(inside) < 2 or len(outside) < 2:
        return None  # nothing to constrain: the group is everything, or a single sequence
    return "((" + ",".join(inside) + ")," + ",".join(outside) + ");\n"


# ---------------------------------------------------------------- model

def model_name(m: SiteModel, data_type: str) -> str:
    """The IQ-TREE name for a hand-picked model, such as "HKY+F+I+G4" or "WAG+F+R4"."""
    if data_type == "protein":
        if m.protein_model not in PROTEIN_NAMES:
            raise InvalidSettings(f"Maximum likelihood has no model called '{m.protein_model}'.")
        base = PROTEIN_NAMES[m.protein_model] + ("+F" if m.protein_empirical_freqs else "")
    else:
        if m.dna_model == "MIXED":
            raise InvalidSettings("Averaging over all substitution models is a MrBayes option; "
                                  "maximum likelihood needs one model.")
        base = m.dna_model + ("" if m.dna_model in DNA_EQUAL_FREQS else "+F")
    n = max(2, m.ngammacat)
    rates = {"equal": "", "gamma": f"+G{n}", "propinv": "+I", "invgamma": f"+I+G{n}",
             "freerate": f"+R{n}"}.get(m.rates)
    if rates is None:
        raise InvalidSettings(f"Maximum likelihood has no rate setting called '{m.rates}'.")
    return base + rates


def model_option(s: AnalysisSettings) -> str:
    """What goes after -m: ModelFinder over IQ-TREE's whole model set, or the chosen model.

    ModelFinder here is not held to the models MrBayes has (-mset mrbayes), as it is for a
    Bayesian run: maximum likelihood can use IQ-TREE's full range.
    """
    if s.use_modelfinder:
        return "MFP"
    return model_name(s.model, s.data_type)


# ---------------------------------------------------------------- the command

def write_inputs(job: Path, s: AnalysisSettings, a: Alignment, run_name: str,
                 start_tree_newick: str | None = None) -> dict[str, str]:
    """Write the files the command refers to. Returns the file names, by kind."""
    files = {"alignment": ALIGNMENT}
    (job / ALIGNMENT).write_text(alignment_text(a, s))
    if s.partitions:
        files["partition"] = f"{run_name}.parts.nex"
        (job / files["partition"]).write_text(partition_text(s, a.nchar))
    tree = constraint_text(s, a)
    if tree:
        files["constraint"] = f"{run_name}.constraint.nwk"
        (job / files["constraint"]).write_text(tree)
    if s.start_tree == "user" and start_tree_newick:
        files["start_tree"] = f"{run_name}.start.nwk"
        (job / files["start_tree"]).write_text(start_tree_newick.strip().rstrip(";") + ";\n")
    return files


def command(s: AnalysisSettings, *, iqtree: str = "iqtree2", run_name: str = "run",
            files: dict[str, str] | None = None, resume: bool = False,
            threads: str = "AUTO", outgroup: str | None = None) -> list[str]:
    """The IQ-TREE command for this run, as a list of arguments.

    resume=True leaves out -redo, so IQ-TREE carries on from its own checkpoint (<run>.ckp.gz);
    a fresh run passes -redo, or IQ-TREE refuses to write over the earlier output.
    """
    if s.method != "ml":
        raise InvalidSettings("These settings are for the Bayesian method, not maximum likelihood.")
    f = files or {"alignment": ALIGNMENT}
    cmd = [iqtree, "-s", f["alignment"], "-m", model_option(s), "--prefix", run_name]
    if "partition" in f:
        # -p: each partition keeps its own rate, with branch lengths in proportion (as MrBayes's
        # prset ratepr=variable). -q: one rate for them all.
        cmd += ["-p" if s.partition_rates_vary else "-q", f["partition"]]
    if "constraint" in f:
        cmd += ["-g", f["constraint"]]
    if "start_tree" in f:
        cmd += ["-t", f["start_tree"]]
    if s.ml_bootstrap == "ultrafast":
        cmd += ["-B", str(s.ml_replicates)]
    elif s.ml_bootstrap == "standard":
        cmd += ["-b", str(s.ml_replicates)]
    if s.ml_alrt:
        cmd += ["--alrt", str(s.ml_replicates)]
    if s.ml_runs > 1:
        cmd += ["--runs", str(s.ml_runs)]
    if s.ml_nstop != 100:
        cmd += ["--nstop", str(s.ml_nstop)]
    og = outgroup if outgroup is not None else s.outgroup
    if og:
        cmd += ["-o", og]
    if s.seed is not None:
        cmd += ["--seed", str(s.seed)]
    cmd += ["-T", threads]
    if not resume:
        cmd.append("-redo")
    return cmd


def command_text(s: AnalysisSettings, a: Alignment | None = None, *, run_name: str = "DILAS") -> str:
    """The command as one line, for the "Commands that will be sent" box."""
    files = {"alignment": ALIGNMENT}
    if s.partitions:
        files["partition"] = f"{run_name}.parts.nex"
    if a is not None and constraint_text(s, a):
        files["constraint"] = f"{run_name}.constraint.nwk"
    if s.start_tree == "user":
        files["start_tree"] = f"{run_name}.start.nwk"
    return " ".join(command(s, run_name=run_name, files=files))


def result_files(run_name: str) -> dict[str, str]:
    """The files IQ-TREE writes that the app shows, by kind.

    `tree` is the one to open in the tree viewer: the maximum likelihood tree, with the support
    values on its branches. `consensus` is the bootstrap consensus tree, written only when the
    ultrafast bootstrap ran, and `report` is IQ-TREE's own account of the run.
    """
    return {"tree": f"{run_name}.treefile", "consensus": f"{run_name}.contree",
            "report": f"{run_name}.iqtree", "log": f"{run_name}.log"}


def support_labels(s: AnalysisSettings) -> list[str]:
    """What the numbers on the tree are, in the order IQ-TREE writes them."""
    out = []
    if s.ml_alrt:
        out.append("SH-aLRT")
    if s.ml_bootstrap == "ultrafast":
        out.append("ultrafast bootstrap")
    elif s.ml_bootstrap == "standard":
        out.append("bootstrap")
    return out
