import json
import threading
import time
from pathlib import Path

import pytest

from drdila import nexus
from drdila.server.runner import Job, next_job, read_status, sample_files, serve, tree_files
from drdila.settings import AnalysisSettings

FAKES = Path(__file__).parent / "fakes"
MB, IQ = str(FAKES / "mb"), str(FAKES / "iqtree2")
CKP = "#NEXUS\n[generation: 50000]\nbegin mrbayes;\nend;\n\n"


def previous_samples(j: Path, gen=50000, samplefreq=1000, nruns=2) -> None:
    """The .p files an interrupted MrBayes run leaves behind, matching its checkpoint."""
    stems = ["drdila"] if nruns == 1 else [f"drdila.run{i}" for i in range(1, nruns + 1)]
    for stem in stems:
        rows = "".join(f"{g}\t-5700.000\t1.000000\n" for g in range(0, gen + 1, samplefreq))
        (j / (stem + ".p")).write_text("[ID: 0000000000]\nGen\tLnL\tTL\n" + rows)
        trees = "".join(f"   tree gen.{g} = [&U] ((A:0.1,B:0.1):0.1,C:0.1,D:0.1);\n"
                        for g in range(0, gen + 1, samplefreq))
        (j / (stem + ".t")).write_text("#NEXUS\nbegin trees;\n" + trees)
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
    previous_samples(j)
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
    previous_samples(j)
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


# ---------- a previous attempt that cannot be continued ----------

def interrupted(tmp_path, name="job1", **settings) -> Path:
    """A job that looks interrupted mid-run, with a checkpoint and sample files."""
    j = make_job(tmp_path, name, use_modelfinder=False, **settings)
    (j / "drdila.ckp").write_text(CKP)
    previous_samples(j, samplefreq=settings.get("samplefreq", 1000))
    (j / "settings.used.json").write_text((j / "settings.json").read_text())
    (j / "status.json").write_text(json.dumps({"state": "running"}))
    return j


@pytest.mark.parametrize("broken,why", [
    ("missing_p", "missing"),
    ("few_samples", "enough samples"),
    ("wrong_samplefreq", "do not match the checkpoint"),
])
def test_output_that_mrbayes_could_not_append_to_starts_again(tmp_path, broken, why):
    """Instead of MrBayes's "Error appending to previous run", DILAS starts the run again."""
    from drdila.server.runner import resume_problem
    j = interrupted(tmp_path)
    if broken == "missing_p":
        (j / "drdila.run2.p").unlink()
    elif broken == "few_samples":
        for n in (1, 2):
            (j / f"drdila.run{n}.p").write_text("[ID: 0]\nGen\tLnL\n0\t-5700.0\n")
    else:  # the user changed "save a tree every" between attempts
        previous_samples(j, samplefreq=5000)
    assert why in resume_problem(j, AnalysisSettings(ngen=100000, samplefreq=1000))
    assert Job(j, MB, IQ).run(poll=0) == "done"
    nex = (j / "seen_job.nex").read_text()
    assert "append=yes" not in nex  # it started from the beginning instead
    st = read_status(j)
    assert why in st["note"] and st["progress"]["generation"] == 100000
    kept = j / "previous-attempt-1"  # nothing was deleted
    assert kept.is_dir() and (kept / "drdila.ckp").exists()


def test_a_good_previous_attempt_is_continued(tmp_path):
    j = interrupted(tmp_path)
    from drdila.server.runner import resume_problem
    assert resume_problem(j, AnalysisSettings(ngen=100000, samplefreq=1000)) is None
    assert Job(j, MB, IQ).run(poll=0) == "done"
    assert "append=yes" in (j / "seen_job.nex").read_text()
    assert not (j / "previous-attempt-1").exists() and read_status(j).get("note") is None


def test_starting_again_is_not_repeated_for_ever(tmp_path):
    from drdila.server.runner import MAX_FRESH_RESTARTS
    j = interrupted(tmp_path)
    (j / "drdila.run1.p").unlink()
    (j / "status.json").write_text(json.dumps({"state": "running", "fresh_restarts": MAX_FRESH_RESTARTS}))
    assert Job(j, MB, IQ).run(poll=0) == "failed"
    assert "could not be continued" in read_status(j)["error"]


def test_settings_cannot_change_under_a_continued_run(tmp_path):
    """The run carries on with the settings it started with, whatever the settings file says now."""
    j = interrupted(tmp_path)
    s = AnalysisSettings(ngen=100000, outgroup="Mouse", use_modelfinder=False, nchains=8)
    (j / "settings.json").write_text(json.dumps(s.to_dict()))  # changed after the run started
    assert Job(j, MB, IQ).run(poll=0) == "done"
    assert "nchains=4" in (j / "seen_job.nex").read_text()


def test_the_append_error_is_explained_in_plain_english():
    from drdila.server.runner import mrbayes_reason
    tail = ["   2. Check (and modify) the number in [generation: number] at line 3 of the .ckp file",
            "      Such deviations may happen if ngen was not divisible by samplefreq.",
            "       Error appending to previous run"]
    out = mrbayes_reason(tail, 1)
    assert "samplefreq" not in out and "could not carry on from where it stopped" in out


@pytest.mark.parametrize("ngen,samplefreq,want", [(100000, 1000, 100000), (99999, 1000, 100000), (12000, 5000, 15000)])
def test_run_length_is_a_whole_number_of_samples(ngen, samplefreq, want):
    """MrBayes cannot continue a run whose last generation was not sampled."""
    from drdila.mrbayes_block import build, generations
    s = AnalysisSettings(ngen=ngen, samplefreq=samplefreq, outgroup="A")
    assert generations(s) == want and want % samplefreq == 0
    assert f"ngen={want} " in build(s, run_name="drdila")


# ---------- repairing an interrupted run instead of starting over ----------

def test_a_power_cut_is_repaired_and_the_run_carries_on(tmp_path):
    """The work so far is worth days, so uneven files are trimmed back into step, not thrown away."""
    from drdila.server.runner import repair_previous, resume_problem
    j = interrupted(tmp_path)
    t = j / "drdila.run2.t"
    t.write_text(t.read_text()[:-20])  # the power went off while MrBayes was writing a tree
    s = AnalysisSettings(ngen=100000, samplefreq=1000)
    assert repair_previous(j, s) == 49000  # the last whole sample every file shares
    assert resume_problem(j, s) is None
    assert "[generation: 49000]" in (j / "drdila.ckp").read_text()  # MrBayes's own remedy
    for f in list(sample_files(j, 2)) + list(tree_files(j, 2)):
        assert f.read_text().rstrip().endswith((";", "1.000000"))
        assert "50000" not in f.read_text()
    # and the whole way through: a second job, broken the same way, repaired by the run itself
    k = interrupted(tmp_path, name="job2")
    t = k / "drdila.run2.t"
    t.write_text(t.read_text()[:-20])
    assert Job(k, MB, IQ).run(poll=0) == "done"
    assert "append=yes" in (k / "seen_job.nex").read_text()  # continued, not restarted
    st = read_status(k)
    assert "carried on from step 49,000" in st["note"] and not (k / "previous-attempt-1").exists()


MCMC = "[ID: 0]\nGen\tAvgStdDev(s)\n" + "".join(f"{g}\t0.05\n" for g in range(1000, 50001, 1000))


@pytest.mark.parametrize("name", ["drdila.mcmc", "drdila.run1.p", "drdila.run2.t"])
def test_zero_bytes_after_a_power_cut_are_cut_off(tmp_path, name):
    """MrBayes crashes (exit code -11) on them; no sample is lost by removing them."""
    j = interrupted(tmp_path)
    (j / "drdila.mcmc").write_text(MCMC)
    whole = (j / name).read_bytes()
    (j / name).write_bytes(whole + b"\0" * 586)
    seen = {}

    class Watch(Job):
        def prepare(self, resume):  # what MrBayes is about to be given
            seen.update(resume=resume, data=(j / name).read_bytes())
            return super().prepare(resume)

    assert Watch(j, MB, IQ).run(poll=0) == "done"
    assert seen == {"resume": True, "data": whole}
    assert (j / f"{name}.damaged-1").read_bytes() == whole + b"\0" * 586  # nothing was deleted
    assert not (j / "previous-attempt-1").exists()


def test_zero_bytes_inside_a_sample_wind_the_run_back(tmp_path):
    from drdila.server.runner import trim_damaged_ends
    j = interrupted(tmp_path)
    p = j / "drdila.run1.p"
    p.write_bytes(p.read_bytes()[:-6] + b"\0" * 100)
    assert trim_damaged_ends(j, 2) == ["drdila.run1.p"]
    assert p.read_text().endswith("1.000000\n") and "50000" not in p.read_text()
    assert trim_damaged_ends(j, 2) == []  # and a sound file is left alone
    assert Job(j, MB, IQ).run(poll=0) == "done"
    assert "carried on from step 49,000" in read_status(j)["note"]


def test_a_run_with_nothing_worth_keeping_is_not_repaired(tmp_path):
    from drdila.server.runner import repair_previous
    j = interrupted(tmp_path)
    for f in list(sample_files(j, 2)) + list(tree_files(j, 2)):  # only the first sample
        f.write_text("\n".join(f.read_text().splitlines()[:3]) + "\n")
    assert repair_previous(j, AnalysisSettings(ngen=100000, samplefreq=1000)) is None
    assert Job(j, MB, IQ).run(poll=0) == "done"
    assert "append=yes" not in (j / "seen_job.nex").read_text()


def test_repair_leaves_a_sound_run_alone(tmp_path):
    from drdila.server.runner import repair_previous
    j = interrupted(tmp_path)
    before = (j / "drdila.run1.t").read_text()
    assert repair_previous(j, AnalysisSettings(ngen=100000, samplefreq=1000)) == 50000
    assert (j / "drdila.run1.t").read_text() == before
    assert "[generation: 50000]" in (j / "drdila.ckp").read_text()


# ---------- putting an earlier attempt back ----------

def test_repair_winds_back_to_the_last_saved_tree(tmp_path):
    """The real case: the checkpoint sits between two saved trees (checkfreq is not samplefreq)."""
    from drdila.server.runner import repair_previous, resume_problem
    j = interrupted(tmp_path, samplefreq=5000)
    previous_samples(j, gen=50000, samplefreq=5000)
    (j / "drdila.ckp").write_text("#NEXUS\n[generation: 54000]\nbegin mrbayes;\nend;\n\n")
    s = AnalysisSettings(ngen=100000, samplefreq=5000)
    assert resume_problem(j, s).startswith("the checkpoint is at step 54,000")
    assert repair_previous(j, s) == 50000
    assert "[generation: 50000]" in (j / "drdila.ckp").read_text()
    assert resume_problem(j, s) is None


def test_recover_puts_the_previous_attempt_back(tmp_path):
    from drdila.server.recover import recover
    j = interrupted(tmp_path)
    (j / "drdila.run1.p").unlink()                     # cannot be continued: it starts again
    assert Job(j, MB, IQ).run(poll=0) == "done"
    assert (j / "previous-attempt-1").is_dir()
    restarted = (j / "drdila.run1.t").read_text()

    out = recover(j)
    assert "previous-attempt-1 is back" in out and not (j / "previous-attempt-1").exists()
    assert (j / "restarted-1" / "drdila.run1.t").read_text() == restarted  # kept, not deleted
    assert (j / "drdila.ckp").read_text() == CKP and (j / "drdila.run2.p").exists()
    st = read_status(j)
    assert st["state"] == "running" and "error" not in st

    # the service picks the job up again, with the earlier attempt in front of it
    assert Job(j, MB, IQ).run(poll=0) == "done"


def test_recover_then_continue(tmp_path):
    """Put back an attempt that can be continued, and the run goes on from its checkpoint."""
    from drdila.server.recover import recover
    j = interrupted(tmp_path)
    kept = j / "previous-attempt-1"  # as a restart would have left it
    kept.mkdir()
    for f in sorted(j.iterdir()):
        if f.is_file() and f.name.startswith("drdila."):
            f.rename(kept / f.name)
    recover(j)
    assert Job(j, MB, IQ).run(poll=0) == "done"
    assert "append=yes" in (j / "seen_job.nex").read_text()
    assert read_status(j)["resumed"] is True


def test_recover_refuses_when_there_is_nothing_to_put_back(tmp_path):
    from drdila.server.recover import recover
    j = interrupted(tmp_path)
    with pytest.raises(SystemExit):
        recover(j)


def test_recover_picks_the_attempt_that_got_furthest(tmp_path):
    """Restarted twice: previous-attempt-2 may hold minutes, previous-attempt-1 days."""
    from drdila.server.recover import best_attempt, recover
    j = interrupted(tmp_path)
    for n, gen in ((1, 1354000), (2, 12000)):
        d = j / f"previous-attempt-{n}"
        d.mkdir()
        (d / "drdila.ckp").write_text(f"#NEXUS\n[generation: {gen}]\nbegin mrbayes;\nend;\n\n")
        (d / "drdila.run1.p").write_text(f"[ID: 0]\nGen\tLnL\n{gen}\t-1.0\n")
    assert best_attempt(j).name == "previous-attempt-1"
    assert "step 1,354,000" in recover(j)
    assert "[generation: 1354000]" in (j / "drdila.ckp").read_text()
    assert (j / "previous-attempt-2").is_dir()  # the lesser one is left where it is


# ---------- continuing a run that has ended ----------

def test_continue_run_asks_for_more_steps_and_restarts_the_job(tmp_path):
    from drdila.server.runner import continue_run
    j = make_job(tmp_path, use_modelfinder=False)
    (j / "status.json").write_text(json.dumps({"state": "done", "finished": 1.0, "error": "none",
                                               "progress": {"generation": 100000, "total": 100000,
                                                            "finished": True}}))
    (j / "CANCEL").write_text("")
    (j / "READY").unlink()
    continue_run(j, ngen=500000, stoprule=False, stopval=None)
    used = json.loads((j / "settings.used.json").read_text())
    st = read_status(j)
    assert used["ngen"] == 500000 and used["stoprule"] is False
    assert st["state"] == "running" and st["continued"] is True
    assert st["progress"]["total"] == 500000 and not st["progress"]["finished"]
    assert not st.get("error") and st.get("finished") in (0, None)
    assert not (j / "CANCEL").exists() and (j / "READY").exists()  # the service picks it up again


def test_continue_run_refuses_a_total_the_run_has_already_passed(tmp_path):
    """MrBayes itself errors when the new total is not past the steps already done."""
    from drdila.server.runner import continue_run
    j = make_job(tmp_path, use_modelfinder=False)
    (j / "status.json").write_text(json.dumps({"state": "done", "progress": {"generation": 100000}}))
    for total in (50000, 100000):
        with pytest.raises(ValueError):
            continue_run(j, ngen=total)
    continue_run(j, ngen=100001)  # one more step is enough


def test_a_new_total_is_kept_when_the_run_has_to_start_again(tmp_path):
    """With no checkpoint yet, the run starts over from settings.json, which must hold the new total."""
    from drdila.server.runner import continue_run
    j = make_job(tmp_path, use_modelfinder=False, stopval=0.01)
    (j / "status.json").write_text(json.dumps({"state": "cancelled", "progress": {"generation": 0}}))
    continue_run(j, ngen=300000)
    first = json.loads((j / "settings.json").read_text())
    assert first["ngen"] == 300000 and first["stopval"] == 0.01


def test_continue_run_keeps_the_settings_the_run_really_used(tmp_path):
    from drdila.server.runner import continue_run
    j = make_job(tmp_path, use_modelfinder=False, nchains=4)
    used = AnalysisSettings(ngen=100000, outgroup="Mouse", nchains=8, use_modelfinder=False)
    (j / "settings.used.json").write_text(json.dumps(used.to_dict()))
    (j / "status.json").write_text(json.dumps({"state": "stopped_early", "progress": {"generation": 40000}}))
    continue_run(j, ngen=200000, stoprule=True, stopval=0.05)
    again = json.loads((j / "settings.used.json").read_text())
    assert again["nchains"] == 8  # the model it actually ran with, not the one on the Home screen
    assert again["stopval"] == 0.05 and again["ngen"] == 200000


def test_cancel_ends_an_analysis_that_ignores_the_polite_stop(tmp_path):
    """MrBayes catches the polite signal and can carry on: DILAS ends it rather than waiting."""
    import subprocess
    import sys
    from drdila.server.runner import _CancelWatch
    code = ("import signal, time\n"
            "signal.signal(signal.SIGTERM, lambda *a: None)\n"  # as MrBayes does
            "time.sleep(60)\n")
    import drdila.server.runner as R
    was, R.STOP_WAIT = R.STOP_WAIT, 1.0
    proc = subprocess.Popen([sys.executable, "-c", code], start_new_session=True)
    flag = tmp_path / "CANCEL"
    said = []
    watch = _CancelWatch(proc, flag, lambda: said.append("stopping"), every=0.05)
    watch.start()
    flag.write_text("")
    try:
        assert proc.wait(timeout=20) != 0  # it was ended, not left running
    finally:
        R.STOP_WAIT = was
        watch.finish()
        if proc.poll() is None:
            proc.kill()
    assert said == ["stopping"]  # and the screen was told as soon as the stop was asked for
