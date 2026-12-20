"""The PC's own user comes first.

The rule is simple:

* When nobody is using the PC (no keyboard or mouse for `idle_minutes`), MrBayes
  uses the GPU fully.
* When someone is using it, MrBayes gets about half (`busy_share`): it runs for
  2 seconds, then pauses for 2 seconds (SIGSTOP / SIGCONT on its process group),
  so the PC's user gets the GPU to themselves half the time.

A GPU can't give one program an exact share, so "half" is half of the time,
not an exact half of the GPU's power. Paused MrBayes keeps its GPU memory.
MrBayes also runs at the lowest CPU priority (see runner.low_priority).

How "idle" is read:
* On the Windows PC (WSL): a small hidden helper that the installer starts when
  someone logs in to Windows writes the seconds since the last keyboard or mouse
  input to C:\\ProgramData\\DrDila\\idle.txt every 20 seconds. If that file
  stops being updated (nobody is logged in), the PC counts as idle.
* On a Linux desktop: `xprintidle`, if installed.
If neither is available, the PC is treated as in use (half speed), to be safe.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

IDLE_FILE = Path("/mnt/c/ProgramData/DrDila/idle.txt")
STALE = 120  # seconds without an update = nobody is logged in to Windows


def idle_seconds(idle_file: Path = IDLE_FILE) -> float | None:
    """Seconds since the last keyboard or mouse input on this PC, or None if unknown."""
    try:
        age = time.time() - idle_file.stat().st_mtime
        if age > STALE:
            return float("inf")  # the helper isn't running: nobody is logged in
        return float(idle_file.read_text().split()[0])
    except (OSError, ValueError, IndexError):
        pass
    if shutil.which("xprintidle"):
        try:
            r = subprocess.run(["xprintidle"], capture_output=True, text=True, timeout=10)
            if r.returncode == 0 and r.stdout.strip():
                return float(r.stdout.split()[0]) / 1000
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    return None


@dataclass
class Policy:
    idle_minutes: float = 5.0  # no input for this long = nobody is using the PC
    busy_share: float = 0.5  # share of time MrBayes runs while someone uses the PC
    period: float = 4.0  # seconds per run/pause cycle while sharing
    check_every: float = 30.0  # seconds between idle checks
    tick: float = 0.25


class Courtesy(threading.Thread):
    """Runs beside one MrBayes process and gives way while the PC is in use."""

    def __init__(self, pgid: int, report: Callable[[dict], None], should_stop: Callable[[], bool],
                 policy: Policy | None = None, idle: Callable[[], float | None] = idle_seconds):
        super().__init__(daemon=True)
        self.pgid, self.report, self.should_stop = pgid, report, should_stop
        self.p, self.idle = policy or Policy(), idle
        self.mode: str | None = None
        self._done = threading.Event()
        self._paused = False

    def _signal(self, sig: int) -> None:
        try:
            os.killpg(self.pgid, sig)
        except ProcessLookupError:
            self._done.set()

    def _pause(self) -> None:
        if not self._paused:
            self._signal(signal.SIGSTOP)
            self._paused = True

    def _resume(self) -> None:
        if self._paused:
            self._signal(signal.SIGCONT)
            self._paused = False

    def finish(self) -> None:
        """Called when MrBayes has exited."""
        self._done.set()

    def _wait(self, seconds: float) -> bool:
        """Sleep in small steps; True if the run ended meanwhile."""
        end = time.monotonic() + seconds
        while not (self._done.is_set() or self.should_stop()):
            left = end - time.monotonic()
            if left <= 0:
                return False
            time.sleep(min(self.p.tick, left))
        return True

    def pc_in_use(self) -> bool:
        s = self.idle()
        return s is None or s < self.p.idle_minutes * 60

    def _set(self, mode: str) -> None:
        if mode != self.mode:
            self.mode = mode
            self.report({"gpu_share": mode})

    def run(self) -> None:
        try:
            while not self._done.is_set():
                busy = self.pc_in_use() and self.p.busy_share < 1
                if not busy:
                    self._resume()
                    self._set("full")
                    if self._wait(self.p.check_every):
                        return
                    continue
                self._set("half" if abs(self.p.busy_share - 0.5) < 1e-9 else "shared")
                on = self.p.period * self.p.busy_share
                end = time.monotonic() + self.p.check_every
                while time.monotonic() < end:
                    self._resume()
                    if self._wait(on):
                        return
                    if on < self.p.period:
                        self._pause()
                        if self._wait(self.p.period - on):
                            return
        finally:
            self._resume()
