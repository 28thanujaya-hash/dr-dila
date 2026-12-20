import json
from pathlib import Path

import pytest

from drdila.client.connection import UNREACHABLE, Config, GpuComputer, NotReady, Unreachable
from drdila.server.runner import serve
from drdila.settings import AnalysisSettings

FAKES = Path(__file__).parent / "fakes"
FASTA = ">Homo sapiens\nACGTACGTAC\n>Pan\nACGTACGTAA\n>Gorilla\nACGTACGAAC\n>Mouse\nACGAACGTAC\n"


@pytest.fixture
def gpu(tmp_path, monkeypatch):
    home = tmp_path / "gpu-home"
    home.mkdir()
    monkeypatch.setenv("FAKE_HOME", str(home))
    cfg = Config(host="gpu-pc", ssh=str(FAKES / "ssh"), scp=str(FAKES / "scp"), timeout=2)
    return GpuComputer(cfg), home


def aln(tmp_path):
    f = tmp_path / "my_alignment.fasta"
    f.write_text(FASTA)
    return f


def test_reachable(gpu, monkeypatch):
    g, _ = gpu
    assert g.reachable()
    monkeypatch.setenv("FAKE_SSH_DOWN", "1")
    assert not g.reachable()


def test_unreachable_message(gpu, tmp_path, monkeypatch):
    g, _ = gpu
    monkeypatch.setenv("FAKE_SSH_DOWN", "1")
    with pytest.raises(Unreachable) as e:
        g.submit(aln(tmp_path), AnalysisSettings(ngen=100000, use_modelfinder=False))
    assert str(e.value) == UNREACHABLE


def test_submit_refuses_must_fix(gpu, tmp_path):
    g, home = gpu
    with pytest.raises(NotReady):
        g.submit(aln(tmp_path), AnalysisSettings(nruns=1))
    assert not (home / "drdila-jobs").exists()


def test_full_round_trip(gpu, tmp_path):
    g, home = gpu
    s = AnalysisSettings(ngen=100000, use_modelfinder=False, outgroup="Mouse")
    job = g.submit(aln(tmp_path), s)
    remote = home / "drdila-jobs" / job
    assert (remote / "READY").exists() and (remote / "alignment.fasta").read_text() == FASTA
    assert not list((home / "drdila-jobs").glob("*.partial"))
    assert g.status(job) == {"state": "queued"}

    serve(home / "drdila-jobs", str(FAKES / "mb"), str(FAKES / "iqtree2"), once=True)
    st = g.status(job)
    assert st["state"] == "done" and st["progress"]["generation"] == 100000

    files = g.fetch_results(job, tmp_path / "results")
    names = {f.name for f in files}
    assert {"status.json", "mrbayes.out", "job.nex", "settings.json", "drdila.ckp"} <= names
    assert all(f.exists() for f in files)


def test_cancel_and_error_report(gpu, tmp_path):
    g, home = gpu
    job = g.submit(aln(tmp_path), AnalysisSettings(ngen=100000, use_modelfinder=False))
    g.cancel(job)
    assert (home / "drdila-jobs" / job / "CANCEL").exists()
    (home / "drdila-jobs" / job / "status.json").write_text(json.dumps(
        {"state": "failed", "error": "MrBayes stopped with exit code 3", "log_tail": ["line a", "line b"]}))
    rep = g.error_report(job)
    assert "exit code 3" in rep and "line b" in rep and "ACGT" not in rep


def test_config_save_load(tmp_path):
    p = tmp_path / "c.json"
    Config(host="home-gpu", user="dila").save(p)
    c = Config.load(p)
    assert c.target == "dila@home-gpu"


def test_resummarise_sends_the_data(gpu, tmp_path):
    """Dry run 2: sumt needs the matrix. The summary file must hold the data block, not just sump/sumt."""
    g, home = gpu
    j = home / "drdila-jobs" / "job1"
    j.mkdir(parents=True)
    (j / "job.nex").write_text("#NEXUS\nbegin data;\n  matrix\n  A ACGT\n  ;\nend;\n\nbegin mrbayes;\n"
                               "  set autoclose=yes;\n  outgroup Mouse;\n  mcmc ngen=1000;\nend;\n")
    g.cfg.mb = str(FAKES / "mb_summary")
    s = AnalysisSettings(burninfrac=0.3)
    g.resummarise("job1", s)
    nex = (j / "resummarise.nex").read_text()
    assert "begin data;" in nex and "outgroup Mouse;" in nex and "sumt filename=drdila burninfrac=0.3" in nex
    assert "mcmc" not in nex
    g.cfg.mb = "false"
    with pytest.raises(RuntimeError, match="Summarising again failed"):
        g.resummarise("job1", s)
