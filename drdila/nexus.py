"""Read an alignment and write it as a NEXUS data block for MrBayes.

Accepts FASTA, PHYLIP, or NEXUS with a data/characters block. MrBayes needs NEXUS,
and it is fussy about taxon names, so names with characters it can't read are
replaced with safe ones and a rename table is kept for the results.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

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


def _refuse_dots(seqs: list[str], kind: str) -> None:
    """Stop at a dot whose meaning the file doesn't give. MrBayes refuses it, and IQ-TREE would
    silently read it as missing data, which gives a wrong tree if it means "the same base"."""
    if any("." in s for s in seqs):
        declare = ", or add matchchar=. to its FORMAT line if they mean that" if kind == "NEXUS" else ""
        raise AlignmentError(f"This {kind} file has dots (.) in the sequences. Some programs use them for gaps and "
                             "others for \"same as the first sequence\", so DILAS can't tell which. Save it with - "
                             f"for gaps and every base written out{declare}.")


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
    _refuse_dots(seqs, "FASTA")
    return _finish(names, seqs)


_MATRIX = re.compile(r"(?is)\bmatrix\b(.*?);")


def _nexus_symbols(text: str) -> dict[str, str]:
    """The characters the file's FORMAT line declares, for "matchchar", "gap" and "missing"."""
    m = _MATRIX.search(text)
    head = re.sub(r"\[[^\]]*\]", " ", text[:m.start()] if m else text)
    formats = re.findall(r"(?is)\bformat\b([^;]*);", head)
    found = {}
    for key in ("matchchar", "gap", "missing"):
        k = re.search(rf"""(?i)\b{key}\s*=\s*(?:(['"])(\S)\1|(\S))""", formats[-1]) if formats else None
        if k:
            found[key] = k.group(2) or k.group(3)
    return found


def _plain_symbols(names: list[str], seqs: list[str], symbols: dict[str, str]) -> list[str]:
    """The sequences written out in full, with - for a gap and ? for missing data.

    DILAS writes its own file for MrBayes and IQ-TREE, without the FORMAT line of the user's file, so
    whatever that line gave a meaning to is replaced here. A matching character stands for whatever
    the first sequence has at the same site (as MrBayes reads it, src/command.c).
    """
    match = symbols.get("matchchar")
    if match and seqs and match in seqs[0]:
        raise AlignmentError(f"The first sequence ({names[0]}) has the character {match}, which this file uses for "
                             "\"same as the first sequence\". Write the first sequence out in full.")
    if match:
        first = seqs[0] if seqs else ""
        seqs = ["".join(first[i] if c == match and i < len(first) else c for i, c in enumerate(s)) for s in seqs]
    standard = {symbols[key]: plain for key, plain in (("gap", "-"), ("missing", "?")) if key in symbols}
    return [s.translate(str.maketrans(standard)) for s in seqs]


def read_nexus_matrix(text: str) -> Alignment:
    m = _MATRIX.search(text)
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
    seqs = _plain_symbols(names, seqs, _nexus_symbols(text))
    _refuse_dots(seqs, "NEXUS")
    return _finish(names, seqs)


# ---- PHYLIP ----
# The first line gives the number of sequences and sites. After it, the layout isn't written in the
# file: names are either exactly 10 characters (strict) or end at the first space (relaxed), and long
# sequences either follow each other (sequential) or come in blocks (interleaved). So every layout is
# tried, and the one that fits the numbers on the first line is used.
_PHYLIP_HEADER = re.compile(r"\s*(\d+)\s+(\d+)(?:\s+[ISis])?\s*$")
_NOT_SEQUENCE = re.compile(r"[^A-Za-z*?.~\-]")
Rows = list[tuple[str, str]]  # (name, sequence)


def is_phylip(text: str) -> bool:
    lines = text.lstrip().splitlines()
    return bool(lines) and bool(_PHYLIP_HEADER.match(lines[0]))


def _join(s: str) -> str:
    return re.sub(r"\s", "", s)


def _relaxed(line: str) -> tuple[str, str]:
    name, *rest = line.split(None, 1)
    return name, _join(rest[0]) if rest else ""


def _strict(line: str) -> tuple[str, str]:
    return line[:10].strip(), _join(line[10:])


def _interleaved(lines: list[str], n: int, split) -> Rows | None:
    """Blocks of n lines. With one block, this is also one line per sequence."""
    if not lines or len(lines) % n:
        return None
    rows = [split(ln) for ln in lines[:n]]
    parts = [[seq] for _, seq in rows]
    for i, ln in enumerate(lines[n:]):
        name = rows[i % n][0]
        again, seq = split(ln)
        parts[i % n].append(seq if again == name else _join(ln))  # some programs repeat the names
    return [(name, "".join(p)) for (name, _), p in zip(rows, parts)]


def _sequential(lines: list[str], nchar: int, split) -> Rows:
    """Each sequence in full, over as many lines as it needs to reach nchar."""
    rows, i = [], 0
    while i < len(lines):
        name, seq = split(lines[i])
        i += 1
        while len(seq) < nchar and i < len(lines):
            seq += _join(lines[i])
            i += 1
        rows.append((name, seq))
    return rows


def _by_line_count(lines: list[str], n: int, split) -> Rows | None:
    """Sequential, taking the same number of lines for each sequence. Used to explain a wrong length."""
    if not lines or len(lines) % n:
        return None
    k = len(lines) // n
    rows = []
    for i in range(0, len(lines), k):
        name, seq = split(lines[i])
        rows.append((name, seq + _join("".join(lines[i + 1:i + k]))))
    return rows


def _plausible(rows: Rows | None) -> bool:
    return bool(rows) and all(name and not _NOT_SEQUENCE.search(seq) for name, seq in rows)


def read_phylip(text: str) -> Alignment:
    head, *body = text.lstrip().splitlines()
    m = _PHYLIP_HEADER.match(head)
    if not m:
        raise AlignmentError("The first line of a PHYLIP file must give the number of sequences and the number of sites.")
    n, nchar = int(m.group(1)), int(m.group(2))
    lines = [ln.rstrip() for ln in body if ln.strip()]
    if n < 4:
        raise AlignmentError("MrBayes needs at least 4 sequences.")

    interleaved, sequential = [], []
    for split in (_relaxed, _strict):
        interleaved.append(_interleaved(lines, n, split))
        sequential.append(_sequential(lines, nchar, split))

    def fits(rows: Rows | None) -> bool:
        return _plausible(rows) and len(rows) == n and all(len(seq) == nchar for _, seq in rows)

    found = []
    for rows in interleaved + sequential:
        if fits(rows) and rows not in found:
            found.append(rows)
    if len(found) > 1:  # a name read as sequence usually has letters that aren't DNA codes
        found = [r for r in found if set("".join(s for _, s in r).upper()) <= _DNA] or found
    if len(found) > 1 and _blank_line_after_block(body, n):
        found = [r for r in found if r in interleaved] or found
    if len(found) > 1:
        raise AlignmentError("This PHYLIP file can be read in more than one way, so DILAS can't tell where the names "
                             "end. Save it as FASTA or NEXUS and choose that file.")
    if not found:
        raise AlignmentError(_explain_phylip(lines, n, nchar))
    names, seqs = [r[0] for r in found[0]], [r[1] for r in found[0]]
    _refuse_dots(seqs, "PHYLIP")
    return _finish(names, seqs)


def _blank_line_after_block(body: list[str], n: int) -> bool:
    """True if the first blank line between the sequences comes after exactly n lines."""
    text = "\n".join(ln.strip() for ln in body).strip().split("\n")
    return "" in text and text.index("") == n


def _explain_phylip(lines: list[str], n: int, nchar: int) -> str:
    """Why no layout fitted: the wrong number of sequences, or which sequences have the wrong length."""
    # One line per sequence, but another number of them than the first line says.
    for split in (_relaxed, _strict):
        rows = [split(ln) for ln in lines]
        if len(rows) != n and _plausible(rows) and all(len(seq) == nchar for _, seq in rows):
            return f"The first line of the file says {n:,} sequences, but the file has {len(rows):,}."
    best: Rows = []
    score = 0
    for split in (_relaxed, _strict):
        for rows in (_interleaved(lines, n, split), _by_line_count(lines, n, split)):
            if not _plausible(rows):
                continue
            right = sum(len(seq) == nchar for _, seq in rows)
            same = Counter(len(seq) for _, seq in rows).most_common(1)[0][1]
            if max(right, same) > score:
                best, score = rows, max(right, same)
    if score * 2 > n:
        lengths = [len(seq) for _, seq in best]
        if len(set(lengths)) == 1:
            return (f"The first line of the file says {nchar:,} sites, but every sequence has {lengths[0]:,}. "
                    "Correct the first line, or save the file again from your alignment program.")
        return _length_problem([name for name, _ in best], lengths)
    return (f"The first line of the file says {n:,} sequences of {nchar:,} sites, but the rest of the file doesn't match "
            "that. A sequence may be missing or have the wrong length. Save the file again from your alignment "
            "program, or use FASTA, where DILAS can name the sequence.")


def to_fasta(a: Alignment) -> str:
    """FASTA text with the original names."""
    return "".join(f">{a.renamed.get(n, n)}\n{s}\n" for n, s in zip(a.names, a.seqs))


def job_file(path: Path) -> tuple[str, bytes]:
    """The file name and contents to give a run. PHYLIP is sent as FASTA, so a GPU computer with an
    older DILAS can read it too, and so is NEXUS with a matching character or its own signs for gaps
    and missing data; other files are sent as they are."""
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    if is_phylip(text):
        return "alignment.fasta", to_fasta(read_phylip(text)).encode("utf-8")
    if not text.lstrip().upper().startswith("#NEXUS"):
        return "alignment.fasta", raw
    symbols = _nexus_symbols(text)
    if "matchchar" in symbols or symbols.get("gap", "-") != "-" or symbols.get("missing", "?") != "?":
        return "alignment.fasta", to_fasta(read_nexus_matrix(text)).encode("utf-8")
    return "alignment.nex", raw


def read(text: str) -> Alignment:
    t = text.lstrip()
    if t.startswith(">"):
        return read_fasta(text)
    if t.upper().startswith("#NEXUS"):
        return read_nexus_matrix(text)
    if is_phylip(text):
        return read_phylip(text)
    raise AlignmentError("Unknown file type. Use FASTA, NEXUS or PHYLIP.")


def _length_problem(names: list[str], lengths: list[int]) -> str:
    """Which sequences have the wrong length, and by how much, next to the length most of them have."""
    usual, count = Counter(lengths).most_common(1)[0]
    start = "The sequences have different lengths, so the file isn't aligned yet. "
    if count * 2 <= len(lengths):
        lo, hi = min(lengths), max(lengths)
        return start + (f"They go from {lo:,} sites ({names[lengths.index(lo)]}) to {hi:,} sites "
                        f"({names[lengths.index(hi)]}). Align them first, then choose the file again.")
    wrong = [(name, k) for name, k in zip(names, lengths) if k != usual]
    shown = [f"{name} has {k:,} ({abs(k - usual):,} too {'few' if k < usual else 'many'})" for name, k in wrong[:5]]
    more = f"; and {len(wrong) - 5:,} more" if len(wrong) > 5 else ""
    return start + f"Most have {usual:,} sites, but " + "; ".join(shown) + more + "."


def _finish(names: list[str], seqs: list[str]) -> Alignment:
    if len(names) < 4:
        raise AlignmentError("MrBayes needs at least 4 sequences.")
    lengths = [len(s) for s in seqs]
    if len(set(lengths)) != 1:
        groups = [re.search(r"\([^()]*\)|\{[^{}]*\}", s) for s in seqs]
        if any(groups) and len({len(re.sub(r"\([^()]*\)|\{[^{}]*\}", "N", s)) for s in seqs}) == 1:
            name, g = next((n, g.group()) for n, g in zip(names, groups) if g)
            raise AlignmentError(f"{name} has several bases at one site, written like {g}. DILAS can't read that yet: "
                                 "use one letter for it, such as R for A or G, and N if any base is possible.")
        raise AlignmentError(_length_problem(names, lengths))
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
