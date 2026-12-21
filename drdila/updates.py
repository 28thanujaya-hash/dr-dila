"""Updates: is there a newer DILAS, and installing it.

The laptop installer is published by the build on the Releases page (tag laptop-latest) with a
small latest.json naming the version and the exact code commit it was built from. The installed
app knows its own commit (drdila/_build.py, written by the build), so it can tell when a newer
build exists. Only the release files are downloaded; nothing about the computer is sent.

The GPU computer follows the same code: its updater (/opt/drdila/update.sh, installed by its
setup) fetches the newest code, reinstalls and restarts the service, and refuses while a run is
going so that no run is interrupted.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from . import __version__

RELEASE = "https://github.com/28thanujaya-hash/dr-dila/releases/download/laptop-latest"
LATEST_URL = f"{RELEASE}/latest.json"
INSTALLER_URL = f"{RELEASE}/Dilas-Setup.exe"


def current_commit() -> str | None:
    """The commit this copy was built from, or None when run from source (no updates offered)."""
    try:
        from ._build import COMMIT  # type: ignore[import-not-found]
        return COMMIT or None
    except ImportError:
        return None


def fetch_latest(timeout: float = 10) -> dict:
    req = urllib.request.Request(LATEST_URL, headers={"User-Agent": f"DILAS/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed https address)
        return json.loads(r.read().decode("utf-8"))


def newer(latest: dict, mine: str | None = None) -> bool:
    """True when the published build differs from this one (the release always holds the newest)."""
    mine = mine if mine is not None else current_commit()
    return bool(mine and latest.get("commit") and latest["commit"] != mine)


def check(timeout: float = 10) -> dict | None:
    """The newer release's details, or None when this copy is the newest (or can't tell)."""
    latest = fetch_latest(timeout)
    return latest if newer(latest) else None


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
