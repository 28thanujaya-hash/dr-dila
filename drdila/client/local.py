"""Runs on this computer: the default when "Connect GPU" is off.

Has the same methods as GpuComputer (connection.py), so the app treats both
alike. Each run is a job folder under ~/.drdila/runs, laid out exactly as on the
GPU computer, and is carried out by drdila.server.runner in a separate
background process, so it keeps going when the app is closed. MrBayes here uses
the processor only (no BEAGLE, no GPU): an MPI build that shares the chains out
over the processor's threads (server/parallel.py), with MrBayes's own Windows
build, which uses one thread, for summaries and wherever MPI can't start.
If the computer is shut down mid-run, the run continues from its MrBayes
checkpoint the next time DILAS is opened.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .. import __version__, names, nexus
from ..server.parallel import Mpi
from ..settings import AnalysisSettings
from ..validate import blocking, check
from .connection import MISSING, RESULT_GLOBS, NotReady, new_job_id

RUNS = Path.home() / ".drdila" / "runs"
# The raw samples and the checkpoint: large, and already in the job folder on this computer.
SAMPLES = re.compile(r"\.(ckp|ckp~|mcmc|dpinfo)$|\.run\d+\.[pt]$|\.[pt]$")


def _samples(name: str) -> bool:
    return bool(SAMPLES.search(name))

ACTIVE = {"queued", "modelfinder", "running", "stopping"}


def tool(name: str, env: str) -> str:
    """MrBayes or IQ-TREE: next to the installed app, or set by an environment variable, or on PATH."""
    if os.environ.get(env):
        return os.environ[env]
    if getattr(sys, "frozen", False):  # the installed Windows app keeps them in its tools folder
        exe = Path(sys.executable).parent / "tools" / f"{name}.exe"
        if exe.exists():
            return str(exe)
    return shutil.which(name) or name


def mpi_engine() -> Mpi | None:
    """MrBayes built with MPI and the program that starts it, or None if this copy has neither.

    The installed app keeps both in tools/mpi; DRDILA_MB_MPI and DRDILA_MPIEXEC name others."""
    mb, mpiexec = os.environ.get("DRDILA_MB_MPI"), os.environ.get("DRDILA_MPIEXEC")
    if not (mb and mpiexec) and getattr(sys, "frozen", False):
        d = Path(sys.executable).parent / "tools" / "mpi"
        mb, mpiexec = str(d / "mb-mpi.exe"), str(d / "mpiexec.exe")
    if mb and mpiexec and Path(mb).exists() and Path(mpiexec).exists():
        return Mpi(mb, mpiexec)
    return None


def runner_command(job: Path) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--run-job", str(job)]
    return [sys.executable, "-m", "drdila.server.runjob", str(job)]


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32  # type: ignore[attr-defined]
        h = k.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not h:
            return False
        try:
            return k.WaitForSingleObject(h, 0) == 0x102  # WAIT_TIMEOUT: still running
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class LocalComputer:
    """This computer. Always reachable."""

    where = "this computer"

    def __init__(self, runs: Path = RUNS, launch=None):
        self.runs = runs
        self.launch = launch or self._launch

    def _job(self, job_id: str) -> Path:
        return self.runs / job_id

    def _launch(self, job: Path) -> int:
        kw: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
        if os.name == "nt":  # its own process, no window, not closed with the app
            kw["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        else:
            kw["start_new_session"] = True
        return subprocess.Popen(runner_command(job), **kw).pid

    def _start(self, job: Path) -> None:
        (job / "runner.pid").write_text(str(self.launch(job)))

    def reachable(self) -> bool:
        return True

    def submit(self, alignment: Path, settings: AnalysisSettings, start_tree: str | None = None) -> str:
        if blocking(check(settings)):
            raise NotReady("Fix the problems marked 'Must fix' on the Review step first.")
        if settings.start_tree == "user" and not start_tree:
            raise NotReady("A start tree was chosen but none was given.")
        name, content = nexus.job_file(alignment)
        job_id = new_job_id()
        d = self._job(job_id)
        d.mkdir(parents=True)
        (d / name).write_bytes(content)
        (d / "settings.json").write_text(json.dumps(settings.to_dict(), indent=1))
        (d / "job.json").write_text(json.dumps({"name": alignment.name, "submitted": time.time(),
                                                "app_version": __version__, "where": "this computer"}))
        if start_tree:
            (d / "start_tree.nwk").write_text(start_tree)
        (d / "READY").touch()
        self._start(d)
        return job_id

    def status(self, job_id: str) -> dict:
        d = self._job(job_id)
        if not d.is_dir():
            return {"state": MISSING}
        try:
            st = json.loads((d / "status.json").read_text())
        except (FileNotFoundError, ValueError):
            st = {"state": "queued"}
        if st.get("state") in ACTIVE and not (d / "CANCEL").exists():
            try:
                pid = int((d / "runner.pid").read_text())
            except (FileNotFoundError, ValueError):
                pid = 0
            if not _alive(pid):  # the computer was shut down mid-run: continue from the checkpoint
                self._start(d)
        return names.shown(st)

    def cancel(self, job_id: str) -> None:
        (self._job(job_id) / "CANCEL").touch()

    def fetch_results(self, job_id: str, dest: Path) -> list[Path]:
        """Copy the run's results into her results folder.

        The samples themselves (.p, .t, the checkpoint) stay in the job folder on this computer
        and are not copied: they can be hundreds of megabytes, Continue and Re-summarise read them
        where they are, and a second copy helps nobody. A run on the GPU computer is different —
        there the copy is the only one on this laptop — so that path copies everything.
        """
        dest.mkdir(parents=True, exist_ok=True)
        out = []
        for pattern in RESULT_GLOBS:
            for f in sorted(self._job(job_id).glob(pattern)):
                if f.is_file() and not _samples(f.name):
                    to = names.result_path(dest, f.name)
                    shutil.copy2(f, to)
                    names.relabel(to)
                    out.append(to)
        return out

    def continue_run(self, job_id: str, ngen: int | None = None, stoprule: bool | None = None,
                     stopval: float | None = None) -> None:
        """Carry on with a run that has ended, from its last saved point."""
        from ..server.runner import continue_run
        d = self._job(job_id)
        continue_run(d, ngen, stoprule, stopval)
        self._start(d)

    def resummarise(self, job_id: str, s: AnalysisSettings) -> None:
        from ..server.runner import resummarise
        resummarise(self._job(job_id), s, tool("mb", "DRDILA_MB"))

    def error_report(self, job_id: str) -> str:
        """Text for the "Send error report" button. Never includes sequences."""
        st = self.status(job_id)
        lines = [f"DILAS {__version__} on {platform.system()} {platform.release()}, run on this computer",
                 f"Job {job_id}: state {st.get('state')}",
                 f"Error: {st.get('error', 'none recorded')}",
                 f"MrBayes processes: {st.get('processes', 'not recorded')}"]
        if st.get("mpi_problem"):
            lines.append(f"Parallel MrBayes did not start: {st['mpi_problem']}")
        lines += ["", "Last log lines:"]
        lines += st.get("log_tail", [])
        return "\n".join(lines)
