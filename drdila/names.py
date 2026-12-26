"""The name on files and messages people see: DILAS.

Inside a run's folder the MrBayes output is still called drdila.* (server/runner.py, RUN). A run
that is going, interrupted or finished must keep finding its own files, and the laptop and the GPU
computer may have different builds, so that name stays. Whatever leaves the run's folder (the
DILAS results folder, messages, error reports) goes through here.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

INSIDE = "drdila"
SHOWN = "DILAS"
# The name as a word of its own ("drdila.run1.p", "filename=drdila"), not as part of a path.
_WORD = re.compile(r"(?<![\w/\\.-])drdila(?![\w/\\-])")
_WORD_BYTES = re.compile(_WORD.pattern.encode())
# Files that name the other files: the commands, the logs and the run's state. The samples and trees don't.
_NAMING = {".nex", ".out", ".log", ".json", ".iqtree"}


def shown(value):
    """The same text, list or dict, with DILAS for the inside name."""
    if isinstance(value, str):
        return _WORD.sub(SHOWN, value)
    if isinstance(value, list):
        return [shown(v) for v in value]
    if isinstance(value, dict):
        return {k: shown(v) for k, v in value.items()}
    return value


def result_path(dest: Path, name: str) -> Path:
    """Where a file from a run's folder goes in the results folder: drdila.con.tre becomes DILAS.con.tre."""
    if not name.startswith(INSIDE + "."):
        return dest / name
    new = dest / (SHOWN + name[len(INSIDE):])
    try:  # results copied by an earlier build: this copy takes the old one's place, not a second set beside it
        os.replace(dest / name, new)
    except OSError:  # not there, or open in another program
        pass
    return new


def relabel(f: Path) -> None:
    """Make a copied file name the other files as they are called in the results folder."""
    if f.suffix in _NAMING:
        old = f.read_bytes()
        new = _WORD_BYTES.sub(SHOWN.encode(), old)
        if new != old:
            f.write_bytes(new)
