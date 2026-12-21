"""Read an alignment and write it as a NEXUS data block for MrBayes.

Accepts FASTA, or NEXUS with a data/characters block. MrBayes needs NEXUS,
and it is fussy about taxon names, so names with characters it can't read are
replaced with safe ones and a rename table is kept for the results.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_SAFE = re.compile(r"[^A-Za-z0-9_.\-]")
_DNA = set("ACGTUNRYKMSWBDHV-?.")


@dataclass
class Alignment:
    names: list[str]
    seqs: list[str]
    renamed: dict[str, str] = field(default_factory=dict)  # safe name -> original

    @property
    def nchar(self) -> int:
        return len(self.seqs[0]) if self.seqs else 0

    def guess_data_type(self) -> str:
        letters = set("".join(self.seqs).upper())
        return "dna" if letters <= _DNA else "protein"


class AlignmentError(ValueError):
    pass


def read_fasta(text: str) -> Alignment:
    names, seqs, cur = [], [], None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(">"):
            names.append(line[1:].strip())
            seqs.append("")
            cur = len(seqs) - 1
        elif cur is None:
            raise AlignmentError("The file doesn't start with a '>' name line, so it isn't FASTA.")
        else:
            seqs[cur] += re.sub(r"\s", "", line)
    return _finish(names, seqs)


def read_nexus_matrix(text: str) -> Alignment:
    m = re.search(r"(?is)\bmatrix\b(.*?);", text)
    if not m:
        raise AlignmentError("No MATRIX found in the NEXUS file.")
    names, seqs, index = [], [], {}
    for line in m.group(1).splitlines():
        line = re.sub(r"\[.*?\]", "", line).strip()
        if not line:
            continue
        parts = line.split(None, 1)
        name = parts[0].strip("'\"")
        chunk = re.sub(r"\s", "", parts[1]) if len(parts) > 1 else ""
        if name in index:  # interleaved
            seqs[index[name]] += chunk
        else:
            index[name] = len(names)
            names.append(name)
            seqs.append(chunk)
    return _finish(names, seqs)


def read(text: str) -> Alignment:
    t = text.lstrip()
    if t.startswith(">"):
        return read_fasta(text)
    if t.upper().startswith("#NEXUS"):
        return read_nexus_matrix(text)
    raise AlignmentError("Unknown file type. Use FASTA or NEXUS.")


def _finish(names: list[str], seqs: list[str]) -> Alignment:
    if len(names) < 4:
        raise AlignmentError("MrBayes needs at least 4 sequences.")
    lengths = {len(s) for s in seqs}
    if len(lengths) != 1:
        raise AlignmentError("The sequences have different lengths, so the file isn't aligned yet.")
    a = Alignment([], seqs)
    used: set[str] = set()
    for n in names:
        safe = _SAFE.sub("_", n) or "taxon"
        base, k = safe, 2
        while safe in used:
            safe, k = f"{base}_{k}", k + 1
        used.add(safe)
        a.names.append(safe)
        if safe != n:
            a.renamed[safe] = n
    return a


def newick_taxa(text: str) -> list[str]:
    """Leaf names in a Newick tree (quoted names allowed). Branch lengths and support are ignored."""
    tree = text.strip().rstrip(";")
    names = []
    for m in re.finditer(r"[(,]\s*('(?:[^']|'')*'|[^(),:;\s\[]+)", tree):
        n = m.group(1)
        names.append(n[1:-1].replace("''", "'") if n.startswith("'") else n)
    return names


def newick_fully_resolved(text: str) -> bool:
    """True if every internal node has two children (a basal three-way split, as in unrooted trees, is allowed)."""
    tree = re.sub(r"'(?:[^']|'')*'", "x", text.strip().rstrip(";"))
    tree = re.sub(r"\[[^\]]*\]", "", tree)
    stack: list[int] = []
    for i, ch in enumerate(tree):
        if ch == "(":
            stack.append(1)
        elif ch == "," and stack:
            stack[-1] += 1
        elif ch == ")" and stack:
            kids = stack.pop()
            if kids != 2 and not (kids == 3 and not stack):
                return False
    return True


def to_nexus(a: Alignment, data_type: str) -> str:
    """NEXUS text with a data block. data_type is 'dna' or 'protein'."""
    w = max(len(n) for n in a.names) + 2
    rows = "\n".join(f"  {n.ljust(w)}{s}" for n, s in zip(a.names, a.seqs))
    return ("#NEXUS\n\nbegin data;\n"
            f"  dimensions ntax={len(a.names)} nchar={a.nchar};\n"
            f"  format datatype={data_type} missing=? gap=-;\n"
            f"  matrix\n{rows}\n  ;\nend;\n")
