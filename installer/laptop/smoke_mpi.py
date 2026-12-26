"""CI check on Windows: MrBayes on several processor threads, with the programs the installer ships.

    python installer/laptop/smoke_mpi.py <Dilas.exe> <alignment>

Starts runs through the built Dilas.exe the way the app does, in a folder with a space and an accent
in its name, and checks what a laptop's owner would notice: that the run is faster than the ordinary
engine, runs below normal priority, opens no window and no network port, leaves nothing running after
Cancel, and carries on afterwards. Needs psutil. Exits non-zero, with the reason, if anything fails.
"""
import ctypes
import json
import sys
import tempfile
import time
from pathlib import Path

import psutil

from drdila.client import local as L
from drdila.server.parallel import threads
from drdila.settings import AnalysisSettings

ENGINES = {"mb-mpi.exe", "mpiexec.exe", "smpd.exe"}


def check(ok: bool, what: str) -> None:
    print("ok  " if ok else "FAIL", what, flush=True)
    if not ok:
        sys.exit(1)


def engines() -> list[psutil.Process]:
    return [p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() in ENGINES]


def windows() -> set[int]:
    """Every window that can be seen."""
    found: set[int] = set()
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    user32 = ctypes.windll.user32
    user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    user32.EnumWindows(proto(lambda h, _: (user32.IsWindowVisible(h) and found.add(h), True)[1]), None)
    return found


def wait(pc: L.LocalComputer, job: str, until, seconds: float) -> dict:
    end = time.time() + seconds
    while True:
        st = pc.status(job)
        failed = st.get("state") == "failed"
        if until(st) and not failed:
            return st
        if time.time() > end or failed:
            print(json.dumps(st, indent=1))
            out = pc._job(job) / "mrbayes.out"
            print(out.read_text(errors="replace")[-3000:] if out.exists() else "no mrbayes.out")
            check(False, "the run failed" if failed else "the run did not get there in time")
        time.sleep(0.5)


def main() -> None:
    exe, aln = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    L.runner_command = lambda job: [str(exe), "--run-job", str(job)]  # the installed app's own runner
    pc = L.LocalComputer(Path(tempfile.mkdtemp()) / "Dilakshini é runs")
    settings = dict(samplefreq=100, printfreq=1000, diagnfreq=10_000, checkfreq=1000, stoprule=False,
                    use_modelfinder=False, seed=1, swapseed=1)
    ended = lambda st: st["state"] == "done"  # noqa: E731  (wait() reports a failed run itself)
    before = windows()

    job = pc.submit(aln, AnalysisSettings(ngen=100_000, **settings))
    st = wait(pc, job, ended, 300)
    check(st["state"] == "done", "a parallel run finishes")
    check(not st.get("mpi_problem"), f"the parallel engine started {st.get('mpi_problem') or ''}")
    check(st["processes"] == min(8, threads()) > 1, f"it used {st['processes']} of {threads()} threads")
    check(bool(list(pc._job(job).glob("*.con.tre"))), "it made a tree")
    parallel = st["finished"] - st["started"]

    # The same run with the ordinary engine, by taking the parallel one away for a moment.
    mpi = exe.parent / "tools" / "mpi"
    away = mpi.with_name("mpi-away")
    mpi.rename(away)
    try:
        one = pc.submit(aln, AnalysisSettings(ngen=100_000, **settings))
        st = wait(pc, one, ended, 600)
    finally:
        away.rename(mpi)
    check(st["state"] == "done" and st["processes"] == 1, "the ordinary engine still works by itself")
    single = st["finished"] - st["started"]
    print(f"     one thread {single:.1f} s, parallel {parallel:.1f} s: {single / parallel:.2f} times faster")
    check(parallel < single, "the parallel run is faster")

    job = pc.submit(aln, AnalysisSettings(ngen=50_000_000, **settings))
    wait(pc, job, lambda st: (pc._job(job) / "drdila.ckp").exists(), 120)
    running = [p for p in engines() if p.name().lower() == "mb-mpi.exe"]
    check(len(running) == min(8, threads()), f"{len(running)} MrBayes processes are running")
    check(all(p.nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS for p in running), "all at below normal priority")
    ports = [c for p in engines() for c in p.net_connections() if c.status == psutil.CONN_LISTEN]
    print("     listening:", ports)
    check(all(c.laddr.ip in ("127.0.0.1", "::1") for c in ports), "no port open to the network (no firewall question)")
    check(not windows() - before, "no window appeared")

    pc.cancel(job)
    t = time.time()
    wait(pc, job, lambda st: st["state"] == "cancelled", 40)
    print(f"     cancelled after {time.time() - t:.1f} s")
    time.sleep(2)
    check(not engines(), "nothing is left running after Cancel")

    done = pc.status(job)["progress"]["generation"]
    pc.continue_run(job, ngen=(done // 1000 + 30) * 1000)
    st = wait(pc, job, ended, 300)
    check(st["state"] == "done" and st["resumed"] and not list(pc._job(job).glob("previous-attempt-*")),
          "Continue carries on from where it stopped")
    check(st["processes"] > 1 and not st.get("mpi_problem"), "in parallel")


if __name__ == "__main__":
    main()
