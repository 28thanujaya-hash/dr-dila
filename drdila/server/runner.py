"""The run service on the home GPU computer.

Jobs are folders under one jobs directory. The laptop copies a job in over SSH:

    <jobs>/<job id>/
        alignment.fasta or alignment.nex   the sequences
        settings.json                      AnalysisSettings.to_dict()
        start_tree.nwk                     optional, for a user start tree
        READY                              written last: the job is complete and can start

The service runs one job at a time (there is one GPU) and writes
`status.json` while it runs. The laptop reads it for the Running screen.
Creating `CANCEL` in a job folder stops that job. If the computer is switched
off mid-run, the job is continued from its MrBayes checkpoint at the next start.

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


def _write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    os.replace(tmp, path)  # readers never see half a file


def low_priority(cmd: list[str]) -> list[str]:
    """Run a command at the lowest CPU and disk priority, where the tools exist."""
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
        return "MrBayes stopped: " + why
    return f"MrBayes stopped unexpectedly (exit code {code}). The error report has its last lines."


def read_status(job: Path) -> dict:
    try:
        return json.loads((job / "status.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


class Job:
    def __init__(self, path: Path, mb: str = "mb", iqtree: str = "iqtree2",
                 policy: Policy | None = None, idle=idle_seconds):
        self.path, self.mb, self.iqtree = path, mb, iqtree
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

    def _modelfinder(self, aln_file: Path, s: AnalysisSettings) -> None:
        self.save(state="modelfinder")
        cmd = [self.iqtree, "-s", str(aln_file), "-m", "MF", "-mset", "mrbayes",
               "--prefix", "modelfinder", "-T", "AUTO", "-redo"]
        r = subprocess.run(low_priority(cmd), cwd=self.path, capture_output=True, text=True)
        report = self.path / "modelfinder.iqtree"
        m = re.search(r"Best-fit model according to BIC:\s*(\S+)", report.read_text()) if report.exists() else None
        if r.returncode != 0 or not m:
            raise RuntimeError("ModelFinder failed:\n" + (r.stderr or r.stdout)[-2000:])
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
        a, aln_file = self._alignment()
        self._rename(s, a)
        if a.renamed:
            _write_json(self.path / "renamed_taxa.json", a.renamed)
        if s.use_modelfinder and not s.partitions and not resume:
            self._modelfinder(aln_file, s)
            _write_json(self.path / "settings.used.json", s.to_dict())
        elif resume and (self.path / "settings.used.json").exists():
            s = AnalysisSettings.from_dict(json.loads((self.path / "settings.used.json").read_text()))
        tree = (self.path / "start_tree.nwk").read_text() if s.start_tree == "user" else None
        text = nexus.to_nexus(a, s.data_type) + "\n" + build(s, run_name=RUN, start_tree_newick=tree, append=resume, alignment=a)
        f = self.path / "job.nex"
        f.write_text(text)
        return f

    def run(self, poll: float = 2.0) -> str:
        # Interrupted mid-run (power cut, reboot) with a checkpoint: continue it.
        resume = self.status.get("state") == "running" and (self.path / f"{RUN}.ckp").exists()
        try:
            nex = self.prepare(resume)
        except Exception as e:  # shown to the user and included in an error report
            self.save(state="failed", error=str(e))
            return "failed"
        self.save(state="running", resumed=bool(resume), started=self.status.get("started") or time.time())
        out = open(self.path / "mrbayes.out", "a" if resume else "w")
        proc = subprocess.Popen(low_priority([self.mb, nex.name]), cwd=self.path, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1, start_new_session=True)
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
                os.killpg(proc.pid, signal.SIGTERM)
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
                                                "error": "Dr. Dila's service hit an internal error."})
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
