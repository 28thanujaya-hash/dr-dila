"""Things that work on Linux and fail on the Windows laptop, and closing DILAS with work going."""
import ast
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).parent.parent
SOURCES = [p for d in ("drdila", "installer", "scripts") for p in sorted((ROOT / d).rglob("*.py"))]
# Padding and case flags such as %-I, %_d and %^a are an extension of Linux and macOS. "%#I" is
# Windows's own, and fails to do the same elsewhere. %P, %s and others are Linux only too.
NOT_PORTABLE = re.compile(r"%(?:[-_^#0EO]+[A-Za-z]|[klPs])")


def date_formats(tree):
    """Every date format in a source file: strftime("...") and f"{d:...}"."""
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) == "strftime":
            texts = [c for a in [*n.args, *(k.value for k in n.keywords)] for c in ast.walk(a)]
        elif isinstance(n, ast.FormattedValue) and n.format_spec:
            texts = list(ast.walk(n.format_spec))
        else:
            continue
        for c in texts:
            if isinstance(c, ast.Constant) and isinstance(c.value, str):
                yield c.lineno, c.value


def bad_formats(text):
    return [(line, f) for line, f in date_formats(ast.parse(text)) if NOT_PORTABLE.search(f)]


def test_no_date_format_that_fails_on_windows():
    """Runs on Linux too, so it catches there what only Windows would refuse to print."""
    assert len(SOURCES) > 20
    assert bad_formats('d.strftime("%d %b %Y, %-I:%M %p")') and bad_formats('f"{d:%-d}"')
    found = [f"{p.relative_to(ROOT)}:{line} {f}" for p in SOURCES
             for line, f in bad_formats(p.read_text(encoding="utf-8"))]
    assert not found, found


@pytest.mark.parametrize("hour, shown", [(0, "12:05 AM"), (9, "9:05 AM"), (12, "12:05 PM"), (14, "2:05 PM")])
def test_finished_time(hour, shown):
    pytest.importorskip("PyQt5.QtWidgets")
    from drdila.app.results import when
    d = datetime(2026, 12, 6, hour, 5)
    assert when(d.timestamp()) == f"{d:%d %b %Y}, {shown}"
    assert when(0) == ""


# ---- background work ----

def _wait(app, until, seconds=10):
    end = time.time() + seconds
    while not until() and time.time() < end:
        app.processEvents()
        time.sleep(0.005)
    assert until()


@pytest.fixture
def qapp():
    QtWidgets = pytest.importorskip("PyQt5.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_every_answer_comes_back_on_the_screen_thread(qapp):
    from drdila.app.main import Background
    b, got = Background(), []

    def fail():
        raise RuntimeError("no")
    for i in range(200):
        b.start(lambda i=i: i, lambda r, e: got.append((r, e, threading.current_thread())))
    b.start(fail, lambda r, e: got.append((r, str(e), threading.current_thread())))
    _wait(qapp, lambda: len(got) == 201)
    assert {t for *_, t in got} == {threading.main_thread()}
    assert {r for r, e, _ in got if e is None} == set(range(200)) and (None, "no") in [g[:2] for g in got]
    assert b.waiting == 0 and not b.timer.isActive()


def test_a_dialog_opened_by_one_answer_does_not_hold_up_the_next(qapp):
    from PyQt5.QtCore import QEventLoop, QTimer
    from drdila.app.main import Background
    b, got, loop = Background(), [], QEventLoop()

    def dialog(*_):  # waits, as a message box does, until the second answer arrives
        QTimer.singleShot(5000, loop.quit)
        b.start(lambda: 1, lambda *_: (got.append("second"), loop.quit()))
        loop.exec_()
        got.append("closed")
    b.start(lambda: 1, dialog)
    _wait(qapp, lambda: "closed" in got)
    assert got == ["second", "closed"]


def test_closing_dilas_while_work_is_going_is_clean():
    """Closing during a check of the GPU computer used to raise "_Sig has been deleted", or crash."""
    pytest.importorskip("PyQt5.QtWidgets")
    code = ("import sys, time\n"
            "from PyQt5.QtCore import QTimer\nfrom PyQt5.QtWidgets import QApplication, QMainWindow\n"
            "from drdila.app.main import Background\n"
            "app = QApplication([]); w = QMainWindow(); b = Background(w)\n"
            "for s in (0.2, 0.3, 0.5, 30): b.start(lambda s=s: time.sleep(s), lambda *_: None)\n"
            "QTimer.singleShot(200, app.quit)\nsys.exit(app.exec_())\n")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=25)
    assert r.returncode == 0, r.stderr
    assert "Error" not in r.stderr and "Traceback" not in r.stderr
