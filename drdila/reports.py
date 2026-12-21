"""Error reports, filed as issues in a PRIVATE GitHub repository.

Both computers use the same small settings file, ~/.drdila/reports.json:

    {"repo": "owner/dr-dila-reports", "token": "github_pat_..."}

The token is a fine-grained GitHub token that can only read and write issues in
that one private repository, nothing else. It is never stored in this (public)
code repository: the GPU computer's installer asks for it once, and the laptop
copies it from the GPU computer when it connects.

What is sent: Dr. Dila's own messages, settings and the last lines of logs.
Reports only ever go to a PRIVATE repository: before sending, Dr. Dila asks
GitHub whether the reports repository is private and refuses if it isn't, so
nothing collected can land in the public code repository.
What is never sent: the sequences. `scrub` also removes any line that looks like
sequence data, in case a log ever quotes some.
"""

from __future__ import annotations

import json
import platform
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import __version__

CONFIG = Path.home() / ".drdila" / "reports.json"
API = "https://api.github.com"
_SEQ = re.compile(r"[ACGTUNRYKMSWBDHVacgtunrykmswbdhv?\-]{30,}|[A-Za-z?\-*]{60,}")
MAX_BODY = 60_000  # GitHub's issue body limit is 65,536 characters


def scrub(text: str) -> str:
    """Drop lines that look like sequence data."""
    return "\n".join("[line removed: looked like sequence data]" if _SEQ.search(l) else l
                     for l in text.splitlines())


@dataclass
class ReportConfig:
    repo: str = ""
    token: str = ""

    @classmethod
    def load(cls, path: Path = CONFIG) -> "ReportConfig":
        try:
            d = json.loads(path.read_text())
            return cls(repo=d.get("repo", ""), token=d.get("token", ""))
        except (FileNotFoundError, ValueError):
            return cls()

    def save(self, path: Path = CONFIG) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"repo": self.repo, "token": self.token}))
        try:
            path.chmod(0o600)
        except OSError:
            pass

    @property
    def ready(self) -> bool:
        return bool(re.fullmatch(r"[\w.-]+/[\w.-]+", self.repo or "") and self.token)


class ReportError(RuntimeError):
    pass


def where() -> str:
    return f"Dr. Dila {__version__} on {socket.gethostname()} ({platform.system()} {platform.release()})"


def _headers(cfg: ReportConfig) -> dict:
    return {"Authorization": f"Bearer {cfg.token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "dr-dila"}


def _require_private(cfg: ReportConfig, opener) -> None:
    req = urllib.request.Request(f"{API}/repos/{cfg.repo}", headers=_headers(cfg))
    try:
        with opener(req, timeout=30) as r:
            private = json.loads(r.read().decode()).get("private")
    except urllib.error.HTTPError as e:
        raise ReportError(f"GitHub refused the reports key ({e.code}). It may have expired.") from None
    except (urllib.error.URLError, OSError) as e:
        raise ReportError(f"Couldn't reach GitHub ({e}). The report is kept and sent later.") from None
    if private is not True:
        raise ReportError(f"Not sent: {cfg.repo} is not a private repository. Reports are only kept privately.")


def file_issue(title: str, body: str, labels: list[str], cfg: ReportConfig | None = None,
               opener=urllib.request.urlopen) -> str:
    """Create an issue in the private reports repository; returns its URL."""
    cfg = cfg or ReportConfig.load()
    if not cfg.ready:
        raise ReportError("Error reports aren't set up on this computer yet (no reports key).")
    _require_private(cfg, opener)
    body = scrub(body)
    if len(body) > MAX_BODY:
        body = body[:2000] + "\n…\n" + body[-(MAX_BODY - 2100):]
    req = urllib.request.Request(
        f"{API}/repos/{cfg.repo}/issues", method="POST",
        data=json.dumps({"title": title[:200], "body": body, "labels": labels}).encode(),
        headers=_headers(cfg))
    try:
        with opener(req, timeout=30) as r:
            return json.loads(r.read().decode()).get("html_url", "")
    except urllib.error.HTTPError as e:
        raise ReportError(f"GitHub refused the report ({e.code}). The reports key may have expired.") from None
    except (urllib.error.URLError, OSError) as e:
        raise ReportError(f"Couldn't reach GitHub ({e}). The report is kept and sent later.") from None


# ---------------- automatic reports from the GPU computer ----------------

class AutoReporter:
    """Collects problems on the GPU computer and files them without anyone pressing a button.

    * A failed run is filed at once.
    * Other warnings and errors from the service log are sent as one batch every
      `every` seconds (6 hours), only if there is something new.
    * If GitHub can't be reached, reports wait in an outbox and are retried.
    """

    def __init__(self, folder: Path, every: float = 6 * 3600, cfg: ReportConfig | None = None, send=file_issue):
        self.folder, self.every, self.cfg, self.send = folder, every, cfg, send
        self.outbox = folder / "reports-outbox"
        self.state_file = folder / "reports-state.json"
        st = self._state()
        self.last_batch = st.get("last_batch", time.time())
        self.log_offset = st.get("log_offset", 0)
        self._lock = threading.Lock()

    def _state(self) -> dict:
        try:
            return json.loads(self.state_file.read_text())
        except (FileNotFoundError, ValueError):
            return {}

    def _save_state(self) -> None:
        self.state_file.write_text(json.dumps({"last_batch": self.last_batch, "log_offset": self.log_offset}))

    def queue(self, title: str, body: str, labels: list[str]) -> None:
        self.outbox.mkdir(parents=True, exist_ok=True)
        old = sorted(self.outbox.glob("*.json"))
        for f in old[:max(0, len(old) - 199)]:  # keep at most 200 waiting reports
            f.unlink(missing_ok=True)
        name = f"{time.time_ns():020d}"  # sorts in the order the reports were made
        (self.outbox / f"{name}.json").write_text(json.dumps({"title": title, "body": scrub(body), "labels": labels}))

    def job_failed(self, job_id: str, status: dict) -> None:
        body = "\n".join([where(), f"Job {job_id} failed.", "", f"Error: {status.get('error', 'none recorded')}",
                          "", "Last log lines:", "```", *status.get("log_tail", []), "```"])
        self.queue(f"Dr. Dila (GPU computer): run {job_id} failed", body, ["dr-dila", "gpu-computer", "run-failed"])
        self.flush()

    def tick(self, log: Path) -> None:
        """Call regularly from the service loop."""
        if time.time() - self.last_batch >= self.every:
            new = self._new_log_problems(log)
            if new:
                body = "\n".join([where(), f"Warnings and errors since the last report ({len(new)} lines):",
                                  "", "```", *new[-400:], "```"])
                self.queue("Dr. Dila (GPU computer): problems in the last hours", body, ["dr-dila", "gpu-computer", "log"])
            self.last_batch = time.time()
            self._save_state()
        self.flush()

    def _new_log_problems(self, log: Path) -> list[str]:
        if not log.exists():
            return []
        size = log.stat().st_size
        if size < self.log_offset:  # log was rotated
            self.log_offset = 0
        with log.open(errors="replace") as f:
            f.seek(self.log_offset)
            lines = f.read().splitlines()
        self.log_offset = size
        return [l for l in lines if " WARNING " in l or " ERROR " in l or "Traceback" in l]

    def flush(self) -> None:
        if not self.outbox.exists():
            return
        with self._lock:
            for f in sorted(self.outbox.glob("*.json")):
                try:
                    r = json.loads(f.read_text())
                except (FileNotFoundError, ValueError):
                    continue
                try:
                    self.send(r["title"], r["body"], r["labels"], self.cfg)
                except ReportError:
                    return  # offline or not set up: keep it and try next time
                f.unlink(missing_ok=True)

    def start(self, log: Path, check_every: float = 600) -> threading.Thread:
        """Keep ticking in the background, also during multi-day runs."""
        def loop():
            while True:
                try:
                    self.tick(log)
                except Exception:  # never let reporting stop the service
                    pass
                time.sleep(check_every)
        t = threading.Thread(target=loop, daemon=True)
        t.start()
        return t
