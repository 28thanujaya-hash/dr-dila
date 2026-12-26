"""Alignments that write repeated residues as dots (NEXUS matchchar), and what is said when a run fails."""
import json
import re
from pathlib import Path

import pytest

from drdila import nexus
from drdila.app.notice import safe_error
from drdila.app.results import failure_reason
from drdila.server.runner import Job, mrbayes_reason
from drdila.settings import AnalysisSettings

EXAMPLES = Path(__file__).parents[1] / "third_party/mrbayes/examples"
AVIAN = EXAMPLES / "avian_ovomucoids.nex"  # 89 protein sequences, matchchar=.
FAKES = Path(__file__).parent / "fakes"


def nex(fmt: str, *rows: str) -> str:
    body = "\n".join(f"t{i} {r}" for i, r in enumerate(rows, 1))
    return f"#NEXUS\n[ format matchchar=x; ]\nbegin data;\n format datatype=dna {fmt};\n matrix\n{body}\n;\nend;\n"


def test_matching_characters_are_written_out():
    a = nexus.read(nex("missing=? gap=- matchchar=.", "ACGT-", "..A..", ".-...", "....?"))
    assert a.seqs == ["ACGT-", "ACAT-", "A-GT-", "ACGT?"]


@pytest.mark.parametrize("fmt", ["matchchar = '.'", 'MATCHCHAR="."', "matchchar=. interleave"])
def test_ways_of_declaring_it(fmt):
    assert nexus.read(nex(fmt, "ACGT", "...A", "....", "C...")).seqs[1] == "ACGA"


def test_interleaved_matches_use_the_same_block():
    a = nexus.read(nex("matchchar=. interleave", "ACG", "...", "..T", "T..", "", "t1 TTA", "t2 ..C", "t3 ...", "t4 G..")
                   .replace("t5 \n", "\n").replace("t6 t1", "t1").replace("t7 t2", "t2").replace("t8 t3", "t3")
                   .replace("t9 t4", "t4"))
    assert a.seqs == ["ACGTTA", "ACGTTC", "ACTTTA", "TCGGTA"]


def test_the_files_own_gap_and_missing_signs_are_kept():
    a = nexus.read(nex("gap=. missing=*", "ACG.", "AC*T", "ACGT", "ACGT"))
    assert a.seqs[:2] == ["ACG-", "AC?T"]


def test_dots_nobody_explained_are_refused_when_the_file_is_chosen():
    with pytest.raises(nexus.AlignmentError, match="matchchar"):
        nexus.read(nex("gap=-", "ACGT", "...A", "ACGT", "ACGT"))
    with pytest.raises(nexus.AlignmentError, match="dots"):
        nexus.read(">a\nACGT\n>b\n...A\n>c\nACGT\n>d\nACGT\n")
    with pytest.raises(nexus.AlignmentError, match="first sequence"):
        nexus.read(nex("matchchar=.", ".CGT", "...A", "ACGT", "ACGT"))


@pytest.mark.parametrize("name", ["avian_ovomucoids.nex", "finch.nex"])
def test_real_files_have_no_dots_left(name):
    a = nexus.read((EXAMPLES / name).read_text())
    assert not any("." in s for s in a.seqs)


@pytest.mark.parametrize("method", ["bayesian", "ml"])
@pytest.mark.parametrize("gpu", [True, False])
@pytest.mark.parametrize("raw", [True, False])  # raw: the NEXUS itself is in the job, as older copies of DILAS send it
def test_what_the_engines_are_given(tmp_path, method, gpu, raw):
    if method == "ml" and gpu:
        pytest.skip("maximum likelihood has no GPU run")
    name, content = ("alignment.nex", AVIAN.read_bytes()) if raw else nexus.job_file(AVIAN)
    (tmp_path / name).write_bytes(content)
    s = AnalysisSettings(method=method, data_type="protein", use_modelfinder=False)
    s.model.protein_model = "wag"
    (tmp_path / "settings.json").write_text(json.dumps(s.to_dict()))
    Job(tmp_path, str(FAKES / "mb"), str(FAKES / "iqtree2"), gpu=gpu).run(poll=0)
    text = (tmp_path / ("job.nex" if method == "bayesian" else "alignment.ml.fasta")).read_text()
    rhea = re.search(r"Rhea_americana\s+(\S+)", text).group(1)
    assert rhea.startswith("VKYPNTNEEGKEVLLPEILN")  # .............L..E..N against the first sequence


def test_an_older_gpu_computer_is_sent_a_file_it_can_read():
    name, content = nexus.job_file(AVIAN)
    assert name == "alignment.fasta"
    assert nexus.read_fasta(content.decode()).seqs == nexus.read(AVIAN.read_text()).seqs


# ---- what is said when a run fails ----

TAIL = ["      Taxon  1 -> Struthio_camelus", "      Taxon  2 -> Rhea_americana",
        "      Unrecognized Protein character '%s'", "      Error while reading character position 1 (charCode -1)",
        '      Error when setting parameter "MatrixInfo" (2)']


def reason(c: str) -> str:
    return mrbayes_reason([line.replace("%s", c) for line in TAIL], 1)


def test_the_reason_is_in_plain_words():
    r = reason(".")
    assert "a dot (.)" in r and "site 1" in r and "Rhea_americana" in r and "charCode" not in r
    shown = failure_reason({"error": r})
    assert shown.startswith("The sequences have a character that MrBayes cannot read, a dot (.)")
    assert "tried" not in shown  # it never got far enough to be carried on
    assert "carry on 3 times" in failure_reason({"error": r, "auto_resumes": 3})
    assert "carry on 1 time." in failure_reason({"auto_resumes": 1})
    assert failure_reason({}) == ""


def test_the_report_keeps_the_reason_but_no_name_and_no_residue():
    r = safe_error(reason("."))  # without the list of names, as when an earlier run is opened
    assert "a dot (.)" in r and "Rhea" not in r
    assert "Rhea" in reason("J") and '"J"' in reason("J")
    r = safe_error(reason("J"))
    assert "Rhea" not in r and "J" not in r
    # The words of a GPU computer with an older DILAS.
    old = "The analysis stopped: Unrecognized Protein character '.' (Error while reading character position 1)"
    assert safe_error(old) == old
    for private in ("'J'", "'7'", "'..'", "'A.'", "'Homo sapiens'", '"x.nex"', "'é'"):
        assert private not in safe_error(f"Unrecognized character {private} here")
