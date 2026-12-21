import json
import threading
import time
from pathlib import Path

import pytest

from drdila import nexus
from drdila.server.runner import Job, next_job, read_status, serve
from drdila.settings import AnalysisSettings

FAKES = Path(__file__).parent / "fakes"
MB, IQ = str(FAKES / "mb"), str(FAKES / "iqtree2")
CKP = "#NEXUS\n[generation: 50000]\nbegin mrbayes;\nend;\n\n"
FASTA = ">Homo sapiens\nACGTACGTAC\n>Pan\nACGTACGTAA\n>Gorilla\nACGTACGAAC\n>Mouse\nACGAACGTAC\n"


def make_job(root: Path, name="job1", **settings) -> Path:
    j = root / name
    j.mkdir(parents=True)
    (j / "alignment.fasta").write_text(FASTA)
    s = AnalysisSettings(ngen=100000, outgroup="Mouse", **settings)
    (j / "settings.json").write_text(json.dumps(s.to_dict()))
    (j / "READY").write_text("")
    return j


# ---------- alignments ----------

def test_fasta_to_nexus_and_safe_names():
    a = nexus.read(FASTA)
    assert a.names[0] == "Homo_sapiens" and a.renamed == {"Homo_sapiens": "Homo sapiens"}
    assert a.guess_data_type() == "dna"
    t = nexus.to_nexus(a, "dna")
    assert "dimensions ntax=4 nchar=10;" in t and "format datatype=dna missing=? gap=-;" in t


def test_interleaved_nexus():
    t = "#NEXUS\nbegin data;\nmatrix\nA ACGT\nB ACGA\nC ACGG\nD ACGC\n\nA TT\nB TT\nC TA\nD TC\n;\nend;"
    a = nexus.read(t)
    assert a.seqs[0] == "ACGTTT" and a.nchar == 6


@pytest.mark.parametrize("bad", [">a\nAC\n>b\nACG\n>c\nAC\n>d\nAC\n", ">a\nAC\n>b\nAC\n", "hello"])
def test_bad_alignments(bad):
    with pytest.raises(nexus.AlignmentError):
        nexus.read(bad)


def test_protein_guess():
    a = nexus.read(">a\nMKLV\n>b\nMKLI\n>c\nMRLV\n>d\nMKEV\n")
    assert a.guess_data_type() == "protein"


# ---------- jobs ----------

def test_job_runs_with_modelfinder(tmp_path):
    j = make_job(tmp_path)
    assert Job(j, MB, IQ).run(poll=0) == "done"
    st = read_status(j)
    assert st["state"] == "done" and st["modelfinder_model"] == "HKY+F+G4"
    assert st["progress"]["generation"] == 100000 and st["progress"]["asdsf"] == 0.009
    nex = (j / "seen_job.nex").read_text()
    assert "lset nst=2 rates=gamma ngammacat=4;" in nex  # from ModelFinder
    assert "outgroup Mouse;" in nex and "Homo_sapiens" in nex
    assert json.loads((j / "renamed_taxa.json").read_text()) == {"Homo_sapiens": "Homo sapiens"}


def test_stopped_early(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_MB_STOP", "1")
    j = make_job(tmp_path, use_modelfinder=False)
    assert Job(j, MB, IQ).run(poll=0) == "stopped_early"


@pytest.fixture(autouse=True)
def no_resume_wait(monkeypatch):
    monkeypatch.setattr("drdila.server.runner.RESUME_WAIT", 0)


def test_failure_keeps_log_tail(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_MB_CRASH", "always")
    j = make_job(tmp_path, use_modelfinder=False)
    assert Job(j, MB, IQ).run(poll=0) == "failed"
    st = read_status(j)
    assert "exit code 3" in st["error"] and any("split frequencies" in x for x in st["log_tail"])
    assert st["auto_resumes"] == 3  # it tried to carry on from the checkpoint first


def test_mrbayes_stopping_mid_run_continues_from_checkpoint(tmp_path, monkeypatch):
    """MrBayes killed or crashed halfway: the run carries on from its checkpoint, nothing lost."""
    monkeypatch.setenv("FAKE_MB_CRASH", "1")  # crashes once, at generation 50000
    j = make_job(tmp_path, use_modelfinder=False)
    assert Job(j, MB, IQ).run(poll=0) == "done"
    st = read_status(j)
    assert st["auto_resumes"] == 1 and st["resumed"] is True and "exit code 3" in st["last_interruption"]
    assert "append=yes" in (j / "seen_job.nex").read_text()
    out = (j / "mrbayes.out").read_text()
    assert out.count("Chain results") == 2  # both parts kept in the log


def test_resume_after_power_cut(tmp_path):
    j = make_job(tmp_path, use_modelfinder=False)
    (j / "drdila.ckp").write_text(CKP)
    (j / "status.json").write_text(json.dumps({"state": "running"}))
    assert Job(j, MB, IQ).run(poll=0) == "done"
    nex = (j / "seen_job.nex").read_text()
    assert "append=yes" in nex and "log start filename=drdila.log append;" in nex
    assert read_status(j)["resumed"] is True


def test_cancel(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_MB_DELAY", "0.2")
    j = make_job(tmp_path, use_modelfinder=False)
    threading.Timer(0.3, lambda: (j / "CANCEL").write_text("")).start()
    assert Job(j, MB, IQ).run(poll=0) == "cancelled"


def test_invalid_settings_fail_cleanly(tmp_path):
    j = make_job(tmp_path, use_modelfinder=False, nruns=1)  # stoprule needs 2 runs
    assert Job(j, MB, IQ).run() == "failed"
    assert "2 runs" in read_status(j)["error"]


def test_queue_order_and_serve_once(tmp_path):
    a = make_job(tmp_path, "a", use_modelfinder=False)
    time.sleep(0.02)
    b = make_job(tmp_path, "b", use_modelfinder=False)
    (b / "status.json").write_text(json.dumps({"state": "running"}))  # interrupted job goes first
    (tmp_path / "c").mkdir()  # not READY: ignored
    assert next_job(tmp_path) == b
    serve(tmp_path, MB, IQ, once=True)
    assert read_status(a)["state"] == "done" and read_status(b)["state"] == "done"
    assert next_job(tmp_path) is None
    assert (tmp_path / "server.json").exists()


def test_failed_run_gives_mrbayes_reason():
    from drdila.server.runner import mrbayes_reason
    tail = ["   Setting calibration", "   Could not find taxon or constraint 'root'", "   Error when setting parameter \"Calibrate\" (2)",
            "   Error in command \"Calibrate\"", "   The error occurred when reading char. 20-24"]
    assert mrbayes_reason(tail, 1) == ("The analysis stopped: Could not find taxon or constraint 'root' "
                                       '(Error when setting parameter "Calibrate" (2))')
    assert "exit code 1" in mrbayes_reason(["no clue"], 1)


def test_run_on_this_computer_has_no_beagle(tmp_path):
    from drdila.server.runner import run_here
    j = make_job(tmp_path, use_modelfinder=False, use_gpu=True)  # the settings file can't turn the GPU on here
    assert run_here(j, MB, IQ) == "done"
    nex = (j / "seen_job.nex").read_text()
    assert "beagle" not in nex.lower()


def test_gpu_service_always_uses_beagle(tmp_path):
    j = make_job(tmp_path, use_modelfinder=False)  # use_gpu False in the file: the GPU computer still uses it
    assert Job(j, MB, IQ).run(poll=0) == "done"
    assert "set usebeagle=yes beagledevice=gpu" in (j / "seen_job.nex").read_text()


def test_resummarise_on_this_computer(tmp_path):
    from drdila.server.runner import resummarise
    j = make_job(tmp_path, use_modelfinder=False)
    assert Job(j, MB, IQ, gpu=False).run(poll=0) == "done"
    s = AnalysisSettings(burninfrac=0.3, outgroup="Mouse")
    resummarise(j, s, MB)
    t = (j / "resummarise.nex").read_text()
    assert "mcmc " not in t and "outgroup Mouse;" in t and "sumt filename=drdila burninfrac=0.3" in t
    assert t.index("#NEXUS") < t.index("begin mrbayes;")


def test_modelfinder_gets_a_clean_fasta(tmp_path):
    """IQ-TREE rejects some NEXUS files MrBayes reads (found with primates.nex on Windows CI)."""
    j = make_job(tmp_path, delete_taxa=["Gorilla"])
    assert Job(j, MB, IQ).run(poll=0) == "done"
    fa = (j / "modelfinder_input.fasta").read_text()
    assert fa.startswith(">Homo_sapiens\nACGTACGTAC\n") and "Gorilla" not in fa and ">Mouse" in fa


def test_cut_short_checkpoint_falls_back_to_the_previous_one(tmp_path):
    """Power cut while MrBayes was writing its checkpoint: continue from the one before."""
    j = make_job(tmp_path, use_modelfinder=False)
    (j / "drdila.ckp").write_text("#NEXUS\n[generation: 52000]\nbegin trees;\n  tree a = (A,")  # cut short
    (j / "drdila.ckp~").write_text(CKP)
    (j / "status.json").write_text(json.dumps({"state": "running"}))
    assert Job(j, MB, IQ).run(poll=0) == "done"
    assert "append=yes" in (j / "seen_job.nex").read_text()


def test_no_usable_checkpoint_starts_again(tmp_path):
    j = make_job(tmp_path, use_modelfinder=False)
    (j / "drdila.ckp").write_text("#NEXUS\n[generation: 2000]\nbegin trees;")  # cut short, nothing before it
    (j / "status.json").write_text(json.dumps({"state": "running"}))
    assert Job(j, MB, IQ).run(poll=0) == "done"
    assert "append=yes" not in (j / "seen_job.nex").read_text()


def test_no_retry_once_mrbayes_had_finished(tmp_path, monkeypatch):
    """A failure after the sampling finished (in the summaries) is not retried from the checkpoint."""
    monkeypatch.setenv("FAKE_MB_FAIL_AFTER_DONE", "1")
    j = make_job(tmp_path, use_modelfinder=False)
    assert Job(j, MB, IQ).run(poll=0) == "failed"
    assert "auto_resumes" not in read_status(j)


@pytest.mark.parametrize("samplefreq,checkfreq,want", [(1000, 1000, 1000), (500, 1000, 1000), (5000, 1000, 5000),
                                                         (1000, 2500, 3000), (200, 1000, 1000)])
def test_checkpoint_falls_on_a_sample(samplefreq, checkfreq, want):
    """MrBayes can only continue from a checkpoint taken at a sampled generation."""
    from drdila.mrbayes_block import build, checkpoint_every
    s = AnalysisSettings(samplefreq=samplefreq, checkfreq=checkfreq, outgroup="A")
    assert checkpoint_every(s) == want and want % samplefreq == 0
    assert f"checkfreq={want} " in build(s, run_name="drdila")
