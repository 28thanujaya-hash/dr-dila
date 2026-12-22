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
