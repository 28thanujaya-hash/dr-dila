"""The "Connect to the GPU computer" screen: a one-time link, step by step."""

from __future__ import annotations

from PyQt5.QtCore import Qt, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..client import pairing
from ..client.connection import Config
from .widgets import STYLE, label


class ConnectDialog(QDialog):
    """Shows four checks with a tick or a fix. Saves the link when all pass."""

    def __init__(self, parent, cfg: Config, run_check=pairing.check, run_async=None):
        super().__init__(parent)
        self.cfg, self.run_check = cfg, run_check
        self.bg = run_async or (lambda fn, cb: cb(*_call(fn)))
        self.result: pairing.Result | None = None
        self.setWindowTitle("Connect to the GPU computer")
        self.setStyleSheet(STYLE)
        v = QVBoxLayout(self)
        t = QLabel("Connect to the GPU computer")
        t.setStyleSheet("font-size:22px; font-weight:600;")
        v.addWidget(t)
        v.addWidget(label("This links the laptop to the home GPU computer once. After that, runs can be started "
                          "from anywhere: home, the office, or a phone hotspot. The GPU computer must have been "
                          "set up with its installer first.", "help"))
        self.grid = QGridLayout()
        self.grid.setColumnStretch(1, 1)
        self.grid.setHorizontalSpacing(10)
        v.addLayout(self.grid)
        self.rows = []
        for i in range(4):
            icon, title, detail = QLabel("○"), QLabel(""), label("", "help")
            icon.setStyleSheet("font-size:18px;")
            icon.setFixedWidth(24)
            fix = QPushButton("")
            fix.hide()
            fix.clicked.connect(lambda _=False, i=i: self._fix(i))
            self.grid.addWidget(icon, 2 * i, 0, Qt.AlignTop)
            self.grid.addWidget(title, 2 * i, 1)
            self.grid.addWidget(fix, 2 * i, 2)
            self.grid.addWidget(detail, 2 * i + 1, 1, 1, 2)
            self.rows.append((icon, title, detail, fix))
        self.summary = label("", "help")
        v.addWidget(self.summary)
        h = QHBoxLayout()
        self.again = QPushButton("Check again")
        self.again.clicked.connect(self.recheck)
        self.done_btn = QPushButton("Close")
        self.done_btn.setProperty("role", "primary")
        self.done_btn.clicked.connect(self.accept)
        h.addWidget(self.again)
        h.addStretch()
        h.addWidget(self.done_btn)
        v.addLayout(h)
        self.resize(620, 460)
        self.recheck()

    def recheck(self) -> None:
        self.summary.setText("Checking…")
        self.again.setEnabled(False)
        self.bg(lambda: self.run_check(self.cfg), self._show)

    def _show(self, res, err) -> None:
        self.again.setEnabled(True)
        if err or res is None:
            self.summary.setText(f"The check could not finish: {err}")
            return
        self.result = res
        first_bad = True
        for (icon, title, detail, fix), s in zip(self.rows, res.steps):
            title.setText(s.title)
            if s.ok:
                icon.setText("✓"); icon.setStyleSheet("font-size:18px; color:#1d7a3a;")
                detail.setText(""); fix.hide()
            elif first_bad:
                first_bad = False
                icon.setText("●"); icon.setStyleSheet("font-size:18px; color:#b3261e;")
                detail.setText(s.detail)
                names = {"install": "Get Tailscale", "signin": "Sign in"}
                fix.setVisible(s.fix in names)
                fix.setText(names.get(s.fix, ""))
                fix.setProperty("fix", s.fix)
            else:
                icon.setText("○"); icon.setStyleSheet("font-size:18px; color:#888;")
                detail.setText(""); fix.hide()
        if res.ok:
            self.cfg.host = res.host
            self.cfg.save()
            self.summary.setText("Connected. The laptop will use this link from now on.")
            self.done_btn.setText("Done")
        else:
            self.summary.setText("Fix the step marked in red, then press Check again.")

    def _fix(self, i: int) -> None:
        what = self.rows[i][3].property("fix")
        if what == "install":
            QDesktopServices.openUrl(QUrl(pairing.DOWNLOAD))
        elif what == "signin":
            pairing.sign_in()


def _call(fn):
    try:
        return fn(), None
    except Exception as e:  # shown in the dialog
        return None, e
