# Dr. Dila

Dr. Dila is a simple desktop app for building Bayesian phylogenetic trees with MrBayes.
It's made for a researcher who doesn't want to use the command line. All runs go to a
home GPU computer (NVIDIA RTX 3060) that uses BEAGLE and CUDA, so runs that used to take
days on a laptop finish much faster.

## How it fits together

- **Engine:** MrBayes 3.2.10 built with BEAGLE (CUDA). The source is pinned in
  `third_party/mrbayes`.
- **Interface:** a fork of [PhyloSuite](https://github.com/dongzhang0725/PhyloSuite)
  with simpler five-step screens: Data, Model, Run settings, Running and Results.
  `mockup/index.html` is the clickable mockup.
- **Runs:** the laptop app sends each job to the home GPU computer and shows progress.
  It fetches the results when the run is done. There's no laptop-run option. If the GPU
  computer can't be reached, the app says: "The GPU computer cannot be reached. Please ask
  someone at home to switch it on."
- **GPU always on:** the app hides the MrBayes options that quietly switch BEAGLE off.
  Those are morphology data, `report ancstates/siterates/possel/siteomega`,
  `lset covarion=yes` and `lset usegibbs=yes`.

## Code

`drdila/` is the core shared by the app and the GPU computer's run service:

| Module | What it does |
| --- | --- |
| `settings.py` | All run settings, with MrBayes defaults, saved and loaded as JSON |
| `validate.py` | The checks on the Review step (errors block the run, warnings don't) |
| `modelfinder.py` | Turns a ModelFinder result such as `GTR+F+I+G4` into MrBayes settings |
| `mrbayes_block.py` | Writes the `begin mrbayes; ... end;` commands for a run |
| `progress.py` | Reads MrBayes output for the Running screen |
| `nexus.py` | Reads FASTA or NEXUS alignments and writes the NEXUS file MrBayes needs |
| `client/` | The laptop side: check the GPU computer is on, send a job, read progress, cancel, fetch results, build an error report |
| `app/` | The six-step desktop app (PyQt5, the same toolkit as PhyloSuite). Screenshots in `docs/screenshots` |
| `server/` | The run service on the GPU computer: job queue, ModelFinder, MrBayes, status, cancel, resume |

Run the tests with `pip install -e ".[test,app]"` and then `pytest`.

## Running the app on the laptop

```
pip install -e ".[app]"
python -m drdila.app
```

The GPU computer's address goes in `~/.drdila/config.json` (see `docs/gpu-pc-setup.md`, step 8).

## Status

Preparation stage. Nothing is built yet.

- [x] MrBayes 3.2.10 source added
- [x] GPU computer setup guide: `docs/gpu-pc-setup.md`
- [x] Core engine: settings, checks, command writer, progress reader
- [ ] Set up the GPU computer and run the CPU vs GPU speed test (step 6 of the guide)
- [x] The six Dr. Dila screens (standalone PyQt5 app; can later be added to a PhyloSuite fork as a window)
- [ ] Windows installer for the laptop
- [ ] Built-in tree viewer (for now the tree opens in FigTree)
- [x] Background run service on the GPU computer that starts at boot
- [x] Job sending, progress and results from the laptop
- [x] Error-report button (copies the report; filing it as a GitHub issue comes later)

## Licence

MrBayes and PhyloSuite are both GPL-3.0, so Dr. Dila is GPL-3.0 as well (see `LICENSE`).
`third_party/mrbayes` is an unmodified copy of MrBayes tag `v3.2.10` from
https://github.com/NBISweden/MrBayes.
