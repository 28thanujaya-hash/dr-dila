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
    assert {"status.json", "mrbayes.out", "job.nex", "settings.json", "DILAS.ckp"} <= names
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


# ---- runs on this computer ----

def test_local_computer_runs_and_restarts(tmp_path, monkeypatch):
    import json as _json
    from drdila.client import local as L
    launched = []
    lc = L.LocalComputer(runs=tmp_path / "runs", launch=lambda job: launched.append(job) or 999999)
    aln = tmp_path / "a.fasta"
    aln.write_text(">A\nACGT\n>B\nACGA\n>C\nACTT\n>D\nAGGT\n")
    from drdila.settings import AnalysisSettings
    job = lc.submit(aln, AnalysisSettings(outgroup="D"), None)
    d = tmp_path / "runs" / job
    assert (d / "READY").exists() and (d / "alignment.fasta").exists() and launched == [d]
    assert (d / "runner.pid").read_text() == "999999"
    # A run that was going when the computer was shut down is started again (it resumes from its checkpoint).
    (d / "status.json").write_text(_json.dumps({"state": "running"}))
    monkeypatch.setattr(L, "_alive", lambda pid: False)
    assert lc.status(job)["state"] == "running" and len(launched) == 2
    monkeypatch.setattr(L, "_alive", lambda pid: True)
    lc.status(job)
    assert len(launched) == 2
    lc.cancel(job)
    assert (d / "CANCEL").exists()
    (d / "drdila.con.tre").write_text("tree")
    got = lc.fetch_results(job, tmp_path / "out")
    assert (tmp_path / "out" / "DILAS.con.tre").exists() and any(p.name == "settings.json" for p in got)
    assert "this computer" in lc.error_report(job)


def test_a_local_run_is_not_kept_twice(tmp_path):
    """The samples stay in the job folder; only what she looks at is copied to her results folder."""
    import json as _json
    from drdila.client import local as L
    from drdila.settings import AnalysisSettings
    lc = L.LocalComputer(runs=tmp_path / "runs", launch=lambda job: 1)
    aln = tmp_path / "a.fasta"
    aln.write_text(">A\nACGT\n>B\nACGA\n>C\nACTT\n>D\nAGGT\n")
    job = lc.submit(aln, AnalysisSettings(outgroup="D"), None)
    d = tmp_path / "runs" / job
    for name in ("drdila.con.tre", "drdila.pstat", "drdila.log", "drdila.run1.p", "drdila.run1.t",
                 "drdila.ckp", "drdila.mcmc"):
        (d / name).write_text("x")
    got = {p.name for p in lc.fetch_results(job, tmp_path / "out")}
    assert "DILAS.con.tre" in got and "DILAS.pstat" in got
    assert not [n for n in got if n.endswith((".p", ".t", ".ckp", ".mcmc"))], got
    assert (d / "drdila.run1.p").exists()  # still there, for Continue and Re-summarise
    assert _json.loads((d / "settings.json").read_text())["outgroup"] == "D"


def test_local_continue_restarts_the_job(tmp_path):
    import json as _json
    from drdila.client import local as L
    from drdila.settings import AnalysisSettings
    launched = []
    lc = L.LocalComputer(runs=tmp_path / "runs", launch=lambda job: launched.append(job) or 7)
    aln = tmp_path / "a.fasta"
    aln.write_text(">A\nACGT\n>B\nACGA\n>C\nACTT\n>D\nAGGT\n")
    job = lc.submit(aln, AnalysisSettings(outgroup="D", ngen=100000), None)
    d = tmp_path / "runs" / job
    (d / "status.json").write_text(_json.dumps({"state": "cancelled", "progress": {"generation": 20000}}))
    lc.continue_run(job, 300000, False, None)
    assert _json.loads((d / "settings.used.json").read_text())["ngen"] == 300000
    assert lc.status(job)["state"] == "running" and len(launched) == 2


def test_gpu_continue_sends_the_settings_back(gpu, tmp_path):
    """The same wind-on, done over the link: read the job's own settings, change them, send them back."""
    import json as _json
    g, home = gpu
    d = home / "drdila-jobs" / "job1"
    d.mkdir(parents=True)
    (d / "settings.json").write_text(_json.dumps(AnalysisSettings(ngen=100000, outgroup="D").to_dict()))
    (d / "status.json").write_text(_json.dumps({"state": "done", "progress": {"generation": 100000}}))
    (d / "CANCEL").write_text("")
    g.continue_run("job1", 400000, True, 0.05)
    assert _json.loads((d / "settings.used.json").read_text())["ngen"] == 400000
    st = _json.loads((d / "status.json").read_text())
    assert st["state"] == "running" and st["continued"] is True
    assert not (d / "CANCEL").exists() and (d / "READY").exists()


def test_a_run_whose_folder_is_gone_is_reported_missing(gpu, tmp_path):
    from drdila.client.local import LocalComputer
    g, home = gpu
    launched = []
    here = LocalComputer(tmp_path / "runs", launch=lambda job: launched.append(job) or 1)
    assert g.status("old-1") == here.status("old-1") == {"state": "missing"} and not launched
    (home / "drdila-jobs" / "old-1").mkdir(parents=True)
    assert g.status("old-1") == {"state": "queued"}  # there, but not started yet


def test_gpu_computer_update_is_offered_only_when_it_is_older_and_free(tmp_path, monkeypatch):
    """The real shell command, run here against a made-up /opt/drdila."""
    import subprocess
    from drdila.client.connection import Config, GpuComputer
    src, jobs = tmp_path / "opt" / "src", tmp_path / "jobs"
    src.mkdir(parents=True)
    (jobs / "j").mkdir(parents=True)

    def git(*a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(src), *a],
                              check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "published build")
    built = git("rev-parse", "HEAD")
    git("commit", "-q", "--allow-empty", "-m", "a later change that made no build")
    (tmp_path / "opt" / "VERSION").write_text(git("rev-parse", "HEAD"))
    g = GpuComputer(Config(jobs_dir=str(jobs)))
    monkeypatch.setattr(g, "_ssh", lambda cmd, check_ok=True: subprocess.run(
        ["bash", "-c", cmd.replace("/opt/drdila", str(tmp_path / "opt"))], capture_output=True, text=True))
    assert not g.needs_update(built)  # ahead of the published build
    assert g.needs_update("f" * 40)
    (jobs / "j" / "status.json").write_text('{"state": "running"}')
    assert not g.needs_update("f" * 40)  # its updater would refuse
    (jobs / "j" / "status.json").write_text('{"state": "done"}')
    assert g.needs_update("f" * 40)
    assert not g.needs_update("; rm -rf x")
