import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PyQt5.QtWidgets")

import drdila.app.main as M  # noqa: E402
from drdila.settings import Partition  # noqa: E402

FASTA = ">Homo sapiens\nACGTACGTAC\n>Pan\nACGTACGTAA\n>Gorilla\nACGTACGAAC\n>Mouse\nACGAACGTAC\n"


class FakeGpu:
    def __init__(self, up=True):
        self.up, self.submitted, self.cancelled, self.continued = up, [], [], []

    def reachable(self):
        return self.up

    def status(self, job):
        return {"state": "running", "progress": {"generation": 5000, "total": 100000, "seconds_left": 120, "asdsf": 0.02}}

    def submit(self, path, s, tree):
        self.submitted.append((path, s, tree))
        return "job-1"

    def cancel(self, job):
        self.cancelled.append(job)

    def continue_run(self, job, ngen, stoprule, stopval):
        self.continued.append((job, ngen, stoprule, stopval))

    def fetch_results(self, job, dest):
        Path(dest).mkdir(parents=True, exist_ok=True)
        return []

    def resummarise(self, job, s):
        return None

    def error_report(self, job):
        return "report"


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _home(monkeypatch, tmp_path):
    home = tmp_path / "home"
    monkeypatch.setattr(M, "HOME", home)
    monkeypatch.setattr(M, "PRESETS", home / "presets")
    monkeypatch.setattr(M, "CURRENT", home / "current.json")
    monkeypatch.setattr(M, "RUNS", home / "runs.json")
    monkeypatch.setattr(M, "PREFS", home / "prefs.json")
    monkeypatch.setattr(M, "RESULTS", tmp_path / "results")


@pytest.fixture
def win(qapp, tmp_path, monkeypatch):
    _home(monkeypatch, tmp_path)
    gpu = FakeGpu()
    w = M.MainWindow(gpu, run_async=False)
    w.timer.stop()
    f = tmp_path / "aln.fasta"
    f.write_text(FASTA)
    w.set_alignment(str(f))
    w.home.og.setCurrentText("Mouse")
    w.refresh()
    return w, gpu


# ---- the Home screen ----

def test_alignment_loaded_and_outgroup_filled(win):
    w, _ = win
    assert w.alignment and len(w.alignment.names) == 4
    assert w.home.og.count() == 6  # Choose…, No outgroup, and the four sequences
    assert w.settings.outgroup == "Mouse"
    assert "4 seqs, 10 sites" in w.home.file_info.text()
    assert w.home.path.text() == "aln.fasta" and w.home.path.toolTip().endswith("aln.fasta")


def test_everything_is_on_one_page(win):
    """No steps: every setting is reachable on the Home screen (person, 22 December)."""
    w, _ = win
    titles = [g.v.itemAt(0).widget().text() for g in w.home.columns.groups if not g.property("gone")]
    assert titles == ["Sequences", "Dated tree", "Saved settings", "GPU, used when connected", "Model",
                      "Starting point", "Run"]
    assert w.stack.count() == 2  # Home and the results, nothing else


def test_settings_keep_their_values(win):
    w, _ = win
    nc = next(b.w for b in w.home.binds if b.field == "nchains")
    nc.setValue(6)
    assert w.settings.nchains == 6
    w.show_results_screen()
    w.go_home(keep=True)
    assert nc.value() == 6 and w.settings.nchains == 6


def test_inline_error_blocks_start(win):
    w, _ = win
    nr = next(b.w for b in w.home.binds if b.field == "nruns")
    nr.setValue(1)
    assert "at least 2 runs" in w.home.msgs["stoprule"].text()
    assert not w.home.start.isEnabled()
    nr.setValue(2)
    assert w.home.start.isEnabled()


def test_model_and_commands(win):
    w, _ = win
    h = w.home
    h.model.setCurrentIndex(h.model.findData("HKY"))
    h.rates.setCurrentIndex(h.rates.findData("gamma"))
    w.refresh()
    cmds = w.commands()
    assert "lset nst=2 rates=gamma ngammacat=4;" in cmds and "outgroup Mouse;" in cmds


def test_controls_with_no_effect_are_greyed_not_removed(win):
    """A control that cannot change anything stays in place, greyed, saying so (person, 23 December)."""
    w, _ = win
    h = w.home
    assert w.settings.use_modelfinder
    assert not h.rates.isEnabled() and h.rates.currentText() == "Chosen for you"
    h.model.setCurrentIndex(h.model.findData("HKY"))
    w.refresh()
    assert h.rates.isEnabled() and h.rates.currentText() != "Chosen for you"


def test_partitions_reach_settings(win):
    w, _ = win
    h = w.home
    h.parts_on.setChecked(True)
    h.parts.table.item(0, 1).setText("1-5")
    h._add_row(h.parts, Partition("p2", "6-10"))
    w.refresh()
    assert [p.sites for p in w.settings.partitions] == ["1-5", "6-10"]
    assert "set partition = DILAS;" in w.commands()


def test_preset_save_and_load(win):
    w, _ = win
    nc = next(b.w for b in w.home.binds if b.field == "nchains")
    nc.setValue(8)
    w.home.pname.setText("My COI run")
    w.save_preset("My COI run")
    assert (M.PRESETS / "My COI run.json").exists()
    nc.setValue(4)
    w.load_preset("My COI run")
    assert w.settings.nchains == 8 and nc.value() == 8
    assert w.settings.outgroup == "Mouse"  # kept from the file, not the preset


def test_method_choice_shows_that_method_only(win):
    """Each method shows its own settings, and Connect GPU belongs to the Bayesian one."""
    w, _ = win
    h = w.home
    h.method.setCurrentIndex(h.method.findData("ml"))
    w.refresh()
    titles = [g.v.itemAt(0).widget().text() for g in h.columns.groups if not g.property("gone")]
    assert "Support values" in titles and "Tree search" in titles
    assert "Run" not in titles and "GPU, used when connected" not in titles
    assert h.start.isEnabled() and "its processor" in h.where.text()
    assert not w.gpu_switch.isEnabled()  # Connect GPU is blocked under maximum likelihood
    assert "-m MFP" in w.commands() or "iqtree" in w.commands().lower()
    assert "bootstrap percentages" in h.support_hint.text().lower()  # the warning follows the method
    h.method.setCurrentIndex(h.method.findData("bayesian"))
    w.refresh()
    assert h.start.isEnabled() and w.gpu_switch.isEnabled()


def test_morphology_inline_error(win):
    w, _ = win
    d = w.home.dtype
    d.setCurrentIndex(d.findData("standard"))
    assert "morphology" in w.home.msgs["data_type"].text().lower()


def test_bad_file_message(win, tmp_path):
    w, _ = win
    f = tmp_path / "bad.fasta"
    f.write_text(">a\nAC\n>b\nACG\n>c\nAC\n>d\nAC\n")
    w.set_alignment(str(f))
    assert w.alignment is None
    issue = [i for i in w.issues() if i.field == "alignment"]
    assert len(issue) == 1 and "isn't aligned" in issue[0].message
    assert "isn't aligned" in w.home.msgs["alignment"].text()


# ---- the run, its window, and the results ----

def test_start_opens_the_run_window_and_locks_home(win):
    w, gpu = win
    w.home.start.click()
    assert gpu.submitted and w.job_id == "job-1" and M.CURRENT.exists()
    assert w.run_window is not None and w.run_window.isVisible()
    assert w.stack.currentWidget() is w.home  # the main window stays on Home behind it
    assert not w.home.start.isVisibleTo(w.home) and w.home.running.isVisibleTo(w.home)
    assert "Click the button to see the run." in w.home.where.text()
    assert not w.home.scroll.isEnabled()
    w.poll()
    assert "5,000 of 100,000" in w.run_window.values["step"].text()
    assert "0.0200" in w.run_window.values["agree"].text() and w.run_window.bar.value() == 50


def test_closing_the_run_window_does_not_stop_the_run(win, monkeypatch):
    w, gpu = win
    w.home.start.click()
    w.run_window.close()
    assert gpu.cancelled == [] and w.run_active()
    w.home.running.click()
    assert w.run_window.isVisible()


def test_the_run_window_closes_itself_and_the_results_take_the_main_window(win, tmp_path):
    w, gpu = win
    w.home.start.click()
    w.on_status({"state": "done", "progress": {"generation": 100000, "total": 100000, "asdsf": 0.004}})
    assert not w.run_window.isVisible()
    assert w.stack.currentWidget() is w.results
    assert w.results.title.text() == "Results"
    assert w.home.start.isVisibleTo(w.home)  # Home is unlocked underneath


def test_results_say_whether_the_tree_can_be_trusted(win, tmp_path):
    """A plain verdict above the buttons, pointing at Continue when the run fell short."""
    w, _ = win
    w.job_id = "job-1"
    w.results_dir = str(tmp_path)
    (tmp_path / "DILAS.pstat").write_text(
        "ID\tMean\tVariance\tLower\tUpper\tMedian\tminESS\tavgESS\tPSRF\n"
        "TL\t1\t0\t0\t2\t1\t41\t60\t1.084\n")
    w.job_status = {"state": "done", "progress": {"generation": 1000000, "total": 1000000, "asdsf": 0.0312}}
    w.show_results_screen()
    assert "did not agree" in w.results.verdict.text() and "Do not use this tree" in w.results.verdict.text()
    assert w.results.verdict.property("role") == "poor"
    figures = w.results.shown_figures
    assert figures["Lowest ESS (100 or more)"] == "41" and figures["PSRF (close to 1)"] == "1.084"
    assert figures["Agreement (below 0.01)"] == "0.0312"


def test_results_of_a_good_run_say_so(win, tmp_path):
    w, _ = win
    w.job_id = "job-1"
    w.results_dir = str(tmp_path)
    (tmp_path / "DILAS.pstat").write_text(
        "ID\tMean\tVariance\tLower\tUpper\tMedian\tminESS\tavgESS\tPSRF\n"
        "TL\t1\t0\t0\t2\t1\t540\t900\t1.001\n")
    w.job_status = {"state": "done", "progress": {"generation": 1000000, "total": 1000000, "asdsf": 0.004}}
    w.show_results_screen()
    assert w.results.verdict.property("role") == "verdict"
    assert "can be used" in w.results.verdict.text() or "agreed" in w.results.verdict.text()


def test_continue_needs_more_steps_than_the_run_already_did(win):
    w, gpu = win
    w.job_id = "job-1"
    w.job_status = {"state": "done", "progress": {"generation": 1000000, "total": 1000000, "asdsf": 0.03}}
    w.show_results_screen()
    r = w.results
    r.total.setText("500,000")
    r.refresh_continue()
    assert not r.cont.isEnabled() and "more than" in r.total_msg.text()
    r.total.setText("2,000,000")
    r.refresh_continue()
    assert r.cont.isEnabled() and r.total_msg.text() == ""
    assert r.stopping.currentData() is None  # "At the new total", so the old target can't stop it at once
    r.cont.click()
    assert gpu.continued == [("job-1", 2_000_000, False, None)]
    assert w.run_window is not None and w.run_window.isVisible()


def test_too_few_samples_is_not_called_a_disagreement(win, tmp_path):
    """The runs can agree perfectly and still have too few samples; the headline has to say which."""
    w, _ = win
    w.job_id, w.results_dir = "job-1", str(tmp_path)
    (tmp_path / "DILAS.pstat").write_text("ID\tminESS\tPSRF\nTL\t53\t1.001\n")
    w.job_status = {"state": "done", "progress": {"generation": 100000, "total": 100000, "asdsf": 0.0}}
    w.show_results_screen()
    text = w.results.verdict.text()
    assert "too few samples" in text and "did not agree" not in text
    assert w.results.verdict.property("role") == "poor"


def test_a_stopped_run_goes_to_the_total_typed_for_it(win):
    w, gpu = win
    w.home.start.click()
    w.on_status({"state": "cancelled", "progress": {"generation": 31000, "total": 100000}})
    r = w.results
    assert r.new_total() == 100_000  # left alone, Continue finishes the run as planned
    r.total.setText("130000")
    w.show_results_screen()  # drawn again meanwhile: the typed number stays
    assert r.new_total() == 130_000
    r.cont.click()
    assert gpu.continued == [("job-1", 130_000, None, None)]  # its own stop rule is kept
    # Once it has finished, the next suggestion is past what is done, and "as set" is no longer offered.
    w.on_status({"state": "done", "progress": {"generation": 130000, "total": 130000}})
    assert r.new_total() > 130_000 and r.cont.isEnabled() and r.stopping.currentData() is None


def test_a_stopped_run_can_be_given_another_stop_rule(win):
    w, gpu = win
    w.home.start.click()
    w.on_status({"state": "cancelled", "progress": {"generation": 31000, "total": 100000}})
    w.results.stopping.setCurrentIndex(w.results.stopping.findData(0.05))
    w.results.cont.click()
    assert gpu.continued == [("job-1", 100_000, True, 0.05)]


def test_maximum_likelihood_shows_its_own_word_for_the_starting_tree(win):
    w, _ = win
    h = w.home
    assert h.start_field.cmd.text() == "startvals"
    h.method.setCurrentIndex(h.method.findData("ml"))
    assert h.start_field.cmd.text() == "-t"


def test_a_stopped_run_can_be_continued(win):
    w, gpu = win
    w.home.start.click()
    w.on_status({"state": "cancelled", "progress": {"generation": 5000, "total": 100000}})
    assert w.stack.currentWidget() is w.results
    assert w.results.title.text() == "Run stopped"
    assert w.results.cont.isEnabled()
    w.results.cont.click()
    assert gpu.continued and gpu.continued[0][0] == "job-1"


def test_home_and_new_run(win):
    w, _ = win
    w.home.start.click()
    w.on_status({"state": "done"})
    w.go_home(keep=True)
    assert w.stack.currentWidget() is w.home and w.alignment is not None
    w.go_home(keep=False)
    assert w.alignment is None and w.home.path.text() == "" and w.job_id is None


def test_earlier_runs_lists_what_happened(win, monkeypatch):
    w, gpu = win
    w.home.start.click()
    w.on_status({"state": "done"})
    runs = w.history.all()
    assert len(runs) == 1 and runs[0].name == "aln.fasta" and runs[0].state == "done"
    d = M.EarlierRuns(w, runs)
    assert d.table.rowCount() == 1
    assert d.table.item(0, 1).text() == "aln.fasta"
    assert ":" in d.table.item(0, 2).text()  # when it started, so that two runs of one file can be told apart
    assert "Finished" in d.table.item(0, 5).text()


def test_earlier_runs_shows_every_cell_in_full(win):
    w, _ = win
    for i in range(3):
        w.history.save(M.Run(job_id=f"job-{i}", file="/data/a_rather_long_name_for_an_alignment.nexus", state="stopped_early",
                             settings={"method": "ml"}, model="TPM2u+F+I+G4", started=1.7e9 + 90 * i))
    d = M.EarlierRuns(w, w.history.all())
    d.show()
    d.resize(d.full_width(), 460)  # the width it opens at, when the screen has the room
    QtWidgets.QApplication.processEvents()
    t = d.table
    for c in range(t.columnCount()):
        assert t.columnWidth(c) >= t.sizeHintForColumn(c)
    # Windows makes no window much wider than its screen, and the build machine's screen is small. What
    # is missing then may need scrolling, but nothing more.
    assert t.horizontalScrollBar().maximum() <= max(0, d.full_width() - d.width())
    d.close()


def test_a_run_is_removed_from_the_list_only_after_yes(win, monkeypatch, tmp_path):
    w, _ = win
    kept = tmp_path / "results-a"
    kept.mkdir()
    w.history.save(M.Run(job_id="a", file="a.nex", state="done", started=1.7e9, results_dir=str(kept)))
    w.history.save(M.Run(job_id="b", file="b.nex", state="running", started=1.7e9))
    d = M.EarlierRuns(w, w.history.all())

    def remove(row):
        return next(b for b in d.table.cellWidget(row, 6).findChildren(QtWidgets.QPushButton))
    assert not remove(0).isEnabled()  # still going: its results could not be found again
    _answer(monkeypatch, QtWidgets.QMessageBox.No)
    remove(1).click()
    assert d.table.rowCount() == 2
    _answer(monkeypatch, QtWidgets.QMessageBox.Yes)
    remove(1).click()
    assert [r.job_id for r in w.history.all()] == ["b"] and d.table.rowCount() == 1
    assert kept.is_dir()


def test_the_run_window_shows_what_iqtree_reports(win):
    w, _ = win
    w.job_id = "job-1"
    s = M.AnalysisSettings(method="ml", ml_bootstrap="standard", ml_replicates=200)
    w.history.save(M.Run(job_id="job-1", file="a.nex", settings=s.to_dict(), state="running"))
    w.show_run_window()
    r = w.run_window

    def shows(state="running", **progress):
        w.on_status({"state": state, "progress": progress})
        return r.headings["step"].text(), r.values["step"].text()
    assert shows("modelfinder", stage="model", models_tested=121, models_total=484) == ("Models tested", "121 of 484")
    assert r.bar.value() == 250 and "Choosing the best model" in r.where.text()
    assert shows(stage="bootstrap", replicate=51) == ("Bootstrap replicate", "51 of 200") and r.bar.value() == 250
    assert shows(stage="search", search_rounds=30, best_score=-5721.65, seconds_left=4000) == ("Search round", "30")
    assert r.values["agree"].text() == "-5,721.650" and "score" in r.headings["agree"].text()
    assert r.values["left"].text() == "about 1 h 6 min"
    assert "Continue" not in r.cancel_text()  # a stopped maximum likelihood run can't be continued
    w.history.save(M.Run(job_id="job-1", file="a.nex", settings=M.AnalysisSettings().to_dict(), state="running"))
    assert shows(generation=5000, total=100000) == ("Step", "5,000 of 100,000")
    assert r.headings["agree"].text() == "Agreement"


# ---- bug reports ----

def test_report_has_only_the_fixed_fields_and_no_names(win):
    w, _ = win
    w.job_status = {"state": "failed", "error": 'Could not open file "/home/dila/SLCMV_AV1.nex" for Homo sapiens',
                    "progress": {"generation": 5000}}
    t = w.report_text()
    assert "SLCMV_AV1" not in t and "Homo sapiens" not in t and "/home/dila" not in t
    assert "[removed]" in t
    for field in ("Report", "DILAS", "Computer", "GPU used", "Screen", "Method", "Settings", "File", "Reached", "Error"):
        assert field in t, field
    assert "ACGTACGT" not in t and "Traceback" not in t
    assert len([line for line in t.splitlines() if line.strip()]) < 30  # a short, fixed list, not a log


def test_nothing_is_sent_before_she_agrees(win, monkeypatch):
    w, _ = win
    sent = []
    monkeypatch.setattr(w, "send_report", lambda: sent.append(1))
    assert not w.prefs.on
    w.job_id = "job-1"
    w.on_status({"state": "failed"})
    assert sent == []  # off: only the one-off offer on the results screen
    w.prefs.on = True
    w.job_id = "job-2"
    w.on_status({"state": "running"})
    w.on_status({"state": "failed"})
    assert sent == [1]


def test_the_notice_says_what_is_never_sent(win):
    from drdila.app.notice import NOTICE
    for phrase in ("never collects your sequences", "Your sequences", "computer's name"):
        assert phrase.lower() in NOTICE.lower(), phrase


# ---- Connect GPU ----

@pytest.fixture
def here(qapp, tmp_path, monkeypatch):
    _home(monkeypatch, tmp_path)
    gpu, local = FakeGpu(), FakeGpu()
    w = M.MainWindow(gpu, run_async=False, local=local, use_gpu=False)
    w.timer.stop()
    f = tmp_path / "aln.fasta"
    f.write_text(FASTA)
    w.set_alignment(str(f))
    w.home.og.setCurrentText("Mouse")
    w.refresh()
    return w, gpu, local


def test_runs_on_this_computer_by_default(here):
    w, gpu, local = here
    gpu.up = False  # the GPU computer doesn't matter while the switch is off
    w.poll()
    assert not w.gpu_switch.isChecked() and not w.home.gpu_msg.isVisibleTo(w.home)
    assert w.gpu_switch.state == "off" and w.gpu_switch.text() == "Connect GPU"
    assert "this computer" in w.home.start.toolTip() and "Keep the lid open" in w.home.where.text()
    assert "beagle" not in w.commands().lower()
    w.start_run()
    assert local.submitted and not gpu.submitted and w.job_on_gpu is False
    assert local.submitted[0][1].use_gpu is False


def test_connect_gpu_switch_sends_runs_to_the_gpu_computer(here):
    w, gpu, local = here
    w.gpu_switch.setChecked(True)
    assert w.use_gpu and "GPU computer" in w.home.start.toolTip()
    assert "usebeagle=yes beagledevice=gpu" in w.commands()
    w.start_run()
    assert gpu.submitted and not local.submitted and w.job_on_gpu is True
    # Turning it off later doesn't move the running job: its progress still comes from the GPU computer.
    w.gpu_switch.setChecked(False)
    assert w.job_computer() is gpu and w.gpu is local


def test_only_the_knob_changes_colour(qapp):
    from PyQt5.QtGui import QColor
    from drdila.app.widgets import ACCENT, Switch
    b = Switch("Connect GPU")
    b.resize(b.sizeHint())
    y = b.height() // 2
    for state in Switch.LOOK:
        b.setChecked(state != "off")
        b.set_state(state)
        im = b.grab().toImage()
        knob_x, pill_x = (b.PAD + 10, b.PAD + 30) if state == "off" else (b.PAD + 30, b.PAD + 10)
        assert im.pixelColor(knob_x, y) == QColor(Switch.LOOK[state][1]), state
        assert im.pixelColor(pill_x, y) == QColor(Switch.PILL), state
        assert im.pixelColor(4, y) == im.pixelColor(b.width() - 4, y) == QColor("white"), state
        label = {im.pixelColor(x, yy).name() for x in range(b.PAD + 50, b.width()) for yy in range(b.height())}
        assert QColor(ACCENT).name() in label, state


def test_connect_gpu_when_unreachable_says_so_and_blocks_start(here):
    w, gpu, _ = here
    gpu.up = False
    w.gpu_switch.setChecked(True)
    w.poll()
    assert w.home.gpu_msg.isVisibleTo(w.home) and w.gpu_switch.text() == "GPU offline"
    assert not w.home.start.isEnabled() and "Waiting for the GPU computer" in w.home.ready.text()


def test_gpu_message_names_the_laptop_cause(win):
    w, _ = win
    w.set_reachable(False, "Tailscale isn't installed on this laptop.")
    assert "Tailscale" in w.home.gpu_msg.text()
    w.set_reachable(False)
    assert w.home.gpu_msg.text() == M.GPU_OFF_MESSAGE


# ---- starting twice, stopping, failing ----

def _answer(monkeypatch, press, seen=None):
    """Answer the next message box by pressing a button (or None: close the window)."""
    def exec_(box):
        if seen is not None:
            seen.append(box)
        if press is None:
            return QtWidgets.QMessageBox.standardButton(box, box.escapeButton())
        return press
    monkeypatch.setattr(QtWidgets.QMessageBox, "exec_", exec_)


def _running(w):
    w.job_id = "job-1"
    w.poll()
    w.show_run_window()
    return w.run_window


def test_cancel_asks_first_and_only_yes_stops_the_run(win, monkeypatch):
    w, gpu = win
    page, seen = _running(w), []
    monkeypatch.setattr(w, "job_computer", lambda: gpu)
    for press in (QtWidgets.QMessageBox.No, None):
        _answer(monkeypatch, press, seen)
        page.cancel.click()
        assert gpu.cancelled == []
    assert seen[0].defaultButton() is seen[0].button(QtWidgets.QMessageBox.No)  # Enter keeps the run
    _answer(monkeypatch, QtWidgets.QMessageBox.Yes)
    page.cancel.click()
    assert gpu.cancelled == ["job-1"]


def test_cancel_question_says_what_is_kept(win):
    w, _ = win
    page = _running(w)
    w.on_status({"state": "running", "progress": {"generation": 5000, "total": 100000}})
    text = page.cancel_text()
    assert "5,000 of 100,000 steps" in text and "Nothing is deleted" in text
    assert "Continue" in text  # a stopped run can be carried on from the results screen
    w.on_status({"state": "queued"})
    assert "No trees have been saved yet" in page.cancel_text()


def test_cancel_that_fails_says_so(win, monkeypatch):
    from drdila.client.connection import Unreachable
    w, gpu = win
    _running(w)

    def gone(job):
        raise Unreachable()
    monkeypatch.setattr(gpu, "cancel", gone)
    said = []
    monkeypatch.setattr(M.QMessageBox, "warning", lambda *a: said.append(a[2]))
    w.cancel_run()
    assert len(said) == 1 and "could not be stopped" in said[0]


def test_start_is_off_while_a_run_is_going_and_on_again_after(win):
    w, gpu = win
    start = w.home.start
    start.click()
    assert len(gpu.submitted) == 1 and not start.isVisibleTo(w.home)
    w.poll()
    w.start_run()  # not even if it is called some other way
    assert len(gpu.submitted) == 1 and w.job_id == "job-1"
    for ended in ("done", "stopped_early", "cancelled", "failed"):
        w.results_dir = "x"  # nothing to fetch in this test
        w.on_status({"state": "running"})
        assert not start.isVisibleTo(w.home)
        w.on_status({"state": ended})
        w.go_home(keep=True)
        assert start.isEnabled() and start.isVisibleTo(w.home), ended


def test_start_is_off_while_a_run_is_being_sent(win, monkeypatch):
    w, gpu = win
    waiting = []
    monkeypatch.setattr(w, "bg", lambda fn, cb: waiting.append((fn, cb)))
    w.start_run()
    assert not w.home.start.isEnabled()
    w.start_run()
    assert len(waiting) == 1
    monkeypatch.setattr(M.QMessageBox, "critical", lambda *a: None)
    waiting[0][1](None, RuntimeError("copy failed"))
    assert w.home.start.isEnabled()  # it failed, so she can try again


def test_start_asks_when_the_earlier_run_cannot_be_checked(win, monkeypatch):
    """A GPU run, then Connect GPU off with the GPU computer unreachable: don't lock Start, but ask."""
    from drdila.client.connection import Unreachable
    w, gpu = win
    w.start_run()
    local = FakeGpu()
    w.local = local
    w.gpu_switch.setChecked(False)

    def gone(job):
        raise Unreachable()
    monkeypatch.setattr(gpu, "status", gone)
    w.poll()
    assert w.home.start.isEnabled()
    _answer(monkeypatch, QtWidgets.QMessageBox.No)
    w.home.start.click()
    assert not local.submitted and w.job_on_gpu
    _answer(monkeypatch, QtWidgets.QMessageBox.Yes)
    w.home.start.click()
    assert len(local.submitted) == 1 and not w.job_on_gpu


def test_second_run_shows_its_own_results(win, tmp_path):
    w, gpu = win
    w.results_dir = str(tmp_path / "first-run")
    w.reachable = True
    w.start_run()
    assert w.results_dir is None


# ---- checks that do not depend on the screens ----

def test_typed_names_and_sites_are_checked(win):
    from drdila.settings import Constraint
    w, _ = win
    w.settings.constraints = [Constraint("group1", ["Homo_sapiens", "Pann"])]
    assert any(i.field == "constraints" and "Pann" in i.message for i in w.issues())
    w.settings.constraints = [Constraint("group1", ["Homo_sapiens", "Pan"])]
    w.settings.delete_taxa = ["Pan"]
    assert any(i.field == "constraints" and "left out" in i.message for i in w.issues())
    w.settings.delete_taxa = ["Gorila"]
    assert any(i.field == "delete_taxa" for i in w.issues())
    w.settings.delete_taxa = []
    w.settings.exclude_sites = "1-3\\2 11"
    assert any(i.field == "exclude_sites" and "past the end" in i.message for i in w.issues())
    w.settings.exclude_sites = "1-3\\2 9"
    assert not any(i.field == "exclude_sites" for i in w.issues())


def test_start_tree_dropped_when_back_to_random(win, tmp_path):
    w, gpu = win
    t = tmp_path / "t.nwk"
    t.write_text("((Homo_sapiens,Pan),(Gorilla,Mouse));")
    sc = w.home.start_combo
    sc.setCurrentIndex(sc.findData("user"))
    w.set_start_tree(str(t))
    assert "starttree=current" in w.commands() and not [i for i in w.issues() if i.field == "start_tree"]
    sc.setCurrentIndex(sc.findData("random"))
    w.refresh()
    assert "starttree=current" not in w.commands() and "begin trees" not in w.commands()
    assert w.tree_for_run() is None


def test_start_tree_for_other_sequences_is_refused(win, tmp_path):
    w, _ = win
    t = tmp_path / "t.nwk"
    t.write_text("((a,b),(c,d));")
    sc = w.home.start_combo
    sc.setCurrentIndex(sc.findData("user"))
    w.set_start_tree(str(t))
    msg = [i.message for i in w.issues() if i.field == "start_tree"]
    assert msg and "aren't in the sequence file" in msg[0]
    t.write_text("((Homo_sapiens,Pan),Gorilla);")
    w.set_start_tree(str(t))
    assert "missing 1" in [i.message for i in w.issues() if i.field == "start_tree"][0]


def test_unresolved_start_tree_is_refused(win, tmp_path):
    w, _ = win
    t = tmp_path / "t.nwk"
    t.write_text("(Homo_sapiens,Pan,Gorilla,Mouse);")
    sc = w.home.start_combo
    sc.setCurrentIndex(sc.findData("user"))
    w.set_start_tree(str(t))
    assert any("fully resolved" in i.message for i in w.issues())


def test_calibration_must_name_a_sequence_or_group(win):
    from drdila.settings import Calibration
    w, _ = win
    w.settings.clock = True
    w.settings.calibrations = [Calibration("root", "uniform(60,90)")]
    assert any(i.field == "calibrations" and i.level == "error" for i in w.issues())
    w.settings.calibrations = [Calibration("Mouse", "uniform(60,90)")]
    assert not any(i.field == "calibrations" and i.level == "error" for i in w.issues())


def test_clock_rate_is_automatic_and_can_be_changed(win):
    from drdila.settings import Calibration
    w, _ = win
    h = w.home
    w.settings.clock = True
    w.settings.calibrations = [Calibration("Mouse", "uniform(60,90)")]
    w._loading = True  # as when settings are opened: no refresh half way through
    h.load(w.settings)
    w._loading = False
    w.refresh()
    note = [i for i in w.issues() if i.field == "clock_rate_prior"]
    assert note and note[0].level == "note" and "automatically" in note[0].message
    assert "clockratepr=lognormal(" in w.commands()
    assert h.rate_type.currentData() == "auto" and not h.rate_vals.isEnabled()
    h.rate_type.setCurrentIndex(h.rate_type.findData("normal"))
    w.refresh()
    assert h.rate_vals.isEnabled() and h.rate_vals.text() == "0.01, 0.005"
    assert w.settings.clock_rate_prior == "normal(0.01,0.005)"
    h.rate_vals.setText("0.2, 0.02")
    w.refresh()
    assert w.settings.clock_rate_prior == "normal(0.2,0.02)" and "clockratepr=normal(0.2,0.02);" in w.commands()
    h.rate_type.setCurrentIndex(h.rate_type.findData("auto"))
    w.refresh()
    assert w.settings.clock_rate_prior == "auto" and not h.rate_vals.isEnabled()


# ---- About, citation, branding, updates ----

def test_about_credits_everyone():
    from drdila import credits
    t = credits.about_text()
    assert "maximum likelihood" in credits.WHAT and "IQ-TREE" in credits.WHAT and "MrBayes" in credits.WHAT
    for who in ("Dilakshini Dayananda", "Ronquist", "Ayres", "Minh", "PhyloSuite", "Anthropic", "GNU GPL version 3"):
        assert who in t
    assert credits.citations_text().count("https://doi.org/") >= 5
    assert credits.citations_text().startswith("Altekar, G.")  # APA: alphabetical
    assert "Dayananda, D. (2026). DILAS: Divergence Inference of Lineages And Species (Version" in credits.citations_text()
    assert "<i>Systematic Biology, 61</i>(3)" in credits.citations_html()
    assert "(if" not in credits.about_text()


def test_about_dialog_opens(win, monkeypatch):
    """The About button must show DILAS's credits, not Python's built-in credits()."""
    w, _ = win
    shown = {}
    monkeypatch.setattr(M.QDialog, "exec_", lambda d: shown.setdefault("text", d.findChild(M.QTextBrowser).toPlainText()))
    w.about()
    assert "Divergence Inference of Lineages And Species" in shown["text"]
    assert "Copyright © 2026 Dr. Dilakshini Dayananda" in shown["text"]
    for notice in ("Copyright 2003 by John P. Huelsenbeck and Fredrik Ronquist", "Copyright (c) 2021 Phylogenetic Likelihood Working Group",
                   "Copyright (C) 2006 by BUI Quang Minh", "Riverbank Computing Limited", "The Qt Company Ltd", "Python Software Foundation"):
        assert notice in shown["text"]
    assert "Dilakshini Dayananda" in shown["text"] and "https://doi.org/10.1093/sysbio/sys029" in shown["text"]


def test_branding_icon_and_name(qapp):
    """DILAS's own icon and name on every window (person's request, 21 December)."""
    assert (M.ICON / "drdila.ico").stat().st_size > 1000 and (M.ICON / "drdila.png").exists()
    M.brand(qapp)
    assert not qapp.windowIcon().isNull() and qapp.applicationName() == "DILAS"


def test_icon_shows_on_any_wallpaper():
    """The desktop icon has its own tile behind the mark, at every size Windows asks for (person's report, 29 December)."""
    from PyQt5.QtGui import QImageReader
    r, sizes = QImageReader(str(M.ICON / "drdila.ico")), set()
    for i in range(r.imageCount()):
        r.jumpToImage(i)
        im = r.read()
        n = im.width()
        sizes.add(n)
        inside = [im.pixelColor(x, y) for x in range(n // 5, n - n // 5) for y in range(n // 5, n - n // 5)]
        assert all(c.alpha() == 255 for c in inside), f"see-through at {n} px"
        assert im.pixelColor(n // 4, n * 3 // 4).lightness() > 200 and any(c.lightness() < 90 for c in inside), n
    assert sizes == {16, 20, 24, 32, 40, 48, 64, 96, 128, 256}


def test_header_artwork_used_when_supplied(qapp, tmp_path, monkeypatch):
    """Once the logo's header picture is in assets, the top bar shows it."""
    import shutil
    shutil.copy(M.ICON / "drdila.png", tmp_path / "drdila.png")
    shutil.copy(M.ICON / "drdila.png", tmp_path / "header.png")
    monkeypatch.setattr(M, "ICON", tmp_path)
    _home(monkeypatch, tmp_path)
    w = M.MainWindow(FakeGpu(), run_async=False)
    w.timer.stop()
    assert not w.tagline.pm.isNull() and M.credits.TAGLINE in w.tagline.toolTip()


def test_citation_matches_the_run(win, tmp_path, monkeypatch):
    """The Citation button: the engine first, BEAGLE only when the run used it, ModelFinder only when it chose the model."""
    from drdila import citation
    w, _ = win
    s = w.settings
    s.use_modelfinder, s.stoprule, s.stopval, s.ngen = True, True, 0.01, 1_000_000
    s.model.dna_model, s.model.rates = "HKY", "invgamma"
    local = citation.citation_text(s, None, 400_000, 0.0081)
    assert "HKY+I+G" in local and "ModelFinder" in local and "Kalyaanamoorthy" in local
    assert "BEAGLE" not in local and "GPU" not in local, local
    assert "performed in MrBayes 3.2.10 (Ronquist et al., 2012), run via DILAS v" in local
    assert "stopped when the average standard deviation of split frequencies fell below 0.01 (final value 0.0081)" in local
    assert "400,000 generations" in local and "Two independent runs of 4 chains" in local
    gpu = citation.citation_text(s, "gpu")
    assert "with the BEAGLE library (Ayres et al., 2012, 2019), using its GPU implementation, run via DILAS v" in gpu and "(Dayananda, 2026)" in gpu and "10.1093/sysbio/syr100" in gpu and "10.1093/sysbio/syz020" in gpu
    cpu = citation.citation_text(s, "cpu")
    assert "using its CPU implementation, run via" in cpu and "GPU" not in cpu and "10.1093/sysbio/syz020" in cpu
    # BEAGLE and its hardware come from the commands the run was given, not from the Connect GPU switch.
    from drdila.mrbayes_block import build
    (tmp_path / "job.nex").write_text("begin mrbayes;\n  set usebeagle=yes beagledevice=cpu;\nend;\n")
    w.results_dir = str(tmp_path)
    assert "using its CPU implementation" in w.run_citation()
    s.use_gpu = True
    assert citation.beagle_used(build(s)) == "gpu"
    s.use_gpu = False
    assert citation.beagle_used(build(s)) is None
    s.use_modelfinder = False
    assert "IQ-TREE" not in citation.citation_text(s, None)
    shown = {}
    monkeypatch.setattr(M.QDialog, "exec_", lambda d: shown.setdefault("t", d.windowTitle()))
    w.job_id = "job-1"
    w.job_status = {"state": "done", "progress": {}}
    w.show_results_screen()
    assert w.results.cite.text() == "Citation" and w.results.cite.isEnabled()
    w.results.cite.click()
    assert shown["t"] == "Citation"


def test_no_other_program_names_in_messages():
    """Error and status messages carry only DILAS's name; credits stay on the About screen."""
    from drdila.server.runner import mrbayes_reason
    assert mrbayes_reason(["ERROR: x"], 1).startswith("The analysis stopped")
    assert mrbayes_reason(["no clue"], 1).startswith("The analysis stopped")


def test_update_check(win, monkeypatch):
    """Update: says up to date, or offers the newer build (from the release's latest.json)."""
    from drdila import updates
    w, _ = win

    def newer(version, build, mine="a", my_build=64):
        return updates.newer({"version": version, "build": build, "commit": "b"}, mine, my_build, "0.1.0")
    assert newer("0.1.0", 65) and newer("0.2.0", 65) and newer("0.10.0", 65)
    assert not newer("0.1.0", 64) and not newer("0.1.0", 63) and not newer("0.0.9", 99)
    assert not updates.newer({"version": "0.1.0", "commit": "b"}, "a", 64, "0.1.0")  # a release without a number
    assert not updates.newer({"version": "9", "build": 65, "commit": "a"}, "a", 64)  # the same code built again
    monkeypatch.setattr(updates, "current_commit", lambda: None)
    assert not updates.newer({"version": "9", "build": 65, "commit": "b"})  # run from source: never offered
    monkeypatch.setattr(updates, "current_build", lambda: 64)
    monkeypatch.setattr(updates, "fetch_latest", lambda timeout=10: {"version": "0.1.0", "build": 65, "commit": "new"})
    monkeypatch.setattr(updates, "current_commit", lambda: "new")
    said = []
    monkeypatch.setattr(M.QMessageBox, "information", lambda *a: said.append(a[2]))
    w.check_updates(quiet=False)
    assert said == ["DILAS is up to date."]
    monkeypatch.setattr(updates, "current_commit", lambda: "old")
    asked = []
    monkeypatch.setattr(w, "ask_update", lambda text: asked.append(text) or "later")
    w.check_updates(quiet=True)
    assert "0.1.0 (build 65)" in asked[0] and "this computer" in asked[0]
    w.check_updates(quiet=True)
    assert len(asked) == 1  # not asked again at the next start
    w.job_status, w.job_on_gpu = {"state": "running"}, False  # never replace the app under a local run
    w.do_update(True, False)
    assert "A run is going on this computer" in said[-1]


def test_update_later_and_skip(tmp_path, monkeypatch):
    from drdila import updates
    f, a, b = tmp_path / "home" / "updates.json", {"commit": "a"}, {"commit": "b"}
    assert not updates.snoozed(a, f)
    updates.snooze(a, f, skip=False)
    assert updates.snoozed(a, f) and not updates.snoozed(b, f)  # a newer build is offered at once
    now = updates.time.time()
    monkeypatch.setattr(updates.time, "time", lambda: now + 8 * 86400)
    assert not updates.snoozed(a, f)
    updates.snooze(a, f, skip=True)
    monkeypatch.setattr(updates.time, "time", lambda: now + 900 * 86400)
    assert updates.snoozed(a, f) and not updates.snoozed(b, f)
    f.write_text("broken")
    assert not updates.snoozed(a, f)


def test_update_question_buttons(win):
    from PyQt5.QtCore import QTimer
    w, _ = win
    for name, want in (("Update", "update"), ("Later", "later"), ("Skip", "skip"), (None, "later")):
        def press():
            box = QtWidgets.QApplication.activeModalWidget()
            if name:
                next(x for x in box.buttons() if x.text() == name).click()
            else:
                box.close()
        QTimer.singleShot(100, press)
        assert w.ask_update("Update now?") == want


# ---- a run that no longer exists ----

def _reopen(tmp_path, gpu=None, local=None, **record):
    """DILAS opened again with this record of its last run."""
    import json
    M.CURRENT.parent.mkdir(parents=True, exist_ok=True)
    M.CURRENT.write_text(json.dumps({"job_id": "old-1", "on_gpu": False, "settings": {}, **record}))
    from drdila.client.local import LocalComputer
    w = M.MainWindow(gpu or FakeGpu(), run_async=False, local=local or LocalComputer(tmp_path / "runs"),
                     use_gpu=bool(record.get("on_gpu")))
    w.timer.stop()
    return w


def _can_start(w, tmp_path):
    f = tmp_path / "aln.fasta"
    f.write_text(FASTA)
    w.set_alignment(str(f))
    w.home.og.setCurrentText("Mouse")
    w.refresh()
    return w.home.start.isEnabled() and w.home.start.isVisibleTo(w.home) and w.home.scroll.isEnabled()


@pytest.mark.parametrize("on_gpu", [False, True])
def test_a_run_that_is_gone_does_not_lock_home(qapp, tmp_path, monkeypatch, on_gpu):
    _home(monkeypatch, tmp_path)
    gpu = FakeGpu()
    monkeypatch.setattr(gpu, "status", lambda job: {"state": "missing"})
    w = _reopen(tmp_path, gpu, on_gpu=on_gpu)
    assert w.job_id is None and not M.CURRENT.exists()  # so it isn't said again next time
    assert "no longer on" in w.home.gone_msg.text() and w.home.gone_msg.isVisibleTo(w.home)
    assert w.history.get("old-1").state == "missing"
    assert _can_start(w, tmp_path)
    w.home.start.click()
    assert w.job_id and not w.home.gone_msg.text()


def test_a_finished_run_whose_folder_was_cleared_still_shows_its_results(qapp, tmp_path, monkeypatch):
    import json
    from drdila.history import History, Run
    _home(monkeypatch, tmp_path)
    kept = tmp_path / "results" / "old-1"
    kept.mkdir(parents=True)
    (kept / "status.json").write_text(json.dumps({"state": "done", "finished": 1.8e9, "progress": {}}))
    History(M.RUNS).save(Run(job_id="old-1", results_dir=str(kept)))
    w = _reopen(tmp_path)
    assert w.stack.currentWidget() is w.results and w.results.tree.isEnabled()
    w.poll()
    assert w.job_id == "old-1" and w.stack.currentWidget() is w.results


def test_a_run_that_cannot_be_checked_can_be_left(qapp, tmp_path, monkeypatch):
    from drdila.client.connection import Unreachable
    _home(monkeypatch, tmp_path)
    gpu = FakeGpu()

    def gone(job):
        raise Unreachable()
    monkeypatch.setattr(gpu, "status", gone)
    w = _reopen(tmp_path, gpu, on_gpu=True)
    leave = w.home.leave
    assert w.job_id == "old-1" and not _can_start(w, tmp_path)  # it may still be going: nothing is dropped
    assert leave.isVisibleTo(w.home)
    _answer(monkeypatch, QtWidgets.QMessageBox.No)
    leave.click()
    assert w.job_id == "old-1"
    _answer(monkeypatch, QtWidgets.QMessageBox.Yes)
    leave.click()
    assert w.job_id is None and not leave.isVisibleTo(w.home) and gpu.cancelled == []
    assert w.history.get("old-1")  # still under Results
    assert w.gpu_switch.isEnabled()
    w.gpu_switch.setChecked(False)  # the GPU computer is off, so the next run goes on this one
    assert _can_start(w, tmp_path)


def test_new_run_is_not_offered_while_the_run_can_be_checked(win):
    w, _ = win
    _running(w)
    assert not w.home.leave.isVisibleTo(w.home)


def test_a_late_answer_about_another_run_is_ignored(win, monkeypatch):
    w, gpu = win
    waiting = []
    w.job_id = "old-1"
    monkeypatch.setattr(gpu, "status", lambda job: {"state": "missing"})
    monkeypatch.setattr(w, "bg", lambda fn, cb: waiting.append((fn, cb)))
    w.poll()
    w.job_id, w.job_status = "job-2", {"state": "running"}
    fn, cb = waiting[0]
    cb(fn(), None)
    assert w.job_id == "job-2" and w.job_status == {"state": "running"}


def test_a_run_that_could_not_start_says_why(win):
    w, _ = win
    w.home.start.click()
    w.on_status({"state": "failed", "error": "The analysis stopped: bad <sign> & more", "progress": {}})
    t = w.results.verdict.text()
    assert "could not start" in t and "Bad &lt;sign&gt; &amp; more." in t
    assert "tried" not in t and "Continue" not in t and w.results.cont_box.isHidden()
    w.on_status({"state": "failed", "error": "x", "auto_resumes": 2, "progress": {"generation": 5000, "total": 9000}})
    w.show_results_screen()
    t = w.results.verdict.text()
    assert "carry on 2 times" in t and "Press Continue" in t and not w.results.cont_box.isHidden()


def test_a_copy_that_cannot_send_reports_does_not_say_it_sent_one(win, monkeypatch):
    """The public installer carries no reports key, so a failed run must not claim a report went out."""
    w = win[0]
    w.prefs.on = True
    for can, words in ((False, "No bug report was sent"), (True, "A bug report was sent by itself")):
        monkeypatch.setattr(w, "can_send_reports", lambda can=can: can)
        w.results.show_run(None, {"state": "failed", "error": "x"}, M.verdict.Checks(), "GTR", True, False)
        assert w.results.sent_note.text().startswith(words)
