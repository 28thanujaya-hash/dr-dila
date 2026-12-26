"""Read progress from IQ-TREE's screen output, for the run window.

A maximum likelihood run has no generations to count. IQ-TREE works in stages and says where it is
(IQ-TREE 2.4.0 writes these lines itself):

    ModelFinder will test up to 484 DNA models (sample size: 898 epsilon: 0.100) ...
      3  GTR+F+G4      5719.419     30  11498.838    11500.983    11642.843
    Best-fit model: TPM2u+F+G4 chosen according to BIC
    ---> START RUN NUMBER 2 (seed: 397683)
    Iteration 30 / LogL: -5721.696 / Time: 0h:0m:13s (0h:0m:0s left)
    ===> START BOOTSTRAP REPLICATE NUMBER 1
    ===> START ANALYSIS ON THE ORIGINAL ALIGNMENT
    TREE SEARCH COMPLETED AFTER 102 ITERATIONS / Time: 0h:0m:13s
    BEST SCORE FOUND : -5721.650
    Analysis results written to:

The tree search has no fixed length: it stops after `--nstop` rounds that found nothing better.
So there is no percentage, only the round it has reached, the best score so far and IQ-TREE's own
estimate of the time left.

The standard bootstrap (-b) comes first and is a whole tree search for each replicate, on resampled
sequences. Those searches' rounds and scores say nothing about the user's own tree, so only the
replicate's number is kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# The stages, in the order they happen, and the words the run window shows.
KEEP_SCORES = 500  # enough to draw the curve, so status.json stays small in a very long search
STAGES = {
    "reading": "Reading the sequences",
    "model": "Choosing the best model",
    "search": "Searching for the best tree",
    "bootstrap": "Bootstrapping",
    "finishing": "Finishing the tree",
    "done": "Finished",
}

_MODELS_TOTAL = re.compile(r"ModelFinder will test up to (\d+) \S+ models")
_MODEL_ROW = re.compile(r"^\s*(\d+)\s+\S+\s+\d+\.\d+\s+\d+\s")
_BEST_MODEL = re.compile(r"Best-fit model:?\s+(\S+?)\s+chosen according to")
_ITERATION = re.compile(r"^Iteration (\d+) / LogL: (-?\d+(?:\.\d+)?) / Time:")
_LEFT = re.compile(r"\((\d+)h:(\d+)m:(\d+)s left\)")
# Scores worth keeping: the best tree found so far, during and at the end of the search. Lines such
# as "Optimal log-likelihood" belong to a single model or tree and are not the best score.
# With --runs each search prints its own "BEST SCORE FOUND", and the summary names the best of them.
_BEST_FOUND = re.compile(r"(?:BEST SCORE FOUND\s*:|Run \d+ gave best log-likelihood:)\s*(-?\d+(?:\.\d+)?)")
_SCORE = re.compile(r"(?:Current best tree score|UPDATE BEST LOG-LIKELIHOOD)\s*:?\s*(-?\d+(?:\.\d+)?)")
_SEARCH_DONE = re.compile(r"TREE SEARCH COMPLETED AFTER (\d+) ITERATIONS")
_REPLICATE = re.compile(r"BOOTSTRAP REPLICATE (?:NUMBER )?(\d+)")
_ORIGINAL = re.compile(r"START ANALYSIS ON THE ORIGINAL ALIGNMENT")  # after the last replicate
_WRITTEN = re.compile(r"Analysis results written to")
_RUN = re.compile(r"-+> START RUN NUMBER (\d+)")  # IQ-TREE's heading for each --runs search


@dataclass
class MLProgress:
    """What the run window shows for a maximum likelihood run."""

    stage: str = "reading"  # a key of STAGES
    models_tested: int = 0
    models_total: int | None = None
    model: str | None = None  # the best-fit model, once ModelFinder has chosen it
    search_rounds: int = 0  # IQ-TREE's "Iteration" count
    best_score: float | None = None  # log likelihood of the best tree so far
    seconds_left: int | None = None
    replicate: int = 0  # standard bootstrap (-b) only
    resampling: bool = False  # a bootstrap replicate is being searched, not the user's own sequences
    run: int = 0  # with --runs, which whole search this is
    finished: bool = False
    scores: list[tuple[int, float]] = field(default_factory=list)  # (round, best score), the last KEEP_SCORES

    @property
    def words(self) -> str:
        return STAGES.get(self.stage, self.stage)


def feed(p: MLProgress, line: str) -> MLProgress:
    """Update `p` with one line of IQ-TREE output. Returns `p`."""
    line = line.rstrip()
    if m := _REPLICATE.search(line):
        p.stage, p.replicate, p.resampling = "bootstrap", int(m.group(1)), True
        p.search_rounds, p.best_score, p.seconds_left, p.scores = 0, None, None, []
        return p
    if _ORIGINAL.search(line):
        p.stage, p.resampling = "search", False
        return p
    if p.resampling:
        return p
    if m := _MODELS_TOTAL.search(line):
        p.stage, p.models_total = "model", int(m.group(1))
    elif p.stage == "model" and (m := _MODEL_ROW.match(line)):
        p.models_tested = max(p.models_tested, int(m.group(1)))
    elif m := _BEST_MODEL.search(line):
        p.model = m.group(1)
    elif m := _RUN.search(line):  # with --runs, each whole search starts its rounds again at 1
        p.run, p.search_rounds, p.stage = int(m.group(1)), 0, "search"
    elif m := _ITERATION.match(line):
        p.stage = "search"
        p.search_rounds = int(m.group(1))
        p.best_score = max(p.best_score, float(m.group(2))) if p.best_score is not None else float(m.group(2))
        p.scores = (p.scores + [(p.search_rounds, p.best_score)])[-KEEP_SCORES:]
        t = _LEFT.search(line)
        p.seconds_left = (int(t.group(1)) * 3600 + int(t.group(2)) * 60 + int(t.group(3))) if t else None
    elif m := _SEARCH_DONE.search(line):
        p.stage, p.search_rounds = "finishing", max(p.search_rounds, int(m.group(1)))
        p.seconds_left = None
    elif "INITIALIZING CANDIDATE TREE SET" in line or "OPTIMIZING CANDIDATE TREE SET" in line:
        if p.stage in ("reading", "model"):
            p.stage = "search"
    elif "Creating bootstrap support values" in line:
        p.stage = "finishing"
    elif _WRITTEN.search(line):
        p.stage, p.finished = "done", True
    if m := _BEST_FOUND.search(line):  # IQ-TREE's own word on the best tree of a search
        v = float(m.group(1))
        p.best_score = v if p.best_score is None else max(p.best_score, v)
    elif (m := _SCORE.search(line)) and p.stage in ("search", "finishing"):
        v = float(m.group(1))
        p.best_score = v if p.best_score is None else max(p.best_score, v)
    return p


def parse_text(text: str) -> MLProgress:
    p = MLProgress()
    for line in text.splitlines():
        feed(p, line)
    return p


def reason(tail: list[str], code: int) -> str:
    """IQ-TREE's own words for why it stopped, for the run window."""
    lines = [l.strip() for l in tail if l.strip()]
    for l in reversed(lines):
        if l.startswith("ERROR:"):
            return "The analysis stopped: " + l[len("ERROR:"):].strip()
    for l in reversed(lines):
        if "ERROR" in l.upper():
            return "The analysis stopped: " + l
    return f"The analysis stopped unexpectedly (exit code {code}). The error report has its last lines."
