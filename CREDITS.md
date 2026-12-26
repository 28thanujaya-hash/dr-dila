# Credits

DILAS is free software under the GNU General Public License, version 3 (see `LICENSE`).
It stands on the work of many people. If DILAS helps your research, please cite the
programs that did the analysis (below), not only DILAS.

## DILAS

- **Created by** Dr. Dilakshini Dayananda, Genetics and Molecular Biology Unit, University of Sri Jayewardenepura, Sri Lanka.
- **Software development:** Claude (Anthropic), AI software engineer. Designed and wrote the
  software and its documentation to the creator's specification.

## The science: please cite these

| Program | What it does in DILAS | Licence | Cite |
| --- | --- | --- | --- |
| **MrBayes 3.2.10** (Fredrik Ronquist, John P. Huelsenbeck and the MrBayes team), included in `third_party/mrbayes`; the laptop installer includes MrBayes's own Windows build (`mb_3.2.10_win_x64.exe` from the MrBayes release) and the same version built with MPI | All Bayesian analyses | GPL-3.0 | Ronquist F, Teslenko M, van der Mark P, Ayres DL, Darling A, Höhna S, Larget B, Liu L, Suchard MA, Huelsenbeck JP. 2012. MrBayes 3.2: efficient Bayesian phylogenetic inference and model choice across a large model space. *Systematic Biology* 61(3): 539–542. https://doi.org/10.1093/sysbio/sys029 |
| **BEAGLE 4.0.1** (Daniel L. Ayres, Marc A. Suchard and the Phylogenetic Likelihood Working Group), downloaded and built by the GPU computer installer | A high-performance library for phylogenetic likelihood calculation, on CPUs or GPUs. Connect GPU chooses the GPU | MIT, © 2021 Phylogenetic Likelihood Working Group | Ayres DL, Cummings MP, Baele G, Darling AE, Lewis PO, Swofford DL, Huelsenbeck JP, Lemey P, Rambaut A, Suchard MA. 2019. BEAGLE 3: improved performance, scaling, and usability for a high-performance computing library for statistical phylogenetics. *Systematic Biology* 68(6): 1052–1061. https://doi.org/10.1093/sysbio/syz020 — and the original BEAGLE paper, which MrBayes and BEAGLE also ask you to cite: Ayres DL, Darling A, Zwickl DJ, Beerli P, Holder MT, Lewis PO, Huelsenbeck JP, Ronquist F, Swofford DL, Cummings MP, Rambaut A, Suchard MA. 2012. BEAGLE: an application programming interface and high-performance computing library for statistical phylogenetics. *Systematic Biology* 61(1): 170–173. https://doi.org/10.1093/sysbio/syr100 |
| **IQ-TREE 2 and ModelFinder** (Bui Quang Minh, Lars S. Jermiin, Robert Lanfear and colleagues), included in the laptop installer (IQ-TREE 2.4.0 for Windows) and installed on the GPU computer | "Choose the best model for me" | GPL-2.0 | Minh BQ, Schmidt HA, Chernomor O, Schrempf D, Woodhams MD, von Haeseler A, Lanfear R. 2020. IQ-TREE 2: new models and efficient methods for phylogenetic inference in the genomic era. *Molecular Biology and Evolution* 37(5): 1530–1534. https://doi.org/10.1093/molbev/msaa015 — and Kalyaanamoorthy S, Minh BQ, Wong TKF, von Haeseler A, Jermiin LS. 2017. ModelFinder: fast model selection for accurate phylogenetic estimates. *Nature Methods* 14(6): 587–589. https://doi.org/10.1038/nmeth.4285 |

Cite DILAS itself as software (APA 7th edition): Dayananda, D. (2026). *DILAS: Divergence
Inference of Lineages And Species* (Version 0.1.0) [Computer software].
https://github.com/28thanujaya-hash/dr-dila

Cite IQ-TREE 2 and ModelFinder only if "Choose the best model for me" was used. Cite BEAGLE
whenever the run used it, on a CPU or a GPU. When MrBayes ran on several processor threads (MPI), it
also asks for: Altekar, G., Dwarkadas, S., Huelsenbeck, J. P., & Ronquist, F. (2004). Parallel
Metropolis coupled Markov chain Monte Carlo for Bayesian phylogenetic inference. *Bioinformatics,
20*(3), 407–415. https://doi.org/10.1093/bioinformatics/btg427

In a methods section, name the engine first and DILAS last, for example: "Bayesian analyses
were performed in MrBayes 3.2.10 with the BEAGLE library, using its GPU implementation, run via
DILAS v0.1.0." The hardware is the part that changes: "using its CPU implementation" for a run on a
processor. The **Citation** button on the Results screen writes the sentence from what each run
really used.

## The design

- **PhyloSuite** (Dong Zhang and colleagues, https://github.com/dongzhang0725/PhyloSuite)
  inspired DILAS's approach of a friendly desktop front end for phylogenetic programs. It is
  design inspiration only: DILAS was written from scratch and contains no PhyloSuite code. You
  only need to cite PhyloSuite if you use PhyloSuite itself. Its paper is: Zhang D, Gao F,
  Jakovlić I, Zou H, Zhang J, Li WX, Wang GT. 2020. PhyloSuite: an integrated and scalable desktop
  platform for streamlined molecular sequence data management and evolutionary phylogenetics
  studies. *Molecular Ecology Resources* 20(1): 348–355. https://doi.org/10.1111/1755-0998.13096
  PhyloSuite's own page asks for this paper. Its team has also published a step-by-step guide:
  Xiang C-Y, Gao F, Jakovlić I, Lei H-P, Hu Y, Zhang H, Zou H, Wang G-T, Zhang D. 2023. Using
  PhyloSuite for molecular phylogeny and tree-based analyses. *iMeta* 2(1): e87.
  https://doi.org/10.1002/imt2.87
- The idea of reading a run's commands next to every option follows the MrBayes manual
  (help text in `third_party/mrbayes/src/command.c`).

## Software DILAS is built with or relies on

| Software | Use | Licence |
| --- | --- | --- |
| Python | The language DILAS is written in | PSF License |
| PyQt5 (Riverbank Computing) and Qt (The Qt Company) | The app's windows and the tree viewer | GPL-3.0 (PyQt5); LGPL-3.0 (Qt) |
| Microsoft MPI 10.1.1 | Starts MrBayes on several processor threads, for runs on this computer; included in the laptop installer | MIT, © Microsoft Corporation |
| CUDA Toolkit (NVIDIA) | Lets BEAGLE use the GPU. Downloaded from NVIDIA by the installer, not included here | NVIDIA's own licence |
| Tailscale | The private link to the GPU computer, used only with Connect GPU. A separate service with its own terms; installed from Tailscale, not included here | BSD-3-Clause (client) |
| Ubuntu and WSL (Canonical, Microsoft) | The Linux system on the GPU computer | Their own licences |
| PyInstaller | Builds the laptop app | GPL-2.0 with an exception for built apps |
| Inno Setup (Jordan Russell and Martijn Laan) | Builds the laptop installer | Inno Setup licence |

Example data in the tests is made up. MrBayes's own example files are in
`third_party/mrbayes/examples`. The primate example used in the DILAS mockup is MrBayes's `primates.nex`,
which comes from: Hayasaka K, Gojobori T, Horai S. 1988. Molecular phylogeny and evolution of
primate mitochondrial DNA. *Molecular Biology and Evolution* 5(6): 626–644.
https://doi.org/10.1093/oxfordjournals.molbev.a040524

## Copyrights and licences

Copyrights and licences of DILAS and of the programs it includes or installs, together in one list (each word for word from the project's own files):

- **DILAS:** "Copyright © 2026 Dr. Dilakshini Dayananda". GNU GPL version 3, `LICENSE`.
- **MrBayes 3.2.10:** "Copyright 2003 by John P. Huelsenbeck and Fredrik Ronquist" (MrBayes's disclaimer); source files "(c) 2002-2023". GNU GPL version 3.
- **IQ-TREE 2.4.0 and ModelFinder:** "Copyright (C) 2006 by BUI Quang Minh, Steffen Klaere, Arndt von Haeseler". GNU GPL version 2.
- **BEAGLE 4.0.1** (GPU computer only): "Copyright (c) 2021 Phylogenetic Likelihood Working Group". MIT License.
- **PyQt5:** "PyQt5 is copyright (c) Riverbank Computing Limited." GNU GPL version 3.
- **Qt 5:** "Copyright (C) The Qt Company Ltd and other contributors." GNU LGPL version 3.
- **Intel OpenMP runtime** (libiomp5md.dll, shipped unmodified with IQ-TREE's Windows build): "Copyright (C) 1997-2014, Intel Corporation. All rights reserved."
- **PyQt5 sip module:** BSD 2-Clause, with its copyright notice in the installed `licenses/PyQt5-sip-LICENSE.txt`.
- **Python:** the Python Software Foundation's notice, as shown in About (read from the bundled Python itself). PSF License, installed as `licenses/Python-LICENSE.txt`.

The laptop installer puts every licence text in its `licenses` and `tools` folders, listed in
`licenses/NOTICES.txt` (from `installer/laptop/NOTICES.txt`). The source code of the bundled
MrBayes and IQ-TREE is attached to each release as `Dilas-third-party-source.zip`.

- DILAS: GPL-3.0, `LICENSE`.
- MrBayes: GPL-3.0, `third_party/mrbayes/COPYING`. An unmodified copy of tag `v3.2.10` from
  https://github.com/NBISweden/MrBayes.
- The laptop installer also carries two unmodified programs, as separate programs: MrBayes 3.2.10's
  Windows build (GPL-3.0; its source is `third_party/mrbayes`, and `tools/MrBayes-COPYING.txt` is
  installed with it) and IQ-TREE 2.4.0 for Windows (GPL-2.0; source at
  https://github.com/iqtree/iqtree2, licence installed as `tools/IQ-TREE-LICENSE.txt`).
- BEAGLE is not included here. The installer builds it from https://github.com/beagle-dev/beagle-lib,
  whose MIT licence asks that its copyright notice be kept with copies:
  "Copyright (c) 2021 Phylogenetic Likelihood Working Group", with permission to use, copy,
  modify, merge, publish, distribute, sublicense and sell, provided the notice is included.
