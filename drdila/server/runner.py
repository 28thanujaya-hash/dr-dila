"""Runs DILAS jobs: the service on the GPU computer, and single runs on this computer.

Jobs are folders under one jobs directory. The laptop copies a job in over SSH:

    <jobs>/<job id>/
        alignment.fasta or alignment.nex   the sequences
        settings.json                      AnalysisSettings.to_dict()
        start_tree.nwk                     optional, for a user start tree
        READY                              written last: the job is complete and can start

The service runs one job at a time (there is one GPU) and writes
`status.json` while it runs. The laptop reads it for the Running screen.
Creating `CANCEL` in a job folder stops that job. If the computer is switched
off mid-run, the job is continued from its MrBayes checkpoint at the next start. If MrBayes
itself stops mid-run (killed, crashed), the job is continued from the checkpoint straight away,
up to AUTO_RESUMES times.

A job whose settings say method "ml" is a maximum likelihood run and goes to mljob.py (IQ-TREE);
everything else below is the Bayesian path (MrBayes).

Status states: queued, modelfinder, running, done, stopped_early, cancelled, failed.
While running, `gpu_share` says how the GPU is shared with the PC's own user
(full when nobody uses the PC, half while someone does); see courtesy.py. MrBayes and IQ-TREE also run
at the lowest CPU priority, so the PC stays responsive.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import os
import re
import signal
import shutil
import subprocess
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from .. import iqtree_block, modelfinder, nexus, progress
from ..reports import AutoReporter
from .courtesy import Courtesy, Policy, idle_seconds
from .parallel import Mpi, processes_for, threads
from ..mrbayes_block import build, generations
from ..settings import AnalysisSettings

log = logging.getLogger("drdila.server")
RUN = "drdila"  # MrBayes output file base name inside each job folder
FINAL = {"done", "stopped_early", "cancelled", "failed"}
# If MrBayes itself stops in the middle of a run (killed, crashed, GPU error) and a checkpoint
# exists, the run is continued from the checkpoint this many times before it counts as failed.
AUTO_RESUMES = 3
RESUME_WAIT = 30.0  # seconds before trying again
# How often a job whose earlier output cannot be continued is started again from the beginning
# before it counts as failed (see resume_problem).
MAX_FRESH_RESTARTS = 2


def _write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    os.replace(tmp, path)  # readers never see half a file


def _complete(ckp: Path) -> bool:
    try:
        return ckp.read_bytes()[-4096:].rstrip().endswith(b"end;")  # MrBayes writes "end;" last
    except OSError:
        return False


def _usable_checkpoint(ckp: Path) -> bool:
    """True if there is a whole checkpoint to continue from.

    MrBayes keeps the previous checkpoint as <name>.ckp~ while it writes a new one. If the power
    went off in the middle of writing, the new file is cut short: fall back to the previous one
    (MrBayes then trims the sample files back to that generation itself)."""
    if _complete(ckp):
        return True
    old = ckp.with_name(ckp.name + "~")
    if _complete(old):
        shutil.copy2(old, ckp)
        log.warning("checkpoint %s was cut short; continuing from the one before it", ckp)
        return True
    return False


def _ckp_generation(ckp: Path) -> int | None:
    """The generation a checkpoint was taken at, from its "[generation: N]" line."""
    try:
        m = re.search(r"\[generation:\s*(\d+)\]", ckp.read_text(errors="replace")[:8000])
    except OSError:
        return None
    return int(m.group(1)) if m else None


def sample_files(job: Path, nruns: int) -> list[Path]:
    """The .p files MrBayes writes for this run (one per run, or one in total with nruns=1)."""
    if nruns <= 1:
        return [job / f"{RUN}.p"]
    return [job / f"{RUN}.run{i}.p" for i in range(1, nruns + 1)]


def tree_files(job: Path, nruns: int) -> list[Path]:
    """The .t files MrBayes writes for this run (one tree per run; DILAS never asks for more)."""
    if nruns <= 1:
        return [job / f"{RUN}.t"]
    return [job / f"{RUN}.run{i}.t" for i in range(1, nruns + 1)]


def _tree_samples_upto(p: Path, gen: int) -> int | None:
    """Trees saved up to generation `gen`, or None if one of them was cut short.

    A power cut while MrBayes was writing leaves a half-written tree line. MrBayes trims samples
    taken after the checkpoint, but a broken line at or before it makes the run uncontinuable.
    """
    n = 0
    try:
        with open(p, errors="replace") as f:
            for line in f:
                m = re.match(r"\s*tree\s+\S*?gen\.(\d+)\s*=", line)
                if not m or int(m.group(1)) > gen:
                    continue
                if not line.rstrip().endswith(";"):
                    return None
                n += 1
    except OSError:
        return 0
    return n


def _samples_upto(p: Path, gen: int) -> int:
    """How many samples a .p file holds up to generation `gen` (MrBayes keeps only these)."""
    n = 0
    try:
        with open(p, errors="replace") as f:
            for line in f:
                head = line.split(None, 1)[0] if line.split() else ""
                if head.isdigit() and int(head) <= gen:
                    n += 1
    except OSError:
        return 0
    return n


def trim_damaged_ends(job: Path, nruns: int) -> list[str]:
    """Cut the zero bytes a power cut leaves in MrBayes's output files. Returns the files changed.

    After a power cut a file can have its new length but not its new contents, so it ends in zero
    bytes. MrBayes crashes (exit code -11) when it copies such a file to continue a run, and that
    includes the .mcmc file, which resume_problem does not look at. Each damaged file is cut back
    to the last whole line before the first zero byte; the original is kept as <name>.damaged-N.
    If samples are lost this way, resume_problem and repair_previous then deal with it as usual.
    """
    changed = []
    for p in [*sample_files(job, nruns), *tree_files(job, nruns), job / f"{RUN}.mcmc"]:
        if not p.exists():
            continue
        keep = pos = 0  # keep: the end of the last whole line before any zero byte
        damaged = False
        with open(p, "rb") as f:
            for line in f:
                if b"\0" in line:
                    damaged = True
                    break
                pos += len(line)
                if line.endswith(b"\n"):
                    keep = pos
        if not damaged:
            continue
        n = 1
        while (kept := p.with_name(f"{p.name}.damaged-{n}")).exists():
            n += 1
        shutil.copy2(p, kept)
        with open(p, "r+b") as f:
            f.truncate(keep)
        changed.append(p.name)
        log.warning("job %s: %s held zero bytes, as after a power cut; cut back to its last whole "
                    "line (the original is kept as %s)", job.name, p.name, kept.name)
    return changed


def resume_problem(job: Path, s: AnalysisSettings) -> str | None:
    """Why the output already in this folder cannot be continued, or None if it can.

    MrBayes continues a run (mcmc append=yes) only if the checkpoint and the .p/.t files agree:
    it checks checkpoint generation / (samples - 1) == samplefreq and otherwise stops with
    "Error appending to previous run" (src/mcmc.c ReusePreviousResults). That happens when the
    settings changed since the earlier attempt (another samplefreq, ngen or number of runs), when
    the earlier attempt was stopped before it saved two samples, or when its files were cut short.
    DILAS checks the same things first, so the user never meets that error.
    """
    ckp = job / f"{RUN}.ckp"
    if not ckp.exists():
        return "there is no saved checkpoint to continue from"
    if not _usable_checkpoint(ckp):
        return "the saved checkpoint is incomplete"
    gen = _ckp_generation(ckp)
    if not gen:
        return "the saved checkpoint does not say which step it was taken at"
    sf = max(1, s.samplefreq)
    if gen % sf:
        return (f"the checkpoint is at step {gen:,}, which is not a step where a tree was saved "
                f"(a tree is saved every {sf:,} steps)")
    for p in sample_files(job, s.nruns):
        if not p.exists():
            return f"a results file from the earlier attempt is missing ({p.name})"
        k = _samples_upto(p, gen)
        if k < 2:
            return "the earlier attempt stopped before it saved enough samples"
        if gen // (k - 1) != sf:
            return (f"the saved samples in {p.name} do not match the checkpoint (the settings may "
                    f"have changed since the earlier attempt)")
    for t in tree_files(job, s.nruns):
        if not t.exists():
            return f"a results file from the earlier attempt is missing ({t.name})"
        k = _tree_samples_upto(t, gen)
        if k is None:
            return f"the last tree saved in {t.name} was cut short, as happens in a power cut"
        if k < 2 or gen // (k - 1) != sf:
            return f"the trees saved in {t.name} do not match the checkpoint"
    return None


def _last_whole_sample(p: Path, limit: int, sf: int) -> tuple[int, int] | None:
    """The last whole sample at or before `limit` in a .p or .t file: its generation and where
    the file should be cut after it. None if the file holds no sample but generation 0."""
    gen, cut, pos = None, 0, 0
    tree = p.suffix == ".t"
    with open(p, "rb") as f:
        for raw in f:
            pos += len(raw)
            line = raw.decode(errors="replace")
            if tree:
                m = re.match(r"\s*tree\s+\S*?gen\.(\d+)\s*=", line)
                whole = line.rstrip().endswith(";")
            else:
                head = line.split(None, 1)[0] if line.split() else ""
                m = re.match(r"(\d+)", head) if head.isdigit() else None
                whole = line.endswith("\n")
            if not m:
                continue
            g = int(m.group(1))
            if g > limit or not whole or g % sf:
                break  # a sample past the checkpoint, or cut short: everything after goes
            gen, cut = g, pos
    return (gen, cut) if gen else None


def repair_previous(job: Path, s: AnalysisSettings) -> int | None:
    """Make an interrupted run continuable again, instead of throwing its work away.

    A power cut leaves the .p and .t files part-written and out of step with the checkpoint, and
    MrBayes then refuses to append. Its own error message says what to do: trim the sample files
    and make the "[generation: number]" line in the .ckp file match them. That is what this does,
    cutting every file back to the last whole sample they all share.

    Returns the generation everything was lined up to, or None if nothing could be saved. The
    chain states in the checkpoint stay as they are, so the run carries on from where it was.
    """
    ckp = job / f"{RUN}.ckp"
    if not _usable_checkpoint(ckp):
        return None
    limit = _ckp_generation(ckp)
    sf = max(1, s.samplefreq)
    if not limit:
        return None
    # A checkpoint between two saved trees is the commonest case of all, not a reason to give up:
    # the run is simply wound back to the last saved tree (checkfreq need not be a multiple of
    # samplefreq, and was not before this was fixed in #10).
    files = [p for p in sample_files(job, s.nruns) + tree_files(job, s.nruns)]
    if not all(p.exists() for p in files):
        return None
    ends = {}
    for p in files:
        last = _last_whole_sample(p, limit, sf)
        if last is None:
            return None
        ends[p] = last
    target = min(g for g, _ in ends.values())
    if target < sf:  # fewer than two samples: there is nothing worth continuing from
        return None
    for p in files:  # cut every file back to the same generation
        if ends[p][0] != target:
            cut = _last_whole_sample(p, target, sf)
            if cut is None or cut[0] != target:
                return None
            ends[p] = cut
        with open(p, "r+b") as f:
            f.truncate(ends[p][1])
    if target != limit:  # MrBayes's own remedy: the checkpoint must say the same generation
        text = ckp.read_text(errors="replace")
        ckp.write_text(re.sub(r"\[generation:\s*\d+\]", f"[generation: {target}]", text, count=1))
    log.warning("job %s: lined the previous output up at step %d (checkpoint was %d)",
                job.name, target, limit)
    return target


def set_aside(job: Path) -> Path:
    """Move a previous attempt's MrBayes or IQ-TREE output into a folder of its own, so a fresh run is clean.

    Nothing is deleted: the earlier files stay in `previous-attempt-N` beside the new ones.
    """
    n = 1
    while (job / f"previous-attempt-{n}").exists():
        n += 1
    kept = job / f"previous-attempt-{n}"
    kept.mkdir()
    for f in sorted(job.iterdir()):
        if f.is_file() and (f.name.startswith(f"{RUN}.") or
                            f.name in ("mrbayes.out", "job.nex", "iqtree.out", iqtree_block.ALIGNMENT)):
            shutil.move(str(f), str(kept / f.name))
    return kept


def low_priority(cmd: list[str]) -> list[str]:
    """Run a command at the lowest CPU and disk priority, where the tools exist."""
    if os.name == "nt":  # on Windows, _background() lowers the priority instead
        return cmd
    if shutil.which("nice"):
        cmd = ["nice", "-n", "19", *cmd]
    if shutil.which("ionice"):
        cmd = ["ionice", "-c", "3", *cmd]
    return cmd


def _unknown_character(lines: list[str]) -> str | None:
    """MrBayes's "Unrecognized Protein character '.'" in plain words, or None if that isn't the problem.

    A letter and the sequence's name are in quotation marks on purpose: bug reports leave out
    anything in quotation marks, so neither can reach one. A punctuation mark holds no data. For the same
    reason there is no apostrophe here: the filter would take it for an opening quotation mark.
    """
    at = next((i for i, l in enumerate(lines) if re.match(r"Unrecognized .*character '.'", l)), None)
    if at is None:
        return None
    c = re.search(r"character '(.)'", lines[at]).group(1)  # type: ignore[union-attr]
    shown = "a dot (.)" if c == "." else f'"{c}"' if c.isalnum() else f"the sign {c}"
    site = next((m.group(1) for l in lines[at:] if (m := re.search(r"reading character position (\d+)", l))), None)
    name = next((m.group(1) for l in reversed(lines[:at]) if (m := re.match(r"Taxon\s+\d+ -> (\S+)", l))), None)
    return ("The analysis stopped: the sequences have a character that MrBayes cannot read, "
            + shown + (f", at site {site}" if site else "") + (f' of the sequence "{name}"' if name else "")
            + ". Correct the sequence file, or check that the right data type (DNA or protein) is chosen.")


def mrbayes_reason(tail: list[str], code: int) -> str:
    """MrBayes's own words for why it stopped, for the Running screen."""
    lines = [l.strip() for l in tail]
    if any("Error appending to previous run" in l for l in lines):
        # MrBayes's own explanation is about its .p/.t files and means nothing to the user.
        return ("The analysis could not carry on from where it stopped, because the results already "
                "in the run's folder do not match these settings. Start the analysis again.")
    unknown = _unknown_character(lines)
    if unknown:
        return unknown
    first = next((i for i, l in enumerate(lines) if "error" in l.lower()), None)
    if first is not None:
        # MrBayes usually explains the problem on the line just before its first "Error ..." line.
        before = next((l for l in reversed(lines[:first]) if l), "")
        why = lines[first] if not before or "error" in before.lower() else f"{before} ({lines[first]})"
        return "The analysis stopped: " + why
    return f"The analysis stopped unexpectedly (exit code {code}). The error report has its last lines."


def _background() -> dict:
    """Popen options: its own process group on Linux; low priority and no window on Windows."""
    if os.name == "nt":
        return {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


STOP_WAIT = 20.0  # seconds a polite stop is given before the run is ended outright


def _stop(proc: subprocess.Popen, wait: float | None = None) -> None:
    """Stop the analysis for certain.

    MrBayes catches the polite signal and can carry on regardless (it ignored two on a real run on
    2026-12-26), so after `wait` seconds the process and everything it started are ended outright.
    Nothing is lost by that: the checkpoint and every sample written so far stay on the disk.
    """
    wait = STOP_WAIT if wait is None else wait
    if os.name == "nt":
        proc.terminate()
    else:
        os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=wait)
        return
    except subprocess.TimeoutExpired:
        log.warning("the analysis did not stop when asked; ending it")
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    else:
        os.killpg(proc.pid, signal.SIGKILL)


class _CancelWatch(threading.Thread):
    """Watches for the CANCEL file while MrBayes runs.

    MrBayes writes its output in blocks, so a run can go minutes without a line. Waiting for the
    next line to notice CANCEL made Cancel look dead for three minutes in the 2026-12-26 test.
    This looks every second instead, and says "stopping" on screen as soon as it has asked.
    """

    def __init__(self, proc: subprocess.Popen, flag: Path, stopping: "Callable[[], None]", every: float = 1.0):
        super().__init__(daemon=True)
        self.proc, self.flag, self.stopping, self.every = proc, flag, stopping, every
        self.asked = threading.Event()
        self.done = threading.Event()

    def run(self) -> None:
        while not self.done.wait(self.every):
            if self.flag.exists() and self.proc.poll() is None:
                self.asked.set()
                try:
                    self.stopping()
                finally:
                    _stop(self.proc)
                return

    def finish(self) -> None:
        self.done.set()


def read_status(job: Path) -> dict:
    try:
        return json.loads((job / "status.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


class Job:
    def __init__(self, path: Path, mb: str = "mb", iqtree: str = "iqtree2",
                 policy: Policy | None = None, idle=idle_seconds, gpu: bool = True, mpi: Mpi | None = None):
        """gpu=True on the GPU computer (BEAGLE on the GPU); False for a run on this computer (CPU).

        mpi: MrBayes built with MPI, to use several processor threads (parallel.py). Not for the GPU
        computer: Courtesy's pauses do not reach the processes mpirun starts."""
        self.mpi = mpi
        self.path, self.mb, self.iqtree, self.gpu = path, mb, iqtree, gpu
        self.policy, self.idle = policy, idle
        self.status = read_status(path) or {"state": "queued"}
        self._lock = threading.Lock()

    def save(self, **kw) -> None:
        with self._lock:  # the GPU-sharing thread saves too
            self.status.update(kw, updated=time.time())
            _write_json(self.path / "status.json", self.status)

    def _alignment(self) -> tuple[nexus.Alignment, Path]:
        for name in ("alignment.fasta", "alignment.fa", "alignment.fas", "alignment.nex"):
            f = self.path / name
            if f.exists():
                return nexus.read(f.read_text()), f
        raise nexus.AlignmentError("No alignment file in the job.")

    def _modelfinder(self, a: nexus.Alignment, s: AnalysisSettings) -> None:
        self.save(state="modelfinder")
        # IQ-TREE gets a plain FASTA copy written by DILAS, not the user's file: its NEXUS reader
        # rejects some files MrBayes reads (for example MrBayes's own primates.nex, "gap=-;").
        # Safe names, and without the sequences left out on the Data step.
        left_out = set(s.delete_taxa)
        aln_file = self.path / "modelfinder_input.fasta"
        aln_file.write_text("".join(f">{n}\n{q}\n" for n, q in zip(a.names, a.seqs)
                                    if n not in left_out and a.renamed.get(n, n) not in left_out))
        cmd = [self.iqtree, "-s", str(aln_file), "-m", "MF", "-mset", "mrbayes",
               "--prefix", "modelfinder", "-T", "AUTO", "-redo"]
        r = subprocess.run(low_priority(cmd), cwd=self.path, capture_output=True, text=True,
                           **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
        report = self.path / "modelfinder.iqtree"
        m = re.search(r"Best-fit model according to BIC:\s*(\S+)", report.read_text()) if report.exists() else None
        if r.returncode != 0 or not m:
            raise RuntimeError(f"Choosing the best model failed (code {r.returncode}):\n" + (r.stderr or r.stdout)[-2000:])
        best = m.group(1)
        s.model = modelfinder.parse(best)
        self.save(modelfinder_model=best)

    def _rename(self, s: AnalysisSettings, a: nexus.Alignment) -> None:
        """Use MrBayes-safe taxon names in settings that name taxa."""
        back = {orig: safe for safe, orig in a.renamed.items()}
        if not back:
            return
        fix = lambda n: back.get(n, n)  # noqa: E731
        if s.outgroup:
            s.outgroup = fix(s.outgroup)
        s.delete_taxa = [fix(n) for n in s.delete_taxa]
        for k in s.constraints:
            k.taxa = [fix(n) for n in k.taxa]
        for c in s.calibrations:
            c.target = fix(c.target)

    def method(self) -> str:
        """Which engine this job asks for: "bayesian" (MrBayes) or "ml" (IQ-TREE)."""
        try:
            return str(json.loads((self.path / "settings.json").read_text()).get("method", "bayesian"))
        except (OSError, ValueError):
            return "bayesian"

    def settings(self, resume: bool) -> AnalysisSettings:
        """The settings this run uses.

        When continuing, the settings the run actually started with (settings.used.json), never
        changed ones: MrBayes cannot continue a run under different settings.
        """
        used = self.path / "settings.used.json"
        f = used if resume and used.exists() else self.path / "settings.json"
        s = AnalysisSettings.from_dict(json.loads(f.read_text()))
        s.use_gpu = self.gpu  # where it runs decides, not what the settings file says
        return s

    def prepare(self, resume: bool) -> Path:
        s = self.settings(resume)
        a, _ = self._alignment()
        self._rename(s, a)
        if a.renamed:
            _write_json(self.path / "renamed_taxa.json", a.renamed)
        if s.use_modelfinder and not s.partitions and not resume:
            self._modelfinder(a, s)
        if not resume:  # what a later continuation must use, model and taxon names included
            _write_json(self.path / "settings.used.json", s.to_dict())
        tree = (self.path / "start_tree.nwk").read_text() if s.start_tree == "user" else None
        text = nexus.to_nexus(a, s.data_type) + "\n" + build(s, run_name=RUN, start_tree_newick=tree, append=resume, alignment=a)
        f = self.path / "job.nex"
        f.write_text(text)
        return f

    def _command(self, nex: Path, s: AnalysisSettings) -> tuple[list[str], int]:
        """What to start, and how many processes it runs as."""
        n = processes_for(s.nruns * s.nchains, threads()) if self.mpi else 1
        # Once the parallel engine has failed to start in this job, or on the last try after it
        # stopped mid-run, the ordinary one-thread MrBayes is used instead.
        if n < 2 or self.status.get("mpi_problem") or int(self.status.get("auto_resumes") or 0) >= AUTO_RESUMES:
            return [self.mb, nex.name], 1
        return self.mpi.command(nex.name, n), n  # type: ignore[union-attr]

    def run(self, poll: float = 2.0) -> str:
        if self.method() == "ml":  # maximum likelihood: IQ-TREE, in its own file
            from .mljob import run_ml
            return run_ml(self, poll)
        # Interrupted mid-run (power cut, reboot, MrBayes killed) with a checkpoint: continue it.
        # Only when MrBayes really can continue, which it checks strictly; see resume_problem.
        resume, note = self.status.get("state") == "running", None
        if resume:
            try:
                s = self.settings(True)
                trim_damaged_ends(self.path, s.nruns)
                why = resume_problem(self.path, s)
            except Exception as e:
                why = f"its settings could not be read ({e})"
            if why:
                # Before throwing the work away, try to line the files up again (MrBayes's own
                # remedy for this: trim the samples, match the checkpoint to them). A long run is
                # worth days of computing, so this is always tried before starting over.
                try:
                    s = self.settings(True)
                    at = repair_previous(self.path, s)
                    repaired = at is not None and resume_problem(self.path, s) is None
                except Exception:
                    log.exception("job %s: repairing the previous output failed", self.path.name)
                    at, repaired = None, False
                if repaired:
                    note = (f"The run was interrupted and its saved results no longer lined up. "
                            f"DILAS put them back in step with each other and carried on from "
                            f"step {at:,}, so the work so far is kept.")
                    log.warning("job %s: %s (%s)", self.path.name, note, why)
                    why = None
            if why and int(self.status.get("fresh_restarts") or 0) >= MAX_FRESH_RESTARTS:
                self.save(state="failed", finished=time.time(),
                          error="The analysis could not be continued and starting it again did not help: "
                                f"{why}. Please send an error report.")
                return "failed"
            if why:
                resume = False
                kept = set_aside(self.path)
                note = (f"The earlier attempt in this folder could not be continued, because {why}. "
                        f"DILAS started the analysis again from the beginning; the earlier files are "
                        f"kept in {kept.name}.")
                log.warning("job %s: %s", self.path.name, note)
                self.status["fresh_restarts"] = int(self.status.get("fresh_restarts") or 0) + 1
        try:
            nex = self.prepare(resume)
        except Exception as e:  # shown to the user and included in an error report
            self.save(state="failed", error=str(e))
            return "failed"
        cmd, processes = self._command(nex, self.settings(True))
        self.save(state="running", resumed=bool(resume), note=note, processes=processes,
                  started=self.status.get("started") or time.time(),
                  **({"progress": asdict(progress.Progress())} if note and not resume else {}))
        state, code, p, tail = self._engine(cmd, resume, poll)
        if state == "failed" and processes > 1 and not p.generation:
            # It never got going: this may be the parallel engine (an old processor, or security
            # software that stops mpiexec), so the same commands go to the ordinary MrBayes.
            why = mrbayes_reason(tail, code)
            log.warning("job %s: MrBayes with %d processes did not start (%s); using one", self.path.name, processes, why)
            self.save(mpi_problem="\n".join([why, *tail[-10:]]), processes=1)
            if resume:  # its files are checked again first
                return self.run(poll)
            state, code, p, tail = self._engine([self.mb, nex.name], False, poll)
        return self._ended(state, code, p, tail, poll)

    def _engine(self, cmd: list[str], resume: bool, poll: float) -> tuple[str, int, progress.Progress, list[str]]:
        """Run MrBayes to its end. Returns the state it ended in, its exit code, progress and last lines."""
        out = open(self.path / "mrbayes.out", "a" if resume else "w")
        try:
            proc = subprocess.Popen(low_priority(cmd), cwd=self.path, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, errors="replace", bufsize=1, **_background())
        except OSError as e:  # the program is missing, or Windows would not start it
            out.close()
            return "failed", -1, progress.Progress(), [f"Error: {Path(cmd[0]).name} could not be started: {e}"]
        share = None
        if self.policy is not None:  # give way to the PC's own user on the GPU
            share = Courtesy(proc.pid, lambda d: self.save(**d), lambda: (self.path / "CANCEL").exists(),
                             self.policy, self.idle)
            share.start()
        p, last = progress.Progress(), 0.0
        tail: list[str] = []
        watch = _CancelWatch(proc, self.path / "CANCEL", lambda: self.save(state="stopping"))
        watch.start()
        for line in proc.stdout:  # type: ignore[union-attr]
            out.write(line)
            tail = (tail + [line.rstrip()])[-50:]
            progress.feed(p, line)
            if watch.asked.is_set():
                break
            if time.time() - last >= poll:
                self.save(progress=asdict(p))
                last = time.time()
        watch.finish()
        if share:
            share.finish()
            share.join(timeout=10)
        code = proc.wait()
        out.close()
        if (self.path / "CANCEL").exists():
            state = "cancelled"
        elif code == 0 and p.finished:
            state = "stopped_early" if p.stopped_early else "done"
        else:
            state = "failed"
        return state, code, p, tail

    def _ended(self, state: str, code: int, p: progress.Progress, tail: list[str], poll: float) -> str:
        """Record how the run ended, or carry on from the checkpoint if it stopped by itself."""
        extra = {"error": mrbayes_reason(tail, code), "log_tail": tail} if state == "failed" else {}
        tries = int(self.status.get("auto_resumes") or 0)
        if state == "failed" and not p.finished and _usable_checkpoint(self.path / f"{RUN}.ckp") and tries < AUTO_RESUMES:
            # Stopped mid-run with a checkpoint: nothing is lost, carry on from it.
            log.warning("job %s: MrBayes stopped (%s); continuing from the checkpoint (try %d of %d)",
                        self.path.name, extra["error"], tries + 1, AUTO_RESUMES)
            self.save(state="running", progress=asdict(p), gpu_share=None, auto_resumes=tries + 1,
                      last_interruption=extra["error"], log_tail=tail)
            time.sleep(RESUME_WAIT)
            if (self.path / "CANCEL").exists():
                self.save(state="cancelled", finished=time.time())
                return "cancelled"
            return self.run(poll)
        self.save(state=state, progress=asdict(p), finished=time.time(), gpu_share=None, **extra)
        return state


def continue_run(job: Path, ngen: int | None = None, stoprule: bool | None = None,
                 stopval: float | None = None) -> None:
    """Make a finished, cancelled or failed run ready to carry on from its last saved point.

    MrBayes continues a run with `mcmc append=yes`, which needs a total (ngen) larger than the
    steps already done; a stop rule that has already been met would stop it again at the next
    check, so the Results screen offers "At the new total" as well. Nothing is deleted here:
    the settings the run started with are kept, with only the new total and stopping changed,
    and the job is marked unfinished so that the service picks it up again.
    """
    used = job / "settings.used.json"
    src = used if used.exists() else job / "settings.json"
    s = AnalysisSettings.from_dict(json.loads(src.read_text()))
    st = read_status(job)
    done = int((st.get("progress") or {}).get("generation") or 0)
    if ngen is not None and ngen <= done:
        raise ValueError(f"The new total must be more than the {done:,} steps already done.")
    asked = {k: v for k, v in (("ngen", ngen), ("stoprule", stoprule), ("stopval", stopval)) if v is not None}
    for k, v in asked.items():
        setattr(s, k, v)
    _write_json(used, s.to_dict())
    first = job / "settings.json"
    if asked and first.exists():  # read instead if the run has to start again, so it needs the new total too
        _write_json(first, {**json.loads(first.read_text()), **asked})
    keep = {k: v for k, v in st.items()
            if k not in ("error", "log_tail", "note", "auto_resumes", "fresh_restarts", "finished", "mpi_problem")}
    keep["state"] = "running"
    keep["continued"] = True
    keep["progress"] = {**(st.get("progress") or {}), "finished": False, "stopped_early": False,
                        "total": generations(s)}
    _write_json(job / "status.json", keep)
    (job / "CANCEL").unlink(missing_ok=True)
    (job / "READY").touch()


def next_job(jobs: Path) -> Path | None:
    """Oldest unfinished job: an interrupted one first, then the oldest READY one."""
    cand = [j for j in jobs.iterdir() if j.is_dir() and (j / "READY").exists()
            and read_status(j).get("state") not in FINAL]
    if not cand:
        return None
    cand.sort(key=lambda j: (read_status(j).get("state") not in ("running", "modelfinder"), (j / "READY").stat().st_mtime))
    return cand[0]


def _setup_log(jobs: Path) -> Path:
    f = jobs / "server.log"
    if not any(isinstance(h, logging.handlers.RotatingFileHandler) for h in log.handlers):
        h = logging.handlers.RotatingFileHandler(f, maxBytes=2_000_000, backupCount=2)
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
    return f


def serve(jobs: Path, mb: str = "mb", iqtree: str = "iqtree2", idle: float = 5.0, once: bool = False,
          policy: Policy | None = None, reporter: AutoReporter | None = None) -> None:
    """policy=None runs MrBayes at full speed; pass a Policy to share the GPU with the PC's user.

    reporter files problems to the private reports repository automatically
    (nobody sits at the GPU computer to press a button)."""
    jobs.mkdir(parents=True, exist_ok=True)
    logfile = _setup_log(jobs)
    log.info("service started (MrBayes: %s)", mb)
    if reporter and not once:
        reporter.start(logfile)
    info = {"pid": os.getpid(), "started": time.time(), "mb": mb,
            "sharing": {"idle_minutes": policy.idle_minutes, "busy_share": policy.busy_share} if policy else None}
    while True:
        # Heartbeat, so the laptop's Connect screen can tell the service is alive.
        _write_json(jobs / "server.json", {**info, "alive": time.time()})
        j = next_job(jobs)
        if j:
            log.info("starting job %s", j.name)
            try:
                job = Job(j, mb, iqtree, policy)
                state = job.run()
            except Exception:
                log.exception("job %s crashed the runner", j.name)
                _write_json(j / "status.json", {**read_status(j), "state": "failed",
                                                "error": "DILAS's service hit an internal error."})
                state, job = "failed", None
            log.log(logging.ERROR if state == "failed" else logging.INFO, "job %s finished: %s", j.name, state)
            if state == "failed" and reporter:
                reporter.job_failed(j.name, read_status(j))
        elif once:
            return
        else:
            time.sleep(idle)
        if once and not next_job(jobs):
            return


def resummarise(job: Path, s: AnalysisSettings, mb: str = "mb") -> None:
    """Run sump and sumt again on a finished run on this computer, for example with another burn-in.

    The same steps as GpuComputer.resummarise does over SSH: reuse the run's data block and its
    taxon changes (exclude, delete, outgroup) from job.nex, then the summary commands. The MCMC
    itself is not run again."""
    if s.method == "ml":
        from .mljob import resummarise as ml_resummarise
        ml_resummarise(job, s, mb)
    if not 0.01 <= s.burninfrac <= 0.5:
        raise ValueError("Burn-in must be between 1% and 50%.")
    t = f"sumt filename={RUN} burninfrac={s.burninfrac} contype={s.contype} conformat={s.conformat}"
    if s.calctreeprobs:
        t += " calctreeprobs=yes"
    text = (job / "job.nex").read_text()
    lines = text.splitlines()
    cut = next((i for i, x in enumerate(lines) if x.startswith("begin mrbayes;")), len(lines))
    keep = [x for x in lines[cut:] if re.match(r"^  (exclude|delete|outgroup) ", x)]
    out = "\n".join(lines[:cut] + ["begin mrbayes;", *keep, "end;",
                                   "begin mrbayes;", "  set autoclose=yes nowarnings=yes;",
                                   f"  sump filename={RUN} burninfrac={s.burninfrac};", f"  {t};", "end;", ""])
    (job / "resummarise.nex").write_text(out)
    with open(job / "resummarise.out", "w") as f:
        r = subprocess.run([mb, "resummarise.nex"], cwd=job, stdout=f, stderr=subprocess.STDOUT,
                           **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
    if r.returncode != 0:
        tail = (job / "resummarise.out").read_text(errors="replace").splitlines()[-5:]
        raise RuntimeError("Summarising again failed: " + " ".join(tail)[-500:])


def run_here(job: Path, mb: str, iqtree: str, mpi: Mpi | None = None) -> str:
    """One run on this computer, without the GPU (the laptop's default)."""
    return Job(job, mb, iqtree, policy=None, gpu=False, mpi=mpi).run()
