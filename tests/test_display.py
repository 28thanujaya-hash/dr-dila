"""Display scaling, window size and the text size keys."""
import json
import os
import subprocess
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PyQt5.QtWidgets")

from PyQt5.QtCore import QSize, Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402

from drdila.app import display as D  # noqa: E402
from drdila.app.widgets import STYLE  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.mark.parametrize("scaling", [1.0, 1.25, 1.5])
def test_app_follows_display_scaling(scaling, tmp_path):
    """The real start of the app, at Windows' 100%, 125% and 150%. The scaling must not be rounded."""
    code = ("import drdila.app.main as M\n"
            "class W:\n"
            "    def show(self):\n"
            "        print(M.QApplication.primaryScreen().devicePixelRatio())\n"
            "        raise SystemExit(0)\n"
            "M.MainWindow = W\n"
            "M.HOME = __import__('pathlib').Path('home')\n"
            "M.main()\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("QT_SCALE", "QT_AUTO", "QT_ENABLE", "QT_SCREEN"))}
    env |= {"QT_FONT_DPI": str(int(96 * scaling)),
            "PYTHONPATH": os.pathsep.join([os.getcwd(), env.get("PYTHONPATH", "")])}
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert float(r.stdout.split()[-1]) == pytest.approx(scaling, abs=0.01)


def test_window_fits_a_small_screen():
    # A 1920 x 1080 laptop at 150% has 1280 x 672 free above the taskbar.
    assert D.size_within(900, 820, QSize(1280, 672)) == QSize(900, 672 - D.TITLE_BAR)
    assert D.size_within(900, 820, QSize(1920, 1040)) == QSize(900, 820)


def test_normal_text_size_is_unchanged(tmp_path):
    assert D.TextSize(tmp_path / "display.json").scale == 1.0
    assert D.style_at(1.0) == STYLE
    assert "QWidget { font-size: 21px; }" in D.style_at(1.4)


def test_keys_change_the_text_size_and_it_is_remembered(qapp, tmp_path):
    f = tmp_path / "home" / "display.json"
    t = D.TextSize(f)
    w = QtWidgets.QWidget()
    t.attach(w)
    w.show()
    w.activateWindow()
    QTest.qWaitForWindowActive(w)
    QTest.keyClick(w, Qt.Key_Plus, Qt.ControlModifier)
    QTest.keyClick(w, Qt.Key_Equal, Qt.ControlModifier)
    assert t.scale == 1.25 and w.styleSheet() == D.style_at(1.25)
    assert D.TextSize(f).scale == 1.25  # the next start
    QTest.keyClick(w, Qt.Key_Minus, Qt.ControlModifier)
    assert t.scale == 1.12
    QTest.keyClick(w, Qt.Key_0, Qt.ControlModifier)
    assert t.scale == 1.0 and json.loads(f.read_text()) == {"text_size": 1.0}
    for _ in range(9):
        t.smaller()
    assert t.scale == 0.9


@pytest.mark.parametrize("text", ["", "not json", "[]", '{"text_size": 7}', '{"text_size": [1]}'])
def test_a_bad_saved_size_means_normal(tmp_path, text):
    f = tmp_path / "display.json"
    f.write_text(text)
    assert D.TextSize(f).scale == 1.0


# ---- resizing ----
def _cut_or_overlapping(w):
    """Buttons and labels in the window that are cut off, cover each other, or need sideways scrolling."""
    W = QtWidgets
    bad = []
    for x in w.findChildren(W.QWidget):
        if not x.isVisible():
            continue
        if isinstance(x, (W.QPushButton, W.QCheckBox, W.QRadioButton)):
            if x.width() < x.sizeHint().width() - 1 or x.height() < x.sizeHint().height() - 2:
                bad.append(("cut", x.text(), x.width(), x.sizeHint().width()))
        if isinstance(x, W.QLabel) and x.wordWrap() and x.height() < x.heightForWidth(x.width()) - 2:
            bad.append(("cut", x.text(), x.height()))
        if isinstance(x, W.QScrollArea) and x.horizontalScrollBar().maximum() > 0:
            bad.append(("sideways", x.horizontalScrollBar().maximum()))
        kids = [k for k in x.children() if isinstance(k, W.QWidget) and k.isVisible() and not k.isWindow()]
        if x.layout() and not isinstance(x, W.QStackedWidget):
            for i, a in enumerate(kids):
                for b in kids[i + 1:]:
                    r = a.geometry() & b.geometry()
                    if r.width() > 1 and r.height() > 1:
                        bad.append(("overlap", type(a).__name__, type(b).__name__))
    return bad


@pytest.fixture
def main_window(qapp, tmp_path, monkeypatch):
    import drdila.app.main as M
    from test_app import FakeGpu
    monkeypatch.setattr(M, "HOME", tmp_path / "home")
    monkeypatch.setattr(M, "CURRENT", tmp_path / "home" / "current.json")
    w = M.MainWindow(FakeGpu(), run_async=False)
    w.timer.stop()
    w.show()
    qapp.processEvents()
    return w


def _settle(w, tries=100):
    """Qt lays a screen out over several rounds, more slowly on a busy computer. Look at the settled result."""
    bad = _cut_or_overlapping(w)
    for _ in range(tries):
        if not bad:
            break
        QTest.qWait(20)
        bad = _cut_or_overlapping(w)
    return bad


def _finished(w, tmp_path):
    """The window showing the results of a run that has ended."""
    w.job_id = "job-1"
    w.results_dir = str(tmp_path)
    w.job_status = {"state": "done", "progress": {"generation": 1000000, "total": 1000000, "asdsf": 0.0312}}
    w.show_results_screen()


@pytest.mark.parametrize("scale", [D.NORMAL, D.STEPS[-1]])
@pytest.mark.parametrize("size", [(100, 100), (640, 632), (960, 1000), (1366, 688), (1920, 1000)])
def test_every_screen_stays_tidy_at_any_window_size(qapp, main_window, tmp_path, scale, size):
    """Home, the results and the run window, at every text size and every window size."""
    w = main_window
    w.text_size._set(scale)
    qapp.processEvents()
    w.resize(*size)
    assert not _settle(w), f"Home at {w.width()} x {w.height()}"
    _finished(w, tmp_path)
    w.resize(*size)
    assert not _settle(w), f"the results at {w.width()} x {w.height()}"
    w.go_home(keep=True)
    w.show_run_window()
    w.run_window.resize(*size)
    assert not _settle(w.run_window), f"the run window at {w.run_window.width()} x {w.run_window.height()}"
    w.run_window.close()


def test_the_settings_reflow_into_fewer_columns_as_the_window_narrows(qapp, main_window):
    """Maximised, the settings use the whole width; narrowed, they fall back to two columns and one."""
    w = main_window
    for width, columns in ((1920, 3), (1366, 3), (1000, 2), (700, 1)):
        for _ in range(6):  # the window shrinks a step at a time as the columns are shared out again
            w.resize(width, 800)
            for _ in range(4):
                qapp.processEvents()
                QTest.qWait(10)
        assert w.home.columns.n == columns, f"{width} gave {w.home.columns.n} columns at {w.width()} px"
    w.resize(1920, 1000)
    for _ in range(8):
        qapp.processEvents()
        QTest.qWait(10)
    # Nothing is held at a fixed width in the middle of the window: the settings fill it.
    assert w.home.columns.width() >= w.width() - 120


def test_smallest_window_fits_half_a_laptop_screen(qapp, main_window):
    # Half of a 1920 x 1080 screen at 150% is 640 wide; a 1366 x 768 one at 150% has about 424 of height free.
    for _ in range(6):
        main_window.resize(1, 1)
        for _ in range(4):
            qapp.processEvents()
            QTest.qWait(10)
    assert main_window.width() <= 640 and main_window.height() <= 424


def test_tree_viewer_buttons_wrap_and_the_tree_follows_the_window(qapp, tmp_path):
    from drdila import tree as T
    from drdila.app.treeview import TreeViewer
    t = D.TextSize(tmp_path / "display.json")
    v = TreeViewer(T.parse_newick("((A:1,B:1):1,(C:1,D:1):2);"), text_size=t)
    v.show()
    for scale in (1.0, 1.4):
        t._set(scale)
        for size in ((100, 100), (640, 632), (1920, 1000)):
            v.resize(*size)
            for _ in range(3):
                qapp.processEvents()
            assert _cut_or_overlapping(v) == [], f"{size} at {scale}"
            seen = v.view.mapToScene(v.view.viewport().rect()).boundingRect()
            assert seen.contains(v.scene.sceneRect()), "the whole tree is in sight"
