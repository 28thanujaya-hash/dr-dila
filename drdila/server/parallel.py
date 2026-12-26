"""MrBayes on several processor threads at once, with MPI, for runs on this computer.

The ordinary MrBayes uses one processor thread: all the chains of a run take turns on it. The MPI
build of the same MrBayes shares the chains out between several processes, so they are calculated
at the same time. A chain can't be split, so there are never more processes than chains.

The analysis is the same one, and the files are the same: a run can be continued by either build,
with any number of processes. A run repeated with the same seed gives the same samples only when it
uses the same number of processes, because each process has its own random numbers.

On Windows the installer puts these in tools/mpi: mb-mpi.exe (MrBayes built with MPI) and Microsoft
MPI's mpiexec.exe, smpd.exe and msmpi.dll, so nothing has to be installed separately.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Mpi:
    """The two programs a parallel run needs."""

    mb: str  # MrBayes built with MPI
    mpiexec: str

    def command(self, nex: str, processes: int) -> list[str]:
        if os.name == "nt":
            # -priority 1 is "below normal": mpiexec starts its processes at normal priority otherwise,
            # whatever its own is. Everything is on this computer, so no network sockets are wanted
            # (they could make Windows Firewall ask a question).
            opts = ["-n", str(processes), "-priority", "1", "-env", "MSMPI_DISABLE_SOCK", "1"]
        else:  # Open MPI: allow a process per thread, not only per core
            opts = ["-n", str(processes), "--oversubscribe", "--bind-to", "none"]
        return [self.mpiexec, *opts, self.mb, nex]


def threads() -> int:
    """Processor threads this program may use."""
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0)) or 1
    return os.cpu_count() or 1


def processes_for(chains: int, available: int) -> int:
    """The fewest processes that give the shortest run.

    MrBayes shares whole chains out, and every step waits for the process with the most of them. With
    8 chains, 5, 6 or 7 processes are no faster than 4 (one of them still has 2 chains), so 4 is used.
    """
    most = max(1, min(chains, available))
    longest = -(-chains // most)
    return max(1, -(-chains // longest))
