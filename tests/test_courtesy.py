"""The PC's own user comes first: full GPU when idle, half while someone uses it."""
import os
import signal
import subprocess
import time

from drdila.server.courtesy import Courtesy, Policy, idle_seconds
from drdila.server.runner import Job, read_status

from test_server import IQ, MB, make_job


def _state(pid: int) -> str:
    return open(f"/proc/{pid}/stat").read().split(")")[1].split()[0]  # R/S running, T stopped


def _child():
    return subprocess.Popen(["sleep", "30"], start_new_session=True)


def test_idle_pc_runs_at_full_speed():
    p, reports = _child(), []
    c = Courtesy(p.pid, reports.append, lambda: False, Policy(idle_minutes=5, check_every=0.2), idle=lambda: 3600)
    c.start()
    time.sleep(0.5)
    assert _state(p.pid) != "T" and reports[0] == {"gpu_share": "full"}
    c.finish(); c.join(2); p.kill()


def test_busy_pc_gets_half_the_time():
    p, reports, seen = _child(), [], []
    c = Courtesy(p.pid, reports.append, lambda: False,
                 Policy(idle_minutes=5, period=0.4, check_every=5, tick=0.01), idle=lambda: 10)
    c.start()
    end = time.time() + 2
    while time.time() < end:
        seen.append(_state(p.pid) == "T")
        time.sleep(0.005)
    c.finish(); c.join(2)
    assert reports[0] == {"gpu_share": "half"}
    assert 0.35 < sum(seen) / len(seen) < 0.65  # paused about half the time
    assert _state(p.pid) != "T"  # always left running at the end
    p.kill()


def test_unknown_idle_counts_as_in_use_and_switches_back():
    vals = iter([None] + [3600] * 100)
    c = Courtesy(0, lambda d: None, lambda: False, Policy(), idle=lambda: next(vals))
    assert c.pc_in_use() is True and c.pc_in_use() is False


def test_cancel_while_paused_resumes_first(tmp_path):
    p, flag = _child(), tmp_path / "CANCEL"
    c = Courtesy(p.pid, lambda d: None, flag.exists, Policy(period=10, busy_share=0.01, tick=0.01), idle=lambda: 0)
    c.start(); time.sleep(0.3)
    assert _state(p.pid) == "T"
    flag.write_text("")
    c.join(2)
    assert _state(p.pid) != "T"
    p.kill()


def test_job_with_sharing_reports_and_clears(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_MB_DELAY", "0.05")
    j = make_job(tmp_path)
    seen = []
    job = Job(j, MB, IQ, Policy(period=0.1, check_every=0.2, tick=0.01), idle=lambda: 3600)
    orig = job.save
    job.save = lambda **kw: (seen.append(kw.get("gpu_share")), orig(**kw))[1]
    assert job.run(poll=0) == "done"
    assert "full" in seen and read_status(j)["gpu_share"] is None


def test_idle_file_from_windows_helper(tmp_path):
    f = tmp_path / "idle.txt"
    f.write_text("42.5\r\n")
    assert idle_seconds(f) == 42.5
    old = time.time() - 600
    os.utime(f, (old, old))
    assert idle_seconds(f) == float("inf")  # helper stopped: nobody logged in
