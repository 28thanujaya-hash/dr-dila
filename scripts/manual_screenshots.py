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
    reports.where = lambda: "DILAS (example) on LAPTOP (Windows 11)"

    # Connect GPU off (the default): runs on this computer. The stand-ins play both computers.
    w = M.MainWindow(StandIn(), run_async=False, local=StandIn(), use_gpu=False)
    w.timer.stop()
    w.set_alignment(str(SAMPLE))
    w.pages[0].path.setText("C:\\Users\\Example\\Documents\\primates.nex")
    w.show()
    for i, name, h in ((0, "1-data.png", 900), (1, "2-model.png", 1000), (2, "3-settings.png", 1150),
                       (3, "4-review.png", 1000)):
        w.show_step(i)
        shot(w, name, height=h)
    # Advanced sections open
    for i, name, h in ((1, "2-model-advanced.png", 2100), (2, "3-settings-advanced.png", 2000)):
        w.show_step(i)
        for c, _ in w.pages[i].groups:
            c.set_open(True)
        shot(w, name, height=h)
        for c, _ in w.pages[i].groups:
            c.set_open(False)
    w.job_id = "example"
    w.poll()
    w.show_step(4)
    shot(w, "5-running.png", height=820)
    w.pages[5].show_results("C:\\Users\\Example\\DILAS results\\primates 1")
    w.show_step(5)
    shot(w, "6-results.png", height=900)

    # The Connect GPU switch, on, and the header it sits in.
    w.show_step(2)
    w.gpu_switch.setChecked(True)
    QApplication.processEvents()
    w.grab(QRect(0, 0, 900, 110)).save(str(OUT / "connect-gpu.png"))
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

    # About and error report: open, grab, close.
    def grab_dialog(open_fn, name, width, height):
        def later():
            for top in app.topLevelWidgets():
                if isinstance(top, QDialog) and top.isVisible():
                    shot(top, name, width=width, height=height)
                    top.reject()
        from PyQt5.QtCore import QTimer
        QTimer.singleShot(200, later)
        open_fn()
    grab_dialog(w.about, "about.png", 680, 560)
    w.job_status = {}  # no made-up run figures: the paragraph uses the settings only
    grab_dialog(w.show_citation, "citation.png", 680, 520)
    w.job_status = {"state": "failed"}
    w.job_id = "example"  # the report then holds the stand-in's text, not a real log
    grab_dialog(w.error_report, "error-report.png", 640, 480)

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
