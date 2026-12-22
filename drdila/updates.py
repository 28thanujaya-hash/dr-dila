"""Updates: is there a newer DILAS, and installing it.

The laptop installer is published by the build on the Releases page (tag laptop-latest) with a
small latest.json naming the version, the build number and the exact code commit it was built from.
The build number goes up with every build, also while the version stays the same. The installed app
knows its own build and commit (drdila/_build.py, written by the build), so an update is offered only
when the published build is newer. "Later" and "Skip" are remembered in ~/.drdila/updates.json.
Only the release files are downloaded; nothing about the computer is sent.

The GPU computer follows the same code: its updater (/opt/drdila/update.sh, installed by its
setup) fetches the newest code, reinstalls and restarts the service, and refuses while a run is
going so that no run is interrupted.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from . import __version__

RELEASE = "https://github.com/28thanujaya-hash/dr-dila/releases/download/laptop-latest"
LATEST_URL = f"{RELEASE}/latest.json"
INSTALLER_URL = f"{RELEASE}/Dilas-Setup.exe"
LATER_DAYS = 7  # "Later" asks again after this many days


def current_commit() -> str | None:
    """The commit this copy was built from, or None when run from source (no updates offered)."""
    try:
        from ._build import COMMIT  # type: ignore[import-not-found]
        return COMMIT or None
    except ImportError:
        return None


def current_build() -> int:
    """This copy's build number; 0 when run from source or built before builds were numbered."""
    try:
        from ._build import BUILD  # type: ignore[import-not-found]
        return int(BUILD)
    except (ImportError, ValueError):
        return 0


def version_text(version: str = __version__, build: int | None = None) -> str:
    """For people: "0.1.0 (build 64)", or "0.1.0" when there is no build number."""
    build = current_build() if build is None else build
    return f"{version} (build {build})" if build else version


def latest_text(latest: dict) -> str:
    return version_text(str(latest.get("version", "")), _build_of(latest))


def _build_of(latest: dict) -> int:
    try:
        return int(latest.get("build") or 0)
    except (TypeError, ValueError):
        return 0


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version))


def fetch_latest(timeout: float = 10) -> dict:
    req = urllib.request.Request(LATEST_URL, headers={"User-Agent": f"DILAS/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed https address)
        return json.loads(r.read().decode("utf-8"))


def newer(latest: dict, mine: str | None = None, build: int | None = None, version: str = __version__) -> bool:
    """True only when the published build is newer than this copy, not merely different."""
    mine = mine if mine is not None else current_commit()
    if not mine or not latest.get("commit") or latest["commit"] == mine:
        return False
    build = current_build() if build is None else build
    return (_numbers(str(latest.get("version", ""))), _build_of(latest)) > (_numbers(version), build)


def snooze(latest: dict, path: Path, skip: bool) -> None:
    """Remember the answer: skip = never offer this build again, else not for LATER_DAYS days."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"commit": latest.get("commit"),
                                "until": None if skip else time.time() + LATER_DAYS * 86400}))


def snoozed(latest: dict, path: Path) -> bool:
    """True when this same build was skipped, or put off and the time isn't up. A newer build is offered."""
    try:
        d = json.loads(path.read_text())
        return d["commit"] == latest.get("commit") and (d["until"] is None or time.time() < d["until"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def download_installer(progress=None) -> Path:
    dest = Path(tempfile.gettempdir()) / "Dilas-Setup.exe"
    req = urllib.request.Request(INSTALLER_URL, headers={"User-Agent": f"DILAS/{__version__}"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:  # noqa: S310
        total, done = int(r.headers.get("Content-Length") or 0), 0
        while chunk := r.read(1 << 16):
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    return dest


def run_installer(path: Path) -> None:
    """Start the installer and let the app close; the installer replaces it and can start it again."""
    if sys.platform != "win32":
        raise RuntimeError("Updates install on Windows only.")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(path), "/CLOSEAPPLICATIONS"], creationflags=flags, close_fds=True,
                     cwd=os.path.dirname(path))
