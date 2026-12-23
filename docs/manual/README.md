# DILAS user manual

*Divergence Inference of Lineages And Species*

DILAS runs Bayesian phylogenetic analyses with MrBayes. You choose your file and settings,
and DILAS runs MrBayes, shows the results and [draws the tree](#11-the-tree-viewer), ready to export as a
picture. By default the run happens on the computer
DILAS is installed on. If you also have a computer with an NVIDIA graphics card (a **GPU
computer**), the **Connect GPU** switch sends runs there instead, which is much faster.
You never type commands. Every choice in the app is a real MrBayes or BEAGLE setting, and the
small blue text under each choice shows the exact command it sets.

DILAS relies on the work of others: **MrBayes** (Fredrik Ronquist, John P. Huelsenbeck and
the MrBayes team) does every analysis, **BEAGLE** (the Phylogenetic Likelihood Working Group)
is the high-performance library that calculates the likelihoods, on a processor (CPU) or a
graphics card (GPU), and **IQ-TREE / ModelFinder** (Bui Quang Minh, Lars S. Jermiin, Robert
Lanfear and colleagues) chooses the model. Please cite them; see
[About and citing](#13-about-and-citing).

The pictures in this manual use MrBayes's own example file, `primates.nex` (12 primate
sequences, 898 sites; Hayasaka, Gojobori & Horai 1988). You can try it yourself: it is in
`third_party/mrbayes/examples` in this repository.

## Contents

1. [How it works](#1-how-it-works)
2. [Installing](#2-installing)
3. [Connect GPU: using a GPU computer (optional)](#3-connect-gpu-using-a-gpu-computer-optional)
4. [The main window](#4-the-main-window)
5. [Step 1: Data](#5-step-1-data)
6. [Step 2: Model](#6-step-2-model)
7. [Step 3: Settings](#7-step-3-settings)
8. [Step 4: Review](#8-step-4-review)
9. [Step 5: Running](#9-step-5-running)
10. [Step 6: Results](#10-step-6-results)
11. [The tree viewer](#11-the-tree-viewer)
12. [Sending an error report](#12-sending-an-error-report)
13. [About and citing](#13-about-and-citing)
14. [Troubleshooting](#14-troubleshooting)
15. [Words used in this manual](#15-words-used-in-this-manual)

---

## 1. How it works

- **On this computer (the default).** DILAS includes MrBayes 3.2.10 and IQ-TREE 2. The run
  happens in the background on your computer's processor, at low priority, so you can keep
  working. You can close DILAS while it runs; it carries on.
- **On a GPU computer (optional).** Turn on **Connect GPU** at the top right. Runs then go to
  the GPU computer and use its graphics card. You can start runs, watch them and get the results from anywhere (home, office, phone hotspot),
  because the two computers are linked privately through **Tailscale**. You can switch your own
  computer off while a GPU run is going.
- **BEAGLE, on either.** BEAGLE calculates the likelihoods for MrBayes, on a CPU or a GPU.
  **Connect GPU** only chooses where a run happens. In version 0.1.0, runs on this computer
  still use MrBayes's own calculations; BEAGLE on the CPU is planned for a later version. The
  **Citation** button always says what a run really used.
- **Sharing the GPU computer.** When nobody has touched its keyboard or mouse for 5 minutes,
  DILAS uses the graphics card fully. While someone is using it, DILAS uses about half, so
  the computer stays usable. The person at the computer always comes first.
- If the computer running MrBayes is switched off in the middle of a run, MrBayes continues
  from its last saved point when it is on again (on your own computer, when you next open
  DILAS).

## 2. Installing

**On your computer (about 5 minutes)**

1. Download **Dilas-Setup.exe** and double-click it.
2. Open DILAS from the Start menu. That's all: runs happen on this computer.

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

**Connect GPU** is the switch at the top right of the main window.

- **Off (the default):** runs happen on this computer.
- **On:** new runs go to the GPU computer.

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

## 4. The main window

![The main window, step 1](images/1-data.png)

**Along the top**

- **Connect GPU**: one switch that shows its own state. Off, it reads **Connect GPU** and runs
  happen on this computer. Switched on, it reads **Connecting…** (amber knob), then **GPU connected**
  (green knob) or **GPU offline** (red knob; a banner explains why, for example "The GPU computer can't be
  reached. Check that it is switched on, or turn off Connect GPU to run on this computer"). It
  checks every 15 seconds. See [section 3](#3-connect-gpu-using-a-gpu-computer-optional).

  ![Connect GPU: off, connecting, connected and offline](images/connect-gpu-states.png)

- **About**: who made DILAS and the programs it is built on, the licences, and what to cite ([section 13](#13-about-and-citing)).

**The six step buttons** (1 Data, 2 Model, 3 Settings, 4 Review, 5 Running, 6 Results): click
any of them to go straight to that step. The step you are on is dark blue, and steps you have
already visited are light blue.

**At the bottom**

- **← Back**: the previous step (shown on steps 2 to 4).
- **Next →**: the next step (shown on steps 1 to 3).

**On every step**

- **Bold title**: the setting. **Grey text** under it explains it. **Blue text** names the MrBayes
  or BEAGLE command it sets, so you can match it to the MrBayes manual or a methods section.
- **▸ Advanced: …** sections are closed at first. Click the title to open or close them. The
  defaults are sensible, so most runs never need them. If you change something inside, the
  title shows how many settings differ from the default, and each changed setting has a
  **Reset** button that puts back the default.
- Red messages under a setting mean it must be fixed before the run can start.

**Text size.** DILAS follows the display scaling set in Windows. To make the text
larger or smaller, hold **Ctrl** and press **+** or **-**. **Ctrl** and **0** puts back the normal size.
DILAS remembers your choice.

**Window size.** Make the window as large or small as you like. The buttons stay in their places, and
longer steps scroll. In a wide window the settings stay in a column in the middle. The window stops
shrinking when the buttons would no longer fit.

## 5. Step 1: Data

**Start from saved settings.** Choose settings you saved earlier on step 4. This fills in
steps 2 and 3 for you. **None, use defaults** starts fresh. Saved settings never contain your
sequences or results.

**Sequence file (FASTA, NEXUS or PHYLIP, already aligned)**

- **Open…**: pick your alignment (`.fasta`, `.fas`, `.fa`, `.nex`, `.nexus`, `.phy`,
  `.phylip`). PHYLIP files can be sequential or interleaved, with short or long names. DILAS does
  not align sequences; align them first.
- After choosing, it shows for example **✓ 12 sequences · 898 sites · aligned**. If something is
  wrong with the file, a red message says what. If a sequence has the wrong length, it names the sequence and
  says how many sites it has too few or too many.
- Sequence names with symbols MrBayes can't read are changed to safe names automatically.
  The list of original and changed names is saved with the results (`renamed_taxa.json`).

**Data type.** DNA, Protein (amino acids) or Morphology. It is detected from the file. Change
it only if the detection is wrong. (Morphology data can't use the GPU, so the review step will
tell you it can't run on DILAS.)

**Genetic code.** For protein-coding genes: Standard, Vertebrate mitochondrial, Invertebrate
mitochondrial, and others. Leave it on Standard unless your genes use another code.

**Outgroup.** The sequence the tree is rooted on when it is drawn. Pick it from the list or type
the name. It must be one of the sequences in your file.

**Advanced: leave out data**

- **Sites to leave out**: column ranges to exclude, for example `1-20 1801-1820` (badly aligned
  ends). MrBayes command `exclude`.
- **Sequences to leave out**: names separated by spaces. MrBayes command `delete`.

## 6. Step 2: Model

![Step 2: Model](images/2-model.png)

**Substitution model**

- **Choose the best model for me**: recommended. Before the analysis starts, ModelFinder
  (part of IQ-TREE) tests the models MrBayes can use and picks the best one for
  your data. The chosen model is shown on the Running screen and saved with the results.
- **Set it myself**: choose the model in the lists below.
- **Substitution model** (DNA): GTR, SYM, HKY, K80 (K2P), F81 or JC. "Estimated base
  frequencies" or "equal base frequencies" says how base frequencies are treated.
- **Protein model** (shown instead for protein data): WAG, JTT, LG, Dayhoff, mtREV, mtMAM, rtREV,
  cpREV, VT, BLOSUM62, Poisson, or **Average over models**, which lets MrBayes average over them.
- **Rate variation across sites**: Gamma + invariant sites, Gamma, Invariant sites only, or
  None. Lets some sites change faster than others.

**Partitions**

- **Separate model for each gene or codon position**: tick it to give parts of the alignment
  their own model. A table appears:
  - **Name**: any short name, for example `COI_pos1`.
  - **Sites**: which columns, in MrBayes's charset style. `1-660` is columns 1 to 660;
    `1-660\3` is every third column starting at 1 (first codon positions).
  - **Model** and **Rates**: the model for that part.
  - **Add** adds a row; **Remove** deletes the row you clicked.
  - **Let each partition evolve at its own overall rate**: usually ticked for codon positions
    or different genes. MrBayes command `prset ratepr=variable`.
- With partitions, ModelFinder isn't used: choose each partition's model in the table.

![Step 2 with the Advanced sections open](images/2-model-advanced.png)

**Advanced: priors and constraints**

- **Average over all substitution models instead of picking one**: MrBayes moves between all
  DNA models during the run (`lset nst=mixed`).
- **Gamma categories**: how finely rate variation is approximated (default 4, 2 to 19).
- **Branch-length prior**: Exponential with mean 0.1 (MrBayes's default) or Gamma-Dirichlet.
- **Keep these sequences together as one group**: names separated by spaces. Only trees where
  they form one group are allowed. Also used as the group for a calibration.

**Advanced: dated tree**

- **Dated tree (molecular clock)**: tick for a tree with ages instead of plain branch lengths.
  You need at least one calibration.
- **Clock type**: Strict, or one of the relaxed clocks (IGR, ILN, TK02, CPP, WN), or
  **Average over clock models**.
- **Tree prior**: Uniform or Birth-death.
- **Clock rate**: **Automatic** (recommended) works out a sensible starting range from your
  sequences and your oldest calibration, so the ages come out in your calibrations' units
  (usually millions of years). If you know the rate, choose Fixed, Normal, Lognormal,
  Exponential or Gamma and type the numbers in the box beside it, for example `0.2, 0.02`.
- **Calibrations**: **Add** adds a row. In **Group or tip** type the group name from
  "Keep these sequences together" (it is called `group1`) or a sequence name. In **Age prior**
  type the age in MrBayes's style, for example `uniform(60,90)` (between 60 and 90 million
  years) or `offsetexponential(55,60)`. **Remove** deletes the row you clicked.

**Advanced: compare models**

- **Estimate the marginal likelihood**: runs MrBayes's
  stepping-stone analysis (`ss`). Use it to compare two models by running each one. It takes
  longer and doesn't make a summary tree.

## 7. Step 3: Settings

![Step 3: Settings](images/3-settings.png)

**Length and stopping**

- **Run length**: **Standard: 1,000,000 steps**, **Quick test: 100,000 steps** (to check that
  everything works), or **Custom** (type any number). Large datasets often need several million.
- **Stop early when the runs agree**: recommended and on by default. MrBayes stops by itself
  once the independent runs found similar trees, so you don't have to guess the length. If they
  haven't agreed by the end of the run length, the run stops at the run length.
- **Agreement target**: **0.01 (strict)** is the usual standard for publication, and the default
  here. 0.05 is looser (it is MrBayes's own default). This is the "average standard deviation of split
  frequencies".

**Runs and sampling**

- **Independent runs**: default 2. They are compared to check agreement.
- **Chains per run**: default 4. One samples; the others are "heated" to help it explore.
- **Save a tree every**: 1,000 steps (default here), 500 (MrBayes's own default) or 5,000. Larger
  numbers make smaller result files for long runs.

**Computer.** **Runs on** says where the run will happen: *This computer, using its processor*,
or *The GPU computer, using its graphics card* when Connect GPU is on. Change it with the
switch at the top right. Options that would make MrBayes silently stop using the GPU
(morphology data, per-site reports, the covarion model, Gibbs sampling of gamma rates) are not
offered.

![Step 3 with Advanced open](images/3-settings-advanced.png)

**Advanced: sampler and GPU**

- **Chain heating**: default 0.1. Lower it (for example to 0.05) if the runs struggle to agree.
- **Starting tree**: **Random** (default) or **A tree I provide**. With your own tree,
  **Browse…** picks a Newick file (`.nwk`, `.tre`, `.tree`, `.treefile`) with the same
  sequence names, for example a maximum-likelihood tree from IQ-TREE.
- **Random changes to the start tree**: how many random changes are made to your start tree
  in each chain, so the chains don't all start identically (default 0).
- **Print every**, **Check agreement every**, **Save checkpoint every**: how often MrBayes
  reports progress, measures agreement and saves a restart point. The defaults are fine.
- **Random seed**: leave empty for a new random seed (recorded in the results). Type a number to
  repeat a run exactly.
- **GPU precision**: **Single** (faster, the default) or **Double** (slower, more exact; useful to
  confirm results on very large datasets). Used only with Connect GPU on.
- **Rescaling**: **Dynamic** (faster, the default) or **Always**. Try Always if a GPU run stops
  with a numerical error. Used only with Connect GPU on.

## 8. Step 4: Review

![Step 4: Review](images/4-review.png)

**Checks.** Problems found in your settings, each with a **Fix** button that takes you
to the setting:

- **Must fix**: MrBayes would reject this. The run can't start until it is fixed.
- **Check**: allowed, but it looks unintended. Read it and decide.
- **Note**: for information.

The checks catch mistakes. They don't tell you whether the model is the right one for your data.

**Summary.** One line per choice: data, outgroup, model, partitions, dated tree, run length,
runs and chains, sampling, computer and seed. **Edit** next to a line takes you to that step.

**Save these settings.** Type a name, for example `COI, 2 runs, strict`, and press
**Save**. Next time, pick it in **Start from saved settings** on step 1.

**▸ Commands that will be sent.** Click to open the exact MrBayes commands. **Copy**
copies them, for example for a methods section or a colleague.

**▶ Start** (it runs on this computer, or on the GPU computer when Connect GPU is
on). Starts the run. It is greyed out while there is a **Must fix** problem, or, with Connect
GPU on, while the GPU computer can't be reached. It is also greyed out while a run is going:
DILAS follows one run at a time, so wait until it finishes, or cancel it on step 5. A message
above the button says which.

## 9. Step 5: Running

![Step 5: Running](images/5-running.png)

You can close DILAS now. The run carries on, and the app picks it up again when you open it.

- **The status line**: Waiting to start, Choosing the best model, Running, Finished,
  Finished: the runs agreed, so it stopped early, Cancelled, or The run stopped with an error.
  On the GPU computer, while running it also says **full speed** (nobody is using the GPU
  computer) or **half speed** (someone is using it).
- **The progress bar**, **Step … of …** and **Estimated time left**.
- **Agreement between runs**: the current average standard deviation of split frequencies, and
  the target. The run stops by itself when it goes below the target.
- **Cancel**: asks "Are you sure you want to stop this run?" and stops it only if you press
  **Yes**. The trees saved so far are kept on the computer that ran it, but there is no final
  tree, and DILAS has no button to continue a cancelled run. (Switching a computer off does not
  cancel a run; it continues later.) If the GPU computer can't be reached, DILAS tells you that
  the run could not be cancelled.
- **Report…**: see [section 12](#12-sending-an-error-report).

When the run finishes, the results are copied to your **DILAS results** folder and step 6 opens.

## 10. Step 6: Results

![Step 6: Results](images/6-results.png)

- **Results saved in …**: results go in the **DILAS results** folder in your user folder, one
  folder per run.
- **Tree**: opens the summary (consensus) tree in DILAS's tree viewer
  ([section 11](#11-the-tree-viewer)).
- **Results**: opens the results folder in Windows Explorer. It holds the MrBayes output
  files: the consensus tree (`.con.tre`), the sampled trees (`.t`), the parameter files (`.p`),
  the parameter summary (`.pstat`), MrBayes's full screen output (`mrbayes.out`), the exact
  commands used (`job.nex`), the settings, and ModelFinder's report if it was used.
- **Citation**: a methods paragraph and the reference list for this run, ready to paste into a
  paper, with a **Copy** button. It names MrBayes first and DILAS last, and only what the run
  used: BEAGLE if the run used it, on the CPU or the GPU, and ModelFinder and IQ-TREE
  only if they chose the model. Check it against your analysis before you use it.

  ![Citation](images/citation.png)

- **Burn-in**: the share of early samples to throw away, taken before the runs settled. Default
  25%. Move the slider, then press **Re-summarise**.
- **Tree file format**: **With support values** (default; a NEXUS tree file with the posterior
  probabilities and their ranges) or **Simple Newick**.
- **Advanced: consensus**
  - **Consensus type**: **Majority rule (50%)** (default) shows groups found in more than half
    of the trees. **All compatible groups** also adds smaller groups that fit.
  - **List the most probable trees (credible set)**: also lists the individual trees that make
    up most of the probability.
- **Re-summarise**: re-makes the summary tree and tables on the GPU
  computer with the new burn-in and options, without re-running MrBayes. It takes a minute.

**Is the run good?** Before using a tree, check that the agreement between runs reached your
target, and in the `.pstat` file that the PSRF values are close to 1.0 and the ESS values are
above 200. If not, run longer.

## 11. The tree viewer

DILAS draws the summary tree itself. Press **Tree** on the Results screen to open it.

![The tree viewer](images/tree-viewer.png)

A short MrBayes run on the example file `primates.nex`, rooted on *Lemur catta*, with two groups
coloured. The numbers are posterior probabilities.

The same tree as a circle:

![The circular layout](images/tree-viewer-circular.png)

**Toolbar**

- **Layout**: **Rectangular, branch lengths** (a phylogram), **Rectangular, tips aligned** (a
  cladogram) or **Circular**.
- **Support values**: tick to show posterior probabilities on the branches.
- **… % and above**: only show support values at or above this, for example 95.
- **Text**: the size of names and numbers.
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
- **Clear**: removes all colours.
- **Ladderize**: tidies the tree so larger groups are on one side. Works without choosing.

**Scale bar.** The bar under **Rectangular, branch lengths** shows expected changes per site. For a dated tree with calibrations it shows time, in the units of your calibrations.

**Keep your drawing.** Colours, collapsed groups and a new root last until you close the viewer.
Export the picture before you close it.

**Zoom.** Hold **Ctrl** and turn the mouse wheel. Use the scroll bars or the wheel to move.

## 12. Sending an error report

If something goes wrong, press **Report…** on the Running screen (step 5). If the app
itself shows an error message, it also tells you to use this button.

![Error report](images/error-report.png)

- **The large box** shows exactly what will be sent: the error, the last lines of the logs and
  the app version. It **never** contains your sequences.
- **The small box** is for an optional note: what were you doing when it went wrong?
- **Send**: sends it to your own private reports repository. It is greyed out until
  error reports are set up, which happens when Connect GPU first connects to a GPU computer
  that has a reports key. DILAS refuses to send anything to a repository that isn't private.
- **Copy**: copies the report so you can paste it into an email or message.

The GPU computer also sends its own reports to the same private repository by itself: straight
away when a run fails, and a batch of logs every 6 hours if there is anything new.

## 13. About and citing

Press **About** at the top right. The same credits are shown during installation, and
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

- **DILAS and MrBayes 3.2**: always.
- **ModelFinder and IQ-TREE 2**: when **Choose the best model for me** was used.
- **BEAGLE**: whenever the run used it, on a CPU or a GPU. BEAGLE's authors ask for both of its papers.

In the methods section, name the engine first and DILAS last, for example: "Bayesian analyses
were performed in MrBayes 3.2.10 with the BEAGLE library, using its GPU implementation, run via
DILAS v0.1.0." For a run on a processor, the hardware part is "using its CPU implementation".

PhyloSuite only inspired DILAS's design, so cite it only if you use PhyloSuite itself.

The easiest way is the **Citation** button on the Results screen: it gives the methods
paragraph and reference list for that run, and **Copy** keeps the italics when pasted into Word.

## 14. Troubleshooting

| What you see | What to do |
| --- | --- |
| Red **GPU computer not reachable** and a banner saying it can't be reached | Check that the GPU computer is switched on; DILAS starts there by itself, nobody needs to log in. Wait a minute. Or turn off **Connect GPU** to run on this computer instead. |
| The banner says Tailscale isn't installed or is signed out on this computer | Turn **Connect GPU** off and on again. DILAS opens Tailscale's download page or sign-in. |
| Connect GPU stopped working after months without use | Tailscale signs computers out after a while (180 days by default). Open Tailscale on each computer and sign in again. |
| The banner says no computer called `gpu-pc` is in the Tailscale account | The GPU computer's setup wasn't finished, or it signed in to a different Tailscale account. |
| **Start** is greyed out | Read the message above it. If a run is going, wait until it finishes. Fix every **Must fix** on the Review step, or (with Connect GPU on) switch the GPU computer on. |
| The file check says the sequences are not aligned | All sequences must have the same length. The message names the ones that don't, and by how much. Align them first, then choose the file again. |
| A run on this computer is slow | That is expected for large datasets: this computer's processor does all the work. Use a GPU computer with Connect GPU if you have one. |
| A GPU run is slower than expected | Someone is probably using the GPU computer, so DILAS is at half speed. It goes back to full speed 5 minutes after they stop. |
| The computer was switched off during a run | Nothing to do. The run continues from its last checkpoint when it is on again (on this computer, when you open DILAS). |
| The runs never reach the agreement target | Run longer (Custom length), or lower **Chain heating** (Advanced, step 3), or check the model. Large datasets can need tens of millions of steps. |
| The run stopped with an error | Press **Report…**, add a note, and send it. Or **Copy** and email it. |
| The app shows "Something went wrong" | Press **Report…** on the Running screen to share the details. |

## 15. Words used in this manual

- **Alignment**: your sequences lined up so each column holds the same position.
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
