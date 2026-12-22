"""Put an earlier attempt back and carry on with it.

    python -m drdila.server.recover <job folder>

When DILAS cannot continue an interrupted run it moves that run's files into `previous-attempt-N`
and starts the analysis again (see runner.resume_problem). If the earlier attempt was in fact
worth keeping -- days of sampling, say -- this undoes that decision: that previous attempt is
put back, whatever the restarted run has written is set aside in its place, and the job is
marked unfinished again, so the service picks it up and continues from the checkpoint.

Stop the run service first, so nothing is writing to the folder:

    systemctl stop drdila-server
    /opt/drdila/venv/bin/python -m drdila.server.recover /home/drdila/drdila-jobs/<job>
    systemctl start drdila-server

A job can be restarted more than once, so the attempt that got furthest is the one put back, not
the newest. Name another with a second argument. Nothing is deleted: the restarted run's files
are kept in `restarted-N` beside the job.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import time
from pathlib import Path

from .. import progress
from .runner import RUN, _ckp_generation, read_status

OWN = re.compile(rf"^(?:{re.escape(RUN)}\.|mrbayes\.out$|job\.nex$|resummarise\.)")


def _attempts(job: Path, prefix: str) -> list[Path]:
    return sorted((d for d in job.iterdir() if d.is_dir() and d.name.startswith(prefix + "-")),
                  key=lambda d: int(d.name.rsplit("-", 1)[-1]) if d.name.rsplit("-", 1)[-1].isdigit() else 0)


def _reached(attempt: Path) -> int:
    """How far that attempt had got, by its checkpoint."""
    return _ckp_generation(attempt / f"{RUN}.ckp") or 0


def best_attempt(job: Path) -> Path | None:
    """The previous attempt worth putting back: the one that got furthest, not the newest.

    A job can be restarted more than once, so previous-attempt-2 may hold a few minutes of a
    restarted run while previous-attempt-1 holds days of the real one.
    """
    attempts = [d for d in _attempts(job, "previous-attempt") if (d / f"{RUN}.ckp").exists()]
    return max(attempts, key=_reached) if attempts else None


def _free_name(job: Path, prefix: str) -> Path:
    n = 1
    while (job / f"{prefix}-{n}").exists():
        n += 1
    return job / f"{prefix}-{n}"


def recover(job: Path, which: Path | None = None) -> str:
    """Restore a previous attempt into `job` and mark the job unfinished.

    By default the attempt that got furthest; pass `which` to name one."""
    if not job.is_dir():
        raise SystemExit(f"No such job folder: {job}")
    if not _attempts(job, "previous-attempt"):
        raise SystemExit(f"{job.name} has no previous-attempt folder to put back.")
    keep = which or best_attempt(job)
    if keep is None:
        raise SystemExit(f"No previous attempt of {job.name} has a checkpoint to carry on from.")
    if not keep.is_dir() or not (keep / f"{RUN}.ckp").exists():
        raise SystemExit(f"{keep} is not a previous attempt with a checkpoint.")

    reached = _reached(keep)
    aside = _free_name(job, "restarted")  # what the restarted run wrote, kept not deleted
    aside.mkdir()
    for f in sorted(job.iterdir()):
        if f.is_file() and OWN.match(f.name):
            shutil.move(str(f), str(aside / f.name))
    for f in sorted(keep.iterdir()):
        if f.is_file():
            shutil.move(str(f), str(job / f.name))
    keep.rmdir()

    out = job / "mrbayes.out"
    p = progress.parse_text(out.read_text(errors="replace")) if out.exists() else progress.Progress()
    st = {k: v for k, v in read_status(job).items()
          if k not in ("error", "log_tail", "note", "auto_resumes", "fresh_restarts", "finished")}
    st.update(state="running", updated=time.time(),
              progress={**vars(p), "finished": False, "stopped_early": False})
    (job / "status.json").write_text(json.dumps(st, indent=1))
    return (f"{keep.name} is back in {job.name} (the restarted run is kept in {aside.name}).\n"
            f"Its checkpoint is at step {reached:,}, its last reported step {p.generation:,}. The service will carry on from the "
            f"checkpoint when it next looks, within a few seconds of being started.")


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    if not 1 <= len(args) <= 2:
        sys.exit("usage: python -m drdila.server.recover <job folder> [previous-attempt-N]")
    job = Path(args[0]).expanduser()
    which = (job / args[1]) if len(args) == 2 and "/" not in args[1] else Path(args[1]).expanduser() if len(args) == 2 else None
    print(recover(job, which))


if __name__ == "__main__":
    main()
