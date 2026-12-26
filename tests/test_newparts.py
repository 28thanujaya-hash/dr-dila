"""The pieces behind the new screens: the list of runs, the verdict on a run, and bug reports."""
import json
import time
from pathlib import Path

import pytest

from drdila import verdict
from drdila.history import History, Run
from drdila.settings import AnalysisSettings

PSTAT = ("ID\tMean\tVariance\tLower\tUpper\tMedian\tminESS\tavgESS\tPSRF\n"
         "TL\t1.2\t0.01\t1.0\t1.4\t1.2\t41\t60\t1.084\n"
         "alpha\t0.4\t0.01\t0.3\t0.5\t0.4\t512\t900\t1.001\n")


# ---- the list of earlier runs ----

def test_runs_are_kept_newest_first(tmp_path):
    h = History(tmp_path / "runs.json")
    assert h.all() == []
    for i in range(3):
        h.save(Run(job_id=f"job-{i}", on_gpu=False, file=f"/data/aln{i}.fasta", settings={}, state="running",
                   started=1000 + i))
    assert [r.job_id for r in h.all()] == ["job-2", "job-1", "job-0"]
    assert h.get("job-1").name == "aln1.fasta"
    assert h.get("nothing") is None


def test_a_run_is_updated_in_place(tmp_path):
    h = History(tmp_path / "runs.json")
    h.save(Run(job_id="job-1", on_gpu=True, file="/data/a.nex", settings={"method": "bayesian"},
               state="queued", started=time.time()))
    h.update("job-1", state="done", results_dir="/results/a")
    again = History(tmp_path / "runs.json")  # read back from the file, as the next start would
    assert len(again.all()) == 1
    r = again.get("job-1")
    assert r.state == "done" and r.results_dir == "/results/a" and r.method == "bayesian"
    assert r.on_gpu is True


def test_the_list_does_not_grow_for_ever(tmp_path):
    h = History(tmp_path / "runs.json")
    for i in range(60):
        h.save(Run(job_id=f"job-{i}", on_gpu=False, file="a.nex", settings={}, state="done", started=i))
    assert len(h.all()) == 50 and h.all()[0].job_id == "job-59"


def test_an_unreadable_list_is_not_fatal(tmp_path):
    f = tmp_path / "runs.json"
    f.write_text("not json")
    h = History(f)
    assert h.all() == []
    h.save(Run(job_id="job-1", on_gpu=False, file="a.nex", settings={}, state="done", started=1))
    assert json.loads(f.read_text())[0]["job_id"] == "job-1"


# ---- does the tree deserve trust ----

def test_a_good_run_passes_all_three_checks(tmp_path):
    (tmp_path / "DILAS.pstat").write_text(PSTAT.replace("41", "540").replace("1.084", "1.004"))
    c = verdict.checks_of(str(tmp_path), 0.004, "DILAS")
    assert c.ess == 512 and c.psrf == pytest.approx(1.004) and c.asdsf == pytest.approx(0.004)
    assert c.good(0.01) and c.why(0.01) == ""  # nothing to warn about


def test_each_check_can_fail_on_its_own(tmp_path):
    (tmp_path / "DILAS.pstat").write_text(PSTAT)  # lowest ESS 41, highest PSRF 1.084
    c = verdict.checks_of(str(tmp_path), 0.0312, "DILAS")
    assert not c.good(0.01)
    why = c.why(0.01)
    assert "Continue" in why
    only_ess = verdict.Checks(asdsf=0.004, ess=41.0, psrf=1.0)
    assert not only_ess.good(0.01) and "effective sample size" in only_ess.why(0.01)
    only_psrf = verdict.Checks(asdsf=0.004, ess=500.0, psrf=1.2)
    assert not only_psrf.good(0.01) and "PSRF" in only_psrf.why(0.01)
    assert verdict.Checks(asdsf=0.03, ess=500.0, psrf=1.0).good(0.05)  # a looser target passes
    assert "did not agree" in c.headline(0.01)
    assert "too few samples" in only_ess.headline(0.01) and "same values" in only_psrf.headline(0.01)


def test_the_lowest_ess_and_the_highest_psrf_are_the_ones_shown(tmp_path):
    (tmp_path / "DILAS.pstat").write_text(PSTAT)
    c = verdict.read_pstat(tmp_path / "DILAS.pstat")
    assert c.ess == 41 and c.psrf == pytest.approx(1.084)


def test_no_results_yet_means_no_figures(tmp_path):
    c = verdict.checks_of(None, None)
    assert c.ess is None and c.psrf is None  # nothing is shown, and nothing is claimed
    assert verdict.read_pstat(tmp_path / "missing.pstat") == verdict.Checks()


# ---- what a bug report holds ----

def test_names_and_places_are_taken_out_of_an_error():
    from drdila.app.notice import safe_error
    text = ('Could not open file "C:\\\\Users\\\\dila\\\\Desktop\\\\SLCMV_AV1.nex" while reading Homo sapiens')
    out = safe_error(text, ["Homo sapiens", "Pan"])
    assert "SLCMV_AV1" not in out and "dila" not in out and "Homo sapiens" not in out
    assert "Could not open file" in out and "[removed]" in out


def test_typed_in_boxes_are_reported_as_used_or_not():
    from drdila.app.notice import settings_line
    s = AnalysisSettings()
    s.exclude_sites = "1-20 1801-1820"
    s.delete_taxa = ["Secret_isolate_7"]
    line = settings_line(s)
    assert "Secret_isolate_7" not in line and "1801" not in line
    assert "sites left out" in line  # that a box was used, never what was typed into it
    assert "no sites left out" in settings_line(AnalysisSettings())


def test_a_report_is_a_short_fixed_list():
    from drdila.app.notice import report_text
    t = report_text(settings=AnalysisSettings(), version="0.1.0 (build 91)", method="Bayesian (MrBayes 3.2.10)",
                    taxa=899, sites=2780, gpu=True, scale=1.0, reached="step 5,000", error="boom")
    assert "899 sequences" in t and "2780 sites" in t and "boom" in t
    assert "Report" in t and "GPU used" in t.replace(":", " ")
    assert len([line for line in t.splitlines() if line.strip()]) < 30


def test_the_choice_is_remembered_between_starts(tmp_path):
    from drdila.app.notice import Prefs
    p = Prefs.load(tmp_path / "prefs.json")
    assert not p.asked and not p.on
    p.save(True)
    again = Prefs.load(tmp_path / "prefs.json")
    assert again.asked and again.on
    again.save(False)
    assert Prefs.load(tmp_path / "prefs.json").asked and not Prefs.load(tmp_path / "prefs.json").on
