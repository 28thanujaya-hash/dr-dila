"""Who made DILAS possible, and what to cite. Shown on the About screen (see CREDITS.md)."""

import sys

from . import __version__
from .updates import version_text

# Tagline: shown near the name, but never part of the brand name or logo.
TAGLINE = "Divergence Inference of Lineages And Species"
WHAT = ("DILAS builds phylogenetic trees by two methods, Bayesian inference with MrBayes and maximum likelihood with "
        "IQ-TREE, and draws them. In the tree viewer you can show support values, re-root the tree, collapse or colour "
        "groups, choose a rectangular or circular layout, and export the picture as PDF, SVG or PNG or the tree as "
        "Newick.")
COPYRIGHT = "Copyright © 2026 Dr. Dilakshini Dayananda"
CREATOR = "Dr. Dilakshini Dayananda, Genetics and Molecular Biology Unit, University of Sri Jayewardenepura, Sri Lanka"

REPO = "https://github.com/28thanujaya-hash/dr-dila"

# References in APA 7th edition style. *...* marks italics (journal, volume, software title):
# plain text drops the marks, and the copied HTML (pasted into Word) keeps the italics.
DOI = ""  # DILAS's own DOI, as https://doi.org/..., once a release is registered (Zenodo)
DILAS_REF = (f"Dayananda, D. (2026). *DILAS: Divergence Inference of Lineages And Species* "
             f"(Version {__version__}) [Computer software]. {DOI or REPO}")
MRBAYES_REF = ("Ronquist, F., Teslenko, M., van der Mark, P., Ayres, D. L., Darling, A., Höhna, S., Larget, B., Liu, L., "
               "Suchard, M. A., & Huelsenbeck, J. P. (2012). MrBayes 3.2: Efficient Bayesian phylogenetic inference and "
               "model choice across a large model space. *Systematic Biology, 61*(3), 539–542. "
               "https://doi.org/10.1093/sysbio/sys029")
MPI_REF = ("Altekar, G., Dwarkadas, S., Huelsenbeck, J. P., & Ronquist, F. (2004). Parallel Metropolis coupled Markov "
           "chain Monte Carlo for Bayesian phylogenetic inference. *Bioinformatics, 20*(3), 407–415. "
           "https://doi.org/10.1093/bioinformatics/btg427")
MODELFINDER_REF = ("Kalyaanamoorthy, S., Minh, B. Q., Wong, T. K. F., von Haeseler, A., & Jermiin, L. S. (2017). ModelFinder: "
                   "Fast model selection for accurate phylogenetic estimates. *Nature Methods, 14*(6), 587–589. "
                   "https://doi.org/10.1038/nmeth.4285")
IQTREE_REF = ("Minh, B. Q., Schmidt, H. A., Chernomor, O., Schrempf, D., Woodhams, M. D., von Haeseler, A., & Lanfear, R. "
              "(2020). IQ-TREE 2: New models and efficient methods for phylogenetic inference in the genomic era. "
              "*Molecular Biology and Evolution, 37*(5), 1530–1534. https://doi.org/10.1093/molbev/msaa015")
UFBOOT_REF = ("Hoang, D. T., Chernomor, O., von Haeseler, A., Minh, B. Q., & Vinh, L. S. (2018). UFBoot2: Improving "
              "the ultrafast bootstrap approximation. *Molecular Biology and Evolution, 35*(2), 518–522. "
              "https://doi.org/10.1093/molbev/msx281")
ALRT_REF = ("Guindon, S., Dufayard, J.-F., Lefort, V., Anisimova, M., Hordijk, W., & Gascuel, O. (2010). New algorithms "
            "and methods to estimate maximum-likelihood phylogenies: Assessing the performance of PhyML 3.0. "
            "*Systematic Biology, 59*(3), 307–321. https://doi.org/10.1093/sysbio/syq010")
BEAGLE3_REF = ("Ayres, D. L., Cummings, M. P., Baele, G., Darling, A. E., Lewis, P. O., Swofford, D. L., Huelsenbeck, J. P., "
               "Lemey, P., Rambaut, A., & Suchard, M. A. (2019). BEAGLE 3: Improved performance, scaling, and usability for "
               "a high-performance computing library for statistical phylogenetics. *Systematic Biology, 68*(6), 1052–1061. "
               "https://doi.org/10.1093/sysbio/syz020")
BEAGLE_REF = ("Ayres, D. L., Darling, A., Zwickl, D. J., Beerli, P., Holder, M. T., Lewis, P. O., Huelsenbeck, J. P., "
              "Ronquist, F., Swofford, D. L., Cummings, M. P., Rambaut, A., & Suchard, M. A. (2012). BEAGLE: An application "
              "programming interface and high-performance computing library for statistical phylogenetics. "
              "*Systematic Biology, 61*(1), 170–173. https://doi.org/10.1093/sysbio/syr100")

# Which references a run needs, by what it used. Each list is in APA order (alphabetical).
CITATIONS = [
    ("For every analysis", [DILAS_REF]),
    ("For a Bayesian analysis", [MRBAYES_REF]),
    ("Also, when MrBayes ran on several processor threads (MPI)", [MPI_REF]),
    ("For a maximum likelihood analysis", [IQTREE_REF]),
    ("Also, when ModelFinder chose the model", [MODELFINDER_REF, IQTREE_REF]),
    ("Also, for the ultrafast bootstrap", [UFBOOT_REF]),
    ("Also, for the SH-aLRT test", [ALRT_REF]),
    ("Also, when the run used BEAGLE, on a CPU or a GPU (BEAGLE asks for both papers)", [BEAGLE3_REF, BEAGLE_REF]),
]


def plain(ref: str) -> str:
    return ref.replace("*", "")


def html_ref(ref: str) -> str:
    import html
    import re
    t = html.escape(ref, quote=False)
    t = re.sub(r"\*(.+?)\*", r"<i>\1</i>", t)
    return re.sub(r"(https://\S+)", r'<a href="\1">\1</a>', t)


def apa_sorted(refs: list[str]) -> list[str]:
    return sorted(refs, key=lambda r: plain(r).casefold())

# Copyright notices of the programs DILAS includes or installs, copied word for word from each
# project's own files: MrBayes's disclaimer (src/command.c) and source headers, IQ-TREE 2.4.0's
# main/main.cpp, BEAGLE 4.0.1's LICENSE, PyQt5's dist-info and Qt's About text. Python's is its own
# sys.copyright, so it always matches the Python inside the installed app.
NOTICES = [
    ("DILAS", COPYRIGHT + ".", "GNU GPL version 3"),
    ("MrBayes 3.2.10", "Copyright 2003 by John P. Huelsenbeck and Fredrik Ronquist; source files (c) 2002-2023.",
     "GNU GPL version 3"),
    ("Microsoft MPI 10.1.1", "Copyright (c) Microsoft Corporation. All rights reserved.", "MIT License"),
    ("IQ-TREE 2.4.0 and ModelFinder", "Copyright (C) 2006 by BUI Quang Minh, Steffen Klaere, Arndt von Haeseler.",
     "GNU GPL version 2"),
    ("Intel OpenMP runtime (shipped with IQ-TREE)", "Copyright (C) 1997-2014, Intel Corporation. All rights reserved.",
     "redistributed unmodified, as in IQ-TREE's Windows release"),
    ("BEAGLE 4.0.1 (on the GPU computer)", "Copyright (c) 2021 Phylogenetic Likelihood Working Group.", "MIT License"),
    ("PyQt5", "PyQt5 is copyright (c) Riverbank Computing Limited.", "GNU GPL version 3"),
    ("Qt 5", "Copyright (C) The Qt Company Ltd and other contributors.", "GNU LGPL version 3"),
    ("Python", sys.copyright.splitlines()[0], "Python Software Foundation License"),
]

THANKS = [
    "MrBayes: Fredrik Ronquist, John P. Huelsenbeck and the MrBayes team (GPL-3.0)",
    "BEAGLE, the high-performance library for phylogenetic likelihood calculation, on CPUs or GPUs: Daniel L. Ayres, "
    "Marc A. Suchard and the Phylogenetic Likelihood Working Group (MIT)",
    "IQ-TREE 2, ModelFinder and the ultrafast bootstrap: Bui Quang Minh, Lars S. Jermiin, Robert Lanfear and "
    "colleagues (GPL-2.0)",
    "PhyloSuite: Dong Zhang and colleagues (design inspiration only; DILAS contains no PhyloSuite code)",
    "PyQt5 (Riverbank Computing) and Qt (The Qt Company), Python, Microsoft MPI, NVIDIA CUDA, Tailscale, Ubuntu and WSL, "
    "PyInstaller and Inno Setup",
    "Software development: Claude (Anthropic), AI software engineer",
]


HEADINGS = ("About DILAS", "Citations", "With thanks to", "Copyrights and licences")


def _heading(title: str) -> list[str]:
    return [title.upper(), "─" * len(title), ""]


def about_text(markup: bool = False) -> str:
    """The About window's text (also the installer's credits page), in four headed sections."""
    lines = _heading("About DILAS") + [f"DILAS {version_text()}", TAGLINE, "", f"Created by {CREATOR}.", "", WHAT, ""]
    lines += _heading("Citations") + [
        "Please cite DILAS and the programs that did your analysis (APA 7th edition style). After a run, "
        "the Citation button on the Results screen gives the methods paragraph and references for that run.", ""]
    for group, refs in CITATIONS:
        lines += [f"{group}:", ""]
        for r in refs:
            lines += [r if markup else plain(r), ""]
    lines += _heading("With thanks to") + [f"• {t}" for t in THANKS] + [""]
    lines += _heading("Copyrights and licences") + [
        "DILAS and the programs it includes. All are free software and come with no warranty; see each licence.", ""]
    for name, notice, licence in NOTICES:
        lines += [f"• {name}: {notice} Licence: {licence}."]
    lines += ["", "The full licence texts are in the licenses and tools folders where DILAS is installed (NOTICES.txt lists them)."]
    return "\n".join(lines)


def about_html() -> str:
    """The About window: the same four sections as about_text, with real headings."""
    import html
    out, para = [], []

    def flush():
        if para:
            items = [p for p in para if p.startswith("• ")]
            if len(para) == 1 and para[0].endswith(":"):
                out.append(f"<p><b>{html.escape(para[0], quote=False)}</b></p>")
            elif items and len(items) == len(para):
                out.append("<ul>" + "".join(f"<li>{link(p[2:])}</li>" for p in para) + "</ul>")
            else:
                out.append("<p>" + "<br>".join(link(p) for p in para) + "</p>")
            para.clear()

    def link(t: str) -> str:
        return html_ref(t)

    lines = about_text(markup=True).split("\n")
    i = 0
    while i < len(lines):
        ln = lines[i]
        if i + 1 < len(lines) and lines[i + 1].startswith("─"):
            flush()
            out.append(f"<h3>{html.escape(next(h for h in HEADINGS if h.upper() == ln))}</h3>")
            i += 2
            continue
        if not ln.strip():
            flush()
        else:
            para.append(ln)
        i += 1
    flush()
    return "<style>h3{margin-top:14px; color:#1f6a8a;} ul{margin-left:-20px;}</style>" + "".join(out)


def all_refs() -> list[str]:
    """Every reference, each once: a paper can belong to more than one group (IQ-TREE to both)."""
    return apa_sorted(list(dict.fromkeys(r for _, refs in CITATIONS for r in refs)))


def citations_text() -> str:
    return "\n\n".join(plain(r) for r in all_refs())


def citations_html() -> str:
    return "".join(f"<p>{html_ref(r)}</p>" for r in all_refs())
