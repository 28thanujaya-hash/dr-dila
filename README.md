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

## Status

Preparation stage. Nothing is built yet.

- [x] MrBayes 3.2.10 source added
- [x] GPU computer setup guide: `docs/gpu-pc-setup.md`
- [ ] Set up the GPU computer and run the CPU vs GPU speed test (step 6 of the guide)
- [ ] Fork PhyloSuite and add the Dr. Dila screens
- [ ] Background run service on the GPU computer that starts at boot
- [ ] Job sending, progress and results from the laptop
- [ ] Error-report button

## Licence

MrBayes and PhyloSuite are both GPL-3.0, so Dr. Dila is GPL-3.0 as well (see `LICENSE`).
`third_party/mrbayes` is an unmodified copy of MrBayes tag `v3.2.10` from
https://github.com/NBISweden/MrBayes.
