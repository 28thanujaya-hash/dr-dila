"""The results screen, and the same screen when a run stopped before it finished.

It fills the main window on its own: no settings behind it or below it. One line says whether
the tree can be used, a row of figures says what the run did, and the buttons below open the
tree, the folder and the citation. The run can be carried on from here, with more steps.
"""

from __future__ import annotations

import html
from datetime import datetime

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QScrollArea,
    QSlider, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import verdict
from ..client.local import ACTIVE
from ..history import Run
from .widgets import FlowLayout, ask_yes_no, combo, label, message, restyle, set_message

ENDINGS = {"done": "Finished", "stopped_early": "Finished, runs agreed", "cancelled": "You stopped it",
           "failed": "Stopped by an error", "running": "Still going", "queued": "Waiting to start",
           "modelfinder": "Choosing the model", "missing": "No longer on its computer"}

AS_BEFORE = "as before"  # the Stopping choice that keeps a stopped run's own stop rule


def when(stamp: float) -> str:
    if not stamp:
        return ""
    d = datetime.fromtimestamp(stamp)
    # The hour without its leading zero is worked out here: strftime's "%-I" does not exist on Windows.
    return f"{d:%d %b %Y}, {d.hour % 12 or 12}:{d:%M} {'AM' if d.hour < 12 else 'PM'}"


class ResultsPage(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        card = QWidget()
        card.setObjectName("card")
        card.setAttribute(Qt.WA_StyledBackground, True)
        outer.addWidget(card, 1)
        box = QVBoxLayout(card)
        box.setContentsMargins(1, 1, 1, 1)
        box.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        scroll.setWidget(body)
        box.addWidget(scroll, 1)
        v = QVBoxLayout(body)
        v.setContentsMargins(16, 12, 16, 12)

        head = QHBoxLayout()
        self.title = label("Results", wrap=False)
        self.title.setStyleSheet("font-size:19px; font-weight:600")
        self.finished = label("", "help")
        head.addWidget(self.title)
        head.addWidget(self.finished, 1)
        v.addLayout(head)

        self.verdict = label("", "verdict")
        v.addWidget(self.verdict)

        self.figures = QWidget()
        self.fig_row = FlowLayout(gap=18)  # the figures continue on a new line in a narrow window
        self.figures.setLayout(self.fig_row)
        v.addWidget(self.figures)

        row = FlowLayout(gap=8)
        self.tree = QPushButton("Tree")
        self.tree.setToolTip("Draw the summary tree: root, colour, collapse and export it")
        self.tree.clicked.connect(lambda: self.app.open_result("tree"))
        self.files = QPushButton("Files")
        self.files.setToolTip("Open the folder this run was saved in")
        self.files.clicked.connect(lambda: self.app.open_result("folder"))
        self.cite = QPushButton("Citation")
        self.cite.setToolTip("A methods paragraph and the references for this run")
        self.cite.clicked.connect(self.app.show_citation)
        for b in (self.tree, self.files, self.cite):
            row.addWidget(b)
        row.addWidget(label("Files opens the folder where this run is saved.", "help"))
        self.buttons = row
        button_row = QWidget()
        button_row.setLayout(row)
        v.addWidget(button_row)
        self.support = label("", "note")
        v.addWidget(self.support)

        # ---- carry on with this run ----
        self.cont_box = QWidget()
        cv = QVBoxLayout(self.cont_box)
        cv.setContentsMargins(0, 10, 0, 0)
        cv.addWidget(_line())
        cont = FlowLayout(gap=14)  # wraps onto a second line in a narrow window
        left = QVBoxLayout()
        left.setSpacing(0)
        self.cont_title = label("Continue this run", wrap=False)
        self.cont_title.setStyleSheet("font-weight:600")
        left.addWidget(self.cont_title)
        self.cont_help = label("Runs more steps from where this run ended. Keeps all the samples so far.", "help")
        left.addWidget(self.cont_help)
        cont.addWidget(_block(left, 250))  # wide enough that the sentence does not wrap into a column
        self._offered: tuple | None = None  # the run and steps the suggested total was made for
        self.total = QLineEdit()
        self.total.setAccessibleName("New total steps")
        self.total.textChanged.connect(lambda *_: self.refresh_continue())
        cont.addWidget(_block(_titled("New total steps", self.total, "mcmc append=yes, ngen")))
        self.stopping = combo([("At the new total", None), ("Early, when below 0.01", 0.01),
                               ("Early, when below 0.05", 0.05)])
        cont.addWidget(_block(_titled("Stopping", self.stopping, "stoprule, stopval")))
        self.cont = QPushButton("Continue")
        self.cont.setToolTip("Carry on with this run")
        self.cont.clicked.connect(self.app.continue_run)
        cont.addWidget(self.cont)
        cv.addWidget(_block(cont))
        self.total_msg = message("error")
        cv.addWidget(self.total_msg)
        v.addWidget(self.cont_box)

        # ---- summarise again ----
        self.sum_box = QWidget()
        sv = QVBoxLayout(self.sum_box)
        sv.setContentsMargins(0, 10, 0, 0)
        sv.addWidget(_line())
        srow = FlowLayout(gap=14)
        self.burn = QSlider(Qt.Horizontal)
        self.burn.setRange(1, 50)
        self.burn.setAccessibleName("Burn-in")
        self.burn_title = label("")
        self.burn.valueChanged.connect(self._burn_changed)
        burn_col = QVBoxLayout()
        burn_col.setSpacing(0)
        burn_col.addWidget(self.burn_title)
        burn_col.addWidget(label("sump, sumt burninfrac", "cmd"))
        burn_col.addWidget(self.burn)
        srow.addWidget(_block(burn_col, 250))
        self.contype = combo([("Majority rule (50%)", "halfcompat"), ("All compatible groups", "allcompat")])
        self.contype.setMinimumContentsLength(20)  # the whole wording, not "Majority rule (50…"
        srow.addWidget(_block(_titled("Consensus type", self.contype, "sumt contype")))
        self.conformat = combo([("With support values", "figtree"), ("Simple Newick", "simple")])
        self.conformat.setMinimumContentsLength(19)
        srow.addWidget(_block(_titled("Tree file format", self.conformat, "sumt conformat")))
        self.resum = QPushButton("Re-summarise")
        self.resum.setToolTip("Make the summary tree again with these settings")
        self.resum.clicked.connect(self.app.resummarise)
        srow.addWidget(self.resum)
        self.resum_msg = label("", "help")
        self.pending_note = ""  # a line to show the next time this screen is drawn
        srow.addWidget(self.resum_msg)
        sv.addWidget(_block(srow))
        v.addWidget(self.sum_box)

        # ---- one bug report, when reports are off ----
        self.report_box = QWidget()
        rv = QVBoxLayout(self.report_box)
        rv.setContentsMargins(0, 10, 0, 0)
        rv.addWidget(_line())
        t = label("Bug reports are off. Send a report of this one problem?")
        t.setStyleSheet("font-weight:600")
        rv.addWidget(t)
        rv.addWidget(label("It helps the next update fix it. It never holds your sequences, trees or results. "
                           "Bug reports stay off afterwards.", "help"))
        rr = QHBoxLayout()
        self.send_once = QPushButton("Send once")
        self.send_once.clicked.connect(self.app.send_one_report)
        self.see_report = QPushButton("See the report")
        self.see_report.clicked.connect(lambda: self.app.show_report_notice(example=True))
        rr.addWidget(self.send_once)
        rr.addWidget(self.see_report)
        rr.addStretch(1)
        rv.addLayout(rr)
        v.addWidget(self.report_box)
        self.sent_note = label("", "help")
        v.addWidget(self.sent_note)
        v.addStretch(1)

        foot = QWidget()
        foot.setObjectName("foot")
        foot.setAttribute(Qt.WA_StyledBackground, True)
        f = QVBoxLayout(foot)
        f.setContentsMargins(14, 8, 14, 8)
        for text, tip, slot in (
                ("Home", "Opens the Home screen with this run's settings filled in. Nothing runs until you press Start.",
                 lambda: self.app.go_home(keep=True)),
                ("New run", "Opens the Home screen empty, for a new sequence file. This run is kept.",
                 lambda: self.app.go_home(keep=False))):
            h = QHBoxLayout()
            b = QPushButton(text)
            b.setToolTip(tip.split(".")[0])
            b.clicked.connect(slot)
            h.addWidget(b)
            h.addWidget(label(tip, "help"), 1)
            f.addLayout(h)
        box.addWidget(foot)

    # ------------------------------------------------------------------
    def _burn_changed(self, v: int) -> None:
        self.burn_title.setText(f"Burn-in: discard first {v}%")
        self.app.settings.burninfrac = v / 100

    def _figures(self, pairs: list[tuple[str, str]]) -> None:
        while self.fig_row.count():
            item = self.fig_row.takeAt(0)
            if item.widget():
                item.widget().setParent(None)
        self.shown_figures = dict(pairs)  # what the figures row says now, by its heading
        for name, value in pairs:
            one = QWidget()
            col = QVBoxLayout(one)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(0)
            col.addWidget(label(name, "help", wrap=False))
            col.addWidget(label(value, "value", wrap=False))
            self.fig_row.addWidget(one)
        self.figures.updateGeometry()

    def show_run(self, run: Run | None, status: dict, checks: verdict.Checks, model: str,
                 reports_on: bool, sent_once: bool) -> None:
        """Fill the screen for this run: finished, or stopped before it finished."""
        state = status.get("state", "done")
        ended = state in ("cancelled", "failed")
        s = self.app.settings
        ml = (run.method if run else s.method) == "ml"
        p = status.get("progress") or {}
        done, total = p.get("generation") or 0, p.get("total") or s.ngen
        self.title.setText("Run stopped" if ended else "Results")
        self.finished.setText(when(status.get("finished") or (run.finished if run else 0)))
        self.sum_box.setVisible(not ended and not ml)
        self.cont_box.setVisible(not ml)
        for b in (self.tree, self.files, self.cite):
            b.setVisible(not ended)
        self.support.setVisible(not ended)
        self.buttons.itemAt(3).widget().setVisible(not ended)

        if ended:
            # A run that failed before its first step has nothing to carry on from.
            nothing = state == "failed" and not ml and not done
            self.cont_box.setVisible(not ml and not nothing)
            why = ("You stopped this run." if state == "cancelled" else
                   "The analysis could not start." if nothing else "The analysis stopped because of an error.")
            detail = failure_reason(status) if state == "failed" else ""
            if ml or nothing:
                detail += "There is no tree. Press Home to change the file or the settings and start again."
            else:
                detail += "There is no final tree yet, but the work so far is saved. Press Continue to carry on."
            self._verdict(why, detail, poor=True)
            self.cont_title.setText("Continue")
            self.cont_help.setText("Carries on from the last saved point. Leave the total as it is to "
                                   "finish the run as planned, or type a new one.")
        else:
            good = checks.good(s.stopval)
            if ml:
                self._verdict("This is the best tree IQ-TREE found.", "Its support values are explained below.", False)
            elif good:
                self._verdict(checks.headline(s.stopval), "The tree is ready to use.", False)
            else:
                self._verdict(checks.headline(s.stopval), checks.why(s.stopval), True)
            self.cont_title.setText("Continue this run")
            self.cont_help.setText("Runs more steps from where this run ended. Keeps all the samples so far.")
            self.cont.setProperty("role", "primary" if not good else "")
            self.tree.setProperty("role", "primary" if good else "")
            restyle(self.cont)
            restyle(self.tree)

        figures = [("Sequence file", run.name if run else self.app.run_file_name()),
                   ("Method", "Maximum likelihood (IQ-TREE)" if ml else "Bayesian (MrBayes)"),
                   ("Model", model)]
        if ended:
            if not ml:  # steps belong to MrBayes
                figures.append(("Steps saved", f"{done:,} of {total:,}"))
        elif not ml:
            figures.append(("Steps", f"{done:,}"))
            figures.append((f"Agreement (below {s.stopval:g})",
                            f"{checks.asdsf:.4f}" if checks.asdsf is not None else "not measured"))
            figures.append(("Lowest ESS (100 or more)", f"{checks.ess:,.0f}" if checks.ess else "—"))
            figures.append(("PSRF (close to 1)", f"{checks.psrf:.3f}" if checks.psrf else "—"))
        self._figures(figures)
        self.support.setText("Support values on this tree are posterior probabilities, from 0 to 1. "
                             "Do not compare them with bootstrap percentages." if not ml else
                             "Support values on this tree are bootstrap percentages, from 0 to 100%. "
                             "Rely on a branch at 95% or more. Do not compare them with Bayesian probabilities.")
        self._offer_total(done, total, ended)
        self.burn.blockSignals(True)
        self.burn.setValue(round(s.burninfrac * 100))
        self.burn.blockSignals(False)
        self.burn_title.setText(f"Burn-in: discard first {self.burn.value()}%")
        self.contype.setCurrentIndex(max(0, self.contype.findData(s.contype)))
        self.conformat.setCurrentIndex(max(0, self.conformat.findData(s.conformat)))
        here = bool(self.app.results_dir)
        for b in (self.tree, self.files, self.cite, self.resum):
            b.setEnabled(here)
        self.resum_msg.setText(self.pending_note)
        self.pending_note = ""
        self.send_once.setEnabled(self.app.can_send_reports())
        self.send_once.setToolTip("Send this one report" if self.app.can_send_reports() else
                                  "Sending is not set up in this copy of DILAS. Use See the report and "
                                  "paste it into an email.")
        self.report_box.setVisible(state == "failed" and not reports_on and not sent_once)
        self.sent_note.setVisible(state == "failed")
        self.sent_note.setText("No bug report was sent, because sending is not set up in this copy of DILAS. "
                               "Please tell the person who gave you DILAS what this screen says."
                               if not self.app.can_send_reports() else
                               "A bug report was sent by itself. It does not hold your sequences, trees or "
                               "results. About shows what is sent." if reports_on else
                               "This one report was sent. Thank you. Bug reports are still off." if sent_once
                               else "")
        self.refresh_continue()

    def _verdict(self, head: str, detail: str, poor: bool) -> None:
        self.verdict.setProperty("role", "poor" if poor else "verdict")
        restyle(self.verdict)
        self.verdict.setText(f"<b>{html.escape(head)}</b><br>{html.escape(detail)}")
        self.verdict.setTextFormat(Qt.RichText)

    def _offer_total(self, done: int, total: int, ended: bool) -> None:
        """Suggest a total and a way to stop. A number already typed for this same run is kept."""
        shown = (self.app.job_id, done, total, ended)
        if shown == self._offered and self.total.text().strip():
            return
        self._offered = shown
        # A run stopped part-way offers its own total, so Continue simply finishes it.
        unfinished = ended and total > done
        self.total.setText(f"{total if unfinished else max(total * 2, done + 1_000_000):,}")
        spare = self.stopping.findData(AS_BEFORE)
        if ended and spare < 0:
            self.stopping.insertItem(0, "As planned", AS_BEFORE)
        elif not ended and spare >= 0:
            self.stopping.removeItem(spare)
        self.stopping.setCurrentIndex(0)

    def new_total(self) -> int:
        digits = "".join(c for c in self.total.text() if c.isdigit())
        return int(digits) if digits else 0

    def refresh_continue(self) -> None:
        """The new total has to be more than the steps already done; MrBayes refuses otherwise."""
        p = self.app.job_status.get("progress") or {}
        done = p.get("generation") or 0
        ok = self.new_total() > done
        self.cont.setEnabled(ok and bool(self.app.job_id))
        set_message(self.total_msg, "" if ok else f"The new total must be more than the {done:,} steps already done.",
                    "error")


class EarlierRuns(QDialog):
    """The list of runs on this computer. Opening one shows its results again."""

    HEADINGS = ["", "File", "Started", "Method", "Model", "How it ended", ""]  # Open first: in sight in any window

    def __init__(self, app, runs: list[Run]):
        super().__init__(app)
        self.app = app
        self.setWindowTitle("Earlier runs")
        if app.text_size:
            app.text_size.attach(self)
        v = QVBoxLayout(self)
        t = self.table = QTableWidget(0, len(self.HEADINGS))
        t.setHorizontalHeaderLabels(self.HEADINGS)
        t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        t.verticalHeader().hide()
        t.setEditTriggers(QTableWidget.NoEditTriggers)
        t.setSelectionBehavior(QTableWidget.SelectRows)
        t.setWordWrap(False)
        t.setHorizontalScrollMode(QTableWidget.ScrollPerPixel)
        # Every column is as wide as its longest text, so nothing ends in dots. In a window too narrow
        # for them all the list scrolls sideways.
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.verticalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        v.addWidget(t, 1)
        self.empty = label("No runs yet. Your runs appear here once you have started one.", "note")
        v.addWidget(self.empty)
        h = QHBoxLayout()
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        h.addWidget(close)
        h.addWidget(label("Goes back to the Home screen as you left it.", "help"), 1)
        v.addLayout(h)
        self._fill(runs)
        from .display import resize_to_fit
        resize_to_fit(self, max(860, self.full_width()), 460)

    def full_width(self) -> int:
        """The window width at which every column is in sight."""
        t = self.table
        t.ensurePolished()
        columns = sum(max(t.sizeHintForColumn(c), t.horizontalHeader().sectionSizeHint(c)) + 1
                      for c in range(t.columnCount()))
        room = self.layout().contentsMargins()
        return (columns + 2 * t.frameWidth() + t.verticalScrollBar().sizeHint().width()
                + room.left() + room.right() + 8)

    def _fill(self, runs: list[Run]) -> None:
        t = self.table
        t.setRowCount(0)
        t.setRowCount(len(runs))
        for r, run in enumerate(runs):
            for c, text in enumerate((run.name, when(run.started or run.finished) or "—",
                                      "Maximum likelihood" if run.method == "ml" else "Bayesian",
                                      run.model or "—", ENDINGS.get(run.state, run.state))):
                t.setItem(r, c + 1, QTableWidgetItem(text))
            open_ = QPushButton("Open")
            open_.setToolTip(f"Show the results of {run.name}")
            open_.clicked.connect(lambda _, x=run: (self.accept(), self.app.open_earlier_run(x)))
            remove = QPushButton("Remove")
            going = run.state in ACTIVE
            remove.setEnabled(not going)
            remove.setToolTip("This run has not ended, as far as DILAS knows. Open it to check." if going else
                              "Take this run off the list. Its files are kept.")
            remove.clicked.connect(lambda _, x=run: self._remove(x))
            for c, b in ((0, open_), (6, remove)):
                b.setProperty("role", "small")
                b.setStyleSheet("min-width: 0; padding-left: 12px; padding-right: 12px")
                holder = QWidget()  # keeps the button its own size in a wide column
                row = QHBoxLayout(holder)
                row.setContentsMargins(4, 3, 4, 3)
                row.addWidget(b)
                row.addStretch(1)
                t.setCellWidget(r, c, holder)
        self.empty.setVisible(not runs)

    def _remove(self, run: Run) -> None:
        started = when(run.started or run.finished)
        kept = f"Its files are kept in {run.results_dir}." if run.results_dir else "Its files are kept."
        if ask_yes_no(self, "Remove a run", f"Take {run.name}{f', started {started},' if started else ''} off this list?",
                      f"{kept} You will not be able to open the run from DILAS again."):
            self.app.history.remove(run.job_id)
            self._fill(self.app.history.all())


def failure_reason(status: dict) -> str:
    """Why a run failed, as recorded with it, and how often DILAS really tried to carry on."""
    why = " ".join((status.get("error") or "").split()).removeprefix("The analysis stopped: ")
    if len(why) > 400:  # some errors end with an engine's own output
        why = why[:400].rstrip() + "…"
    out = f"{why[0].upper()}{why[1:]}{'' if why[-1] in '.!?…' else '.'} " if why else ""
    tries = int(status.get("auto_resumes") or 0)
    return out + (f"DILAS tried to carry on {tries} time{'' if tries == 1 else 's'}. " if tries else "")


def _block(layout, wide: int = 0) -> QWidget:
    """A layout as a widget, so that it can sit in a row that wraps."""
    w = QWidget()
    w.setLayout(layout)
    if wide:
        w.setMinimumWidth(wide)
    return w


def _line() -> QWidget:
    w = QWidget()
    w.setFixedHeight(1)
    w.setStyleSheet("background:#cfd9de;")
    return w


def _titled(title: str, w: QWidget, cmd: str) -> QVBoxLayout:
    v = QVBoxLayout()
    v.setSpacing(0)
    t = label(title, wrap=False)
    t.setBuddy(w)
    v.addWidget(t)
    v.addWidget(label(cmd, "cmd", wrap=False))
    v.addWidget(w)
    return v
