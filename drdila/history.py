"""The list of runs DILAS has started on this computer, for the "Earlier runs" window.

One small JSON file, ~/.drdila/runs.json, holding the newest runs first. Each entry is what
the Home screen needs to open that run again: where it ran, which file and settings it used,
how it ended, and where its results were copied to. No sequences and no trees are kept here.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

MAX_RUNS = 50  # older entries are dropped; nothing in the run's own folder is touched


@dataclass
class Run:
    job_id: str
    on_gpu: bool = False
    file: str = ""  # the sequence file this run used
    settings: dict = field(default_factory=dict)
    state: str = "queued"
    started: float = 0.0
    finished: float = 0.0
    results_dir: str = ""
    model: str = ""  # the model it really used, once ModelFinder has chosen

    @property
    def name(self) -> str:
        return Path(self.file).name or "run"

    @property
    def method(self) -> str:
        return self.settings.get("method", "bayesian")

    @classmethod
    def from_dict(cls, d: dict) -> "Run":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in known})


class History:
    def __init__(self, path: Path):
        self.path = path

    def all(self) -> list[Run]:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return []
        return [Run.from_dict(d) for d in data if isinstance(d, dict) and d.get("job_id")]

    def get(self, job_id: str) -> Run | None:
        return next((r for r in self.all() if r.job_id == job_id), None)

    def save(self, run: Run) -> None:
        """Add this run, or update the entry it already has. Newest first."""
        runs = [r for r in self.all() if r.job_id != run.job_id]
        runs.insert(0, run)
        self._write(runs[:MAX_RUNS])

    def update(self, job_id: str, **fields_: Any) -> Run | None:
        run = self.get(job_id)
        if run is None:
            return None
        for k, v in fields_.items():
            setattr(run, k, v)
        self.save(run)
        return run

    def remove(self, job_id: str) -> None:
        """Take a run off the list. The run's own files and its results stay where they are."""
        self._write([r for r in self.all() if r.job_id != job_id])

    def _write(self, runs: list[Run]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps([asdict(r) for r in runs], indent=1))
            tmp.replace(self.path)
        except OSError:
            pass  # the list of earlier runs is a convenience; never stop a run over it
