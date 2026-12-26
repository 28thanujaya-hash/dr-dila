"""The run window: a window of its own holding the run, and nothing else.

Closing it never stops the run. The main window behind it then shows a "Running" button that
opens it again, and the results appear in the main window when the run ends.
"""

from __future__ import annotations

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QDialog, QHBoxLayout, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget

from .. import mlprogress
from .display import resize_to_fit
from .widgets import FlowLayout, ask_yes_no, label, message, set_message

STATES = {"queued": "Waiting to start", "modelfinder": "Choosing the best model", "running": "Running",
          "stopping": "Stopping the run…",
          "done": "Finished", "stopped_early": "Finished: the runs agreed, so it stopped early",
          "cancelled": "Cancelled", "failed": "The run stopped with an error"}
KEEP_AWAKE = ("Keep this laptop plugged in with its lid open. If it shuts down, open DILAS again "
              "and the run carries on.")
ON_GPU = "You can close the laptop. The run is on the GPU computer and carries on by itself."
GPU_LOST = ("This is the last DILAS saw. If the GPU computer was switched off, switch it on and the "
            "run carries on from its last saved point.")


class RunWindow(QDialog):
    """Shows one run. The app keeps it and feeds it each new status."""

    closed = pyqtSignal()

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.setWindowTitle("Run")
        self.setWindowFlags(self.windowFlags() | Qt.WindowMinMaxButtonsHint)
        self.setModal(False)
        if app.text_size:
            app.text_size.attach(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()  # a short window scrolls rather than cutting the lines off
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        v = QVBoxLayout(inner)
        head = QHBoxLayout()
        self.title = label("Run", wrap=False)
        self.title.setStyleSheet("font-size:17px; font-weight:600")
        self.where = label("", "help")
        head.addWidget(self.title)
        head.addWidget(self.where, 1)
        v.addLayout(head)
        self.lid = label("", "note")
        v.addWidget(self.lid)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setFormat("%p%")
        v.addWidget(self.bar)
        grid = QWidget()
        g = FlowLayout(gap=18)  # the four figures wrap onto a second line in a narrow window
        grid.setLayout(g)
        self.values, self.headings = {}, {}
        for key, name in (("step", "Step"), ("left", "Time left"), ("model", "Model"), ("agree", "Agreement")):
            one = QWidget()
            one.setMinimumWidth(120)  # the four figures line up in even columns
            col = QVBoxLayout(one)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(0)
            self.headings[key] = label(name, "help", wrap=False)
            col.addWidget(self.headings[key])
            w = label("", "value", wrap=False)
            self.values[key] = w
            col.addWidget(w)
            g.addWidget(one)
        v.addWidget(grid)
        self.err = message("error")
        v.addWidget(self.err)
        self.note = message("warning")
        v.addWidget(self.note)
        row = FlowLayout(gap=10)
        self.cancel = QPushButton("Cancel")
        self.cancel.setToolTip("Stop this run")
        self.cancel.clicked.connect(self._cancel)
        row.addWidget(self.cancel)
        row.addWidget(label("You can close this window. The run carries on. To see it again, click Running "
                            "in the main window.", "help"))
        bottom = QWidget()
        bottom.setLayout(row)
        v.addWidget(bottom)
        resize_to_fit(self, 780, 330)
        self.setMinimumWidth(380)  # narrower than this the figures and buttons have nowhere to go

    # ---- what it shows ----
    def show_status(self, st: dict) -> None:
        state = st.get("state", "queued")
        on_gpu = self.app.job_on_gpu
        ml = (self.app.job_settings().method if self.app.job_settings() else "bayesian") == "ml"
        where = "the GPU computer" if on_gpu else "this computer"
        lost = on_gpu and not self.app.reachable
        self.setWindowTitle(f"Run: {self.app.run_file_name()}, {'Maximum likelihood' if ml else 'Bayesian'}")
        text = STATES.get(state, state)
        if state == "running":
            text = f"Running on {where}"
            if st.get("continued"):
                text += ", continuing from its last saved point"
            share = {"full": "full speed (nobody is using the GPU computer)",
                     "half": "half speed, because someone is using the GPU computer"}.get(st.get("gpu_share") or "")
            if share:
                text += f" · {share}"
            if not on_gpu and not ml and (st.get("processes") or 1) > 1:
                text += f", using {st['processes']} processor threads"
        elif state in ("queued", "modelfinder"):
            text = f"{STATES[state]} on {where}"
        p = st.get("progress") or {}
        if ml and state in ("modelfinder", "running"):  # IQ-TREE's own stage says more than "Running"
            text = f"{mlprogress.STAGES.get(p.get('stage') or 'reading', 'Running')} on {where}"
        self.where.setText("Can't reach the GPU computer" if lost else text)
        self.lid.setVisible(state in ("queued", "modelfinder", "running"))
        set_message(self.lid, GPU_LOST if lost else ON_GPU if on_gpu else KEEP_AWAKE, "note")
        if ml:
            self._show_ml(p, state, lost)
        else:
            self._show_bayesian(p, state, lost)
        self.values["model"].setText(st.get("modelfinder_model") or self.app.model_name())
        set_message(self.err, st.get("error", "") if state == "failed" else "", "error")
        set_message(self.note, st.get("note") or "", "warning")
        self.cancel.setEnabled(bool(self.app.job_id) and state in ("queued", "modelfinder", "running") and not lost)
        self.cancel.setToolTip("DILAS has asked the analysis to stop" if state == "stopping" else "Stop this run")

    def _name_figures(self, step: str, agree: str) -> None:
        for key, name in (("step", step), ("agree", agree)):
            self.headings[key].setText(name)

    def _show_bar(self, part: float | None) -> None:
        """How far the run is, from 0 to 1. None: not known. A bar that slides then says "working", where
        0% looks stuck."""
        self.bar.setRange(0, 0 if part is None else 1000)
        if part is not None:
            self.bar.setValue(int(1000 * part))

    def _show_ml(self, p: dict, state: str, lost: bool) -> None:
        """What IQ-TREE reports. It counts models, bootstrap replicates and search rounds, and it can't say how
        many rounds the search will take."""
        going = state in ("queued", "modelfinder", "running")
        s = self.app.job_settings() or self.app.settings
        stage = p.get("stage") or "reading"
        models, of_models = p.get("models_tested") or 0, p.get("models_total")
        replicate, rounds = p.get("replicate") or 0, p.get("search_rounds") or 0
        part = None
        if stage == "model":
            name, value = "Models tested", f"{models:,} of {of_models:,}" if of_models else f"{models:,}"
            part = min(1.0, models / of_models) if of_models and models else None
        elif stage == "bootstrap":
            name, value = "Bootstrap replicate", f"{replicate:,} of {s.ml_replicates:,}"
            part = min(1.0, (replicate - 1) / s.ml_replicates) if replicate else None
        else:
            name, value = "Search round", f"{rounds:,}" if rounds else "not started"
            if s.ml_runs > 1 and p.get("run"):
                value += f" (search {p['run']} of {s.ml_runs})"
        self._name_figures(name, "Best score (log likelihood)")
        self.values["step"].setText(value)
        self._show_bar(part if going else 1.0 if state in ("done", "stopped_early") else 0.0)
        left = p.get("seconds_left")
        self.values["left"].setText("not known" if lost or not going or left is None else
                                    "under a minute" if left < 60 else
                                    f"about {left // 3600} h {left % 3600 // 60} min")
        best = p.get("best_score")
        self.values["agree"].setText(f"{best:,.3f}" if best is not None else "none yet")

    def _show_bayesian(self, p: dict, state: str, lost: bool) -> None:
        self._name_figures("Step", "Agreement")
        g, t = p.get("generation", 0), p.get("total")
        if g or state not in ("queued", "modelfinder", "running"):
            self._show_bar(g / t if t else 0.0)
        else:
            self._show_bar(None)
        self.values["step"].setText(f"{g:,} of {t:,}" if t else
                                    "starting" if state in ("queued", "modelfinder", "running") else "not started")
        s = p.get("seconds_left")
        self.values["left"].setText("not known" if lost else
                                    f"about {s // 3600} h {s % 3600 // 60} min" if s and state == "running" else
                                    "—")
        a = p.get("asdsf")
        target = self.app.settings.stopval
        stop = self.app.settings.stoprule
        self.values["agree"].setText(f"{a:.4f}" + (f" (stops below {target:g})" if stop else "") if a is not None
                                     else "not measured yet")

    def cancel_text(self) -> str:
        st = self.app.job_status
        s = self.app.job_settings()
        if s and s.method == "ml":
            return ("A maximum likelihood run has no tree until it finishes. If you stop now, you will have to start "
                    "the run again from the beginning.")
        if st.get("state") in ("queued", "modelfinder"):
            return ("No trees have been saved yet. If you stop now, you will have to start the run again "
                    "from the beginning.")
        p = st.get("progress") or {}
        g, t = p.get("generation"), p.get("total")
        done = f"It has done {g:,} of {t:,} steps. " if g and t else ""
        where = "the GPU computer" if self.app.job_on_gpu else "this computer"
        return (f"{done}They are kept on {where}, and you can continue the run later with the Continue "
                "button. Nothing is deleted.")

    def _cancel(self) -> None:
        if ask_yes_no(self, "Stop this run", "Are you sure you want to stop this run?", self.cancel_text()) \
                and self.cancel.isEnabled():
            self.app.cancel_run()

    def closeEvent(self, e) -> None:  # closing it never stops the run
        e.accept()
        self.hide()
        self.closed.emit()

    def reject(self) -> None:
        """Escape, and the window's own close button, only put the window away: the run carries on.
        QDialog's own close sends Escape here, so this must not call close() again."""
        self.hide()
        self.closed.emit()
