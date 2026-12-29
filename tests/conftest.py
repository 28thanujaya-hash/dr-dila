"""One Qt application for the whole test run. When only a test held it, Python could delete it half-way
through a later test, and the tree viewer tests then crashed now and again."""
import os

import pytest


@pytest.fixture(scope="session", autouse=True)
def _keep_qt_alive():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PyQt5 import QtWidgets
    except ImportError:
        yield None
        return
    yield QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
