"""DILAS's main window: the Home screen, and the results of the last run.

Start it with:  python -m drdila.app

The window holds one screen at a time. Home has every setting and the Start button; Start opens
the run in a window of its own and locks Home behind it, with a "Running" button where Start
was. When the run ends, its results take over the main window.
"""

from __future__ import annotations

import json
import queue
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from PyQt5.QtCore import QMimeData, QObject, Qt, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices, QIcon
from PyQt5.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
    QStackedWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from .. import citation, clockrate, credits, iqtree_block, names, nexus, reports, settings as settings_mod, updates, verdict
from ..client.connection import MISSING, UNREACHABLE, Config, GpuComputer, NotReady, Unreachable
from ..client import pairing
from ..client.local import ACTIVE, LocalComputer
from ..history import History, Run
from ..mrbayes_block import build
from ..settings import AnalysisSettings
from ..validate import ERROR, NOTE, STEP_DATA, Issue, check
from .display import TextSize, follow_display_scaling, resize_to_fit
from .home import HomePage
from .notice import AboutBox, Prefs, ReportNotice, report_text, safe_error
from .results import AS_BEFORE, EarlierRuns, ResultsPage
from .runwindow import RunWindow
from .treeview import open_tree_file
from .widgets import ACCENT, NAVY, Artwork, FlowLayout, Switch, ask_yes_no, label, set_message

HOME = Path.home() / ".drdila"
PRESETS = HOME / "presets"
CURRENT = HOME / "current_job.json"
RUNS = HOME / "runs.json"
PREFS = HOME / "prefs.json"
RESULTS = Path.home() / "DILAS results"
RUN_NAME = names.SHOWN  # what the run's own files are called in the results folder
MIN_HEIGHT = 420
ICON = Path(__file__).parent / "assets"
EXAMPLE_ERROR = 'Could not open file "[removed]"'


class Background(QObject):
    """Run slow network work off the screen thread, and hand each answer back on the screen thread.

    The work never touches Qt: a plain thread puts its answer in a queue, and a timer on the
    screen thread, running only while something is on its way, collects it. Answers used to travel
    on a Qt signal made for each piece of work. When DILAS was closed while the GPU computer was
    being checked, that signal was deleted under the thread still using it ("wrapped C/C++ object
    of type _Sig has been deleted"), which could also crash DILAS on its way out. The threads are
    daemons, so work still going does not hold DILAS open when it is closed.
    """

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.answers: queue.SimpleQueue = queue.SimpleQueue()
        self.waiting = 0  # pieces of work whose answer hasn't been collected
        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self._collect)

    def start(self, fn: Callable[[], Any], cb: Callable[[Any, Any], None]) -> None:
        answers = self.answers  # the thread holds the queue only, never this object

        def work() -> None:
            try:
                answer = (fn(), None)
            except Exception as e:  # passed to the callback, shown to the user
                answer = (None, e)
            answers.put((cb, answer))
        self.waiting += 1
        self.timer.start()
        threading.Thread(target=work, daemon=True).start()

    def _collect(self) -> None:
        while True:
            try:
                cb, answer = self.answers.get_nowait()
            except queue.Empty:
                break
            self.waiting -= 1
            # Each callback gets a turn of its own: one that opens a dialog, or fails, must not
            # hold up the answers behind it.
            QTimer.singleShot(0, lambda cb=cb, answer=answer: cb(*answer))
        if not self.waiting:
            self.timer.stop()


class MainWindow(QMainWindow):
    def __init__(self, gpu: GpuComputer | None = None, run_async: bool = True, local: LocalComputer | None = None,
                 use_gpu: bool | None = None):
        """gpu: the GPU computer (or a stand-in); local: this computer. use_gpu is the "Connect GPU" switch,
        read from the laptop's own settings unless given (a stand-in GPU computer turns it on, for tests)."""
        super().__init__()
        self.remote = gpu or GpuComputer()
        self.local = local or LocalComputer()
        self.use_gpu = (gpu is not None or Config.load().use_gpu) if use_gpu is None else use_gpu
        self.job_on_gpu = self.use_gpu
        self.run_async = run_async
        self.background = Background(self)
        self.settings = AnalysisSettings()
        self.alignment: nexus.Alignment | None = None
        self.alignment_path: str | None = None
        self.alignment_error: str | None = None
        self.start_tree: str | None = None
        self.reachable = True
        self.job_id: str | None = None
        self.job_status: dict = {}
        self.job_seen: bool | None = None
        self.sending = False
        self.results_dir: str | None = None
        self.run_window: RunWindow | None = None
        self.sent_once = False
        self.reported: set[str] = set()  # runs whose failure has already been reported
        self.history = History(RUNS)
        self.prefs = Prefs.load(PREFS)
        self._loading = False

        self.setWindowTitle("DILAS")
        resize_to_fit(self, 1120, 780)
        self.setMinimumHeight(MIN_HEIGHT)
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(6, 6, 6, 6)
        outer.setSpacing(6)
        self.text_size = TextSize(HOME / "display.json")
        self._topbar(outer)
        self.text_size.attach(self)

        self.stack = QStackedWidget()
        self.home = HomePage(self)
        self.results = ResultsPage(self)
        self.home.put_controls(self.gpu_switch, *self.top_buttons)
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.results)
        outer.addWidget(self.stack, 1)

        self.load_settings(self.settings)
        self.home.set_presets(self.preset_names())
        self.home.show_alignment("", None, None)
        self._resume_job()
        self.refresh()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(15000)
        self.poll()
        if self.run_async:
            QTimer.singleShot(300, self.first_use)
            if updates.current_commit():  # installed copies look for a newer DILAS once at start
                QTimer.singleShot(5000, lambda: self.check_updates(quiet=True))

    # ---------------------------------------------------------------- the top bar
    def _topbar(self, outer: QVBoxLayout) -> None:
        self.top_buttons: list = []
        bar = QWidget()
        bar.setObjectName("topbar")
        bar.setAttribute(Qt.WA_StyledBackground, True)
        bar.setStyleSheet(TOPBAR_STYLE)
        head = FlowLayout(gap=8)  # on a narrow window, or at a large text size, this wraps onto two lines
        head.setContentsMargins(8, 2, 10, 2)
        bar.setLayout(head)
        banner = ICON / "header.png"
        if banner.exists():  # the logo lockup: the mark, DILAS, and the subtitle beside it
            art = Artwork(str(banner), 56, smallest=30)  # shrinks so the window can be made narrow
            art.setObjectName("banner_art")
            art.setToolTip(f"DILAS: {credits.TAGLINE}")
            head.addWidget(art)
            self.tagline = art
        else:
            logo = QLabel()
            logo.setPixmap(QIcon(str(ICON / "drdila.png")).pixmap(36, 36))
            head.addWidget(logo)
            t = QLabel("DILAS")
            t.setStyleSheet("font-size:28px; font-weight:600; color:white;")
            head.addWidget(t)
            tag = label(credits.TAGLINE, "tagline", wrap=False)
            tag.setStyleSheet("color:#d6e9f1; font-size:12px; padding-bottom:4px;")
            head.addWidget(tag)
            self.tagline = tag
        # Nothing else goes on the heading: the switch and the buttons live on the screen below,
        # where the choice is made. They are made here and handed to the Home screen.
        self.gpu_switch = Switch("Connect GPU")
        self.gpu_switch.setChecked(self.use_gpu)
        self.gpu_switch.set_state("connecting" if self.use_gpu else "off")
        self.gpu_switch.toggled.connect(self.set_use_gpu)
        for text, tip, slot in (("Commands", "The commands DILAS sends to the program that does the analysis",
                                 self.show_commands),
                                ("About", "What DILAS is, the credits, the licence and what to cite", self.about)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            self.top_buttons.append(b)
        outer.addWidget(bar)
        self.bar = bar

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.fit_banner()

    def fit_banner(self) -> None:
        """Keep the logo lockup and the rest of the top bar on one line by shrinking the lockup."""
        art = getattr(self, "tagline", None)
        if not isinstance(art, Artwork):
            return
        room = self.width() - 40  # the window's own width: the bar catches up only afterwards
        art.set_height(room * art.pm.height() / max(art.pm.width(), 1))

    @property
    def gpu(self):
        """The computer new runs go to: the GPU computer when Connect GPU is on, else this computer."""
        return self.remote if self.use_gpu else self.local

    def job_computer(self):
        """The computer the current run is on."""
        return self.remote if self.job_on_gpu else self.local

    # ---------------------------------------------------------------- Connect GPU
    def local_reason(self) -> str | None:
        """Why the GPU computer can't be reached, when the cause is on this laptop."""
        if not hasattr(self.remote, "cfg"):  # a stand-in used by tests
            return None
        return pairing.local_reason()

    def set_use_gpu(self, on: bool) -> None:
        """The Connect GPU switch. The first time, it opens Tailscale's own sign-in if needed."""
        self.use_gpu = on
        if hasattr(self.remote, "cfg"):
            self.remote.cfg.use_gpu = on
            self.remote.cfg.save()
        self.settings.use_gpu = on
        if on:
            self.set_reachable(False, "Looking for the GPU computer…")
            self.gpu_switch.set_state("connecting")
            self.link_gpu()
        else:
            self.set_reachable(True)

    def link_gpu(self) -> None:
        if not hasattr(self.remote, "cfg"):  # a stand-in used by tests
            self.poll()
            return
        cfg = self.remote.cfg
        self.gpu_switch.set_state("connecting")

        def done(res, err):
            if err or res is None:
                self.set_reachable(False)
                return
            if res.ok:
                cfg.host = res.host
                cfg.save()
                self.set_reachable(True)
                return
            fix = pairing.fix_of(res)
            if fix == "install":
                if QMessageBox.question(self, "Connect GPU", "Connect GPU uses Tailscale to reach the GPU computer, "
                                        "and Tailscale isn't installed on this computer. Open the Tailscale download "
                                        "page now?") == QMessageBox.Yes:
                    QDesktopServices.openUrl(QUrl(pairing.DOWNLOAD))
            elif fix == "signin":
                pairing.sign_in()  # Tailscale opens its sign-in page in the browser
                QMessageBox.information(self, "Connect GPU", "Sign in to Tailscale in the browser window that "
                                        "opened, with the same account as the GPU computer. DILAS connects by "
                                        "itself once you are signed in.")
            self.set_reachable(False, pairing.summary(res))
        self.bg(lambda: pairing.check(cfg), done)

    def set_reachable(self, ok: bool, reason: str | None = None) -> None:
        self.reachable = ok
        self.gpu_switch.set_state("off" if not self.use_gpu else "connected" if ok else "offline")
        self.home.gpu_msg.setText(reason or GPU_OFF_MESSAGE)
        self.refresh()

    # ---------------------------------------------------------------- background work
    def bg(self, fn: Callable[[], Any], cb: Callable[[Any, Any], None]) -> None:
        if self.run_async:
            self.background.start(fn, cb)
        else:
            try:
                cb(fn(), None)
            except Exception as e:
                cb(None, e)

    # ---------------------------------------------------------------- updates
    def check_updates(self, quiet: bool) -> None:
        """Look for a newer DILAS. quiet: the check at start, which says nothing unless there is one."""
        gpu_on = self.use_gpu and self.reachable and hasattr(self.remote, "needs_update")

        def work():
            latest = updates.fetch_latest()
            there = False
            if gpu_on:
                try:
                    there = self.remote.needs_update(str(latest.get("commit", "")))
                except (Unreachable, RuntimeError):
                    pass  # the GPU computer went away: this computer can still update
            return latest, there

        def done(res, err):
            if err or not res:
                if not quiet:
                    QMessageBox.information(self, "Update", "DILAS couldn't check for updates. Check the internet "
                                                            "connection and try again.")
                return
            latest, there = res
            here = updates.newer(latest)
            if not here and not there:
                if not quiet:
                    mine = updates.current_commit()
                    QMessageBox.information(self, "Update", "DILAS is up to date." if mine else
                                            "This copy of DILAS runs from its source code, so it updates with git.")
                return
            if quiet and updates.snoozed(latest, HOME / "updates.json"):
                return
            what = " and ".join(w for w, n in (("this computer", here), ("the GPU computer", there)) if n)
            answer = self.ask_update(f"A newer DILAS, version {updates.latest_text(latest)}, is ready for {what}. "
                                     "Update now?")
            if answer == "update":
                self.do_update(here, there)
            else:
                updates.snooze(latest, HOME / "updates.json", skip=answer == "skip")
        self.bg(work, done)

    def ask_update(self, text: str) -> str:
        """Returns "update", "later" or "skip". Closing the window means later."""
        box = QMessageBox(QMessageBox.Question, "Update", text, QMessageBox.NoButton, self)
        box.setInformativeText(f"Later asks again in {updates.LATER_DAYS} days. Skip doesn't ask again for this "
                               "version.")
        yes = box.addButton("Update", QMessageBox.AcceptRole)
        later = box.addButton("Later", QMessageBox.RejectRole)
        skip = box.addButton("Skip", QMessageBox.DestructiveRole)
        box.setDefaultButton(yes)
        box.setEscapeButton(later)
        box.exec_()
        return {yes: "update", skip: "skip"}.get(box.clickedButton(), "later")

    def do_update(self, here: bool, there: bool) -> None:
        busy = self.job_status.get("state") in ACTIVE
        if here and busy and not self.job_on_gpu:
            QMessageBox.information(self, "Update", "A run is going on this computer. Update after it finishes; "
                                                    "the run is not interrupted.")
            here = False

        def laptop():
            if not here:
                return
            self.bg(updates.download_installer, lambda path, err: QMessageBox.warning(self, "Update", f"The download "
                    f"failed: {err}") if err else (updates.run_installer(path), QApplication.quit()))
        if there:
            self.bg(self.remote.update, lambda msg, err: (QMessageBox.information(self, "Update", str(err or msg)),
                                                          laptop()))
        else:
            laptop()

    # ---------------------------------------------------------------- About, commands
    def about(self) -> None:
        AboutBox(self, ICON / "about.png").exec_()

    def copy_citations(self) -> None:
        copy_rich(credits.citations_text(), credits.citations_html())

    def show_commands(self) -> None:
        d = QDialog(self)
        d.setWindowTitle("Commands")
        self.text_size.attach(d)
        v = QVBoxLayout(d)
        v.addWidget(label("What DILAS sends to the program that does the analysis.", "help"))
        t = QPlainTextEdit(self.commands(), readOnly=True)
        v.addWidget(t, 1)
        h = QHBoxLayout()
        cp = QPushButton("Copy")
        cp.setToolTip("Copy these commands")
        cp.clicked.connect(lambda: (QApplication.clipboard().setText(t.toPlainText()), cp.setText("Copied")))
        close = QPushButton("Close")
        close.clicked.connect(d.accept)
        h.addWidget(cp)
        h.addStretch(1)
        h.addWidget(close)
        v.addLayout(h)
        resize_to_fit(d, 720, 520)
        d.exec_()

    def commands(self) -> str:
        if self.settings.method == "ml":
            try:
                return iqtree_block.command_text(self.settings, self.alignment, run_name=RUN_NAME)
            except Exception as e:
                return f"[Not ready: {e}]"
        try:
            block = build(self.settings, run_name=RUN_NAME, start_tree_newick=self.tree_for_run(),
                          alignment=self.alignment)
        except Exception as e:
            return f"[Not ready: {e}]"
        if self.settings.use_modelfinder and not self.settings.partitions:
            # Say so: the model line below is a placeholder until the best model has been chosen.
            note = ("[ The best model is chosen first, before the analysis starts. The lset and prset lines\n"
                    "  for the model below are then replaced with the model it chooses. ]\n\n")
            return note + block
        return block

    # ---------------------------------------------------------------- settings
    def load_settings(self, s: AnalysisSettings) -> None:
        self._loading = True
        self.settings = s
        self.home.load(s)
        self._loading = False
        self.refresh()

    def preset_names(self) -> list[str]:
        return sorted(p.stem for p in PRESETS.glob("*.json")) if PRESETS.exists() else []

    def save_preset(self, name: str) -> None:
        name = "".join(c for c in name.strip() if c.isalnum() or c in " _-,.").strip()
        if not name:
            self.home.saved_msg.setText("Type a name first.")
            return
        if (PRESETS / f"{name}.json").exists() and not ask_yes_no(
                self, "Save settings", f'Replace the settings called "{name}"?',
                "The settings saved under that name are replaced by these ones."):
            return
        PRESETS.mkdir(parents=True, exist_ok=True)
        (PRESETS / f"{name}.json").write_text(json.dumps(self.settings.to_dict(), indent=1))
        self.home.saved_msg.setText(f'Saved as "{name}".')
        self.home.set_presets(self.preset_names())

    def load_preset(self, name: str | None) -> None:
        if not name:
            self.load_settings(AnalysisSettings(data_type=self.settings.data_type, outgroup=self.settings.outgroup,
                                                method=self.settings.method))
            return
        s = AnalysisSettings.from_dict(json.loads((PRESETS / f"{name}.json").read_text()))
        s.data_type, s.outgroup = self.settings.data_type, self.settings.outgroup  # these belong to the file
        self.load_settings(s)

    # ---------------------------------------------------------------- the data
    def set_alignment(self, path: str) -> None:
        try:
            self.alignment = nexus.read(Path(path).read_text(errors="replace"))
            err = None
        except (OSError, nexus.AlignmentError) as e:
            self.alignment, err = None, str(e)
        self.alignment_path, self.alignment_error = path, err
        if self.alignment:
            d = self.home.dtype
            d.setCurrentIndex(d.findData(self.alignment.guess_data_type()))
        self.home.show_alignment(path, self.alignment, err)
        self.refresh()

    def set_start_tree(self, path: str) -> None:
        self.start_tree = Path(path).read_text().strip()
        self.refresh()

    def tree_for_run(self) -> str | None:
        """The start tree, only while 'A tree I provide' is chosen."""
        return self.start_tree if self.settings.start_tree == "user" else None

    # ---------------------------------------------------------------- checks
    def issues(self) -> list[Issue]:
        out = []
        s = self.settings
        if not self.alignment:
            out.append(Issue(ERROR, STEP_DATA, "alignment", self.alignment_error or "Open a sequence file to begin."))
        elif s.outgroup and s.outgroup not in [self.alignment.renamed.get(n, n) for n in self.alignment.names]:
            out.append(Issue(ERROR, STEP_DATA, "outgroup", "The outgroup isn't one of the sequences in the file."))
        if s.start_tree == "user" and not self.start_tree:
            out.append(Issue(ERROR, 3, "start_tree", "Choose a start tree file, or set Starting tree back to Random."))
        known = set()
        if self.alignment:
            known = set(self.alignment.names) | {self.alignment.renamed.get(n, n) for n in self.alignment.names}
        if s.start_tree == "user" and self.start_tree and self.alignment:
            tree = nexus.newick_taxa(self.start_tree)
            unknown = [n for n in tree if n not in known]
            kept = [n for n in self.alignment.names if self.alignment.renamed.get(n, n) not in s.delete_taxa]
            missing = [self.alignment.renamed.get(n, n) for n in kept
                       if n not in tree and self.alignment.renamed.get(n, n) not in tree]
            if unknown:
                out.append(Issue(ERROR, 3, "start_tree", f"The start tree has names that aren't in the sequence file: "
                                 f"{', '.join(unknown[:5])}{' …' if len(unknown) > 5 else ''}. Choose the tree made for this file."))
            elif missing:
                out.append(Issue(ERROR, 3, "start_tree", f"The start tree is missing {len(missing)} of the sequences, such as "
                                 f"{', '.join(missing[:3])}. It must contain every sequence."))
            elif not nexus.newick_fully_resolved(self.start_tree):
                out.append(Issue(ERROR, 3, "start_tree", "The start tree has groups of three or more branches joined at one "
                                 "point. The analysis needs a fully resolved (bifurcating) start tree."))
        if self.alignment:
            out += self._name_checks(known)
        if s.clock and self.alignment:
            groups = {k.name for k in s.constraints}
            bad = [c.target for c in s.calibrations if c.target.strip() and c.target not in known | groups]
            if bad:
                out.append(Issue(ERROR, 2, "calibrations", f"'{bad[0]}' isn't a sequence name or group1, so it can't "
                                 "be dated. Use a sequence name, or group1 for the group under 'Keep as one group'."))
            elif s.calibrations and s.clock_rate_prior == clockrate.AUTO:
                r = clockrate.auto_rate(self.alignment, s.data_type, s.calibrations)
                out.append(Issue(NOTE, 2, "clock_rate_prior", f"Clock rate is chosen automatically: a broad prior centred on "
                                 f"about {r:.3g} substitutions per site per time unit, from your sequences and oldest "
                                 "calibration." if r else
                                 "Clock rate: the calibrations' ages couldn't be read, so the rate stays fixed at 1. "
                                 "Choose a clock rate instead."))
        return out + check(s)

    def _name_checks(self, known: set[str]) -> list[Issue]:
        """Names and sites typed by hand must exist in the file."""
        s, out = self.settings, []
        unknown = [n for n in s.delete_taxa if n not in known]
        if unknown:
            out.append(Issue(ERROR, STEP_DATA, "delete_taxa", f"'{unknown[0]}' isn't a sequence in the file. "
                             "Check the spelling (spaces in names are written as _)."))
        for k in s.constraints:
            bad = [n for n in k.taxa if n not in known]
            if bad:
                out.append(Issue(ERROR, 2, "constraints", f"'{bad[0]}' isn't a sequence in the file. Check the spelling "
                                 "(spaces in names are written as _)."))
            elif set(k.taxa) & set(s.delete_taxa):
                out.append(Issue(ERROR, 2, "constraints", f"'{sorted(set(k.taxa) & set(s.delete_taxa))[0]}' is in the group "
                                 "but is also left out above. Remove it from one of them."))
        nums = [int(x) for x in re.findall(r"\d+", re.sub(r"\\\d+", "", s.exclude_sites))]  # "1-30\3": \3 is a step
        if s.exclude_sites.strip() and not re.fullmatch(r"[\d\s\-\\]+", s.exclude_sites.strip()):
            out.append(Issue(ERROR, STEP_DATA, "exclude_sites", "Sites to leave out: use numbers and ranges such as 1-30 45 100-120."))
        elif nums and max(nums) > self.alignment.nchar:
            out.append(Issue(ERROR, STEP_DATA, "exclude_sites", f"Site {max(nums):,} is past the end of the data, "
                             f"which has {self.alignment.nchar:,} sites."))
        return out

    # ---------------------------------------------------------------- what is shown
    def refresh(self) -> None:
        if self._loading or not hasattr(self, "home"):
            return
        before = self.settings.method
        self.home.store(self.settings)
        if self.settings.method != before:
            # Each method has its own model list, and Connect GPU belongs to the Bayesian one.
            settings_mod.switch_method(self.settings, self.settings.method)
            self._loading = True
            self.home.load(self.settings)
            self._loading = False
            self.home.store(self.settings)
            if self.use_gpu and self.settings.method == "ml":
                self.gpu_switch.setChecked(False)
        self.settings.use_gpu = self.use_gpu
        issues = self.issues()
        self.home.refresh()
        self.home.show_issues(issues)
        running = self.run_active()
        self.home.lock(running, running)
        unseen = running and self.job_seen is False
        self.home.leave.setVisible(unseen)
        self.home.gone_msg.setVisible(bool(self.home.gone_msg.text()) and not running)
        ml = self.settings.method == "ml"
        self.gpu_switch.setEnabled(not ml and not running)
        lost = self.use_gpu and not self.reachable and not ml
        self.home.gpu_msg.setVisible(lost and not running)
        blocked = self.start_blocked()
        ready = (not any(i.level == ERROR for i in issues) and not lost
                 and self.home.og_chosen())
        self.home.start.setEnabled(ready and not blocked)
        self.home.start.setToolTip("Start the run on the GPU computer" if self.use_gpu and not ml else
                                   "Start the run on this computer")
        self.home.where.setText(self.home.where.text())
        self.home.ready.setText("" if running else
                                "Open a sequence file to begin." if not self.alignment else
                                "Choose the outgroup to begin." if not self.home.og_chosen() else
                                "Waiting for the GPU computer." if lost else
                                blocked or "✓ Ready to start")
        self.home.where.setText("DILAS can't check this run at the moment. It may still be going." if unseen else
                                "Click the button to see the run." if running else
                                "" if not ready else
                                "Runs on this computer, on its processor." if ml else
                                "Runs on the GPU computer. You can close the laptop." if self.use_gpu else
                                "Runs on this computer. Keep the lid open until it ends.")
        if self.run_window is not None and self.run_window.isVisible():
            self.run_window.show_status(self.job_status)

    def model_name(self) -> str:
        s = self.settings
        if self.job_status.get("modelfinder_model"):
            return self.job_status["modelfinder_model"]
        if s.partitions:
            return "One per part"
        if s.use_modelfinder:
            return "chosen for you"
        return s.model.protein_model.upper() if s.data_type == "protein" else s.model.dna_model

    def run_file_name(self) -> str:
        run = self.history.get(self.job_id or "")
        return run.name if run else Path(self.alignment_path or "run").name

    def job_settings(self) -> AnalysisSettings | None:
        run = self.history.get(self.job_id or "")
        return AnalysisSettings.from_dict(run.settings) if run and run.settings else None

    # ---------------------------------------------------------------- starting and following a run
    def run_active(self) -> bool:
        """The current run hasn't ended, as far as DILAS knows."""
        return bool(self.job_id) and self.job_status.get("state", "queued") in ACTIVE

    def start_blocked(self) -> str:
        """Why Start is off: DILAS follows one run, so a second Start would hide the first."""
        if self.sending:
            return "The run is being sent."
        if self.run_active() and self.job_seen is not False:
            where = "the GPU computer" if self.job_on_gpu else "this computer"
            return f"A run is already going on {where}."
        return ""

    def confirm_leave_run(self) -> bool:
        where = "the GPU computer" if self.job_on_gpu else "this computer"
        return ask_yes_no(self, "Start", "Are you sure you want to start a new run?",
                          f"DILAS can't check your earlier run on {where}. It may still be going.\n\nIf you start a "
                          "new run, DILAS will show only the new one.")

    def start_run(self) -> None:
        self.refresh()
        if not self.alignment_path or self.start_blocked():
            return
        if self.run_active() and not (self.confirm_leave_run() and not self.start_blocked()):
            return
        path, s, tree = Path(self.alignment_path), self.settings, self.tree_for_run()
        on_gpu, computer = self.use_gpu, self.gpu
        self.results_dir = None  # a new run: its results replace the last run's
        self.home.gone_msg.setText("")
        self.sending = True
        self.sent_once = False
        self.refresh()

        def done(job_id, err):
            self.sending = False
            self.refresh()
            if isinstance(err, (Unreachable, NotReady)):
                QMessageBox.warning(self, "DILAS", str(err))
                if isinstance(err, Unreachable):
                    self.set_reachable(False)
                return
            if err:
                QMessageBox.critical(self, "DILAS", f"The run couldn't be sent: {err}")
                return
            self.job_id, self.job_on_gpu = job_id, on_gpu
            HOME.mkdir(parents=True, exist_ok=True)
            CURRENT.write_text(json.dumps({"job_id": job_id, "on_gpu": on_gpu, "settings": s.to_dict()}))
            self.history.save(Run(job_id=job_id, on_gpu=on_gpu, file=str(path), settings=s.to_dict(),
                                  state="queued", started=time.time()))
            self.on_status({"state": "queued"})
            self.show_run_window()
        self.bg(lambda: computer.submit(path, s, tree), done)

    def _resume_job(self) -> None:
        """Pick the last run up again when DILAS is opened, with its file and settings."""
        try:
            d = json.loads(CURRENT.read_text())
            self.job_id = d["job_id"]
            self.job_on_gpu = bool(d.get("on_gpu", True))
            self._loading = True
            self.settings = AnalysisSettings.from_dict(d.get("settings", {}))
            self.home.load(self.settings)
            self._loading = False
        except (FileNotFoundError, KeyError, json.JSONDecodeError, OSError):
            return
        run = self.history.get(self.job_id or "")
        if run and run.file and Path(run.file).exists():
            self.set_alignment(run.file)
        if run and run.results_dir and Path(run.results_dir).exists():
            self.results_dir = run.results_dir

    def leave_run(self) -> None:
        """Stop following a run DILAS can't check, so that Home can be used again. The run is not stopped."""
        where = "the GPU computer" if self.job_on_gpu else "this computer"
        if not ask_yes_no(self, "New run", "Leave this run and set up a new one?",
                          f"DILAS can't check this run on {where}. It may still be going, and leaving it does not "
                          "stop it.\n\nYou can open it again later with the Results button."):
            return
        if self.run_active() and self.job_seen is False:  # it may have been found again meanwhile
            self.forget_run()

    def forget_run(self, state: str | None = None) -> None:
        """Unlock Home from the current run. The run stays in the list of earlier runs."""
        job = self.job_id or ""
        if self.history.get(job) is None:  # a run from a DILAS that kept no list
            self.history.save(Run(job_id=job, on_gpu=self.job_on_gpu, settings=self.settings.to_dict()))
        if state:
            self.history.update(job, state=state)
        try:
            if json.loads(CURRENT.read_text()).get("job_id") == job:
                CURRENT.unlink()
        except (OSError, ValueError, AttributeError):
            pass
        self.job_id, self.job_status, self.job_seen, self.results_dir = None, {}, None, None
        if self.run_window is not None:
            self.run_window.close()
        self.stack.setCurrentWidget(self.home)
        self.refresh()

    def run_missing(self) -> None:
        """The current run's folder is no longer on its computer (removed, or DILAS was installed again).

        If its results were copied to the results folder, they are still there to show. If not,
        there is nothing left to follow, and Home must not stay locked on it.
        """
        if not self.run_active():  # it ended while DILAS was open, and what is shown stays shown
            return
        saved = {}
        if self.results_dir:
            try:
                saved = json.loads((Path(self.results_dir) / "status.json").read_text())
            except (OSError, ValueError):
                pass
        if saved.get("state") in ("done", "stopped_early"):
            before = self.job_status.get("state")
            self.job_status, self.job_seen = saved, True
            if self.run_window is not None:
                self.run_window.close()
            if before != saved["state"]:
                self.show_results_screen()
            self.refresh()
            return
        where = "the GPU computer" if self.job_on_gpu else "this computer"
        run = self.history.get(self.job_id or "")
        name = f", {run.name}," if run and run.file else ""
        set_message(self.home.gone_msg, f"Your last run{name} is no longer on {where}, so DILAS "
                    "has stopped following it. You can start a new run.", "warning")
        self.forget_run(state=MISSING)

    def poll(self) -> None:
        asked = self.job_id

        def work():
            ok = self.gpu.reachable()
            job = self.job_computer()
            st = job.status(asked) if asked and (job is not self.gpu or ok) else None
            why = None if ok else self.local_reason()
            return ok, st, why

        def done(res, err):
            same = asked == self.job_id  # else the answer is about a run no longer shown
            if err or res is None:
                self.job_seen = False if same else self.job_seen
                self.set_reachable(False)
                return
            ok, st, why = res
            if same:
                self.job_seen = st is not None
            self.set_reachable(ok, why)
            if st is None or not same:
                return
            if st.get("state") == MISSING:
                self.run_missing()
            else:
                self.on_status(st)
        self.bg(work, done)

    def on_status(self, st: dict) -> None:
        was, before = self.start_blocked(), self.job_status.get("state")
        self.job_status, self.job_seen = st, True
        state = st.get("state", "queued")
        ended = state not in ACTIVE
        if self.job_id:
            self.history.update(self.job_id, state=state, model=st.get("modelfinder_model") or self.model_name(),
                                finished=st.get("finished") or (time.time() if ended else 0))
        if self.run_window is not None and self.run_window.isVisible():
            self.run_window.show_status(st)
        if state != before and ended:
            if state in ("done", "stopped_early"):
                self.fetch_results()  # the results screen opens once they are here
            else:
                self.show_results_screen()
            if self.run_window is not None:
                self.run_window.close()
        if state == "failed" and state != before:
            self.report_failure()
        if self.start_blocked() != was or state != before:
            self.refresh()

    def cancel_run(self) -> None:
        if not self.job_id:
            return

        def done(_, err):
            if err:
                QMessageBox.warning(self, "Stop the run", "The run could not be stopped, so it may still be going. "
                                    f"Try again in a few minutes.\n\nReason: {err}")
            self.poll()
        self.bg(lambda: self.job_computer().cancel(self.job_id), done)

    def continue_run(self) -> None:
        """Carry on with the run that is shown, from its last saved point."""
        if not self.job_id:
            return
        total, stopping = self.results.new_total(), self.results.stopping.currentData()
        if stopping == AS_BEFORE:
            stoprule = stopval = None  # a stopped run keeps the stop rule it was started with
        else:
            stoprule, stopval = stopping is not None, stopping
        job, computer = self.job_id, self.job_computer()

        def done(_, err):
            if err:
                QMessageBox.warning(self, "Continue", f"The run couldn't be continued: {err}")
                return
            self.results_dir = None
            self.job_status = {**self.job_status, "state": "running"}
            self.stack.setCurrentWidget(self.home)
            self.show_run_window()
            self.poll()
        self.bg(lambda: computer.continue_run(job, total, stoprule, stopval), done)

    def fetch_results(self) -> None:
        job = self.job_id
        run = self.history.get(job or "")
        stem = Path(run.file).stem if run and run.file else Path(self.alignment_path or "run").stem
        dest = RESULTS / f"{stem} {job}"

        def done(files, err):
            if err:
                return
            self.results_dir = str(dest)
            if job:
                self.history.update(job, results_dir=str(dest))
            self.show_results_screen()
        self.bg(lambda: self.job_computer().fetch_results(job, dest), done)

    # ---------------------------------------------------------------- the screens
    def show_run_window(self) -> None:
        if self.run_window is None:
            self.run_window = RunWindow(self, self)
            self.run_window.closed.connect(self.refresh)
        self.stack.setCurrentWidget(self.home)
        self.run_window.show_status(self.job_status)
        self.run_window.show()
        self.run_window.raise_()
        self.run_window.activateWindow()
        self.refresh()

    def checks(self) -> verdict.Checks:
        p = self.job_status.get("progress") or {}
        return verdict.checks_of(self.results_dir, p.get("asdsf"), RUN_NAME)

    def show_results_screen(self) -> None:
        self.results.show_run(self.history.get(self.job_id or ""), self.job_status, self.checks(),
                              self.model_name(), self.prefs.on, self.sent_once)
        self.stack.setCurrentWidget(self.results)

    def go_home(self, keep: bool) -> None:
        """Home keeps this run's settings; New run empties the screen. Neither runs anything."""
        if not keep:
            self.job_id, self.job_status, self.results_dir = None, {}, None
            self.alignment, self.alignment_path, self.alignment_error = None, None, None
            self.start_tree = None
            self.home.path.setText("")
            self.home.show_alignment("", None, None)
            self.load_settings(AnalysisSettings(method=self.settings.method))
        self.stack.setCurrentWidget(self.home)
        self.refresh()

    def show_earlier_runs(self) -> None:
        EarlierRuns(self, self.history.all()).exec_()

    def open_earlier_run(self, run: Run) -> None:
        """Show an earlier run again, with the settings it used."""
        self.job_id, self.job_on_gpu = run.job_id, run.on_gpu
        self.results_dir = run.results_dir if run.results_dir and Path(run.results_dir).exists() else None
        self.load_settings(AnalysisSettings.from_dict(run.settings) if run.settings else AnalysisSettings())
        if run.file and Path(run.file).exists():
            self.set_alignment(run.file)
        try:
            self.job_status = self.job_computer().status(run.job_id)
        except Exception:
            self.job_status = {"state": run.state, "progress": {}}
        if self.job_status.get("state") == MISSING:
            self.job_status = {}
            self.run_missing()
            return
        self.home.gone_msg.setText("")
        if self.job_status.get("state") in ACTIVE:
            self.show_run_window()
        else:
            self.show_results_screen()

    def open_result(self, what: str) -> None:
        if not self.results_dir:
            return
        p = Path(self.results_dir)
        if what == "tree":
            if self.settings.method == "ml":
                tre = p / iqtree_block.result_files(RUN_NAME)["tree"]
                if not tre.exists():
                    tre = None
                if tre is not None:
                    self.tree_window = open_tree_file(
                        str(tre), self, self.text_size,
                        support_names=tuple(iqtree_block.support_labels(self.settings)))
                    return
                QMessageBox.information(self, "DILAS", "This run has no tree file yet.")
                return
            tre = next(iter(sorted(p.glob("*.con.tre"))), None)
            if tre is None:
                QMessageBox.information(self, "DILAS", "This run has no summary tree (model comparison runs don't "
                                                       "make one).")
                return
            self.tree_window = open_tree_file(str(tre), self, self.text_size)  # DILAS's own viewer
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def can_send_reports(self) -> bool:
        """Whether this copy of DILAS can send a report at all (the public installer carries no key)."""
        return reports.ReportConfig.load().ready

    def resummarise(self) -> None:
        if not self.job_id:
            return
        if self.settings.method == "ml":
            QMessageBox.information(self, "DILAS", "A maximum likelihood run gives one tree, and it is "
                                                   "final. There is nothing to summarise again.")
            return
        s, job = self.settings, self.job_id
        s.burninfrac = self.results.burn.value() / 100
        s.contype = self.results.contype.currentData()
        s.conformat = self.results.conformat.currentData()
        self.results_dir = None
        self.results.resum_msg.setText("Making the summary again…")
        self.results.resum.setEnabled(False)

        def done(_, err):
            self.results.resum.setEnabled(True)
            if err:
                self.results.resum_msg.setText("")
                QMessageBox.warning(self, "DILAS", str(err))
                return
            self.results.pending_note = f"Summary made again, with {self.results.burn.value()}% left out."
            self.fetch_results()  # draws the screen again, with that line on it
        self.bg(lambda: self.job_computer().resummarise(job, s), done)

    # ---------------------------------------------------------------- citation
    def run_citation(self, as_html: bool = False) -> str:
        """Methods and references for the finished run, from the settings it really used."""
        s = self.settings
        used = Path(self.results_dir or "") / "settings.used.json"
        if self.results_dir and used.exists():
            s = AnalysisSettings.from_dict(json.loads(used.read_text()))
            s.burninfrac, s.contype = self.settings.burninfrac, self.settings.contype
        p = (self.job_status or {}).get("progress") or {}
        make = citation.citation_html if as_html else citation.citation_text
        model = (self.job_status or {}).get("modelfinder_model")
        if s.method == "ml" and not model and self.results_dir:
            report = Path(self.results_dir) / iqtree_block.result_files(RUN_NAME)["report"]
            if report.exists():
                model = citation.model_from_report(report.read_text(errors="replace"))
        nex = Path(self.results_dir or "") / "job.nex"
        if self.results_dir and nex.exists():
            beagle = citation.beagle_used(nex.read_text(errors="replace"))
        else:
            beagle = "gpu" if self.job_on_gpu else None
        if s.method == "ml":
            return make(s, None, None, None, model)
        return make(s, beagle, p.get("generation") or None, p.get("asdsf"),
                    parallel=((self.job_status or {}).get("processes") or 1) > 1)

    def show_citation(self) -> None:
        d = QDialog(self)
        d.setWindowTitle("Citation")
        self.text_size.attach(d)
        resize_to_fit(d, 680, 520)
        v = QVBoxLayout(d)
        v.addWidget(label("For your paper: a methods paragraph and the references for this run. "
                          "Check it against your own analysis before you use it.", "help"))
        text, rich = self.run_citation(), self.run_citation(as_html=True)
        t = QTextBrowser()
        t.setOpenExternalLinks(True)
        t.setHtml(rich)
        v.addWidget(t)
        h = QHBoxLayout()
        cp = QPushButton("Copy")
        cp.setToolTip("Copies with italics, for Word; plain text elsewhere")
        cp.clicked.connect(lambda: (copy_rich(text, rich), cp.setText("Copied")))
        close = QPushButton("Close")
        close.clicked.connect(d.accept)
        h.addWidget(cp)
        h.addStretch(1)
        h.addWidget(close)
        v.addLayout(h)
        d.exec_()

    # ---------------------------------------------------------------- bug reports
    def first_use(self) -> None:
        """The notice, once, before anything can be sent."""
        if not self.prefs.asked:
            self.show_report_notice(first=True)

    def show_report_notice(self, first: bool = False, example: bool = False) -> None:
        own = example and bool(self.job_id) and self.job_status.get("state") == "failed"
        ReportNotice(self, self.prefs, first, self.report_text(), show_example=example, own=own).exec_()
        if self.stack.currentWidget() is self.results:
            self.show_results_screen()
        self.refresh()

    def report_text(self) -> str:
        """Exactly what a report holds: the fixed list of fields, and no names."""
        s = self.settings
        p = self.job_status.get("progress") or {}
        a = self.alignment
        reached = "not started"
        if p.get("generation"):
            tries = self.job_status.get("auto_resumes")
            reached = f"step {p['generation']:,}" + (f", restarted {tries} times" if tries else "")
        known = ([*a.names, *(a.renamed.get(n, n) for n in a.names)] if a else [])
        known += [k.name for k in s.constraints] + [c.target for c in s.calibrations]
        return report_text(settings=s, version=updates.version_text(),
                           method="Maximum likelihood (IQ-TREE)" if s.method == "ml" else "Bayesian (MrBayes 3.2.10)",
                           taxa=len(a.names) if a else 0, sites=a.nchar if a else 0, gpu=self.job_on_gpu,
                           scale=self.text_size.scale, reached=reached,
                           error=safe_error(self.job_status.get("error", ""), known) or EXAMPLE_ERROR)

    def report_failure(self) -> None:
        """A failed run reports itself, but only once the person has agreed to it."""
        if not self.prefs.on or not self.job_id or self.job_id in self.reported:
            return
        self.reported.add(self.job_id)
        self.send_report()

    def send_one_report(self) -> None:
        """The single report offered when a run fails and bug reports are off."""
        self.sent_once = True
        self.send_report()
        self.show_results_screen()

    def send_report(self) -> None:
        cfg = reports.ReportConfig.load()
        if not cfg.ready:
            return  # no reports key on this computer: nothing is sent, and nothing is kept
        body = self.report_text()
        self.bg(lambda: reports.file_issue(f"DILAS: {self.job_status.get('state', 'problem')}", body,
                                           ["dilas", "laptop"], cfg), lambda *_: None)


GPU_OFF_MESSAGE = UNREACHABLE


def _log_errors() -> None:
    """Keep the app open on an unexpected error, and keep it for the error report."""
    import traceback

    def hook(kind, value, tb):
        HOME.mkdir(parents=True, exist_ok=True)
        text = "".join(traceback.format_exception(kind, value, tb))
        with open(HOME / "app.log", "a") as f:
            # When and which build: the file is kept across updates, so old errors must not look new.
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  DILAS {updates.version_text()}\n{text}\n")
        QMessageBox.critical(None, "DILAS", f"Something went wrong: {value}")
    sys.excepthook = hook


TOPBAR_STYLE = f"""
#topbar {{ background: {NAVY}; border-radius: 8px; }}
#topbar QLabel {{ color: white; }}
#topbar QPushButton#topbutton {{ background: white; color: {NAVY}; font-weight: 600; border: none;
    border-radius: 6px; padding: 0 14px; min-height: 36px; max-height: 36px; min-width: 90px; }}
#topbar QPushButton#topbutton:hover {{ background: #e6f1f5; }}
"""


def copy_rich(text: str, html: str) -> None:
    """Put both plain text and HTML on the clipboard, so Word keeps the italics."""
    m = QMimeData()
    m.setText(text)
    m.setHtml(html)
    QApplication.clipboard().setMimeData(m)


def brand(app: QApplication) -> None:
    """DILAS's name and icon on every window, dialog and the taskbar."""
    app.setApplicationName("DILAS")
    app.setOrganizationName("DILAS")
    app.setWindowIcon(QIcon(str(ICON / ("drdila.ico" if sys.platform == "win32" else "drdila.png"))))
    if sys.platform == "win32":  # group the taskbar button under DILAS's own icon, not Python's
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Dilas.App")  # type: ignore[attr-defined]
        except (AttributeError, OSError):
            pass


def main() -> None:
    follow_display_scaling()
    app = QApplication(sys.argv)
    brand(app)
    _log_errors()
    w = MainWindow()
    w.show()
    sys.exit(app.exec_())
