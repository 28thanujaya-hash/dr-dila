# DILAS

*Divergence Inference of Lineages And Species*

DILAS is a simple desktop app for building phylogenetic trees, by Bayesian inference with MrBayes
or by maximum likelihood with IQ-TREE, and for drawing them.
It's made for a researcher who doesn't want to use the command line. Runs happen on the
computer DILAS is installed on. With the **Connect GPU** switch on, they go instead to a
GPU computer (any PC with a recent NVIDIA graphics card), so runs that take days on a laptop
finish much faster. **BEAGLE** is the library that calculates the likelihoods for MrBayes, on a
CPU or a GPU; Connect GPU is only the choice of where to run.

## Drawing the tree

When a run finishes, press **Tree** to open its summary tree in DILAS's own tree viewer. There you can:

- draw it with branch lengths, with the tips aligned, or as a circle;
- show the support values (posterior probabilities or bootstrap percentages), all of them or only those above a limit you set;
- re-root the tree on any branch, order its groups by size, and collapse or colour any group;
- export the picture as PDF, SVG or PNG, and save the tree as a Newick file.

![A tree of twelve primates in the DILAS tree viewer](docs/manual/images/tree-viewer.png)

## How it fits together

- **Engine:** MrBayes 3.2.10. The source is pinned in `third_party/mrbayes`. On the GPU
  computer it is built with BEAGLE (CUDA); on this computer the app uses MrBayes's own
  Windows build (processor only), which the laptop installer includes with IQ-TREE 2.
- **Interface:** written from scratch in Python and PyQt5, on one page: a Home screen with the
  sequence file, the outgroup and every setting, a run in a window of its own, and the results
  in the main window. `mockup/index.html` is the clickable mockup.
- **Runs:** by default on this computer, in the background, so the app can be closed.
  With **Connect GPU** on, the app sends each job to the GPU computer over Tailscale, shows
  progress and fetches the results. If the GPU computer can't be reached, the app says so
  and suggests turning Connect GPU off.
- **The PC's own user comes first:** when nobody has touched the GPU computer's keyboard
  or mouse for 5 minutes, MrBayes uses the GPU fully. While someone is using it, MrBayes
  gets half (it runs 2 seconds, then pauses 2 seconds). It also runs at the lowest CPU
  priority, with no windows. Both numbers can be changed in `deploy/drdila-server.service`.
- **Error reports are kept privately:** this repository holds code only. Error reports,
  logs and anything else collected from the people using DILAS go to a separate
  **private** repository of your own, as GitHub issues. Its name and key are entered when the GPU computer is set up and are kept only on your computers, never in this repository. The laptop sends a report
  when its user presses *Report…* (after a preview). The GPU computer sends by
  itself, because nobody watches it: a failed run at once, and other warnings every 6
  hours. Sequences are never sent, and DILAS refuses to send to a repository that
  isn't private.
- **GPU-safe options only:** the app hides the MrBayes options that quietly switch BEAGLE off.
  Those are morphology data, `report ancstates/siterates/possel/siteomega`,
  `lset covarion=yes` and `lset usegibbs=yes`.

## Code

`drdila/` is the core shared by the app and the GPU computer's run service:

| Module | What it does |
| --- | --- |
| `settings.py` | All run settings, with MrBayes defaults, saved and loaded as JSON |
| `validate.py` | The checks on the settings (errors block the run, warnings don't) |
| `modelfinder.py` | Turns a ModelFinder result such as `GTR+F+I+G4` into MrBayes settings |
| `mrbayes_block.py` | Writes the `begin mrbayes; ... end;` commands for a run |
| `progress.py` | Reads MrBayes output for the run window |
| `nexus.py` | Reads FASTA, NEXUS or PHYLIP alignments and writes the NEXUS file MrBayes needs |
| `client/` | The laptop side: check the GPU computer is on, send a job, read progress, cancel, fetch results, build an error report. `local.py` runs jobs on this computer; `pairing.py` finds the GPU computer for Connect GPU |
| `tree.py`, `app/treeview.py` | The built-in tree viewer: reads MrBayes's summary tree; support values, reroot, ladderize, collapse, colour, three layouts, PDF/SVG/PNG and Newick export |
| `reports.py` | Files error reports as issues in the private reports repository (never sequences) |
| `app/` | The desktop app (PyQt5): `home.py`, `runwindow.py`, `results.py`, `notice.py`. Screenshots in `docs/manual/images` |
| `history.py`, `verdict.py` | The list of earlier runs, and whether a run's tree can be trusted (agreement, ESS, PSRF) |
| `server/` | The run service on the GPU computer: job queue, ModelFinder, MrBayes, status, cancel, resume. `courtesy.py` gives way to the PC's user |
| `installer/` | The GPU computer installer (Windows + WSL) and the laptop installer (built by GitHub Actions) |

Run the tests with `pip install -e ".[test,app]"` and then `pytest`.

## User manual

How to install, connect and use DILAS, screen by screen and button by button:
**[docs/manual](docs/manual/README.md)**.

## Installing

See **[docs/installing.md](docs/installing.md)**. In short:

1. **GPU computer (a Windows PC with an NVIDIA graphics card):** download `Dilas-GPU-Computer-Setup.zip`
   from [Releases](../../releases/tag/laptop-latest), unzip it, and double-click
   `Install-GPU-Computer.cmd`. It sets up everything and starts DILAS at every boot, hidden.
2. **Laptop:** download `Dilas-Setup.exe` from the same page and double-click it. Runs
   happen on the laptop. To use the GPU computer, sign in to Tailscale with the same account
   and turn on **Connect GPU**. The first time, DILAS opens Tailscale's sign-in if needed.

For development: `pip install -e ".[app]"` and `python -m drdila.app`.

## Status

The app, the run service and both installers are written and tested with stand-ins for
MrBayes, IQ-TREE, SSH and Tailscale. They have not yet run on the real GPU computer.

- [x] MrBayes 3.2.10 source added
- [x] Core engine: settings, checks, command writer, progress reader
- [x] The DILAS interface: one Home screen, the run in its own window, the results in the main window
- [x] Background run service on the GPU computer that starts at boot and gives way to the PC's user
- [x] Job sending, progress and results from the laptop; Connect screen for the link
- [x] Error reports to the private reports repository (asked once on the laptop, automatic on the GPU computer)
- [x] GPU computer installer and Windows laptop installer
- [ ] First real install on the GPU computer, and the CPU vs GPU speed test
- [x] Built-in tree viewer: support values, reroot, collapse or colour clades, three layouts, PNG/SVG/PDF export
- [ ] Trace and convergence plots

## Credits and citing

Created by Dr. Dilakshini Dayananda (Genetics and Molecular Biology Unit, University of
Sri Jayewardenepura, Sri Lanka). Software development: Claude (Anthropic), AI software
engineer. DILAS is a front end: the science is done by **MrBayes** (Ronquist,
Huelsenbeck and colleagues), **BEAGLE** (the likelihood library, for CPUs or GPUs; Ayres, Suchard and colleagues) and, when it
chooses the model, **IQ-TREE 2 / ModelFinder** (Minh, Jermiin, Lanfear and colleagues).
Its design was inspired by **PhyloSuite** (Dong Zhang and colleagues); DILAS contains no
PhyloSuite code.

If you publish results, cite those programs. The full references are in
[CREDITS.md](CREDITS.md), in [CITATION.cff](CITATION.cff), and in the app under **About**
(with a *Copy* button).

## Licence

DILAS is free software under the GNU General Public License, version 3 (see `LICENSE`).
That is DILAS's own choice of licence, and it fits MrBayes and PyQt5, which are GPL-3.0 too.
Anyone may use, study, change and share it. Changed versions that are shared must also be GPL-3.0, with their source.
`third_party/mrbayes` is an unmodified copy of MrBayes tag `v3.2.10` from
https://github.com/NBISweden/MrBayes (licence in `third_party/mrbayes/COPYING`). BEAGLE is
not included; the GPU computer installer builds it from source (MIT licence). Other
licences are listed in [CREDITS.md](CREDITS.md), where all the copyrights and licences, DILAS's
included, are listed together.
