"""What leaves a run's folder is called DILAS; inside the folder nothing changes."""
import json
import re
from pathlib import Path

from drdila import names
from drdila.client.local import LocalComputer
from drdila.mrbayes_block import build
from drdila.settings import AnalysisSettings, Partition

ROOT = Path(__file__).resolve().parents[1]


def finished(tmp_path):
    d = tmp_path / "runs" / "j1"
    d.mkdir(parents=True)
    (d / "drdila.con.tre").write_text("new tree")
    (d / "job.nex").write_text("  mcmc filename=drdila;\n  partition drdila = 1: a;\n")
    (d / "status.json").write_text(json.dumps({"state": "done", "note": "missing (drdila.run1.p)"}))
    return LocalComputer(tmp_path / "runs"), d


def test_results_are_named_dilas_and_agree_with_each_other(tmp_path):
    pc, d = finished(tmp_path)
    before = {f.name: f.read_bytes() for f in d.iterdir()}
    out = tmp_path / "out"
    out.mkdir()
    (out / "drdila.con.tre").write_text("copied by an earlier build")
    pc.fetch_results("j1", out)
    assert {f.name for f in out.iterdir()} == {"DILAS.con.tre", "job.nex", "status.json"}
    assert (out / "DILAS.con.tre").read_text() == "new tree"
    assert (out / "job.nex").read_text() == "  mcmc filename=DILAS;\n  partition DILAS = 1: a;\n"
    assert {f.name: f.read_bytes() for f in d.iterdir()} == before  # the run's own folder is untouched


def test_messages_say_dilas_but_paths_stay_true(tmp_path):
    pc, _ = finished(tmp_path)
    assert pc.status("j1")["note"] == "missing (DILAS.run1.p)"
    for path in ("/opt/drdila/update.sh", "/home/drdila/drdila-jobs", "~/.drdila/config.json", "drdila-server"):
        assert names.shown(path) == path


def test_a_run_keeps_its_inside_name():
    s = AnalysisSettings(partitions=[Partition("a", "1-10"), Partition("b", "11-20")])
    inside, seen = build(s, run_name="drdila"), build(s, run_name="DILAS")
    assert "set partition = drdila;" in inside and "drdila" not in seen
    assert names.shown(inside) == seen


def test_old_name_is_not_written_anywhere_people_read():
    old = re.compile(r"\bdr\.? dila\b", re.I)
    files = [p for d in ("drdila", "docs", "installer") for p in (ROOT / d).rglob("*")
             if p.suffix in (".py", ".md", ".ps1", ".sh", ".cmd", ".txt", ".iss")] + list(ROOT.glob("*.md"))
    bad = [f"{p.name}: {line.strip()}" for p in files for line in p.read_text(encoding="utf-8").splitlines() if old.search(line)]
    # The installer names the old shortcuts only to remove them.
    assert [b for b in bad if not b.startswith("drdila.iss: ")] == []
