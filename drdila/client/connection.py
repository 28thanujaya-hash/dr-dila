"""Send jobs to the GPU computer and follow them (when Connect GPU is on).

The laptop reaches the GPU computer over Tailscale with plain `ssh` and `scp`
(built into Windows 10/11, macOS and Linux), so no passwords are stored here:
Tailscale SSH handles sign-in. See docs/gpu-pc-setup.md, step 8.
"""

from __future__ import annotations

import json
import platform
import re
import secrets
import shlex
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from .. import __version__, names, nexus
from ..settings import AnalysisSettings
from ..validate import blocking, check

UNREACHABLE = ("The GPU computer can't be reached. Check that it is switched on, or turn off Connect GPU "
               "to run on this computer.")
MISSING = "missing"  # the state of a run whose folder is no longer on its computer
CONFIG = Path.home() / ".drdila" / "config.json"
RESULT_GLOBS = ("drdila*", "mrbayes.out", "iqtree.out", "status.json", "settings.json", "settings.used.json",
                "renamed_taxa.json", "job.nex", "modelfinder.iqtree")


def no_window() -> dict:
    """On Windows, run ssh/scp without flashing a black console window."""
    return {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # CREATE_NO_WINDOW


def _ssh_opts(c: "Config") -> list[str]:
    # accept-new: trust the GPU computer the first time it is seen (inside the private
    # Tailscale network), and refuse if its identity ever changes afterwards.
    return ["-o", "BatchMode=yes", "-o", f"ConnectTimeout={c.timeout}", "-o", "StrictHostKeyChecking=accept-new"]


class Unreachable(ConnectionError):
    def __init__(self) -> None:
        super().__init__(UNREACHABLE)


class NotReady(ValueError):
    """The settings have a "Must fix" problem."""


@dataclass
class Config:
    host: str = "gpu-pc"  # Tailscale machine name of the GPU computer
    user: str = "drdila"  # Linux user on the GPU computer (made by its installer)
    jobs_dir: str = "drdila-jobs"  # relative to that user's home folder
    ssh: str = "ssh"
    scp: str = "scp"
    mb: str = "mb"  # MrBayes on the GPU computer, for re-summarising results
    timeout: int = 8  # seconds before deciding the computer is off
    use_gpu: bool = False  # the "Connect GPU" switch: off runs on this computer

    @classmethod
    def load(cls, path: Path = CONFIG) -> "Config":
        try:
            known = cls.__dataclass_fields__
            return cls(**{k: v for k, v in json.loads(path.read_text()).items() if k in known})
        except (FileNotFoundError, ValueError):
            return cls()

    @staticmethod
    def exists(path: Path = CONFIG) -> bool:
        return path.exists()

    def save(self, path: Path = CONFIG) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=1))

    @property
    def target(self) -> str:
        return f"{self.user}@{self.host}" if self.user else self.host


def new_job_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)


class GpuComputer:
    def __init__(self, cfg: Config | None = None):
        self.cfg = cfg or Config.load()

    # ---- low level ----
    def _ssh(self, remote_cmd: str, check_ok: bool = True) -> subprocess.CompletedProcess:
        c = self.cfg
        args = [c.ssh, *_ssh_opts(c), c.target, remote_cmd]
        try:
            r = subprocess.run(args, capture_output=True, text=True, timeout=c.timeout + 30, **no_window())
        except subprocess.TimeoutExpired:
            raise Unreachable() from None
        if r.returncode == 255:  # ssh's own code for "could not connect"
            raise Unreachable()
        if check_ok and r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or f"command failed: {remote_cmd}")
        return r

    def _scp(self, *args: str) -> None:
        c = self.cfg
        r = subprocess.run([c.scp, *_ssh_opts(c), "-q", *args], capture_output=True, text=True, **no_window())
        if r.returncode != 0:
            if "Could not resolve" in r.stderr or "timed out" in r.stderr or "Connection refused" in r.stderr:
                raise Unreachable()
            raise RuntimeError(r.stderr.strip() or "copy failed")

    def _job(self, job_id: str) -> str:
        return f"{self.cfg.jobs_dir}/{job_id}"

    # ---- what the screens use ----
    def reachable(self) -> bool:
        try:
            self._ssh("true")
            return True
        except (Unreachable, RuntimeError):
            return False

    def needs_update(self, commit: str) -> bool:
        """True when the GPU computer's code lacks this commit and it is free to update.

        It follows the main branch, so it can be ahead of the last published build; that is not
        out of date. While a run is going its updater refuses, so there is nothing to offer yet.
        This only reads; it changes nothing on the GPU computer.
        """
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            return False
        jobs = shlex.quote(self.cfg.jobs_dir)
        r = self._ssh(
            f"if grep -qsE '\"state\": *\"(running|modelfinder|queued)\"' {jobs}/*/status.json; then echo BUSY; "
            f"elif [ \"$(cat /opt/drdila/VERSION 2>/dev/null)\" = {commit} ] || "
            f"git -c safe.directory=/opt/drdila/src -C /opt/drdila/src merge-base --is-ancestor {commit} HEAD "
            "2>/dev/null; then echo CURRENT; else echo OLD; fi", check_ok=False)
        return r.stdout.strip() == "OLD"

    def update(self) -> str:
        """Bring the GPU computer to the newest DILAS. It refuses while a run is going."""
        r = self._ssh("sudo -n /opt/drdila/update.sh", check_ok=False)
        if r.returncode != 0:
            raise RuntimeError((r.stdout + r.stderr).strip().splitlines()[-1] if (r.stdout + r.stderr).strip()
                               else "The GPU computer couldn't update.")
        return r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "Updated."

    def server_info(self) -> dict:
        """The service's heartbeat file; empty if the service has never run."""
        r = self._ssh(f"cat {shlex.quote(self.cfg.jobs_dir)}/server.json 2>/dev/null || true")
        try:
            return json.loads(r.stdout) if r.stdout.strip() else {}
        except ValueError:
            return {}

    def submit(self, alignment: Path, settings: AnalysisSettings, start_tree: str | None = None) -> str:
        """Copy a job to the GPU computer and queue it. Returns the job id."""
        if settings.is_ml:
            # IQ-TREE has no GPU version, so maximum likelihood always runs on this computer.
            raise NotReady("Maximum likelihood runs on this computer's processor, so it can't be sent to the "
                           "GPU computer. Turn Connect GPU off, or choose the Bayesian method.")
        if blocking(check(settings)):
            raise NotReady("Fix the problems marked 'Must fix' on the Review step first.")
        if settings.start_tree == "user" and not start_tree:
            raise NotReady("A start tree was chosen but none was given.")
        job_id = new_job_id()
        name, content = nexus.job_file(alignment)
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / f"{job_id}.partial"
            d.mkdir()
            (d / name).write_bytes(content)
            (d / "settings.json").write_text(json.dumps(settings.to_dict(), indent=1))
            (d / "job.json").write_text(json.dumps({"name": alignment.name, "submitted": time.time(),
                                                    "app_version": __version__}))
            if start_tree:
                (d / "start_tree.nwk").write_text(start_tree)
            self._ssh(f"mkdir -p {shlex.quote(self.cfg.jobs_dir)}")
            self._scp("-r", str(d), f"{self.cfg.target}:{self.cfg.jobs_dir}/")
        j = shlex.quote(self._job(job_id))
        # Rename then mark READY, so the service never sees a half-copied job.
        self._ssh(f"mv {j}.partial {j} && touch {j}/READY")
        return job_id

    def status(self, job_id: str) -> dict:
        j = shlex.quote(self._job(job_id))
        r = self._ssh(f"cat {j}/status.json 2>/dev/null || [ -d {j} ] || echo {MISSING}", check_ok=False)
        if r.stdout.strip() == MISSING:
            return {"state": MISSING}
        if r.returncode != 0 or not r.stdout.strip():
            return {"state": "queued"}
        return names.shown(json.loads(r.stdout))

    def cancel(self, job_id: str) -> None:
        self._ssh(f"touch {shlex.quote(self._job(job_id))}/CANCEL")

    def fetch_results(self, job_id: str, dest: Path) -> list[Path]:
        dest.mkdir(parents=True, exist_ok=True)
        j = self._job(job_id)
        listing = self._ssh(f"cd {shlex.quote(j)} && ls -1 {' '.join(RESULT_GLOBS)} 2>/dev/null", check_ok=False)
        out = []
        for n in listing.stdout.split():
            f = names.result_path(dest, n)
            self._scp(f"{self.cfg.target}:{j}/{n}", str(f))
            names.relabel(f)
            out.append(f)
        return out

    def continue_run(self, job_id: str, ngen: int | None = None, stoprule: bool | None = None,
                     stopval: float | None = None) -> None:
        """Carry on with a run that has ended, from its last saved point, on the GPU computer.

        The small files that say what the run is doing are brought here, changed with the
        same code the GPU computer itself uses, and put back. The run's results are not touched.
        """
        from ..server.runner import continue_run
        j = self._job(job_id)
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for name in ("settings.used.json", "settings.json", "status.json"):
                r = self._ssh(f"cat {shlex.quote(j)}/{name} 2>/dev/null || true")
                if r.stdout.strip():
                    (d / name).write_text(r.stdout)
            if not (d / "settings.used.json").exists() and not (d / "settings.json").exists():
                raise RuntimeError("This run's settings are no longer on the GPU computer, so it can't be continued.")
            continue_run(d, ngen, stoprule, stopval)
            for name in ("settings.used.json", "settings.json", "status.json"):
                if (d / name).exists():
                    self._scp(str(d / name), f"{self.cfg.target}:{j}/{name}")
        self._ssh(f"cd {shlex.quote(j)} && rm -f CANCEL && touch READY")

    def resummarise(self, job_id: str, s: AnalysisSettings) -> None:
        """Run sump and sumt again on finished results, for example with another burn-in."""
        if not 0.01 <= s.burninfrac <= 0.5:
            raise NotReady("Burn-in must be between 1% and 50%.")
        t = f"sumt filename=drdila burninfrac={s.burninfrac} contype={s.contype} conformat={s.conformat}"
        if s.calctreeprobs:
            t += " calctreeprobs=yes"
        block = ("begin mrbayes;\n  set autoclose=yes nowarnings=yes;\n"
                 f"  sump filename=drdila burninfrac={s.burninfrac};\n  {t};\nend;\n")
        j = shlex.quote(self._job(job_id))
        # sumt needs the data matrix: reuse the run's data block, its taxon changes (exclude/delete/outgroup)
        # from job.nex, and then the summary commands. The MCMC itself is not run again.
        prep = ("sed '/^begin mrbayes;/,$d' job.nex > resummarise.nex && "
                "printf 'begin mrbayes;\\n' >> resummarise.nex && "
                "{ grep -E '^  (exclude|delete|outgroup) ' job.nex >> resummarise.nex || true; } && "
                "printf 'end;\\n' >> resummarise.nex && "
                f"printf %s {shlex.quote(block)} >> resummarise.nex")
        r = self._ssh(f"cd {j} && {prep} && {shlex.quote(self.cfg.mb)} resummarise.nex > resummarise.out 2>&1; "
                      "echo EXIT=$?; tail -5 resummarise.out", check_ok=False)
        if "EXIT=0" not in r.stdout:
            raise RuntimeError("Summarising again failed: " + r.stdout.split("EXIT=", 1)[-1].strip()[-500:])

    def error_report(self, job_id: str) -> str:
        """Text for the manual "Send error report" button. Never includes sequences."""
        st = self.status(job_id)
        lines = [f"DILAS {__version__} on {platform.system()} {platform.release()}",
                 f"Job {job_id}: state {st.get('state')}",
                 f"Error: {st.get('error', 'none recorded')}", "", "Last log lines:"]
        lines += st.get("log_tail", [])
        return "\n".join(lines)
