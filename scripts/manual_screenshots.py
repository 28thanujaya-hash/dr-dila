"""Make the screenshots in docs/manual/images from public example data only.

Run from the repository root:  QT_QPA_PLATFORM=offscreen python scripts/manual_screenshots.py

It uses MrBayes's own example file third_party/mrbayes/examples/primates.nex and a
stand-in for the GPU computer, so the pictures hold nothing from anyone's computers.
The example tree, docs/manual/examples/primates.con.tre, is a short MrBayes run on that file
(200,000 steps, 2 runs of 4 chains, seed 1).
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PyQt5.QtCore import QRect
from PyQt5.QtWidgets import QApplication, QDialog  # noqa: E402

import drdila.app.main as M  # noqa: E402
from drdila import reports, tree as T  # noqa: E402
from drdila.app.treeview import TreeViewer  # noqa: E402

OUT = ROOT / "docs" / "manual" / "images"
SAMPLE = ROOT / "third_party" / "mrbayes" / "examples" / "primates.nex"
TREE = ROOT / "docs" / "manual" / "examples" / "primates.con.tre"


class StandIn:
    """Plays the GPU computer: always reachable, a run half way through."""

    def __init__(self, state="running"):
        self.state = state

    def reachable(self):
        return True

    def fetch_results(self, job, dest):
        Path(dest).mkdir(parents=True, exist_ok=True)
        return []

    def continue_run(self, job, ngen=None, stoprule=None, stopval=None):
        pass

    def resummarise(self, job, s):
        pass

    def status(self, job):
        return {"state": self.state, "gpu_share": "full",
                "progress": {"generation": 430000, "total": 1000000, "seconds_left": 9000, "asdsf": 0.0123}}

    def submit(self, path, s, tree):
        return "example"

    def cancel(self, job):
        pass

    def error_report(self, job):
        return "Run state: failed.\nMrBayes: Error when setting parameter \"Stopval\" (example)."


def shot(w, name, width=900, height=None):
    w.resize(width, height or w.height())
    QApplication.processEvents()
    w.grab().save(str(OUT / name))
    print("saved", name)


def example_tree() -> T.Node:
    """The example tree, rooted on the lemur, with the apes and the macaques coloured."""
    tree = T.read_nexus_tree(TREE.read_text())
    tree = T.reroot(tree, next(n for n in tree.leaves() if n.name == "Lemur_catta"))
    for colour, tips in (("#1f6a8a", {"Homo_sapiens", "Pan", "Gorilla", "Pongo", "Hylobates"}),
                         ("#b45f06", {"Macaca_fuscata", "M_mulatta", "M_fascicularis", "M_sylvanus"})):
        next(n for n in tree.walk() if {t.name for t in n.leaves()} == tips).colour = colour
    return tree


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    M.brand(app)
    home = Path(tempfile.mkdtemp())
    M.HOME, M.PRESETS, M.CURRENT = home, home / "presets", home / "current.json"
    M.RUNS, M.PREFS, M.RESULTS = home / "runs.json", home / "prefs.json", home / "results"
    reports.where = lambda: "DILAS (example) on LAPTOP (Windows 11)"

    # Connect GPU off (the default): runs on this computer. The stand-ins play both computers.
    w = M.MainWindow(StandIn(), run_async=False, local=StandIn(), use_gpu=False)
    w.timer.stop()
    w.set_alignment(str(SAMPLE))
    w.home.path.setText("primates.nex")
    w.home.og.setCurrentText("Lemur_catta")
    w.refresh()
    w.show()
    shot(w, "1-home.png", width=1200, height=760)
    shot(w, "1-home-narrow.png", width=820, height=700)

    # The same screen for maximum likelihood, then back.
    w.home.method.setCurrentIndex(w.home.method.findData("ml"))
    QApplication.processEvents()
    shot(w, "1-home-ml.png", width=1200, height=560)
    w.home.method.setCurrentIndex(w.home.method.findData("bayesian"))
    QApplication.processEvents()

    # The run, in its own window, with Home locked behind it.
    w.job_id = "example"
    w.poll()
    w.show_run_window()
    shot(w.run_window, "2-run.png", width=820, height=360)
    shot(w, "2-home-locked.png", width=1200, height=400)
    w.history.save(M.Run(job_id="example-ml", file=str(SAMPLE), settings=M.AnalysisSettings(method="ml").to_dict(),
                         state="running", started=1798270000, model="TPM2u+F+G4"))
    w.job_id = "example-ml"
    w.run_window.show_status({"state": "running", "modelfinder_model": "TPM2u+F+G4", "progress": {
        "stage": "search", "search_rounds": 60, "best_score": -5721.663, "seconds_left": 25}})
    shot(w.run_window, "2-run-ml.png", width=820, height=360)
    w.history.update("example-ml", state="done")
    w.job_id = "example"
    w.run_window.close()

    # The results of a run that finished, in the main window.
    results = Path(tempfile.mkdtemp())
    (results / "DILAS.pstat").write_text(
        "ID\tMean\tVariance\tLower\tUpper\tMedian\tminESS\tavgESS\tPSRF\n"
        "TL\t0.57\t0.001\t0.50\t0.64\t0.57\t512\t900\t1.002\n")
    w.results_dir = str(results)
    w.job_status = {"state": "done", "finished": 0,
                    "progress": {"generation": 1000000, "total": 1000000, "asdsf": 0.0082}}
    w.history.save(M.Run(job_id="example", on_gpu=False, file=str(SAMPLE), settings=w.settings.to_dict(),
                         state="done", started=1798280000, finished=0, results_dir=str(results)))
    w.show_results_screen()
    shot(w, "3-results.png", width=1200, height=820)

    # A maximum likelihood run that finished.
    ml = M.AnalysisSettings(method="ml")
    w.settings, bayesian = ml, w.settings
    w.results.show_run(M.Run(job_id="example-ml", file=str(SAMPLE), settings=ml.to_dict(), state="done",
                             started=1798270000, model="TPM2u+F+G4"),
                       {"state": "done"}, M.verdict.Checks(), "TPM2u+F+G4", reports_on=False, sent_once=False)
    shot(w, "3-results-ml.png", width=1200, height=420)
    w.settings = bayesian

    # A run that was stopped: the same screen, with Continue.
    w.job_status = {"state": "cancelled", "progress": {"generation": 430000, "total": 1000000}}
    w.show_results_screen()
    shot(w, "4-run-stopped.png", width=1200, height=560)

    # The list of earlier runs.
    runs = M.EarlierRuns(w, w.history.all())
    runs.show()
    shot(runs, "5-earlier-runs.png", width=960, height=320)
    runs.reject()
    w.go_home(keep=True)

    # The Connect GPU switch, on, in the band it sits in.
    w.gpu_switch.setChecked(True)
    QApplication.processEvents()
    w.grab(QRect(0, 64, 1200, 92)).save(str(OUT / "connect-gpu.png"))
    print("saved connect-gpu.png")
    w.gpu_switch.setChecked(False)

    # The switch in each of its four states, on the header's blue.
    from PyQt5.QtWidgets import QVBoxLayout, QWidget
    from drdila.app.widgets import ACCENT, Switch
    box = QWidget()
    box.setStyleSheet(f"background: {ACCENT};")
    col = QVBoxLayout(box)
    for state in Switch.LOOK:
        b = Switch("")
        b.setChecked(state != "off")
        b.set_state(state)
        col.addWidget(b)
    box.show()
    QApplication.processEvents()
    box.grab().save(str(OUT / "connect-gpu-states.png"))
    print("saved connect-gpu-states.png")
    box.close()

    # About, the citation, and the bug report notice: open, grab, close.
    def grab_dialog(open_fn, name, width, height):
        def later():
            for top in app.topLevelWidgets():
                if isinstance(top, QDialog) and top.isVisible():
                    shot(top, name, width=width, height=height)
                    top.accept()  # the first-use notice refuses reject(): it wants a real answer
        from PyQt5.QtCore import QTimer
        QTimer.singleShot(200, later)
        open_fn()
    grab_dialog(w.about, "about.png", 680, 620)
    w.job_status = {}  # no made-up run figures: the paragraph uses the settings only
    grab_dialog(w.show_citation, "citation.png", 680, 520)
    w.job_status = {"state": "failed", "error": 'Could not open file "[removed]"'}
    grab_dialog(lambda: w.show_report_notice(first=True), "bug-reports.png", 720, 620)
    grab_dialog(lambda: w.show_report_notice(example=True), "bug-report-example.png", 720, 560)
    grab_dialog(w.show_commands, "commands.png", 720, 520)

    # Tree viewer
    tv = TreeViewer(example_tree(), "example tree")
    tv.show()
    tv.draw()
    tv.fit()
    shot(tv, "tree-viewer.png", width=980, height=620)
    tv.layout_box.setCurrentIndex(tv.layout_box.findData("circular"))
    shot(tv, "tree-viewer-circular.png", width=980, height=820)


if __name__ == "__main__":
    main()
