"""The maximum likelihood method: the IQ-TREE command, the run path, support values and citations."""

import json
import os
import shutil
import threading
from pathlib import Path

import pytest

from drdila import citation, iqtree_block as IQ, mlprogress, nexus, tree as T
from drdila.server.runner import Job, read_status, serve
from drdila.settings import AnalysisSettings, Constraint, Partition, SiteModel, switch_method
from drdila.validate import blocking, check

FAKES = Path(__file__).parent / "fakes"
MB, FAKE_IQ = str(FAKES / "mb"), str(FAKES / "iqtree2")
FASTA = (">Homo sapiens\nACGTACGTAC\n>Pan\nACGTACGTAA\n>Gorilla\nACGTACGAAC\n>Mouse\nACGAACGTAC\n")
REAL_IQ = os.environ.get("DRDILA_IQTREE") or shutil.which("iqtree2")


def ml_settings(**kw) -> AnalysisSettings:
    s = AnalysisSettings(**kw)
    switch_method(s, "ml")
    return s


def make_job(root: Path, name="job1", fasta=FASTA, **kw) -> Path:
    j = root / name
    j.mkdir(parents=True)
    (j / "alignment.fasta").write_text(fasta)
    (j / "settings.json").write_text(json.dumps(ml_settings(**kw).to_dict()))
    (j / "READY").write_text("")
    return j


# ---------- sites ----------

def test_parse_sites_handles_ranges_steps_and_the_last_site():
    assert IQ.parse_sites("1-5", 10) == [1, 2, 3, 4, 5]
    assert IQ.parse_sites("3 7", 10) == [3, 7]
    assert IQ.parse_sites("1-9\\3", 10) == [1, 4, 7]
    assert IQ.parse_sites("8-.", 10) == [8, 9, 10]
    assert IQ.parse_sites("5-20", 10) == [5, 6, 7, 8, 9, 10]  # past the end is cut


def test_parse_sites_rejects_nonsense():
    with pytest.raises(IQ.InvalidSettings):
        IQ.parse_sites("one to five", 10)
    with pytest.raises(IQ.InvalidSettings):
        IQ.parse_sites("9-2", 10)


def test_site_ranges_keeps_even_steps_short():
    assert IQ.site_ranges([1, 2, 3, 7]) == "1-3 7"
    assert IQ.site_ranges(list(range(1, 100, 3))) == "1-97\\3"
    assert IQ.site_ranges([4]) == "4"


def test_excluded_sites_are_cut_out_of_the_alignment():
    a = nexus.read(FASTA)
    s = ml_settings(exclude_sites="1-3")
    text = IQ.alignment_text(a, s)
    assert ">Homo_sapiens\nTACGTAC\n" in text
    assert len(nexus.read_fasta(text).seqs[0]) == 7


def test_sequences_left_out_are_not_written():
    a = nexus.read(FASTA + ">Lemur\nACGTACGTAC\n")
    s = ml_settings(delete_taxa=["Mouse"])
    text = IQ.alignment_text(a, s)
    assert "Mouse" not in text
    assert len(nexus.read_fasta(text).names) == 4


def test_partition_sites_move_when_sites_are_left_out():
    a = nexus.read(FASTA)
    s = ml_settings(exclude_sites="1-2", partitions=[Partition("first", "1-5"), Partition("rest", "6-10")])
    text = IQ.partition_text(s, a.nchar)
    assert "charset first = 1-3;" in text  # sites 3, 4, 5 became 1, 2, 3
    assert "charset rest = 4-8;" in text


def test_codon_positions_stay_short_in_the_partition_file():
    s = ml_settings(partitions=[Partition("pos1", "1-99\\3")])
    assert "charset pos1 = 1-97\\3;" in IQ.partition_text(s, 99)


def test_a_partition_with_nothing_left_is_an_error():
    s = ml_settings(exclude_sites="1-5", partitions=[Partition("gone", "1-5")])
    with pytest.raises(IQ.InvalidSettings):
        IQ.partition_text(s, 10)


# ---------- model names ----------

@pytest.mark.parametrize("dna, rates, want", [
    ("GTR", "invgamma", "GTR+F+I+G4"),
    ("HKY", "gamma", "HKY+F+G4"),
    ("JC", "equal", "JC"),
    ("K80", "propinv", "K80+I"),
    ("SYM", "freerate", "SYM+R4"),
])
def test_dna_model_names_are_iqtree_names(dna, rates, want):
    assert IQ.model_name(SiteModel(dna_model=dna, rates=rates), "dna") == want


def test_protein_model_names():
    m = SiteModel(protein_model="jones", rates="gamma", protein_empirical_freqs=True)
    assert IQ.model_name(m, "protein") == "JTT+F+G4"
    assert IQ.model_name(SiteModel(protein_model="blosum", rates="equal"), "protein") == "Blosum62"


def test_models_mrbayes_alone_has_are_refused():
    with pytest.raises(IQ.InvalidSettings):
        IQ.model_name(SiteModel(dna_model="MIXED"), "dna")
    with pytest.raises(IQ.InvalidSettings):
        IQ.model_name(SiteModel(protein_model="mixed"), "protein")


def test_switching_method_keeps_a_model_both_have_and_drops_one_only_mrbayes_has():
    s = AnalysisSettings(use_modelfinder=False, model=SiteModel(dna_model="HKY", rates="gamma"))
    switch_method(s, "ml")
    assert not s.use_modelfinder and s.model.dna_model == "HKY"  # kept
    s.model.dna_model = "MIXED"
    switch_method(s, "ml")
    assert s.use_modelfinder  # silently back to choosing the model automatically
    s.use_modelfinder, s.model = False, SiteModel(rates="freerate")
    switch_method(s, "bayesian")
    assert s.use_modelfinder  # free rates is an IQ-TREE option only


def test_switching_to_maximum_likelihood_turns_the_gpu_off():
    s = AnalysisSettings(use_gpu=True)
    switch_method(s, "ml")
    assert not s.use_gpu


# ---------- the command ----------

def test_the_command_has_modelfinder_bootstrap_and_the_outgroup():
    s = ml_settings(outgroup="Mouse")
    cmd = IQ.command(s, run_name="DILAS")
    assert cmd[:2] == ["iqtree2", "-s"]
    for pair in (["-m", "MFP"], ["--prefix", "DILAS"], ["-B", "1000"], ["-o", "Mouse"], ["-T", "AUTO"]):
        i = cmd.index(pair[0])
        assert cmd[i:i + 2] == pair
    assert "-redo" in cmd and "--alrt" not in cmd


def test_modelfinder_is_not_held_to_the_mrbayes_models():
    # The person's choice: maximum likelihood uses IQ-TREE's whole model set (-m MFP, no -mset).
    assert "-mset" not in IQ.command(ml_settings())


def test_bootstrap_choices():
    assert "-B" in IQ.command(ml_settings(ml_bootstrap="ultrafast"))
    assert "-b" in IQ.command(ml_settings(ml_bootstrap="standard", ml_replicates=200))
    cmd = IQ.command(ml_settings(ml_bootstrap="none"))
    assert "-B" not in cmd and "-b" not in cmd
    cmd = IQ.command(ml_settings(ml_alrt=True))
    assert cmd[cmd.index("--alrt") + 1] == "1000"


def test_a_hand_picked_model_goes_in_the_command():
    s = ml_settings(use_modelfinder=False)
    s.model = SiteModel(dna_model="HKY", rates="invgamma")
    assert IQ.command(s)[IQ.command(s).index("-m") + 1] == "HKY+F+I+G4"


def test_continuing_leaves_out_redo_so_iqtree_uses_its_checkpoint():
    assert "-redo" not in IQ.command(ml_settings(), resume=True)


def test_partitions_use_proportional_or_equal_branch_lengths():
    s = ml_settings(partitions=[Partition("a", "1-5")])
    files = {"alignment": IQ.ALIGNMENT, "partition": "p.nex"}
    assert "-p" in IQ.command(s, files=files)
    s.partition_rates_vary = False
    assert "-q" in IQ.command(s, files=files)


def test_a_bayesian_run_is_refused_by_the_iqtree_writer():
    with pytest.raises(IQ.InvalidSettings):
        IQ.command(AnalysisSettings())


def test_write_inputs_makes_the_files_the_command_names(tmp_path):
    a = nexus.read(FASTA)
    s = ml_settings(partitions=[Partition("a", "1-5"), Partition("b", "6-10")],
                    constraints=[Constraint("group1", ["Homo sapiens", "Pan"])])
    files = IQ.write_inputs(tmp_path, s, a, "DILAS")
    cmd = IQ.command(s, run_name="DILAS", files=files)
    for name in files.values():
        assert (tmp_path / name).exists()
        assert name in cmd
    assert (tmp_path / files["constraint"]).read_text().startswith("((Homo_sapiens,Pan),")


def test_the_commands_box_shows_one_line():
    text = IQ.command_text(ml_settings(outgroup="Mouse"))
    assert text.startswith("iqtree2 -s alignment.ml.fasta") and "-o Mouse" in text


def test_support_labels_say_what_the_numbers_are():
    assert IQ.support_labels(ml_settings()) == ["ultrafast bootstrap"]
    assert IQ.support_labels(ml_settings(ml_alrt=True)) == ["SH-aLRT", "ultrafast bootstrap"]
    assert IQ.support_labels(ml_settings(ml_bootstrap="none")) == []


# ---------- checks ----------

def test_the_default_maximum_likelihood_settings_pass():
    issues = check(ml_settings())
    assert not blocking(issues)
    assert any("bootstrap percentages" in i.message for i in issues)  # the warning he asked for


def test_connect_gpu_is_blocked_with_maximum_likelihood():
    s = ml_settings()
    s.use_gpu = True
    assert blocking(check(s))
    assert any("Connect GPU" in i.message for i in check(s))


def test_too_few_bootstrap_replicates_is_blocked():
    assert blocking(check(ml_settings(ml_replicates=100)))  # ultrafast needs 1,000
    assert not blocking(check(ml_settings(ml_bootstrap="standard", ml_replicates=100)))
    assert blocking(check(ml_settings(ml_bootstrap="none", ml_alrt=True, ml_replicates=100)))


def test_bayesian_only_settings_are_warnings_not_errors():
    issues = check(ml_settings(clock=True, stepping_stone=True))
    assert not blocking(issues)
    assert sum(i.level == "warning" for i in issues) >= 2


def test_mrbayes_run_settings_are_not_checked_for_a_maximum_likelihood_run():
    # nruns=1 with "stop early" blocks a Bayesian run; neither setting reaches IQ-TREE.
    assert blocking(check(AnalysisSettings(nruns=1, stoprule=True)))
    assert not blocking(check(ml_settings(nruns=1, stoprule=True)))


def test_no_support_at_all_is_a_warning():
    issues = check(ml_settings(ml_bootstrap="none"))
    assert not blocking(issues)
    assert any("no support values" in i.message for i in issues)


# ---------- progress ----------

def test_progress_follows_the_stages():
    p = mlprogress.MLProgress()
    for line in ["ModelFinder will test up to 484 DNA models (sample size: 898 epsilon: 0.100) ...",
                 "  3  GTR+F+G4      5719.419     30  11498.838    11500.983    11642.843"]:
        mlprogress.feed(p, line)
    assert (p.stage, p.models_tested, p.models_total) == ("model", 3, 484)
    mlprogress.feed(p, "Best-fit model: TPM2u+F+G4 chosen according to BIC")
    assert p.model == "TPM2u+F+G4"
    mlprogress.feed(p, "Iteration 30 / LogL: -5721.696 / Time: 0h:0m:13s (0h:1m:30s left)")
    assert (p.stage, p.search_rounds, p.seconds_left) == ("search", 30, 90)
    assert p.best_score == -5721.696
    mlprogress.feed(p, "TREE SEARCH COMPLETED AFTER 102 ITERATIONS / Time: 0h:0m:13s")
    assert (p.stage, p.search_rounds, p.seconds_left) == ("finishing", 102, None)
    mlprogress.feed(p, "BEST SCORE FOUND : -5721.650")
    mlprogress.feed(p, "Analysis results written to: ")
    assert p.finished and p.best_score == -5721.650 and p.words == "Finished"


def test_progress_does_not_take_a_single_model_score_as_the_best_tree():
    p = mlprogress.parse_text("ModelFinder will test up to 484 DNA models (sample size: 10 epsilon: 0.1) ...\n"
                              "Optimal log-likelihood: -5000.000\n")
    assert p.best_score is None


def test_each_tree_search_starts_its_rounds_again():
    p = mlprogress.MLProgress()
    mlprogress.feed(p, "Iteration 30 / LogL: -5721.696 / Time: 0h:0m:13s")
    mlprogress.feed(p, "---> START RUN NUMBER 2 (seed: 397683)")
    assert (p.run, p.search_rounds, p.stage) == (2, 0, "search")
    mlprogress.feed(p, "Iteration 10 / LogL: -5725.000 / Time: 0h:0m:15s")
    assert p.search_rounds == 10 and p.best_score == -5721.696  # the best of both searches
    mlprogress.feed(p, "BEST SCORE FOUND : -5728.067")  # run 2's own best, worse than run 1's
    mlprogress.feed(p, "Run 1 gave best log-likelihood: -5728.064")
    assert p.best_score == -5721.696


def test_the_score_history_cannot_grow_without_end():
    lines = [f"Iteration {i} / LogL: -5721.6 / Time: 0h:0m:1s" for i in range(1, 700)]
    p = mlprogress.parse_text("\n".join(lines))
    assert len(p.scores) == mlprogress.KEEP_SCORES


def test_standard_bootstrap_replicates_are_counted():
    p = mlprogress.parse_text("BOOTSTRAP REPLICATE 7\n")
    assert (p.stage, p.replicate) == ("bootstrap", 7)


def test_the_reason_a_run_stopped_is_iqtrees_own_words():
    assert "problematic" in mlprogress.reason(["ERROR: Some sequences are problematic"], 2)
    assert "exit code 9" in mlprogress.reason(["all fine"], 9)


# ---------- the run ----------

def test_a_whole_run_finishes_and_leaves_a_tree(tmp_path):
    j = make_job(tmp_path, outgroup="Mouse")
    assert Job(j, MB, FAKE_IQ, gpu=False).run(poll=0) == "done"
    st = read_status(j)
    assert st["state"] == "done" and st["method"] == "ml"
    assert st["progress"]["search_rounds"] == 102 and st["progress"]["best_score"] == -5721.650
    assert st["modelfinder_model"] == "HKY+F+G4"
    assert st["support"] == ["ultrafast bootstrap"]
    assert (j / "drdila.treefile").exists()
    assert (j / "settings.used.json").exists()  # so a continuation uses the same settings
    assert "iqtree2" in (j / "iqtree.out").read_text()


def test_the_service_picks_up_a_maximum_likelihood_job(tmp_path):
    make_job(tmp_path / "jobs", outgroup="Mouse")
    serve(tmp_path / "jobs", MB, FAKE_IQ, once=True)
    assert read_status(tmp_path / "jobs" / "job1")["state"] == "done"


def test_a_failed_run_keeps_iqtrees_message(tmp_path, monkeypatch):
    monkeypatch.setenv("DRDILA_FAKE_IQ", "fail")
    j = make_job(tmp_path)
    assert Job(j, MB, FAKE_IQ, gpu=False).run(poll=0) == "failed"
    st = read_status(j)
    assert "problematic" in st["error"] and st["log_tail"]


def test_an_interrupted_run_carries_on_from_the_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("DRDILA_FAKE_IQ", "halfway")
    j = make_job(tmp_path)
    job = Job(j, MB, FAKE_IQ, gpu=False)
    monkeypatch.setattr("drdila.server.runner.RESUME_WAIT", 0)
    assert job.run(poll=0) == "failed"  # every try stops in the middle
    st = read_status(j)
    assert st["auto_resumes"] == 3 and (j / "drdila.ckp.gz").exists()
    # The next start continues from the checkpoint instead of beginning again.
    monkeypatch.delenv("DRDILA_FAKE_IQ")
    st["state"] = "running"
    (j / "status.json").write_text(json.dumps(st))
    j2 = Job(j, MB, FAKE_IQ, gpu=False)
    assert j2.run(poll=0) == "done"
    assert read_status(j)["resumed"] is True
    assert "-redo" not in (j / "iqtree.out").read_text().split("Command:")[-1].splitlines()[0]


def test_a_checkpoint_that_cannot_be_read_starts_the_run_again(tmp_path, monkeypatch):
    monkeypatch.setenv("DRDILA_FAKE_IQ", "badckp")  # IQ-TREE complains about its checkpoint every time
    j = make_job(tmp_path)
    (j / "status.json").write_text(json.dumps({"state": "running"}))
    (j / "drdila.ckp.gz").write_bytes(b"not a checkpoint")
    assert Job(j, MB, FAKE_IQ, gpu=False).run(poll=0) == "failed"
    # Started again from the beginning twice before giving up, and nothing was deleted.
    assert (j / "previous-attempt-1").exists() and (j / "previous-attempt-2").exists()
    assert read_status(j)["fresh_restarts"] == 2


def test_cancel_stops_a_maximum_likelihood_run(tmp_path, monkeypatch):
    monkeypatch.setenv("DRDILA_FAKE_IQ_WAIT", "0.4")
    j = make_job(tmp_path)
    job = Job(j, MB, FAKE_IQ, gpu=False)
    threading.Timer(0.3, lambda: (j / "CANCEL").touch()).start()
    assert job.run(poll=0) == "cancelled"
    assert read_status(j)["state"] == "cancelled"


def test_resummarising_a_maximum_likelihood_run_says_there_is_nothing_to_redo(tmp_path):
    from drdila.server.runner import resummarise
    j = make_job(tmp_path)
    with pytest.raises(RuntimeError, match="no burn-in"):
        resummarise(j, ml_settings(), MB)


# ---------- support values in the tree ----------

def test_iqtree_support_is_read_as_percent_and_kept_as_a_fraction():
    text = "(Mouse:0.4,Gorilla:0.3,(Homo:0.04,Pan:0.05)90.4/91:0.02);"
    assert T.percent_support(text)
    root = T.parse_newick(text, percent=True)
    node = next(n for n in root.walk() if n.support is not None)
    assert node.support == 0.91 and node.alrt == pytest.approx(0.904)
    assert "90.4/91" in T.to_newick(root, percent=True)


def test_a_single_bootstrap_value_has_no_second_number():
    root = T.parse_newick("(A:0.4,B:0.3,(C:0.04,D:0.05)91:0.02);", percent=True)
    node = next(n for n in root.walk() if n.support is not None)
    assert node.support == 0.91 and node.alrt is None


def test_mrbayes_probabilities_are_not_treated_as_percent():
    nex = ("#NEXUS\nbegin trees;\n  tree con = ((A:0.1,B:0.1)0.95:0.1,C:0.1,D:0.1);\nend;\n")
    assert not T.percent_support(nex)
    root = T.read_nexus_tree(nex)
    assert next(n for n in root.walk() if n.support is not None).support == 0.95


def test_rerooting_keeps_both_support_values():
    root = T.parse_newick("(A:0.4,B:0.3,((C:0.04,D:0.05)90/91:0.02,E:0.1)80/85:0.03);", percent=True)
    cd = next(n for n in root.walk() if n.support == 0.91)
    new = T.reroot(root, cd)
    # Each support value keeps the SH-aLRT value that belongs with it (0.9 with 0.91, 0.8 with 0.85).
    pairs = {(round(n.support, 2), round(n.alrt, 2)) for n in new.walk() if n.support is not None}
    assert pairs == {(0.91, 0.9), (0.85, 0.8)}


# ---------- citations ----------

def test_the_methods_paragraph_names_iqtree_first_and_dilas_last():
    text = citation.methods(ml_settings(ml_alrt=True), None, model="TPM2u+F+G4")
    assert text.startswith("Maximum likelihood analyses were performed in IQ-TREE 2.4.0")
    assert "run via DILAS" in text and "TPM2u+F+G4" in text
    assert "1,000 ultrafast bootstrap replicates" in text and "SH approximate likelihood ratio test" in text
    assert "MrBayes" not in text and "BEAGLE" not in text


def test_only_the_papers_the_run_used_are_cited():
    refs = " ".join(citation.references(ml_settings(ml_bootstrap="none"), None))
    assert "Minh" in refs and "Hoang" not in refs and "Guindon" not in refs and "Ronquist" not in refs
    refs = " ".join(citation.references(ml_settings(ml_alrt=True), None))
    assert "Hoang" in refs and "Guindon" in refs


def test_a_hand_picked_model_is_named_without_a_report():
    s = ml_settings(use_modelfinder=False)
    s.model = SiteModel(dna_model="HKY", rates="gamma")
    text = citation.methods(s, None)
    assert "The substitution model was HKY+F+G4." in text and "ModelFinder" not in text


def test_the_model_is_read_from_iqtrees_own_report():
    assert citation.model_from_report("Best-fit model according to BIC: GTR+F+I+G4\n") == "GTR+F+I+G4"
    assert citation.model_from_report("Model of substitution: HKY+F\n") == "HKY+F"
    assert citation.model_from_report("nothing here") is None


# ---------- a real IQ-TREE, when one is installed ----------

PRIMATES = Path(__file__).parent / "data" / "primates.nex"  # MrBayes's own example alignment


@pytest.mark.skipif(not REAL_IQ, reason="IQ-TREE isn't installed here")
def test_a_real_iqtree_run_on_real_sequences(tmp_path):
    """The whole path with the real engine: command, progress, tree and support values."""
    j = make_job(tmp_path, outgroup="Tarsius_syrichta", ml_alrt=True, exclude_sites="1-20")
    (j / "alignment.fasta").unlink()
    (j / "alignment.nex").write_text(PRIMATES.read_text())
    assert Job(j, MB, REAL_IQ, gpu=False).run(poll=0) == "done"
    st = read_status(j)
    assert st["progress"]["best_score"] < 0 and st["progress"]["search_rounds"] > 0
    text = (j / "drdila.treefile").read_text()
    assert T.percent_support(text)
    root = T.parse_newick(text, percent=True)
    assert all(0 <= n.support <= 1 for n in root.walk() if n.support is not None)
    assert citation.model_from_report((j / "drdila.iqtree").read_text())


def test_a_standard_bootstrap_shows_its_replicates_and_only_the_users_own_score():
    # The headings and scores IQ-TREE 2.4.0 writes for -b, shortened. A replicate is a search on resampled data.
    p = mlprogress.parse_text("""===> START BOOTSTRAP REPLICATE NUMBER 1
Iteration 10 / LogL: -5336.543 / Time: 0h:0m:0s (0h:0m:3s left)
BEST SCORE FOUND : -5336.543
===> START BOOTSTRAP REPLICATE NUMBER 2
Iteration 20 / LogL: -5683.361 / Time: 0h:0m:0s (0h:0m:3s left)
""")
    assert (p.stage, p.replicate, p.best_score, p.seconds_left) == ("bootstrap", 2, None, None)
    for line in ("===> START ANALYSIS ON THE ORIGINAL ALIGNMENT",
                 "Iteration 10 / LogL: -5730.100 / Time: 0h:0m:0s (0h:0m:3s left)", "BEST SCORE FOUND : -5728.066"):
        mlprogress.feed(p, line)
    assert (p.stage, p.best_score, p.search_rounds) == ("search", -5728.066, 10)
