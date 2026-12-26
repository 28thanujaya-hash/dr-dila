"""MrBayes on several processor threads (MPI), for runs on this computer.

The tests with the real engine need an MPI build of MrBayes, named by DRDILA_MB_MPI and DRDILA_MPIEXEC
(and the ordinary one by DRDILA_MB); without them only the logic is tested. The Windows installer build
runs installer/laptop/smoke_mpi.py with the programs it ships.
"""
import json
import os
import stat
import threading
import time
from pathlib import Path

import pytest

from drdila import citation
from drdila.client import local
from drdila.server import parallel, runner
from drdila.server.parallel import Mpi, processes_for
from drdila.server.runner import Job, read_status
from drdila.settings import AnalysisSettings

from test_server import IQ, MB, make_job


@pytest.mark.parametrize("chains, threads, want", [
    (8, 1, 1), (8, 2, 2), (8, 4, 4), (8, 8, 8), (8, 16, 8),  # never more than there are chains
    (8, 6, 4), (8, 7, 4), (8, 3, 3), (6, 4, 3), (1, 8, 1), (12, 8, 6)])
def test_processes(chains, threads, want):
    assert processes_for(chains, threads) == want


def test_windows_command_keeps_the_pc_usable(monkeypatch):
    monkeypatch.setattr(parallel.os, "name", "nt")
    cmd = Mpi("mb-mpi.exe", "mpiexec.exe").command("job.nex", 8)
    assert cmd[:3] == ["mpiexec.exe", "-n", "8"] and cmd[-2:] == ["mb-mpi.exe", "job.nex"]
    assert cmd[cmd.index("-priority") + 1] == "1"  # below normal


@pytest.fixture
def four_threads(monkeypatch):
    monkeypatch.setattr(runner, "threads", lambda: 4)


def launcher(tmp_path, body: str) -> Mpi:
    """A stand-in for mpiexec."""
    f = tmp_path / "mpiexec"
    f.write_text("#!/bin/sh\n" + body + "\n")
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return Mpi(MB, str(f))


RUN_IT = 'while [ $# -gt 2 ]; do shift; done; echo used >> used-mpi; exec "$1" "$2"'


@pytest.mark.skipif(os.name == "nt", reason="stand-in programs are shell scripts")
class TestWithStandIns:
    def test_run_uses_the_processes(self, tmp_path, four_threads):
        j = make_job(tmp_path)
        assert Job(j, "no-such-mb", IQ, gpu=False, mpi=launcher(tmp_path, RUN_IT)).run(poll=0) == "done"
        assert read_status(j)["processes"] == 4 and (j / "used-mpi").exists()

    def test_one_thread_uses_the_ordinary_engine(self, tmp_path, monkeypatch):
        monkeypatch.setattr(runner, "threads", lambda: 1)
        j = make_job(tmp_path)
        assert Job(j, MB, IQ, gpu=False, mpi=launcher(tmp_path, RUN_IT)).run(poll=0) == "done"
        assert read_status(j)["processes"] == 1 and not (j / "used-mpi").exists()

    @pytest.mark.parametrize("mpi", ["exit 5", None])
    def test_falls_back_when_it_does_not_start(self, tmp_path, four_threads, mpi):
        j = make_job(tmp_path)
        m = launcher(tmp_path, mpi) if mpi else Mpi(MB, str(tmp_path / "missing"))
        assert Job(j, MB, IQ, gpu=False, mpi=m).run(poll=0) == "done"
        st = read_status(j)
        assert st["processes"] == 1 and st["mpi_problem"] and not st.get("note")
        assert not list(j.glob("previous-attempt-*"))

    def test_stopping_mid_run_continues_in_parallel_then_alone(self, tmp_path, four_threads, monkeypatch):
        monkeypatch.setenv("FAKE_MB_CRASH", "always")
        monkeypatch.setattr(runner, "RESUME_WAIT", 0)
        j = make_job(tmp_path)
        assert Job(j, MB, IQ, gpu=False, mpi=launcher(tmp_path, RUN_IT)).run(poll=0) == "failed"
        assert (j / "used-mpi").read_text().count("used") == runner.AUTO_RESUMES  # the last try without
        assert read_status(j)["processes"] == 1


def test_engine_is_found_beside_the_installed_app(tmp_path, monkeypatch):
    monkeypatch.delenv("DRDILA_MB_MPI", raising=False)
    monkeypatch.delenv("DRDILA_MPIEXEC", raising=False)
    assert local.mpi_engine() is None
    monkeypatch.setattr(local.sys, "frozen", True, raising=False)
    monkeypatch.setattr(local.sys, "executable", str(tmp_path / "Dilas.exe"))
    assert local.mpi_engine() is None  # an incomplete copy runs as before
    d = tmp_path / "tools" / "mpi"
    d.mkdir(parents=True)
    for n in ("mb-mpi.exe", "mpiexec.exe"):
        (d / n).write_text("")
    assert local.mpi_engine() == Mpi(str(d / "mb-mpi.exe"), str(d / "mpiexec.exe"))


def test_citation_names_the_parallel_version_only_when_used():
    s = AnalysisSettings()
    assert "Altekar" not in citation.citation_text(s, None)
    text = citation.citation_text(s, None, parallel=True)
    assert "in its parallel (MPI) version (Altekar et al., 2004)" in text and "btg427" in text


# ---- the real engine ----
REAL = local.mpi_engine()
real = pytest.mark.skipif(os.name == "nt" or REAL is None or not os.environ.get("DRDILA_MB"), reason="no MPI build of MrBayes named")
DATA = Path(__file__).parent / "data" / "primates.nex"


def real_job(tmp_path, **kw) -> Job:
    s = AnalysisSettings(**{**dict(ngen=20_000, samplefreq=100, printfreq=500, diagnfreq=1000, checkfreq=1000,
                                   stoprule=False, use_modelfinder=False, seed=1, swapseed=1), **kw})
    j = tmp_path / "real"
    j.mkdir()
    (j / "alignment.nex").write_bytes(DATA.read_bytes())
    (j / "settings.json").write_text(json.dumps(s.to_dict()))
    return Job(j, os.environ["DRDILA_MB"], IQ, gpu=False, mpi=REAL)


@real
@pytest.mark.parametrize("kw", [{}, {"stepping_stone": True, "samplefreq": 50}, {"nruns": 1, "nchains": 3}],
                         ids=["mcmc", "stepping-stone", "3 chains"])
def test_real_run(tmp_path, four_threads, kw):
    job = real_job(tmp_path, **kw)
    assert job.run(poll=0) == "done", read_status(job.path)
    st = read_status(job.path)
    assert st["processes"] == (3 if "nchains" in kw else 4) and not st.get("mpi_problem")
    if "stepping_stone" not in kw:  # its steps are split 50 ways and end a little earlier
        assert st["progress"]["generation"] == 20_000


@real
def test_real_cancel_then_continue_with_another_number_of_processes(tmp_path, four_threads, monkeypatch):
    job = real_job(tmp_path, ngen=5_000_000)
    t = threading.Thread(target=job.run, kwargs={"poll": 0})
    t.start()
    while not (job.path / "drdila.ckp").exists() and t.is_alive():
        time.sleep(0.2)
    time.sleep(1)
    (job.path / "CANCEL").touch()
    t0 = time.time()
    t.join(40)
    assert not t.is_alive() and read_status(job.path)["state"] == "cancelled", read_status(job.path)
    assert time.time() - t0 < 25
    time.sleep(1)
    assert not [p for p in Path("/proc").glob("[0-9]*/cwd") if _cwd(p) == str(job.path)]  # nothing left running
    at = runner._ckp_generation(job.path / "drdila.ckp")
    (job.path / "CANCEL").unlink()
    runner.continue_run(job.path, ngen=(read_status(job.path)["progress"]["generation"] // 1000 + 20) * 1000)
    monkeypatch.setattr(runner, "threads", lambda: 2)
    again = Job(job.path, job.mb, IQ, gpu=False, mpi=REAL)
    assert again.run(poll=0) == "done", read_status(job.path)
    st = read_status(job.path)
    assert st["resumed"] and st["processes"] == 2 and st["progress"]["generation"] > at
    assert not list(job.path.glob("previous-attempt-*"))


def _cwd(p: Path) -> str:
    try:
        return os.readlink(p)
    except OSError:
        return ""
