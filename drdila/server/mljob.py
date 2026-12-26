"""Carry out one maximum likelihood run: IQ-TREE instead of MrBayes.

Called by runner.Job.run() when the job's settings say method "ml". The job folder, status.json
and CANCEL work exactly as for a Bayesian run, so the app follows both the same way; only what
status.json holds under `progress` differs (see mlprogress.py).

IQ-TREE saves its own checkpoint (<run>.ckp.gz) and carries on from it when it is started again
without -redo, so an interrupted run is continued instead of started over, as MrBayes runs are.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import time
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING

from .. import iqtree_block, mlprogress
from ..settings import AnalysisSettings

if TYPE_CHECKING:
    from .runner import Job

log = logging.getLogger("drdila.server")
# IQ-TREE's words when its own checkpoint can't be used (utils/checkpoint.cpp). The run then starts
# again from the beginning rather than stopping.
_CHECKPOINT_TROUBLE = re.compile(r"checkpoint", re.I)


def checkpoint(job: Path, run: str) -> Path:
    return job / f"{run}.ckp.gz"


def result_tree(job: Path, run: str) -> Path:
    """The tree people open: the maximum likelihood tree, with support values on it."""
    return job / f"{run}.treefile"


def prepare(j: "Job", s: AnalysisSettings, resume: bool) -> list[str]:
    """Write the run's files and return the IQ-TREE command."""
    from .runner import RUN

    a, _ = j._alignment()
    j._rename(s, a)
    if a.renamed:
        from .runner import _write_json
        _write_json(j.path / "renamed_taxa.json", a.renamed)
    tree = (j.path / "start_tree.nwk").read_text() if s.start_tree == "user" and (j.path / "start_tree.nwk").exists() else None
    files = iqtree_block.write_inputs(j.path, s, a, RUN, tree)
    if not resume:  # what a later continuation must use, model and taxon names included
        from .runner import _write_json
        _write_json(j.path / "settings.used.json", s.to_dict())
    return iqtree_block.command(s, iqtree=j.iqtree, run_name=RUN, files=files, resume=resume)


def run_ml(j: "Job", poll: float = 2.0) -> str:
    """One IQ-TREE run in this job folder. Returns the final state."""
    from .runner import AUTO_RESUMES, MAX_FRESH_RESTARTS, RESUME_WAIT, RUN, _background, _stop, low_priority, set_aside

    ckp = checkpoint(j.path, RUN)
    resume = j.status.get("state") in ("running", "modelfinder") and ckp.exists()
    note = None
    try:
        s = j.settings(resume)
        cmd = prepare(j, s, resume)
    except Exception as e:  # shown to the user and included in an error report
        j.save(state="failed", error=str(e), method="ml", finished=time.time())
        return "failed"
    if resume:
        note = ("The run was interrupted. DILAS carried on from IQ-TREE's own saved checkpoint, so the "
                "work so far is kept.")
        log.warning("job %s: continuing the maximum likelihood run from %s", j.path.name, ckp.name)
    p = mlprogress.MLProgress()
    j.save(state="running", method="ml", resumed=bool(resume), note=note,
           support=iqtree_block.support_labels(s), progress=asdict(p),
           started=j.status.get("started") or time.time())
    out = open(j.path / "iqtree.out", "a" if resume else "w")
    proc = subprocess.Popen(low_priority(cmd), cwd=j.path, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1, **_background())
    tail: list[str] = []
    last, stage = 0.0, p.stage
    for line in proc.stdout:  # type: ignore[union-attr]
        out.write(line)
        tail = (tail + [line.rstrip()])[-50:]
        mlprogress.feed(p, line)
        if (j.path / "CANCEL").exists():
            _stop(proc)
            break
        if time.time() - last >= poll or p.stage != stage:
            j.save(progress=asdict(p), state="modelfinder" if p.stage == "model" else "running",
                   **({"modelfinder_model": p.model} if p.model else {}))
            last, stage = time.time(), p.stage
    code = proc.wait()
    out.close()
    if (j.path / "CANCEL").exists():
        j.save(state="cancelled", progress=asdict(p), finished=time.time())
        return "cancelled"
    if code == 0 and p.finished and result_tree(j.path, RUN).exists():
        j.save(state="done", progress=asdict(p), finished=time.time(),
               **({"modelfinder_model": p.model} if p.model else {}))
        return "done"

    error = mlprogress.reason(tail, code)
    tries = int(j.status.get("auto_resumes") or 0)
    bad_checkpoint = any(_CHECKPOINT_TROUBLE.search(l) and "ERROR" in l.upper() for l in tail)
    if ckp.exists() and not bad_checkpoint and tries < AUTO_RESUMES:
        # Stopped in the middle with a checkpoint: nothing is lost, carry on from it.
        log.warning("job %s: IQ-TREE stopped (%s); continuing from its checkpoint (try %d of %d)",
                    j.path.name, error, tries + 1, AUTO_RESUMES)
        j.save(state="running", progress=asdict(p), auto_resumes=tries + 1,
               last_interruption=error, log_tail=tail)
        time.sleep(RESUME_WAIT)
        if (j.path / "CANCEL").exists():
            j.save(state="cancelled", finished=time.time())
            return "cancelled"
        return run_ml(j, poll)
    fresh = int(j.status.get("fresh_restarts") or 0)
    if bad_checkpoint and fresh < MAX_FRESH_RESTARTS:
        kept = set_aside(j.path)
        log.warning("job %s: IQ-TREE's checkpoint could not be used (%s); starting again from the "
                    "beginning (the earlier files are kept in %s)", j.path.name, error, kept.name)
        j.status.update(fresh_restarts=fresh + 1, auto_resumes=0)
        j.save(state="queued", progress=asdict(mlprogress.MLProgress()),
               note=("The saved checkpoint of the earlier attempt could not be read, so DILAS started the "
                     f"analysis again from the beginning. The earlier files are kept in {kept.name}."))
        return run_ml(j, poll)
    j.save(state="failed", progress=asdict(p), finished=time.time(), error=error, log_tail=tail)
    return "failed"


def resummarise(job: Path, s: AnalysisSettings, iqtree: str = "iqtree2") -> None:
    """A maximum likelihood run has nothing to summarise again.

    Burn-in and consensus settings belong to the Bayesian method: the tree IQ-TREE writes is final.
    """
    raise RuntimeError("A maximum likelihood run has no burn-in to change: its tree is final. "
                       "Start a new run to change the settings.")


def read_settings(job: Path) -> AnalysisSettings | None:
    for name in ("settings.used.json", "settings.json"):
        f = job / name
        if f.exists():
            try:
                return AnalysisSettings.from_dict(json.loads(f.read_text()))
            except (OSError, ValueError):
                return None
    return None
