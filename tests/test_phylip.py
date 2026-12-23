"""PHYLIP files: every layout of a real alignment (MrBayes's primates.nex) reads back the same."""

from pathlib import Path

import pytest

from drdila import nexus

PRIMATES = nexus.read((Path(__file__).parents[1] / "third_party/mrbayes/examples/primates.nex").read_text())
N, NCHAR = len(PRIMATES.names), PRIMATES.nchar


def phylip(a=PRIMATES, *, strict=False, interleaved=False, width=None, group=0, indent=0, blank=True,
           repeat_names=False, first_width=None, header=None):
    def name(s):
        return s[:10].ljust(10) if strict else s + "  "

    def spaced(s):
        return " ".join(s[i:i + group] for i in range(0, len(s), group)) if group else s

    longest = max(map(len, a.seqs))
    first, width = first_width or width or longest, width or longest
    cuts = [0, first, *range(first + width, longest + width, width)] if first < longest else [0, longest]
    rows = [[s[i:j] for i, j in zip(cuts, cuts[1:])] for s in a.seqs]
    out = [header or f" {len(a.names)} {a.nchar}"]
    if interleaved:
        for b in range(len(cuts) - 1):
            if b and blank:
                out.append("")
            for n, r in zip(a.names, rows):
                out.append((name(n) if b == 0 or repeat_names else " " * indent) + spaced(r[b]))
    else:
        for n, r in zip(a.names, rows):
            out.append(name(n) + spaced(r[0]))
            out += [" " * indent + spaced(x) for x in r[1:]]
    return "\n".join(out) + "\n"


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("layout", [
    {},
    {"group": 10},
    {"width": 60},
    {"width": 60, "group": 10, "indent": 10},
    {"width": 60, "first_width": 50},  # every line equally long, with the 10-letter name counted in
    {"interleaved": True, "width": 60},
    {"interleaved": True, "width": 60, "group": 10, "indent": 10},
    {"interleaved": True, "width": 60, "blank": False},
    {"interleaved": True, "width": 60, "first_width": 50, "blank": False},
    {"interleaved": True, "width": 60, "repeat_names": True},
])
def test_every_layout_reads_the_same(strict, layout):
    a = nexus.read(phylip(strict=strict, **layout))
    assert a.seqs == PRIMATES.seqs
    assert a.names == [n[:10] if strict else n for n in PRIMATES.names]
    assert a.guess_data_type() == "dna"


def test_windows_line_ends_and_layout_letter():
    t = phylip(interleaved=True, width=60, header=f"{N} {NCHAR} I").replace("\n", "\r\n")
    assert nexus.read(t).seqs == PRIMATES.seqs


def changed(**edits):
    return nexus.Alignment(list(PRIMATES.names), [edits.get(n, s) for n, s in zip(PRIMATES.names, PRIMATES.seqs)])


PAN, GORILLA = PRIMATES.seqs[PRIMATES.names.index("Pan")], PRIMATES.seqs[PRIMATES.names.index("Gorilla")]
WRONG = changed(Pan=PAN[:-8], Gorilla=GORILLA + "AC")


@pytest.mark.parametrize("text", [
    phylip(WRONG, header=f"{N} {NCHAR}"),
    phylip(WRONG, header=f"{N} {NCHAR}", strict=True),
    phylip(WRONG, header=f"{N} {NCHAR}", interleaved=True, width=60),
    phylip(WRONG, header=f"{N} {NCHAR}", width=60),
    nexus.to_fasta(WRONG),
    nexus.to_nexus(WRONG, "dna"),
])
def test_names_the_sequences_with_the_wrong_length(text):
    with pytest.raises(nexus.AlignmentError) as e:
        nexus.read(text)
    assert "Pan has 890 (8 too few)" in str(e.value) and "Gorilla has 900 (2 too many)" in str(e.value)
    assert "Most have 898 sites" in str(e.value) and "Homo" not in str(e.value)


def test_several_bases_at_one_site_are_not_called_a_wrong_length():
    text = nexus.to_nexus(changed(Pan="(AG)" + PAN[1:]), "dna")
    with pytest.raises(nexus.AlignmentError, match=r"Pan has several bases at one site, written like \(AG\)"):
        nexus.read(text)


def test_unaligned_file_gives_the_range():
    a = nexus.Alignment(list(PRIMATES.names), [s[:NCHAR - 5 * i] for i, s in enumerate(PRIMATES.seqs)])
    with pytest.raises(nexus.AlignmentError, match=rf"from 843 sites \({PRIMATES.names[-1]}\) to 898 sites \({PRIMATES.names[0]}\)"):
        nexus.read(nexus.to_fasta(a))


@pytest.mark.parametrize("header,message", [
    (f"{N + 1} {NCHAR}", "says 13 sequences, but the file has 12"),
    (f"{N} {NCHAR + 2}", "says 900 sites, but every sequence has 898"),
])
def test_wrong_first_line(header, message):
    with pytest.raises(nexus.AlignmentError, match=message):
        nexus.read(phylip(header=header))


def test_missing_line_and_dots_are_refused():
    lines = phylip(interleaved=True, width=60).splitlines()
    with pytest.raises(nexus.AlignmentError, match="doesn't match"):
        nexus.read("\n".join(lines[:-1]))
    with pytest.raises(nexus.AlignmentError, match="dots"):
        nexus.read(phylip(changed(Pan="." + PAN[1:])))


def test_runs_get_phylip_as_fasta(tmp_path):
    """So a GPU computer with an older DILAS, which can't read PHYLIP, can still run it."""
    f = tmp_path / "primates.phy"
    f.write_text(phylip(interleaved=True, width=60))
    name, content = nexus.job_file(f)
    assert name == "alignment.fasta" and nexus.read_fasta(content.decode()).seqs == PRIMATES.seqs
    f.write_text(nexus.to_nexus(PRIMATES, "dna"))
    assert nexus.job_file(f) == ("alignment.nex", f.read_bytes())
