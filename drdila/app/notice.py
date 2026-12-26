"""Bug reports: the notice shown once, the same text under About, and what a report holds.

Nothing is sent before the person has pressed "I agree", and nothing is sent after they switch
bug reports off, apart from the single report offered when a run fails. A report is made from
the fixed list of fields below, and from nothing else: no log lines, no file names, no computer
name, no sequence or group names, and a fresh random number each time.
"""

from __future__ import annotations

import json
import os
import platform
import re
import secrets
import string
from dataclasses import dataclass
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QPushButton, QTextBrowser, QVBoxLayout, QWidget,
)

from .. import credits
from ..settings import AnalysisSettings
from .display import resize_to_fit
from .widgets import label

NOTICE = """<p>If a run goes wrong, or part of a window does not fit your screen, DILAS sends a bug report to
its developers by itself, so that the next update can fix it. Otherwise nothing is sent.
<b>DILAS never collects your sequences, your trees or your results.</b></p>
<table width="100%"><tr valign="top"><td width="50%">
<h3>What is sent</h3>
<ul>
<li>The error message, with names and file locations taken out</li>
<li>The settings of that run, except words you typed in</li>
<li>How many sequences and sites the file has</li>
<li>The step it reached and how long it ran</li>
<li>Your computer's processor, number of cores and memory</li>
<li>Whether a GPU was used</li>
<li>Your screen size, display scaling and text size, and any button or text that did not fit</li>
<li>The versions of Windows and DILAS</li>
<li>A random number, new for each report</li>
</ul></td><td width="50%">
<h3>What is never sent</h3>
<ul>
<li>Your sequences or your alignment</li>
<li>Your trees, support values or any other result</li>
<li>Names of sequences, species or groups</li>
<li>File names and folder locations</li>
<li>Your name, your email or your computer's name</li>
<li>Your location</li>
<li>Log files or pictures of your screen</li>
</ul>
<h3>Where it goes</h3>
<p>Reports are kept in a private store on GitHub that the public cannot open. Only the DILAS
developers, and the AI tools they use to fix DILAS, can read them. Your internet address is
needed to deliver a report, but it is not stored.</p>
</td></tr></table>"""
EITHER_WAY = ("<p>DILAS works fully either way. You can read this again, or change your mind, "
              "under <b>About</b>.</p>")
REMOVED = "[removed]"
_QUOTED = re.compile(r"""["'“”][^"'“”\n]{1,200}["'“”]""")
_PATHS = re.compile(r"(?:[A-Za-z]:)?[\\/][^\s,;]+")


@dataclass
class Prefs:
    """What the person chose about bug reports, in ~/.drdila/prefs.json."""

    path: Path
    asked: bool = False
    on: bool = False

    @classmethod
    def load(cls, path: Path) -> "Prefs":
        try:
            d = json.loads(path.read_text())
            return cls(path, bool(d.get("asked")), bool(d.get("bug_reports")))
        except (OSError, ValueError):
            return cls(path)

    def save(self, on: bool) -> None:
        self.asked, self.on = True, on
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"asked": True, "bug_reports": on}))
        except OSError:
            pass  # the choice still holds for this time the app is open


def memory_gb() -> str:
    try:
        if os.name == "nt":
            import ctypes

            class S(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            s = S()
            s.dwLength = ctypes.sizeof(S)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))  # type: ignore[attr-defined]
            return f"{round(s.ullTotalPhys / 1024 ** 3)} GB memory"
        total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        return f"{round(total / 1024 ** 3)} GB memory"
    except (OSError, ValueError, AttributeError):
        return "memory not known"


def _unquote(m: re.Match) -> str:
    inside = m.group()[1:-1]
    return m.group() if len(inside) == 1 and inside in string.punctuation else REMOVED


def safe_error(text: str, names: list[str] | None = None) -> str:
    """An error message with every name, file and folder taken out.

    Anything in quotation marks, anything that looks like a path, and the names DILAS knows
    about (sequences, groups, the Windows user) are replaced. What is left is the kind of error.
    A single punctuation mark in quotation marks stays: it can't be a name, a place or sequence
    data, and it is often the whole reason ("Unrecognized Protein character '.'").
    """
    if not text:
        return ""
    out = _PATHS.sub(REMOVED, _QUOTED.sub(_unquote, text))
    for n in sorted(filter(None, names or []), key=len, reverse=True):
        out = out.replace(n, REMOVED)
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    if user:
        out = out.replace(user, REMOVED)
    return out.strip()


def settings_line(s: AnalysisSettings) -> str:
    """The run's settings as menu choices and numbers only; typed-in boxes become used/not used."""
    bits = [s.data_type,
            "model chosen by DILAS" if s.use_modelfinder and not s.partitions else "model chosen by hand",
            f"{len(s.partitions)} parts" if s.partitions else "no parts",
            f"{s.nruns} runs", f"{s.nchains} chains", f"{s.ngen:,} steps",
            f"stop early below {s.stopval:g}" if s.stoprule else "no early stop",
            "outgroup chosen" if s.outgroup else "no outgroup",
            "groups used" if s.constraints else "no groups",
            "dated" if s.clock else "not dated",
            "sites left out" if s.exclude_sites.strip() else "no sites left out"]
    return ", ".join(bits)


def screen_line(scale: float) -> str:
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return "screen not known"
    g = screen.geometry()
    return (f"{g.width()} x {g.height()}, display scaling {round(screen.devicePixelRatio() * 100)}%, "
            f"text size {round(scale * 100)}%")


def report_text(*, settings: AnalysisSettings, version: str, method: str, taxa: int, sites: int,
                gpu: bool, scale: float, reached: str, error: str, fit: str = "everything fitted") -> str:
    """One report: these lines and nothing else."""
    cores = os.cpu_count() or 0
    rows = [("Report", secrets.token_hex(4)),
            ("DILAS", f"{version}, on {platform.system()} {platform.release()}"),
            ("Computer", f"{platform.machine()}, {cores} cores, {memory_gb()}"),
            ("GPU used", "yes" if gpu else "no"),
            ("Screen", screen_line(scale)),
            ("Method", method),
            ("Settings", settings_line(settings)),
            ("File", f"{taxa} sequences, {sites} sites"),
            ("Window fit", fit),
            ("Reached", reached),
            ("Error", error or "none recorded")]
    return "\n".join(f"{k + ':':<14}{v}" for k, v in rows)


class ReportNotice(QDialog):
    """The notice itself: first use (I agree / No thanks), or read again from About."""

    def __init__(self, parent, prefs: Prefs, first: bool, example: str, show_example: bool = False,
                 own: bool = False):
        super().__init__(parent)
        self.prefs = prefs
        self.first = first
        self.example = example
        self.own = own  # this is the real report about to be sent, not a made-up one
        self.setWindowTitle("Bug reports" if first else "What is sent")
        if getattr(parent, "text_size", None):
            parent.text_size.attach(self)
        v = QVBoxLayout(self)
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        v.addWidget(self.text, 1)
        row = QHBoxLayout()
        self.agree = QPushButton("I agree")
        self.agree.setProperty("role", "primary")
        self.agree.clicked.connect(lambda: (prefs.save(True), self.accept()))
        self.no = QPushButton("No thanks")
        self.no.clicked.connect(lambda: (prefs.save(False), self.accept()))
        self.example_btn = QPushButton("See an example")
        self.example_btn.clicked.connect(self._toggle)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.accept)
        for b in (self.agree, self.no):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.example_btn)
        row.addWidget(self.close_btn)
        v.addLayout(row)
        resize_to_fit(self, 860, 560)
        self.showing_example = False
        self._show(show_example)

    def _toggle(self) -> None:
        self._show(not self.showing_example)

    def _show(self, example: bool) -> None:
        self.showing_example = example
        if example:
            lead = ("This is the whole report that would be sent. Nothing else goes with it." if self.own else
                    "An example with made-up values. A real report has these lines and nothing else.")
            self.text.setHtml(f"<p>{lead}</p><pre>{_escape(self.example)}</pre>")
            self.example_btn.setText("Back to the list")
            self.example_btn.setVisible(not self.own)
            self.agree.setVisible(False)
            self.no.setVisible(False)
            self.close_btn.setVisible(True)
        else:
            self.text.setHtml(NOTICE + (EITHER_WAY if self.first else ""))
            self.example_btn.setText("See an example")
            self.example_btn.setVisible(True)
            self.agree.setVisible(self.first)
            self.no.setVisible(self.first)
            self.close_btn.setVisible(not self.first)

    def reject(self) -> None:
        if self.first and not self.showing_example:
            return  # the first time, the question is answered with one of its two buttons
        self.accept()


class AboutBox(QDialog):
    """About DILAS: what it is, the bug report choice, the credits and what to cite."""

    def __init__(self, app, logo: Path | None):
        super().__init__(app)
        self.app = app
        self.setWindowTitle("About DILAS")
        if getattr(app, "text_size", None):
            app.text_size.attach(self)
        v = QVBoxLayout(self)
        if logo and logo.exists():
            from .widgets import Artwork
            art = Artwork(str(logo), 140, smallest=80)
            art.setToolTip(f"DILAS: {credits.TAGLINE}")
            v.addWidget(art, 0, Qt.AlignLeft)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        self.reports = QCheckBox("Send a bug report when something goes wrong")
        self.reports.setChecked(app.prefs.on)
        self.reports.toggled.connect(lambda on: app.prefs.save(on))
        h.addWidget(self.reports)
        what = QPushButton("What is sent")
        what.setProperty("role", "small")
        what.clicked.connect(lambda: app.show_report_notice(example=False))
        h.addWidget(what)
        h.addStretch(1)
        v.addWidget(row)
        v.addWidget(label("DILAS never collects your sequences, your trees or your results. You can change "
                          "this at any time.", "help"))
        t = QTextBrowser()
        t.setOpenExternalLinks(True)
        t.setHtml(credits.about_html())
        v.addWidget(t, 1)
        self.body = t
        h2 = QHBoxLayout()
        cp = QPushButton("Copy")
        cp.setToolTip("Copy all the references")
        cp.clicked.connect(lambda: (app.copy_citations(), cp.setText("Copied")))
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        h2.addWidget(cp)
        h2.addStretch(1)
        h2.addWidget(close)
        v.addLayout(h2)
        resize_to_fit(self, 700, 620)


def _escape(text: str) -> str:
    import html
    return html.escape(text, quote=False)
