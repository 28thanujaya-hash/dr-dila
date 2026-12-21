"""Who made DILAS possible, and what to cite. Shown on the About screen (see CREDITS.md)."""

import sys

from . import __version__

# Tagline: shown near the name, but never part of the brand name or logo.
TAGLINE = "Divergence Inference of Lineages And Species"
COPYRIGHT = "Copyright © 2026 Dr. Dilakshini Dayananda"
CREATOR = "Dr. Dilakshini Dayananda, Genetics and Molecular Biology Unit, University of Sri Jayewardenepura, Sri Lanka"

CITATIONS = [
    ("MrBayes 3.2", "Ronquist F, Teslenko M, van der Mark P, Ayres DL, Darling A, Höhna S, Larget B, Liu L, "
     "Suchard MA, Huelsenbeck JP. 2012. MrBayes 3.2: efficient Bayesian phylogenetic inference and model choice "
     "across a large model space. Systematic Biology 61(3): 539–542. https://doi.org/10.1093/sysbio/sys029"),
    ("BEAGLE (if the run used Connect GPU)", "Ayres DL, Cummings MP, Baele G, Darling AE, Lewis PO, Swofford DL, Huelsenbeck JP, Lemey P, "
     "Rambaut A, Suchard MA. 2019. BEAGLE 3: improved performance, scaling, and usability for a high-performance "
     "computing library for statistical phylogenetics. Systematic Biology 68(6): 1052–1061. "
     "https://doi.org/10.1093/sysbio/syz020"),
    ("BEAGLE, original paper (if the run used Connect GPU)", "Ayres DL, Darling A, Zwickl DJ, Beerli P, Holder MT, Lewis PO, Huelsenbeck JP, "
     "Ronquist F, Swofford DL, Cummings MP, Rambaut A, Suchard MA. 2012. BEAGLE: an application programming "
     "interface and high-performance computing library for statistical phylogenetics. Systematic Biology 61(1): "
     "170–173. https://doi.org/10.1093/sysbio/syr100"),
    ("IQ-TREE 2 (if ModelFinder chose the model)", "Minh BQ, Schmidt HA, Chernomor O, Schrempf D, Woodhams MD, "
     "von Haeseler A, Lanfear R. 2020. IQ-TREE 2: new models and efficient methods for phylogenetic inference in "
     "the genomic era. Molecular Biology and Evolution 37(5): 1530–1534. https://doi.org/10.1093/molbev/msaa015"),
    ("ModelFinder (if it chose the model)", "Kalyaanamoorthy S, Minh BQ, Wong TKF, von Haeseler A, Jermiin LS. 2017. "
     "ModelFinder: fast model selection for accurate phylogenetic estimates. Nature Methods 14(6): 587–589. "
     "https://doi.org/10.1038/nmeth.4285"),
]

# Copyright notices of the programs DILAS includes or installs, copied word for word from each
# project's own files: MrBayes's disclaimer (src/command.c) and source headers, IQ-TREE 2.4.0's
# main/main.cpp, BEAGLE 4.0.1's LICENSE, PyQt5's dist-info and Qt's About text. Python's is its own
# sys.copyright, so it always matches the Python inside the installed app.
NOTICES = [
    ("DILAS", COPYRIGHT + ".", "GNU GPL version 3"),
    ("MrBayes 3.2.10", "Copyright 2003 by John P. Huelsenbeck and Fredrik Ronquist; source files (c) 2002-2023.",
     "GNU GPL version 3"),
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
    "BEAGLE: Daniel L. Ayres, Marc A. Suchard and the Phylogenetic Likelihood Working Group (MIT)",
    "IQ-TREE 2 and ModelFinder: Bui Quang Minh, Lars S. Jermiin, Robert Lanfear and colleagues (GPL-2.0)",
    "PhyloSuite, which inspired the design: Dong Zhang and colleagues (GPL-3.0)",
    "PyQt5 (Riverbank Computing) and Qt (The Qt Company), Python, NVIDIA CUDA, Tailscale, Ubuntu and WSL, "
    "PyInstaller and Inno Setup",
    "Software development: Claude (Anthropic), AI software engineer",
]


def about_text() -> str:
    lines = [f"DILAS {__version__}", "", TAGLINE, "", f"Created by {CREATOR}.",
             "",
             "Please cite the programs that did your analysis:", ""]
    for what, ref in CITATIONS:
        lines += [f"{what}:", ref, ""]
    lines += ["Copyrights and licences (DILAS and the programs it includes). All are free software and come with no warranty; see each licence:"]
    for name, notice, licence in NOTICES:
        lines += [f"• {name}: {notice} Licence: {licence}."]
    lines += ["The full licence texts are in the licenses and tools folders where DILAS is installed (NOTICES.txt lists them)."]
    lines += ["", "With thanks to:"] + [f"• {t}" for t in THANKS]
    return "\n".join(lines)


def citations_text() -> str:
    return "\n\n".join(ref for _, ref in CITATIONS)
