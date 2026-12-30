# DILAS user manual

*Divergence Inference of Lineages And Species*

DILAS builds phylogenetic trees, by Bayesian inference with MrBayes or by maximum likelihood with
IQ-TREE. You choose your file and settings, and DILAS runs the analysis, shows the results and
[draws the tree](#12-the-tree-viewer), ready to export as a picture. By default the run happens on the computer
DILAS is installed on. If you also have a computer with an NVIDIA graphics card (a **GPU
computer**), the **Connect GPU** switch sends runs there instead, which is much faster.
You never type commands. Every choice in the app is a real MrBayes, BEAGLE or IQ-TREE setting, and the
small blue text under each choice shows the exact command it sets.

DILAS relies on the work of others: **MrBayes** (Fredrik Ronquist, John P. Huelsenbeck and
the MrBayes team) does the Bayesian analyses, **BEAGLE** (the Phylogenetic Likelihood Working Group)
is the high-performance library that calculates the likelihoods, on a processor (CPU) or a
graphics card (GPU), and **IQ-TREE / ModelFinder** (Bui Quang Minh, Lars S. Jermiin, Robert
Lanfear and colleagues) does the maximum likelihood analyses and chooses the model. Please cite them; see
[About and citing](#14-about-and-citing).

The pictures in this manual use MrBayes's own example file, `primates.nex` (12 primate
sequences, 898 sites; Hayasaka, Gojobori & Horai 1988). You can try it yourself: open
[primates.nex](https://raw.githubusercontent.com/28thanujaya-hash/dr-dila/main/third_party/mrbayes/examples/primates.nex)
in your browser and press **Ctrl** and **S** to save it.

## Contents

1. [How it works](#1-how-it-works)
2. [Installing](#2-installing)
3. [Connect GPU: using a GPU computer (optional)](#3-connect-gpu-using-a-gpu-computer-optional)
4. [The Home screen](#4-the-home-screen)
5. [Your sequences](#5-your-sequences)
6. [The model](#6-the-model)
7. [The run](#7-the-run)
8. [While the run is going](#8-while-the-run-is-going)
9. [The results](#9-the-results)
10. [If a run stops before it finishes](#10-if-a-run-stops-before-it-finishes)
11. [Earlier runs](#11-earlier-runs)
12. [The tree viewer](#12-the-tree-viewer)
13. [Bug reports](#13-bug-reports)
14. [About and citing](#14-about-and-citing)
15. [Troubleshooting](#15-troubleshooting)
16. [Words used in this manual](#16-words-used-in-this-manual)

---

## 1. How it works

- **On this computer (the default).** DILAS includes MrBayes 3.2.10 and IQ-TREE 2. The run
  happens in the background on your computer's processor, at low priority, so you can keep
  working. You can close DILAS while it runs; it carries on.
- **Several processor threads at once.** For a Bayesian run on this computer, DILAS shares the
  chains out over the processor's threads, so they are calculated at the same time. It chooses how
  many by itself, and the run window shows the number. A chain can't be split, so the usual 8 chains
  (2 runs of 4) use up to 8 threads. To repeat a run exactly, use the same seed on a computer that
  gives it the same number of threads. A run on the GPU computer isn't shared out this way.
- **On a GPU computer (optional).** Turn on **Connect GPU** on the Home screen. Bayesian runs then go to
  the GPU computer and use its graphics card. You can start runs, watch them and get the results from anywhere (home, office, phone hotspot),
  because the two computers are linked privately through **Tailscale**. You can switch your own
  computer off while a GPU run is going. Maximum likelihood runs always happen on this computer.
- **BEAGLE, on either.** BEAGLE calculates the likelihoods for MrBayes, on a CPU or a GPU.
  **Connect GPU** only chooses where a run happens. In version 0.1.0, runs on this computer
  still use MrBayes's own calculations; BEAGLE on the CPU is planned for a later version. The
  **Citation** button always says what a run really used.
- **Sharing the GPU computer.** When nobody has touched its keyboard or mouse for 5 minutes,
  DILAS uses the graphics card fully. While someone is using it, DILAS uses about half, so
  the computer stays usable. The person at the computer always comes first.
- If the computer doing the run is switched off in the middle of it, the run continues
  from its last saved point when it is on again (on your own computer, when you next open
  DILAS).

## 2. Installing

**On your computer (about 5 minutes).** You need a 64-bit Windows computer. Nothing else has to be
installed first.

1. Download **[Dilas-Setup.exe](https://github.com/28thanujaya-hash/dr-dila/releases/download/laptop-latest/Dilas-Setup.exe)**
   and double-click it.
2. Windows may show a blue box saying **Windows protected your PC**, because DILAS does not have a
   paid publisher's certificate yet. Press **More info**, then **Run anyway**. Do this only if you
   downloaded the file from the link above.
3. Follow the installer, then open DILAS from the Start menu. That's all: runs happen on this computer.

This manual is installed too: in the Start menu, open **DILAS**, then **DILAS user manual**.

**Your first run (a few minutes)**

1. Open your aligned sequence file with **Open…**, and pick the **Outgroup**.
2. Set **Run length** to **Quick test: 100,000 steps**, to see that everything works.
3. Press **▶ Start**. When the run ends, the results open by themselves. Press **Tree** to see the tree.

A quick test is often too short for a tree you can publish, and the results screen says so when it is.

**Only if you will use a GPU computer.** Full details are in
[Installing DILAS](../installing.md). In short:

1. Make a free **Tailscale** account at https://login.tailscale.com (you can sign in with
   Google or Microsoft). Both computers sign in to this same account.
2. In Tailscale's admin console, allow background connections (one minute; see
   [the GPU computer setup notes](../gpu-pc-setup.md#tailscale-ssh-allow-the-laptop-without-a-browser-check)).
3. Optional: for error reports, a **private** GitHub repository of your own and a "reports key"
   for it (a GitHub fine-grained token that can only read and write Issues in that one
   repository). Without it, reports are kept on the GPU computer until a key is added.
4. **On the GPU computer** (about 30 to 60 minutes, mostly waiting): update the NVIDIA driver
   and restart. Download `Dilas-GPU-Computer-Setup.zip`, unzip it, and double-click
   **Install-GPU-Computer.cmd**. Answer **Yes** when Windows asks for permission. If Windows
   needs to restart, setup carries on by itself after you log in again. Answer its questions
   (reports repository and key, or Enter to skip; the Tailscale sign-in; whether to keep the
   computer awake, **yes** recommended). When it says **Done**, you are finished with it.
5. **On your computer:** install Tailscale from https://tailscale.com/download and sign in
   with the **same** account. Then turn on **Connect GPU** ([section 3](#3-connect-gpu-using-a-gpu-computer-optional)).

Tailscale is a separate service. Check its terms for your use. Each person or organisation
uses their own Tailscale account; DILAS does not include one.

Nothing about your computers is stored in DILAS's public code. The link to your GPU computer
is saved only on your own computer, in a folder called `.drdila` in your user folder.

## 3. Connect GPU: using a GPU computer (optional)

**Connect GPU** is the switch under **Where it runs**, in the band at the top of the Home screen.

- **Off (the default):** runs happen on this computer.
- **On:** new Bayesian runs go to the GPU computer.

The switch turns off by itself, and can't be used, while the method is maximum likelihood: IQ-TREE runs
on this computer's processor.

![The Connect GPU switch, on](images/connect-gpu.png)

The first time you turn it on, DILAS looks for the GPU computer in your Tailscale account:

- If **Tailscale isn't installed** on this computer, DILAS offers to open Tailscale's
  download page. Install it, sign in, and turn the switch off and on again.
- If **Tailscale isn't signed in**, DILAS opens Tailscale's own sign-in page in your
  browser. Sign in with the same account as the GPU computer. DILAS connects by itself once
  you're signed in.
- Otherwise it finds the GPU computer (its setup named it `gpu-pc`) and shows **GPU
  connected**, with a green knob in the switch. Error reports are set up at the same time.

After the first time, nothing is asked again. Turning the switch on or off is all anyone does.
A run that has already started stays where it is: if you turn the switch off during a GPU run,
that run carries on on the GPU computer and DILAS still shows its progress.

## 4. The Home screen

Everything is on one page. You open your sequence file, check the settings, and press **Start**.

![The Home screen](images/1-home.png)

**The band at the top of the page** holds the choices every run needs:

- **Method**: **Bayesian (MrBayes)** or **Maximum likelihood (IQ-TREE)**. The settings below change to
  suit the method. Bayesian support values are probabilities from 0 to 1; maximum likelihood support
  values are bootstrap percentages. Don't compare one with the other.
- **Sequence file**: **Open…** picks your alignment. Beside the heading it says what was read,
  for example **12 seqs, 898 sites**. The box shows the file's name; hold the mouse over it for
  the whole path.
- **Outgroup**: the sequence the tree is rooted on. Pick it from the list, or choose
  **No outgroup**.
- **Where it runs**: the **Connect GPU** switch, which shows its own state. Off, it reads
  **Connect GPU** and runs happen on this computer. Switched on, it reads **Connecting…** (amber knob),
  then **GPU connected** (green knob) or **GPU offline** (red knob, with a line under the band saying
  why). It checks every 15 seconds. See [section 3](#3-connect-gpu-using-a-gpu-computer-optional).

  ![Connect GPU: off, connecting, connected and offline](images/connect-gpu-states.png)

**Under the band** are the settings, in groups: Sequences, Dated tree, Saved settings, GPU,
Model, Starting point and Run. Maximum likelihood has Support values and Tree search instead of Dated
tree, GPU and Run. Most runs need no change to any of them.

- **Bold title**: the setting. **Blue text** under it names the MrBayes, BEAGLE or IQ-TREE command it
  sets, so you can match it to that program's manual or a methods section.
- A setting that cannot change anything is **greyed out** and says why, for example **Chosen for
  you** while DILAS is choosing the model. Nothing is hidden from you.
- Red messages under a setting mean it must be fixed before the run can start.

**At the foot**

- **▶ Start**, and beside it either **✓ Ready to start** or the one thing still missing.
  Next to that, where the run will happen.
- **Commands**: the exact commands DILAS will send to MrBayes or IQ-TREE, with a **Copy** button, for a
  methods section or a colleague.

  ![The commands DILAS will send](images/commands.png)

- **About**: who made DILAS and the programs it is built on, the licences, and what to cite
  ([section 14](#14-about-and-citing)).
- **Results**: the list of your earlier runs ([section 11](#11-earlier-runs)).

**Text size.** DILAS follows the display scaling set in Windows. To make the text
larger or smaller, hold **Ctrl** and press **+** or **-**. **Ctrl** and **0** puts back the normal size.
DILAS remembers your choice.

**Window size.** Make the window as large or small as you like, and the page uses the room it
is given: the settings sit in three columns in a wide window, two in a smaller one and one in a
narrow one, and the band and the buttons follow.

![The Home screen in a narrow window](images/1-home-narrow.png)

## 5. Your sequences

**Sequence file (FASTA, NEXUS or PHYLIP, already aligned).** **Open…** picks your alignment
(`.fasta`, `.fas`, `.fa`, `.nex`, `.nexus`, `.phy`, `.phylip`). PHYLIP files can be sequential or
interleaved, with short or long names. A NEXUS file may use a matching character for bases that are
the same as in the first sequence (`matchchar=.` in its FORMAT line); DILAS writes them out in full.
DILAS does not align sequences; align them first.

- After choosing, the band says for example **12 seqs, 898 sites**. If something is wrong with
  the file, a red message says what. If a sequence has the wrong length, it names the sequence
  and says how many sites it has too few or too many.
- Sequence names with symbols MrBayes can't read are changed to safe names automatically.
  The list of original and changed names is saved with the results (`renamed_taxa.json`).

**Outgroup.** The sequence the tree is rooted on when it is drawn. Pick it from the list or type
the name. It must be one of the sequences in your file. **No outgroup** is also a choice.

**In the Sequences group**

- **Data type**: DNA, Protein (amino acids) or Morphology. It is detected from the file. Change
  it only if the detection is wrong. (Morphology data can't be run by DILAS, and it says so.)
- **Sites to leave out**: column ranges to exclude, for example `1-20 1801-1820` (badly aligned
  ends). MrBayes command `exclude`.
- **Sequences to leave out**: names separated by spaces. MrBayes command `delete`.

**In the Saved settings group**

- **Load**: settings you saved earlier. **None, use defaults** starts fresh. Saved settings never
  contain your sequences or results.
- **Save as**: type a name, for example `COI, 2 runs, strict`, and press **Save**. If that name
  already exists, DILAS asks before replacing it.

## 6. The model

**Model.** The first choice in the list is **Choose the best model for me**, and it is
recommended: before the analysis starts, ModelFinder (part of IQ-TREE) tests the models the method
can use and picks the best one for your data. The chosen model is shown while the run goes and
saved with the results. The rest of the list is the models themselves: GTR, SYM, HKY, K80 (K2P),
F81 or JC for DNA; and for protein data WAG, JTT, LG, Dayhoff, mtREV, mtMAM, rtREV, cpREV, VT, BLOSUM62, Poisson or
**Average over models** (Bayesian only).

- **Rates across sites** and **Gamma categories** are greyed out while DILAS is choosing the
  model, because ModelFinder chooses those too. Pick a model yourself and they come back.
- **Separate model for each gene or codon position**: tick it to give parts of the alignment
  their own model. A table appears, starting with one part covering the whole alignment:
  - **Name**: any short name, for example `COI_pos1`.
  - **Sites**: which columns, in MrBayes's charset style. `1-660` is columns 1 to 660;
    `1-660\3` is every third column starting at 1 (first codon positions).
  - **Model** and **Rates**: the model for that part.
  - **Add** adds a row; **Remove** deletes the row you clicked.
  - **Each part has its own overall rate**: lets some parts change faster than others, as third codon
    positions usually do.
  - With parts, choose each part's model in the table.
- **Branch-length prior** (Bayesian only): Exponential with mean 0.1 (MrBayes's default) or Gamma-Dirichlet.
- **Keep as one group**: names separated by spaces. Only trees where they form one group are
  allowed. Also used as the group for a calibration.
- **Estimate the marginal likelihood** (Bayesian only): runs MrBayes's stepping-stone analysis (`ss`). Use it to
  compare two models by running each one. It takes longer and doesn't make a summary tree.

**Dated tree (molecular clock), Bayesian only.** Tick it for a tree with ages instead of plain branch
lengths. Add at least one calibration to get ages in time; without one, the ages are only relative. It opens:

- **Clock type**: Strict, or one of the relaxed clocks (IGR, ILN, TK02, CPP, WN), or
  **Average over clock models**.
- **Tree prior**: Uniform or Birth-death.
- **Clock rate**: **Automatic** (recommended) works out a sensible starting range from your
  sequences and your oldest calibration, so the ages come out in your calibrations' units
  (usually millions of years). If you know the rate, choose Fixed, Normal, Lognormal,
  Exponential or Gamma and type the numbers in the box beside it, for example `0.2, 0.02`.
- **Calibrations**: **Add** adds a row. In **Group or tip** type the group name from
  **Keep as one group** (it is called `group1`) or a sequence name. In **Age prior** type the age
  in MrBayes's style, for example `uniform(60,90)` (between 60 and 90 million years) or
  `offsetexponential(55,60)`. **Remove** deletes the row you clicked.

## 7. The run

**In the Run group** (Bayesian)

- **Run length**: **Standard: 1,000,000 steps**, **Quick test: 100,000 steps** (to check that
  everything works), or **Custom** (type any number). Large datasets often need several million.
- **Stop early when the runs agree, below**: recommended and on by default. MrBayes stops by
  itself once the independent runs found similar trees, so you don't have to guess the length.
  If they haven't agreed by the end of the run length, the run stops there. **0.01** is the usual
  standard for publication and the default here; **0.05** is looser (it is MrBayes's own
  default). This is the "average standard deviation of split frequencies".
- **Independent runs**: default 2. They are compared to check agreement.
- **Chains per run**: default 4. One samples; the others are "heated" to help it explore.
- **Chain heating**: default 0.1. Lower it (for example to 0.05) if the runs struggle to agree.
- **Save a tree every**: 1,000 steps (default here), 500 (MrBayes's own default) or 5,000. Larger
  numbers make smaller result files for long runs.
- **Print every**, **Check agreement every**, **Save checkpoint every**: how often MrBayes
  reports progress, measures agreement and saves a restart point. The defaults are fine.

**In the Starting point group**

- **Random seed**: leave it as **random** for a new seed (recorded in the results). Type a number
  to repeat a run exactly.
- **Starting tree**: **Random** (default) or **A tree I provide**. With your own tree,
  **Browse…** picks a Newick file (`.nwk`, `.tre`, `.tree`, `.treefile`) with the same
  sequence names, for example a maximum-likelihood tree from IQ-TREE.

**In the Support values group** (maximum likelihood)

- **Bootstrap**: **Ultrafast** (the default), **Standard, slower** (the classic, non-parametric
  bootstrap) or **None** (a tree without support values).
- **Replicates**: 1,000 is the default. The standard bootstrap takes much longer for each replicate.
- **Also test each branch (SH-aLRT)**: a second support value for each branch. The tree viewer then shows
  both numbers, SH-aLRT first.

**In the Tree search group** (maximum likelihood)

- **Independent searches**: default 1. More searches start from different trees and keep the best result.
- **Stop after rounds with no gain**: default 100. A larger number searches longer before giving up.

![The Home screen for maximum likelihood](images/1-home-ml.png)

**In the GPU group** (used only with Connect GPU on)

- **Precision**: **Single** (faster, the default) or **Double** (slower, more exact; useful to
  confirm results on very large datasets).
- **Rescaling**: **Dynamic** (faster, the default) or **Always**. Try Always if a GPU run stops
  with a numerical error.

**Starting.** **▶ Start** is greyed out while something must be fixed, while a run is already
going, or, with Connect GPU on, while the GPU computer can't be reached. The words beside it say
which. Press it and the run opens in a window of its own.

If DILAS can't check a run that was going, for example because the GPU computer is switched off,
a **New run** button appears beside **Running**. It leaves that run, without stopping it, so that
you can start another. The run stays in the list of earlier runs.

## 8. While the run is going

![The run](images/2-run.png)

The run has its own window. **Closing it never stops the run** — only **Cancel** does. The main
window waits behind it with the settings greyed out and a **Running** button where **Start** was:
press that to see the run again.

![Home, locked while the run is going](images/2-home-locked.png)

You can close DILAS altogether. The run carries on, and the app picks it up again when you open
it.

- **The line under the title**: Waiting to start, Choosing the best model, Running, Stopping the
  run…, Finished, Cancelled, or The run stopped with an error. On the GPU computer, while running
  it also says **full speed** (nobody is using the GPU computer) or **half speed** (someone is).
- **The progress bar** slides until the first step is reported, then shows how far along the run
  is. Under it: **Step … of …**, **Time left**, **Model** and **Agreement**. On this computer, the line
  under the title also says how many processor threads the run is using.
- **A maximum likelihood run** shows what IQ-TREE reports instead. The line under the title names the
  stage. Under the bar are the models tested, the bootstrap replicate or the search round it has
  reached, then **Time left**, **Model** and the **Best score** so far (the log likelihood of the best
  tree; closer to zero is better). IQ-TREE can't say beforehand how many rounds a search will take,
  so during the search the bar slides.

![A maximum likelihood run](images/2-run-ml.png)

- **Cancel**: asks "Are you sure you want to stop this run?" and stops it only if you press
  **Yes**. The line changes to **Stopping the run…** at once. For a Bayesian run, everything saved
  so far is kept, and the results screen then offers **Continue** to carry on from that point. A
  maximum likelihood run has no tree until it finishes, so a cancelled one starts from the beginning.

When the run ends, its window closes itself and the results take over the main window.

## 9. The results

![The results](images/3-results.png)

**The verdict** is the first line: either *The runs agreed. The checks look good.*, or which check
failed (the runs did not agree yet, there are too few samples yet, or the runs have not settled on
the same values yet) and *Do not use this tree.*, with what to do about it. It is based on three
numbers MrBayes reports, all shown in the row under it:

- **Agreement**: how differently the independent runs see the tree, against your target.
- **Lowest ESS**: the smallest effective sample size of any parameter; 100 or more is the least
  usually accepted.
- **PSRF**: should be close to 1.

If the run stopped because of an error, this line says what the error was instead, and whether there
is saved work to **Continue** from.

**After a maximum likelihood run** the first line says *This is the best tree IQ-TREE found.* There are no
steps, agreement or ESS to check, so rely on the support values: for the ultrafast bootstrap, a branch at
95% or more. **Continue** and **Re-summarise** belong to MrBayes and are not shown.

![The results of a maximum likelihood run](images/3-results-ml.png)

**Tree** opens the tree in DILAS's tree viewer ([section 12](#12-the-tree-viewer)).

**Files** opens the folder the run is saved in: your **DILAS results** folder, one folder per
run. It holds the consensus tree (`DILAS.con.tre`), the parameter summary (`.pstat`), MrBayes's
full screen output, the exact commands used (`job.nex`), the settings, and ModelFinder's report
if it was used. For a run on this computer, the sampled trees and parameter files themselves stay
in the job folder rather than being copied twice; **Continue** and **Re-summarise** read them
where they are. For a maximum likelihood run it holds the tree with its support values
(`DILAS.treefile`) and IQ-TREE's own report (`DILAS.iqtree`).

**Citation** gives a methods paragraph and the reference list for this run, ready to paste into a
paper, with a **Copy** button. It names the engine first and DILAS last, and only what the run used.
Check it against your analysis before you use it.

![Citation](images/citation.png)

**Continue this run** carries on from where the run ended, keeping every sample so far.

- **New total steps**: the total the run should reach, counting the steps already done. It must
  be larger than those; DILAS says so if it isn't.
- **Stopping**: **At the new total** (the default) runs the whole way. The other choices stop
  early again if the runs agree below 0.01 or 0.05. (If the old target has already been met, the
  run would stop again at once, which is why **At the new total** is the default.)
- **Continue** sends it off, and the run window opens again.

**Re-summarise** makes the summary tree again from the samples already taken, without running
MrBayes again. Move **Burn-in** (the share of early samples thrown away, default 25%), choose the
**Consensus type** (Majority rule, or all compatible groups) and the **Tree file format** (with
support values, or simple Newick), then press it. It says when it is done.

**Home** goes back to the Home screen with this run's settings filled in. Nothing runs until you
press Start. **New run** does the same with an empty screen, for a new sequence file. The run you
were looking at is kept either way.

## 10. If a run stops before it finishes

If you cancel a run, or it stops with an error DILAS could not get past, the same screen appears
with the title **Run stopped**.

![A run that was stopped](images/4-run-stopped.png)

It says what happened, how many steps were saved, and offers **Continue**: the run carries on
from its last saved point. **New total steps** starts at the total the run was set up with, and
**Stopping** at **As planned**, so pressing **Continue** straight away finishes the run as
planned. Change either one first if you want a longer run or another stop. Nothing is deleted when a run is stopped, and
switching a computer off does not cancel a run — it continues later. A maximum likelihood run that was
cancelled has no **Continue**; start it again from the Home screen.

## 11. Earlier runs

**Results** at the foot of the Home screen opens the list of your earlier runs, newest first.

![Earlier runs](images/5-earlier-runs.png)

Each line says the file, when the run was started, the method and model, and how it ended. **Open** brings that run
back: its results if it has finished, its run window if it is still going. The Home screen is
left as you had it.

**Remove** takes a run off the list, after asking. Its files are kept, but you will not be able to
open the run from DILAS again. A run that is still going can't be removed.

## 12. The tree viewer

DILAS draws the tree itself. Press **Tree** on the Results screen to open it.

![The tree viewer](images/tree-viewer.png)

A short MrBayes run on the example file `primates.nex`, rooted on *Lemur catta*, with two groups
coloured. The numbers are posterior probabilities.

The same tree as a circle:

![The circular layout](images/tree-viewer-circular.png)

**Toolbar**

- **Layout**: **Rectangular, branch lengths** (a phylogram), **Rectangular, tips aligned** (a
  cladogram) or **Circular**.
- **Support values**: tick to show them on the branches: posterior probabilities, or bootstrap percentages
  for maximum likelihood (the box is then named after the test).
- **… % and above**: only show support values at or above this, for example 95.
- **Text**: the size of names and numbers. DILAS picks a size to suit the window until you change it.
- **Export…**: save the picture as **PDF**, **SVG** (for editing in Inkscape or Illustrator) or
  **PNG**. The whole tree is exported, not only the part on the screen. PDF and SVG stay sharp at
  any size, so they suit large trees best.
- **Newick…**: save the tree as it is now (re-rooted, for example) as a Newick file, with
  its branch lengths and support values. Colours and collapsed groups are not kept in it.

**Choosing a group (clade).** Click a branch point (grey dot) or a name. The hint at the bottom
says what you chose. Then:

- **Root**: re-roots the tree on that branch.
- **Collapse**: folds the group into one triangle. Press again to unfold.
- **Colour…**: colours the group's branches and names.
- **Clear colours**: removes all colours.
- **Ladderize**: tidies the tree so larger groups are on one side. Works without choosing.

**Scale bar.** The bar under **Rectangular, branch lengths** shows expected changes per site. For a dated tree with calibrations it shows time, in the units of your calibrations.

**Keep your drawing.** Colours, collapsed groups and a new root last until you close the viewer.
Export the picture before you close it.

**Size and zoom.** The tree fills the window, and follows it when you change its size. A tree with too
many names to fit is drawn at a readable size, and you scroll down through it. A circle is always
shown whole, so zoom in to read the names of a large one: hold **Ctrl** and turn the mouse wheel. Use
the scroll bars or the wheel to move. **Fit** undoes the zooming and lets DILAS pick the text size
again.

## 13. Bug reports

The first time you open DILAS, it asks once whether it may send a bug report by itself when
something goes wrong.

![The bug report notice](images/bug-reports.png)

**I agree** means that when a run fails, or part of a window does not fit your screen, DILAS
sends one short report to its developers so the next update can fix it. **No thanks** means
nothing is sent by itself; if a run then fails, DILAS offers to send that one report only, and you can
read it first. You can change your mind at any time under **About**.

**In this version, sending works only on a computer where it has been set up.** A copy installed from
the public download has not been set up, so it sends nothing, whichever you choose. If a run fails, the
results screen says that no report was sent. Please tell the person who gave you DILAS what it says.

**DILAS never collects your sequences, your trees or your results.** A report is a fixed, short
list and nothing else:

- the error message, with names and file locations taken out;
- the settings of that run as menu choices and numbers, never what you typed into a box (a box
  you used is reported only as "used");
- how many sequences and sites the file has;
- the step the run reached and how long it ran;
- your computer's processor, number of cores and memory, and whether a GPU was used;
- your screen size, display scaling and text size, and any button or text that did not fit;
- a fresh random number for each report, so reports cannot be tied to one computer.

Your computer's name is never sent, and neither are log lines.

![What a report looks like](images/bug-report-example.png)

**See an example** shows a complete report, exactly as it would be sent.

If you also run a GPU computer with a reports key of your own, it sends its own reports to your
own private repository: straight away when a run fails, and a batch of logs every 6 hours if
there is anything new.

## 14. About and citing

Press **About** at the foot of the Home screen. The same credits are shown during installation, and
`CREDITS.md` and the licences are installed in DILAS's folder.

![About](images/about.png)

It has four headed sections: **About DILAS** (who created it), **Citations** (the references
to cite), **With thanks to** (everyone whose work it uses) and **Copyrights and licences** (one
list for DILAS and every program it includes). After a run, the **Citation** button on the
Results screen gives the references for that run alone. **Copy** copies the references, ready to paste
into a manuscript. **Close** closes it.

**Updating DILAS.** There is no update button: DILAS looks for a newer version each time it
starts. When there is one, it asks before doing anything. **Update** installs it, **Later** asks
again in 7 days, and **Skip** doesn't ask again for that version. It updates this
computer (it downloads the new installer, closes and installs) and, with Connect GPU on, the GPU
computer too (in the background). Your settings, saved settings and results are kept. An update
never interrupts a run: if one is going on this computer, DILAS asks you to update after it finishes,
and the GPU computer is only offered an update when it has no run. Only the
new version is downloaded; nothing about your computer or your data is sent.

**What to cite in a paper.** References follow APA 7th edition style:

- **DILAS**: always.
- **MrBayes 3.2**: for a Bayesian run.
- **IQ-TREE 2**: for a maximum likelihood run, with the papers for the ultrafast bootstrap and SH-aLRT
  if the run used them.
- **ModelFinder and IQ-TREE 2**: when **Choose the best model for me** was used.
- **BEAGLE**: whenever the run used it, on a CPU or a GPU. BEAGLE's authors ask for both of its papers.
- **Parallel MrBayes** (Altekar et al., 2004): when a run used several processor threads.

In the methods section, name the engine first and DILAS last, for example: "Bayesian analyses
were performed in MrBayes 3.2.10 with the BEAGLE library, using its GPU implementation, run via
DILAS v0.1.0." For a run on a processor, the hardware part is "using its CPU implementation".

PhyloSuite only inspired DILAS's design, so cite it only if you use PhyloSuite itself.

The easiest way is the **Citation** button on the Results screen: it gives the methods
paragraph and reference list for that run, and **Copy** keeps the italics when pasted into Word.

## 15. Troubleshooting

| What you see | What to do |
| --- | --- |
| **GPU offline**, and a line under the band saying it can't be reached | Check that the GPU computer is switched on; DILAS starts there by itself, nobody needs to log in. Wait a minute. Or turn off **Connect GPU** to run on this computer instead. |
| The line says Tailscale isn't installed or is signed out on this computer | Turn **Connect GPU** off and on again. DILAS opens Tailscale's download page or sign-in. |
| Connect GPU stopped working after months without use | Tailscale signs computers out after a while (180 days by default). Open Tailscale on each computer and sign in again. |
| The line says no computer called `gpu-pc` is in the Tailscale account | The GPU computer's setup wasn't finished, or it signed in to a different Tailscale account. |
| **Start** is greyed out | Read the words beside it: they say the one thing missing. If a run is going, wait until it finishes or stop it. |
| Home says your last run is no longer on its computer | The run's folder was removed, or DILAS was installed again. Nothing is left to follow, so start a new run. |
| The file check says the sequences are not aligned | All sequences must have the same length. The message names the ones that don't, and by how much. Align them first, then choose the file again. |
| A run on this computer is slow | That is expected for large datasets: this computer's processor does all the work, on as many threads as the run has chains for. The computer must stay awake. Use a GPU computer with Connect GPU if you have one. |
| A GPU run is slower than expected | Someone is probably using the GPU computer, so DILAS is at half speed. It goes back to full speed 5 minutes after they stop. |
| The computer was switched off during a run | Nothing to do. The run continues from its last checkpoint when it is on again (on this computer, when you open DILAS). |
| The runs never reach the agreement target | Use **Continue this run** on the results screen to give it more steps, or lower **Chain heating**, or check the model. Large datasets can need tens of millions of steps. |
| The run stopped with an error | The results screen says so and offers **Continue** to carry on from the last saved point. |
| Cancel seems to take a while | DILAS asks the analysis to stop, says **Stopping the run…**, and ends it outright if it has not stopped within 20 seconds. Nothing saved is lost. |
| The app shows "Something went wrong" | Press **OK**. DILAS stays open, and a run that is going is not stopped. If it comes back, close and reopen DILAS, and tell the person who gave you DILAS what the message says. |
| Windows says **Windows protected your PC** when you install | Press **More info**, then **Run anyway**. See [section 2](#2-installing). |

## 16. Words used in this manual

- **Alignment**: your sequences lined up so each column holds the same position.
- **Bootstrap**: the support value of a maximum likelihood tree, from 0 to 100%: how often a group comes
  back when the sites are sampled again.
- **Burn-in**: the early samples thrown away, taken before the runs settled.
- **Chain, run**: MrBayes runs several independent **runs**, each with several **chains**.
- **Checkpoint**: a restart point MrBayes saves during a run.
- **Consensus tree**: one tree summarising all the sampled trees, with each group's support.
- **GPU**: the graphics card, which does the calculations much faster.
- **Outgroup**: the sequence the tree is rooted on.
- **Posterior probability**: the support value on a branch, from 0 to 1.
- **Split frequencies (average standard deviation of)**: how differently the independent runs
  see the tree. Below 0.01 means they agree well.
- **Tailscale**: a separate service that links your computer and the GPU computer privately,
  with encryption. Used only with Connect GPU.
