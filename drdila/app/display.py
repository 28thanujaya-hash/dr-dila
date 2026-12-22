"""How big DILAS is on the screen: Windows' display scaling, the size of the windows, and the text size keys.

All sizes in the app are written for a screen at 100%. Qt 5 leaves them at that many real pixels unless it is
told to follow the display scaling, which makes the whole app too small on a laptop set to 125% or 150%.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from PyQt5.QtCore import QObject, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QGuiApplication, QKeySequence
from PyQt5.QtWidgets import QApplication, QDialog, QShortcut, QWidget

from .widgets import STYLE

STEPS = (0.9, 1.0, 1.12, 1.25, 1.4)  # of the normal text size
NORMAL = 1.0
TITLE_BAR = 40  # room for the title bar, which Qt doesn't count in a window's size


def follow_display_scaling() -> None:
    """Follow the display scaling set in Windows. Must be called before the QApplication is made."""
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    # Without this Qt rounds the scaling to a whole number: 125% would stay 100%, and 150% would become 200%.
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)


def size_within(width: int, height: int, available: QSize) -> QSize:
    """The wanted window size, or less when the free part of the screen is smaller."""
    return QSize(min(width, available.width()), min(height, available.height() - TITLE_BAR))


def resize_to_fit(w: QWidget, width: int, height: int) -> None:
    """Size a window so that all of it, with its bottom buttons, is on the screen."""
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        w.resize(width, height)
        return
    free = screen.availableGeometry()
    size = size_within(width, height, free.size())
    w.resize(size)
    if not isinstance(w, QDialog):  # Qt places dialogs over their window, and keeps them on the screen
        w.move(free.x() + (free.width() - size.width()) // 2,
               free.y() + (free.height() - TITLE_BAR - size.height()) // 2)


def style_at(scale: float) -> str:
    """The app's style with its text, and the heights and widths that hold text, at this scale."""
    return re.sub(r"(font-size|(?:min|max)-(?:height|width)): (\d+)px",
                  lambda m: f"{m[1]}: {round(int(m[2]) * scale)}px", STYLE)


class TextSize(QObject):
    """Ctrl and + / - / 0 change the text size of every DILAS window. The choice is remembered in a file."""

    changed = pyqtSignal(str)  # the new style

    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self.scale = NORMAL
        try:
            saved = json.loads(path.read_text())["text_size"]
            if saved in STEPS:
                self.scale = float(saved)
        except (OSError, ValueError, KeyError, TypeError):
            pass  # nothing saved, or not readable: the normal size

    def attach(self, window: QWidget) -> None:
        """Give this window the current text size and the keys that change it."""
        window.setStyleSheet(style_at(self.scale))
        self.changed.connect(window.setStyleSheet)
        for keys, fn in (("Ctrl++", self.larger), ("Ctrl+=", self.larger), ("Ctrl+-", self.smaller),
                         ("Ctrl+0", self.normal)):
            QShortcut(QKeySequence(keys), window, fn)

    def larger(self) -> None:
        self._set(STEPS[min(STEPS.index(self.scale) + 1, len(STEPS) - 1)])

    def smaller(self) -> None:
        self._set(STEPS[max(STEPS.index(self.scale) - 1, 0)])

    def normal(self) -> None:
        self._set(NORMAL)

    def _set(self, scale: float) -> None:
        if scale == self.scale:
            return
        self.scale = scale
        self.changed.emit(style_at(scale))
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"text_size": scale}))
        except OSError:
            pass  # the size still changes, it just isn't remembered
