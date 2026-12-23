"""Small building blocks shared by the DILAS screens."""

from __future__ import annotations

from typing import Any, Callable

from PyQt5.QtCore import QPoint, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPixmap
from PyQt5.QtWidgets import (
    QAbstractButton, QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QLayout, QLineEdit,
    QMessageBox, QPushButton, QSizePolicy, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

ACCENT = "#1f6a8a"
STYLE = f"""
QWidget {{ font-size: 15px; }}
QLabel[role="title"] {{ font-size: 24px; font-weight: 600; }}
QLabel[role="lead"], QLabel[role="help"] {{ color: #5b6770; }}
QLabel[role="help"] {{ font-size: 13px; }}
QLabel[role="cmd"] {{ color: {ACCENT}; font-family: monospace; font-size: 12px; }}
QLabel[role="h3"] {{ font-weight: 600; font-size: 16px; padding-top: 10px; }}
QLabel[role="error"] {{ background: #fdecea; color: #b3261e; border: 1px solid #b3261e; border-radius: 6px; padding: 6px; }}
QLabel[role="warning"] {{ background: #fff4dc; color: #8a5a00; border: 1px solid #8a5a00; border-radius: 6px; padding: 6px; }}
QLabel[role="note"] {{ background: #eef3f6; color: #3b5563; border: 1px solid #d3dde2; border-radius: 6px; padding: 6px; }}
QLabel[role="banner"] {{ background: #fdecea; color: #b3261e; border: 1px solid #b3261e; border-radius: 8px; padding: 10px; font-weight: 600; }}
QPushButton {{ min-height: 36px; max-height: 36px; min-width: 112px; padding: 0 14px; }}
QPushButton[role="small"] {{ min-width: 70px; }}
QPushButton[role="primary"] {{ background: {ACCENT}; color: white; font-weight: 600; border-radius: 6px; }}
QPushButton[role="primary"]:disabled {{ background: #9fb6c2; }}
QPushButton[role="step"] {{ min-height: 44px; max-height: 44px; min-width: 82px; padding: 0 6px; border: 1px solid #d3dde2; border-radius: 6px; background: white; }}
QPushButton[role="step"][state="cur"] {{ background: {ACCENT}; color: white; }}
QPushButton[role="step"][state="done"] {{ background: #e2eff5; border-color: {ACCENT}; }}
QPushButton[role="step"][bad="true"] {{ border-bottom: 3px solid #b3261e; }}
"""


class _Text(QLabel):
    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.updateGeometry()  # Qt remembers the height from before a change of text size made while hidden


def label(text: str = "", role: str | None = None, wrap: bool = True) -> QLabel:
    w = _Text(text)
    w.setWordWrap(wrap)
    w.setTextInteractionFlags(Qt.TextSelectableByMouse)
    if role:
        w.setProperty("role", role)
    return w


def ask_yes_no(parent: QWidget, title: str, question: str, detail: str) -> bool:
    """An "are you sure" question. True only for Yes: Enter, Escape and closing the window all mean No."""
    box = QMessageBox(QMessageBox.Warning, title, question, QMessageBox.Yes | QMessageBox.No, parent)
    box.setInformativeText(detail)
    box.setDefaultButton(QMessageBox.No)
    box.setEscapeButton(QMessageBox.No)
    return box.exec_() == QMessageBox.Yes


def message(role: str) -> QLabel:
    """An inline error, warning or note. Hidden while empty."""
    w = label("", role)
    w.hide()
    return w


def set_message(w: QLabel, text: str, role: str | None = None) -> None:
    if role:
        w.setProperty("role", role)
        w.style().unpolish(w)
        w.style().polish(w)
    w.setText(text)
    w.setVisible(bool(text))


def restyle(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)


class Artwork(QWidget):
    """A picture that keeps its shape and gets smaller when the window is too narrow for it."""

    def __init__(self, path: str, height: int, smallest: int):
        super().__init__()
        self.pm = QPixmap(path)
        self.full, self.smallest = height, smallest
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)

    def _at(self, height: int) -> int:
        return round(self.pm.width() * height / max(self.pm.height(), 1))

    def sizeHint(self) -> QSize:
        return QSize(self._at(self.full), self.full)

    def minimumSizeHint(self) -> QSize:
        return QSize(self._at(self.smallest), self.full)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        size = self.pm.size().scaled(self.size(), Qt.KeepAspectRatio)
        dpr = self.devicePixelRatioF()
        pm = self.pm.scaled(size * dpr, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap(QRect(QPoint(0, (self.height() - size.height()) // 2), size), pm)


class FlowLayout(QLayout):
    """Puts widgets side by side and continues on a new line when the window is too narrow."""

    def __init__(self, gap: int = 6):
        super().__init__()
        self.items: list = []
        self.setSpacing(gap)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:
        self.items.append(item)

    def count(self) -> int:
        return len(self.items)

    def itemAt(self, i: int):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i: int):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def expandingDirections(self):
        return Qt.Orientations(Qt.Orientation(0))

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._place(QRect(0, 0, width, 0), move=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self.items:
            size = size.expandedTo(item.minimumSize())
        return size

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._place(rect, move=True)

    def _place(self, rect: QRect, move: bool) -> int:
        """Lay the widgets out in lines, each centred in its line. Returns the height used."""
        lines: list[list] = [[]]
        x = 0
        for item in self.items:
            w = item.sizeHint().width()
            if lines[-1] and x + w > rect.width():
                lines.append([])
                x = 0
            lines[-1].append(item)
            x += w + self.spacing()
        y = rect.y()
        for line in lines:
            tall = max((i.sizeHint().height() for i in line), default=0)
            x = rect.x()
            for item in line:
                s = item.sizeHint()
                if move:
                    item.setGeometry(QRect(QPoint(x, y + (tall - s.height()) // 2), s))
                x += s.width() + self.spacing()
            y += tall + self.spacing()
        return y - self.spacing() - rect.y()


class Collapsible(QWidget):
    """An "Advanced" group: a header button that shows or hides its body."""

    def __init__(self, title: str):
        super().__init__()
        self.title = title
        self.btn = QToolButton(text=f"▸ {title}")
        self.btn.setCheckable(True)
        self.btn.setStyleSheet("QToolButton { border: none; font-weight: 600; min-height: 40px; }")
        self.btn.toggled.connect(self.set_open)
        self.body = QFrame()
        self.body.setFrameShape(QFrame.StyledPanel)
        self.inner = QVBoxLayout(self.body)
        self.body.hide()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.addWidget(self.btn)
        lay.addWidget(self.body)
        self.changed = 0

    def set_open(self, on: bool) -> None:
        self.btn.setChecked(on)
        self.body.setVisible(on)
        self._title()

    def set_changed(self, n: int) -> None:
        self.changed = n
        self._title()

    def _title(self) -> None:
        arrow = "▾" if self.btn.isChecked() else "▸"
        extra = f"   ({self.changed} changed)" if self.changed else ""
        self.btn.setText(f"{arrow} {self.title}{extra}")


class Bound:
    """Ties one widget to one AnalysisSettings field.

    get(settings) -> value shown, put(settings, value) stores it. When `default`
    is given, a "Changed from default · Reset" line appears under the widget
    whenever its value differs (used for Advanced settings).
    """

    def __init__(self, widget: QWidget, field: str, get: Callable[[Any], Any] | None = None,
                 put: Callable[[Any, Any], None] | None = None, default: Any = None,
                 changed: Callable[[], None] | None = None):
        self.w, self.field, self.default = widget, field, default
        self._get = get or (lambda s: getattr(s, field))
        self._put = put or (lambda s, v: setattr(s, field, v))
        self.marker: QWidget | None = None
        if default is not None:
            self.marker = QWidget()
            h = QHBoxLayout(self.marker)
            h.setContentsMargins(0, 2, 0, 4)
            h.addWidget(label("Changed from default", "cmd", wrap=False))
            reset = QPushButton("Reset")
            reset.setAccessibleName("Reset to default")
            self.marker.setMinimumHeight(reset.sizeHint().height() + 6)  # never cut off
            reset.clicked.connect(lambda: (self.set(self.default), changed and changed()))
            h.addWidget(reset)
            h.addStretch()
            self.marker.hide()

    def value(self) -> Any:
        w = self.w
        if isinstance(w, QAbstractButton):
            return w.isChecked()
        if isinstance(w, QComboBox):
            return w.currentData()
        if isinstance(w, (QSpinBox, QDoubleSpinBox)):
            return w.value()
        if isinstance(w, QLineEdit):
            return w.text()
        raise TypeError(type(w))

    def set(self, v: Any) -> None:
        w = self.w
        if isinstance(w, QAbstractButton):
            w.setChecked(bool(v))
        elif isinstance(w, QComboBox):
            i = w.findData(v)
            if i >= 0:
                w.setCurrentIndex(i)
        elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
            w.setValue(v)
        elif isinstance(w, QLineEdit):
            w.setText("" if v is None else str(v))

    def load(self, s) -> None:
        self.set(self._get(s))

    def store(self, s) -> None:
        self._put(s, self.value())

    def is_changed(self) -> bool:
        return self.default is not None and self.value() != self.default

    def refresh_marker(self) -> None:
        if self.marker:
            self.marker.setVisible(self.is_changed())


def combo(items: list[tuple[str, Any]]) -> QComboBox:
    c = QComboBox()
    for text, data in items:
        c.addItem(text, data)
    return c


class StepButton(QPushButton):
    go = pyqtSignal(int)

    def __init__(self, i: int, title: str):
        super().__init__(f"{i + 1}  {title}")
        self.i = i
        self.setProperty("role", "step")
        self.clicked.connect(lambda: self.go.emit(self.i))

    def mark(self, state: str, bad: bool) -> None:
        self.setProperty("state", state)
        self.setProperty("bad", "true" if bad else "false")
        restyle(self)


class Switch(QCheckBox):
    """The Connect GPU control: a white button holding a sliding pill, which shows its own state
    in its label and colour, like a VPN or Bluetooth toggle. States: off, connecting, connected, offline.
    Connected looks like off, except that the round knob is green."""

    PAD = 10
    LOOK = {  # state: (label, text colour, pill colour, knob colour, tooltip)
        "off": ("Connect GPU", ACCENT, "#b8c2c8", "white",
                "Runs happen on this computer. Switch on to send them to the GPU computer, through Tailscale."),
        "connecting": ("Connecting…", ACCENT, "#e0a100", "white", "Looking for the GPU computer."),
        "connected": ("GPU connected", ACCENT, "#b8c2c8", "#1d9a46",
                      "New runs go to the GPU computer. Switch off to run on this computer."),
        "offline": ("GPU offline", "#b3261e", "#d9534f", "white",
                    "The GPU computer can't be reached. Check that it is switched on, or switch off to run on this computer."),
    }

    def __init__(self, text: str):
        super().__init__(text)
        self.state = "off"
        self.setCursor(Qt.PointingHandCursor)
        self.set_state("off")

    def set_state(self, state: str) -> None:
        self.state = state
        text, *_, tip = self.LOOK[state]
        self.setText(text)
        self.setToolTip(tip)
        self.update()

    def sizeHint(self) -> QSize:
        f = self.font()
        f.setBold(True)
        from PyQt5.QtGui import QFontMetrics
        fm = QFontMetrics(f)
        widest = max(fm.horizontalAdvance(v[0]) for v in self.LOOK.values())  # no jumping as the label changes
        return QSize(self.PAD + 40 + 10 + widest + 8 + self.PAD, max(36, fm.height() + 12))

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _e) -> None:
        _, ink, pill, knob, _ = self.LOOK[self.state]
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("white"))
        p.drawRoundedRect(QRectF(self.rect()), 6, 6)
        h = 20
        top = (self.height() - h) / 2
        on = self.isChecked()
        x = self.PAD
        p.setBrush(QColor(pill if on else "#b8c2c8"))
        p.drawRoundedRect(QRectF(x, top, 40, h), h / 2, h / 2)
        p.setBrush(QColor(knob if on else "white"))
        p.drawEllipse(QRectF(x + (22 if on else 2), top + 2, h - 4, h - 4))
        p.setPen(QColor(ink))
        f = self.font()
        f.setBold(True)
        p.setFont(f)
        tx = x + 40 + 10
        p.drawText(QRectF(tx, 0, self.width() - tx, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
