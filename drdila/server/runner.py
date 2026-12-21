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

from .. import modelfinder, nexus, progress
from ..reports import AutoReporter
from .courtesy import Courtesy, Policy, idle_seconds
from ..mrbayes_block import build
from ..settings import AnalysisSettings

log = logging.getLogger("drdila.server")
RUN = "drdila"  # MrBayes output file base name inside each job folder
FINAL = {"done", "stopped_early", "cancelled", "failed"}
# If MrBayes itself stops in the middle of a run (killed, crashed, GPU error) and a checkpoint
# exists, the run is continued from the checkpoint this many times before it counts as failed.
AUTO_RESUMES = 3
RESUME_WAIT = 30.0  # seconds before trying again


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


def low_priority(cmd: list[str]) -> list[str]:
    """Run a command at the lowest CPU and disk priority, where the tools exist."""
    if os.name == "nt":  # on Windows, _background() lowers the priority instead
        return cmd
    if shutil.which("nice"):
        cmd = ["nice", "-n", "19", *cmd]
    if shutil.which("ionice"):
        cmd = ["ionice", "-c", "3", *cmd]
    return cmd


def mrbayes_reason(tail: list[str], code: int) -> str:
    """MrBayes's own words for why it stopped, for the Running screen."""
    lines = [l.strip() for l in tail]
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


def _stop(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        proc.terminate()
    else:
        os.killpg(proc.pid, signal.SIGTERM)


def read_status(job: Path) -> dict:
    try:
        return json.loads((job / "status.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


class Job:
    def __init__(self, path: Path, mb: str = "mb", iqtree: str = "iqtree2",
                 policy: Policy | None = None, idle=idle_seconds, gpu: bool = True):
        """gpu=True on the GPU computer (BEAGLE on the GPU); False for a run on this computer (CPU)."""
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

    def prepare(self, resume: bool) -> Path:
        s = AnalysisSettings.from_dict(json.loads((self.path / "settings.json").read_text()))
        s.use_gpu = self.gpu  # where it runs decides, not what the settings file says
        a, _ = self._alignment()
        self._rename(s, a)
        if a.renamed:
            _write_json(self.path / "renamed_taxa.json", a.renamed)
        if s.use_modelfinder and not s.partitions and not resume:
            self._modelfinder(a, s)
            _write_json(self.path / "settings.used.json", s.to_dict())
        elif resume and (self.path / "settings.used.json").exists():
            s = AnalysisSettings.from_dict(json.loads((self.path / "settings.used.json").read_text()))
            s.use_gpu = self.gpu
        tree = (self.path / "start_tree.nwk").read_text() if s.start_tree == "user" else None
        text = nexus.to_nexus(a, s.data_type) + "\n" + build(s, run_name=RUN, start_tree_newick=tree, append=resume, alignment=a)
        f = self.path / "job.nex"
        f.write_text(text)
        return f

    def run(self, poll: float = 2.0) -> str:
        # Interrupted mid-run (power cut, reboot) with a checkpoint: continue it.
        resume = self.status.get("state") == "running" and _usable_checkpoint(self.path / f"{RUN}.ckp")
        try:
            nex = self.prepare(resume)
        except Exception as e:  # shown to the user and included in an error report
            self.save(state="failed", error=str(e))
            return "failed"
        self.save(state="running", resumed=bool(resume), started=self.status.get("started") or time.time())
        out = open(self.path / "mrbayes.out", "a" if resume else "w")
        proc = subprocess.Popen(low_priority([self.mb, nex.name]), cwd=self.path, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1, **_background())
        share = None
        if self.policy is not None:  # give way to the PC's own user on the GPU
            share = Courtesy(proc.pid, lambda d: self.save(**d), lambda: (self.path / "CANCEL").exists(),
                             self.policy, self.idle)
            share.start()
        p, last = progress.Progress(), 0.0
        tail: list[str] = []
        for line in proc.stdout:  # type: ignore[union-attr]
            out.write(line)
            tail = (tail + [line.rstrip()])[-50:]
            progress.feed(p, line)
            if (self.path / "CANCEL").exists():
                _stop(proc)
                break
            if time.time() - last >= poll:
                self.save(progress=asdict(p))
                last = time.time()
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


def run_here(job: Path, mb: str, iqtree: str) -> str:
    """One run on this computer, without the GPU (the laptop's default)."""
    return Job(job, mb, iqtree, policy=None, gpu=False).run()
