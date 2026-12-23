"""DILAS main window: a step bar, the six screens, and the GPU computer status.

Start it with:  python -m drdila.app
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

from PyQt5.QtCore import QMimeData, QObject, QRunnable, Qt, QThreadPool, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QIcon
from PyQt5.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
    QStackedWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from .. import citation, clockrate, credits, nexus, reports, updates
from ..client.connection import UNREACHABLE, Config, GpuComputer, NotReady, Unreachable
from ..client import pairing
from ..client.local import ACTIVE, LocalComputer
from .display import TextSize, follow_display_scaling, resize_to_fit
from .treeview import open_tree_file
from ..mrbayes_block import build
from ..settings import AnalysisSettings
from ..validate import ERROR, NOTE, STEP_DATA, Issue, check
from .pages import DataPage, ModelPage, ResultsPage, ReviewPage, RunningPage, RunPage
from .widgets import ACCENT, Artwork, StepButton, Switch, ask_yes_no, label

HOME = Path.home() / ".drdila"
PRESETS = HOME / "presets"
CURRENT = HOME / "current_job.json"
RESULTS = Path.home() / "DILAS results"
STEPS = ["Data", "Model", "Settings", "Review", "Running", "Results"]
MIN_HEIGHT = 420  # below this there is no room left for the settings
COLUMN = 1000  # the widest the settings get
ICON = Path(__file__).parent / "assets"  # drdila.png and drdila.ico (scripts/make_icon.py)


class _Sig(QObject):
    done = pyqtSignal(object, object)  # result, error


class _Task(QRunnable):
    """Run slow network work off the screen thread."""

    def __init__(self, fn: Callable[[], Any], cb: Callable[[Any, Any], None]):
        super().__init__()
        self.fn, self.sig = fn, _Sig()
        self.sig.done.connect(cb)

    def run(self) -> None:
        try:
            self.sig.done.emit(self.fn(), None)
        except Exception as e:  # passed to the callback, shown to the user
            self.sig.done.emit(None, e)


class MainWindow(QMainWindow):
    def __init__(self, gpu: GpuComputer | None = None, run_async: bool = True, local: LocalComputer | None = None,
                 use_gpu: bool | None = None):
        """gpu: the GPU computer (or a stand-in); local: this computer. use_gpu is the "Connect GPU" switch,
        read from the laptop's own settings unless given (a stand-in GPU computer turns it on, for tests)."""
        super().__init__()
        self.remote = gpu or GpuComputer()
        self.local = local or LocalComputer()
        self.use_gpu = (gpu is not None or Config.load().use_gpu) if use_gpu is None else use_gpu
        self.job_on_gpu = self.use_gpu  # where the current run is, which may differ from the switch
        self.run_async = run_async
        self.pool = QThreadPool.globalInstance()
        self.settings = AnalysisSettings()
        self.alignment: nexus.Alignment | None = None
        self.alignment_path: str | None = None
        self.start_tree: str | None = None
        self.alignment_error: str | None = None
        self.reachable = True
        self.job_id: str | None = None
        self.job_status: dict = {}
        self.job_seen: bool | None = None  # did the last look at the current run work? None: not looked yet
        self.sending = False  # a new run is on its way to its computer
        self.results_dir: str | None = None
        self.seen = {0}
        self._loading = False

        self.setWindowTitle("DILAS")
        resize_to_fit(self, 900, 820)
        self.setMinimumHeight(MIN_HEIGHT)  # the smallest width follows from the buttons, at any text size
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        # The top bar: DILAS's blue, with white name and tagline; Connect GPU and About are white with blue text.
        topbar = QWidget()
        topbar.setObjectName("topbar")
        topbar.setAttribute(Qt.WA_StyledBackground, True)
        topbar.setStyleSheet(TOPBAR_STYLE)
        head = QHBoxLayout(topbar)
        head.setContentsMargins(4, 2, 10, 2)
        banner = ICON / "header.png"  # the artwork's ribbon: icon + DILAS + tagline, when it is supplied
        if banner.exists():
            art = Artwork(str(banner), 70, smallest=50)
            art.setObjectName("banner_art")
            art.setToolTip(f"DILAS: {credits.TAGLINE}")
            head.addWidget(art)
            self.tagline = art
        else:
            logo = QLabel()
            logo.setPixmap(QIcon(str(ICON / "drdila.png")).pixmap(36, 36))
            logo.setObjectName("logo")
            head.addWidget(logo)
            t = QLabel("DILAS")
            t.setStyleSheet("font-size:28px; font-weight:600; color:white;")
            head.addWidget(t)
            # The tagline sits at the bottom right of the name, apart from it: it is not part of the brand or logo.
            head.addSpacing(8)
            tag = label(credits.TAGLINE, "tagline", wrap=False)
            tag.setStyleSheet("color:#d6e9f1; font-style:italic; font-size:12px; padding-bottom:4px;")
            head.addWidget(tag, 0, Qt.AlignBottom)
            self.tagline = tag
        head.addStretch()
        # One control that shows its own state, like a VPN or Bluetooth toggle: no status text beside it.
        self.gpu_switch = Switch("Connect GPU")
        self.gpu_switch.setChecked(self.use_gpu)
        self.gpu_switch.set_state("connecting" if self.use_gpu else "off")
        self.gpu_switch.toggled.connect(self.set_use_gpu)
        head.addWidget(self.gpu_switch)
        about = QPushButton("About")
        about.setObjectName("topbutton")
        about.setToolTip("Credits, licence and what to cite")
        about.clicked.connect(self.about)
        head.addWidget(about)
        outer.addWidget(topbar)
        # Everything below the top bar is one column. In a wide window it stays readable, in the middle, instead
        # of stretching the fields and pulling the buttons away from what they belong to.
        column = QWidget()
        column.setObjectName("column")
        column.setMaximumWidth(COLUMN)
        middle = QHBoxLayout()
        middle.addStretch(1)
        middle.addWidget(column, 1000)
        middle.addStretch(1)
        outer.addLayout(middle, 1)
        v = QVBoxLayout(column)
        v.setContentsMargins(0, 0, 0, 0)
        self.banner = label(UNREACHABLE, "banner")
        self.banner.hide()
        v.addWidget(self.banner)
        bar = QHBoxLayout()
        self.step_btns = [StepButton(i, s) for i, s in enumerate(STEPS)]
        for b in self.step_btns:
            b.go.connect(self.show_step)
            bar.addWidget(b)
        v.addLayout(bar)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        self.pages = [DataPage(self), ModelPage(self), RunPage(self), ReviewPage(self), RunningPage(self), ResultsPage(self)]
        for p in self.pages:
            self.stack.addWidget(p)
        nav = QHBoxLayout()
        self.back, self.next = QPushButton("← Back"), QPushButton("Next →")
        self.next.setProperty("role", "primary")
        self.back.clicked.connect(lambda: self.show_step(self.stack.currentIndex() - 1))
        self.next.clicked.connect(lambda: self.show_step(self.stack.currentIndex() + 1))
        nav.addWidget(self.back)
        nav.addStretch()
        nav.addWidget(self.next)
        v.addLayout(nav)
        self.text_size = TextSize(HOME / "display.json")
        self.text_size.attach(self)

        self.load_settings(self.settings)
        self.pages[0].set_presets(self.preset_names())
        self.show_step(0)
        self._resume_job()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(15000)
        self.poll()
        if self.run_async and updates.current_commit():  # installed copies look for a newer DILAS once at start
            QTimer.singleShot(5000, lambda: self.check_updates(quiet=True))

    @property
    def gpu(self):
        """The computer new runs go to: the GPU computer when Connect GPU is on, else this computer."""
        return self.remote if self.use_gpu else self.local

    def job_computer(self):
        """The computer the current run is on."""
        return self.remote if self.job_on_gpu else self.local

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
            self.banner.hide()  # the switch itself says "Connecting…"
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

    def about(self) -> None:
        d = QDialog(self)
        d.setWindowTitle("About DILAS")
        v = QVBoxLayout(d)
        top = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(QIcon(str(ICON / "drdila.png")).pixmap(64, 64))
        name = QLabel("DILAS")
        name.setStyleSheet("font-size:26px; font-weight:600;")
        top.addWidget(logo)
        top.addWidget(name)
        top.addStretch()
        v.addLayout(top)
        t = QTextBrowser()
        t.setOpenExternalLinks(True)
        t.setHtml(credits.about_html())
        v.addWidget(t)
        h = QHBoxLayout()
        cp = QPushButton("Copy")
        cp.setToolTip("Copy all the references")
        cp.clicked.connect(lambda: (copy_rich(credits.citations_text(), credits.citations_html()), cp.setText("Copied")))
        close = QPushButton("Close")
        close.clicked.connect(d.accept)
        h.addWidget(cp)
        h.addStretch()
        h.addWidget(close)
        v.addLayout(h)
        resize_to_fit(d, 680, 560)
        d.exec_()

    # ---- background work ----
    # ---- updates ----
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
        busy = self.job_status.get("state") in ("queued", "modelfinder", "running")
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

    def bg(self, fn: Callable[[], Any], cb: Callable[[Any, Any], None]) -> None:
        if self.run_async:
            self.pool.start(_Task(fn, cb))
        else:
            try:
                cb(fn(), None)
            except Exception as e:
                cb(None, e)

    # ---- navigation ----
    def show_step(self, i: int) -> None:
        i = max(0, min(len(self.pages) - 1, i))
        self.seen.add(i)
        self.stack.setCurrentIndex(i)
        self.back.setVisible(0 < i < 4)
        self.next.setVisible(i < 3)
        self.next.setText("Next →" if i < 3 else "")
        self.refresh()

    def go_to(self, step: int, field: str) -> None:
        self.show_step(step - 1)
        self.pages[step - 1].go_to(field)

    # ---- settings ----
    def load_settings(self, s: AnalysisSettings) -> None:
        self._loading = True
        self.settings = s
        for p in self.pages:
            p.load(s)
        self._loading = False
        self.refresh()

    def issues(self) -> list[Issue]:
        out = []
        if not self.alignment:
            out.append(Issue(ERROR, STEP_DATA, "alignment", self.alignment_error or "Choose an aligned sequence file."))
        elif self.settings.outgroup and self.settings.outgroup not in [self.alignment.renamed.get(n, n) for n in self.alignment.names]:
            out.append(Issue(ERROR, STEP_DATA, "outgroup", "The outgroup isn't one of the sequences in the file."))
        s = self.settings
        if s.start_tree == "user" and not self.start_tree:
            out.append(Issue(ERROR, 3, "start_tree", "Choose a start tree file, or set Starting tree back to Random."))
        names = set()
        if self.alignment:
            names = set(self.alignment.names) | {self.alignment.renamed.get(n, n) for n in self.alignment.names}
        if s.start_tree == "user" and self.start_tree and self.alignment:
            tree = nexus.newick_taxa(self.start_tree)
            unknown = [n for n in tree if n not in names]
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
            out += self._name_checks(names)
        if s.clock and self.alignment:
            groups = {k.name for k in s.constraints}
            bad = [c.target for c in s.calibrations if c.target.strip() and c.target not in names | groups]
            if bad:
                out.append(Issue(ERROR, 2, "calibrations", f"'{bad[0]}' isn't a sequence name or group1, so it can't "
                                 "be dated. Use a sequence name, or group1 for the group under 'Keep these sequences together'."))
            elif s.calibrations and s.clock_rate_prior == clockrate.AUTO:
                r = clockrate.auto_rate(self.alignment, s.data_type, s.calibrations)
                out.append(Issue(NOTE, 2, "clock_rate_prior", f"Clock rate is chosen automatically: a broad prior centred on "
                                 f"about {r:.3g} substitutions per site per time unit, from your sequences and oldest "
                                 "calibration. Change it under Advanced: dated tree if you know your rate." if r else
                                 "Clock rate: the calibrations' ages couldn't be read, so the rate stays fixed at 1. "
                                 "Choose a clock rate under Advanced: dated tree."))
        return out + check(s)

    def _name_checks(self, names: set[str]) -> list[Issue]:
        """Names and sites typed by hand must exist in the file (dry run 2, fault 5)."""
        s, out = self.settings, []
        unknown = [n for n in s.delete_taxa if n not in names]
        if unknown:
            out.append(Issue(ERROR, STEP_DATA, "delete_taxa", f"'{unknown[0]}' isn't a sequence in the file. "
                             "Check the spelling (spaces in names are written as _)."))
        for k in s.constraints:
            bad = [n for n in k.taxa if n not in names]
            if bad:
                out.append(Issue(ERROR, 2, "constraints", f"'{bad[0]}' isn't a sequence in the file. Check the spelling "
                                 "(spaces in names are written as _)."))
            elif set(k.taxa) & set(s.delete_taxa):
                out.append(Issue(ERROR, 2, "constraints", f"'{sorted(set(k.taxa) & set(s.delete_taxa))[0]}' is in the group "
                                 "but is also left out on the Data step. Remove it from one of them."))
        nums = [int(x) for x in re.findall(r"\d+", re.sub(r"\\\d+", "", s.exclude_sites))]  # "1-30\3": \3 is a step
        if s.exclude_sites.strip() and not re.fullmatch(r"[\d\s\-\\]+", s.exclude_sites.strip()):
            out.append(Issue(ERROR, STEP_DATA, "exclude_sites", "Sites to leave out: use numbers and ranges such as 1-30 45 100-120."))
        elif nums and max(nums) > self.alignment.nchar:
            out.append(Issue(ERROR, STEP_DATA, "exclude_sites", f"Site {max(nums):,} is past the end of the data, "
                             f"which has {self.alignment.nchar:,} sites."))
        return out

    def tree_for_run(self) -> str | None:
        """The start tree, only while 'A tree I provide' is chosen."""
        return self.start_tree if self.settings.start_tree == "user" else None

    def refresh(self) -> None:
        if self._loading or not hasattr(self, "pages"):
            return
        for p in self.pages:
            p.store(self.settings)
        self.settings.use_gpu = self.use_gpu
        issues = self.issues()
        bad = {i.step for i in issues if i.level == ERROR}
        cur = self.stack.currentIndex()
        for i, b in enumerate(self.step_btns):
            b.mark("cur" if i == cur else "done" if i in self.seen and i < 4 else "", (i + 1) in bad and i in self.seen)
        for p in self.pages:
            p.refresh()
            p.show_issues(issues)
        self.pages[3].show_review(issues, self.summary(), self.commands(), self.reachable or not self.use_gpu, self.use_gpu,
                                  self.start_blocked())

    def summary(self) -> list[tuple[str, str, int]]:
        s, a = self.settings, self.alignment
        model = ("Chosen automatically" if s.use_modelfinder and not s.partitions else
                 s.model.protein_model.upper() if s.data_type == "protein" else s.model.dna_model)
        return [
            ("Data", f"{Path(self.alignment_path).name} · {len(a.names):,} sequences · {s.data_type}" if a else "No file chosen", 0),
            ("Outgroup", s.outgroup or "None", 0),
            ("Model", f"{model} · rates {s.model.rates}", 1),
            ("Partitions", f"{len(s.partitions)}" if s.partitions else "None", 1),
            ("Dated tree", f"{s.clock_model} clock · {len(s.calibrations)} calibration(s) · rate "
             f"{clockrate.resolve(s.clock_rate_prior, a, s.data_type, s.calibrations)}" if s.clock else "No", 1),
            ("Run length", f"{s.ngen:,} steps" + (", full length (model comparison)" if s.stepping_stone else
                                                  f", stop early at {s.stopval}" if s.stoprule else ""), 2),
            ("Runs × chains", f"{s.nruns} × {s.nchains}", 2),
            ("Tree saved every", f"{s.samplefreq:,} steps", 2),
            ("Computer", f"GPU computer, {s.beagle_precision} precision" if self.use_gpu else
             "This computer (processor only)", 2),
            ("Random seed", str(s.seed) if s.seed is not None else "Random, recorded with the results", 2),
        ]

    def commands(self) -> str:
        try:
            return build(self.settings, run_name="drdila", start_tree_newick=self.tree_for_run(), alignment=self.alignment)
        except Exception as e:
            return f"[Not ready: {e}]"

    # ---- data ----
    def set_alignment(self, path: str) -> None:
        try:
            self.alignment = nexus.read(Path(path).read_text(errors="replace"))
            err = None
        except (OSError, nexus.AlignmentError) as e:
            self.alignment, err = None, str(e)
        self.alignment_path, self.alignment_error = path, err
        if self.alignment:
            self.pages[0].dtype.setCurrentIndex(self.pages[0].dtype.findData(self.alignment.guess_data_type()))
        self.pages[0].show_alignment(path, self.alignment, err)
        self.refresh()

    def set_start_tree(self, path: str) -> None:
        self.start_tree = Path(path).read_text().strip()
        self.refresh()

    # ---- saved settings ----
    def preset_names(self) -> list[str]:
        return sorted(p.stem for p in PRESETS.glob("*.json")) if PRESETS.exists() else []

    def save_preset(self, name: str) -> None:
        name = "".join(c for c in name.strip() if c.isalnum() or c in " _-,.").strip()
        rp = self.pages[3]
        if not name:
            rp.saved.setText("Type a name first.")
            return
        PRESETS.mkdir(parents=True, exist_ok=True)
        (PRESETS / f"{name}.json").write_text(json.dumps(self.settings.to_dict(), indent=1))
        rp.saved.setText(f'Saved as "{name}". Load it on step 1 next time.')
        self.pages[0].set_presets(self.preset_names())

    def load_preset(self, name: str | None) -> None:
        if not name:
            self.load_settings(AnalysisSettings(data_type=self.settings.data_type, outgroup=self.settings.outgroup))
            return
        s = AnalysisSettings.from_dict(json.loads((PRESETS / f"{name}.json").read_text()))
        s.data_type, s.outgroup = self.settings.data_type, self.settings.outgroup  # these belong to the file
        self.load_settings(s)

    # ---- the GPU computer ----
    def set_reachable(self, ok: bool, reason: str | None = None) -> None:
        self.reachable = ok
        gpu = self.use_gpu
        self.banner.setText(reason or UNREACHABLE)
        self.banner.setVisible(gpu and not ok)
        # Nothing is shown while Connect GPU is off: running on this computer is just the default.
        self.gpu_switch.set_state("off" if not gpu else "connected" if ok else "offline")
        self.refresh()

    def poll(self) -> None:
        def work():
            ok = self.gpu.reachable()
            job = self.job_computer()
            st = job.status(self.job_id) if self.job_id and (job is not self.gpu or ok) else None
            why = None if ok else self.local_reason()
            return ok, st, why

        def done(res, err):
            if err or res is None:
                self.job_seen = False
                self.set_reachable(False)
                return
            ok, st, why = res
            self.job_seen = st is not None
            self.set_reachable(ok, why)
            if st is not None:
                self.on_status(st)
        self.bg(work, done)

    def run_active(self) -> bool:
        """The current run hasn't ended, as far as DILAS knows (a run it hasn't looked at yet counts as going)."""
        return bool(self.job_id) and self.job_status.get("state", "queued") in ACTIVE

    def start_blocked(self) -> str:
        """Why Start is off: DILAS follows one run, so a second Start would hide the first. Empty if it may start.
        When the run's computer can't be reached, Start stays on and start_run asks first."""
        if self.sending:
            return "The run is being sent."
        if self.run_active() and self.job_seen is not False:
            where = "the GPU computer" if self.job_on_gpu else "this computer"
            return (f"A run is already going on {where}, so a new one can't start yet. Wait until it finishes, "
                    "or cancel it on the Running screen.")
        return ""

    def confirm_leave_run(self) -> bool:
        where = "the GPU computer" if self.job_on_gpu else "this computer"
        return ask_yes_no(self, "Start", "Are you sure you want to start a new run?",
                          f"DILAS can't check your earlier run on {where}. It may still be going.\n\nIf you start a new "
                          "run, DILAS will show only the new one. The progress and results of the earlier run will no "
                          "longer appear here.")

    def start_run(self) -> None:
        self.refresh()
        if not self.alignment_path or self.start_blocked():
            return
        if self.run_active() and not (self.confirm_leave_run() and not self.start_blocked()):
            return
        path, s, tree = Path(self.alignment_path), self.settings, self.tree_for_run()
        on_gpu, computer = self.use_gpu, self.gpu
        self.results_dir = None  # a new run: its results replace the last run's
        self.pages[5].show_results(None)
        self.sending = True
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
                QMessageBox.critical(self, "DILAS", f"The job couldn't be sent: {err}")
                return
            self.job_id, self.job_on_gpu = job_id, on_gpu
            HOME.mkdir(parents=True, exist_ok=True)
            CURRENT.write_text(json.dumps({"job_id": job_id, "on_gpu": on_gpu, "settings": s.to_dict()}))
            self.on_status({"state": "queued"})
            self.show_step(4)
        self.bg(lambda: computer.submit(path, s, tree), done)

    def _resume_job(self) -> None:
        try:
            d = json.loads(CURRENT.read_text())
            self.job_id = d["job_id"]
            self.job_on_gpu = bool(d.get("on_gpu", True))  # runs before this switch existed were all on the GPU
            self._loading = True
            self.settings = AnalysisSettings.from_dict(d.get("settings", {}))
            for p in self.pages:
                p.load(self.settings)
            self._loading = False
        except (FileNotFoundError, KeyError, json.JSONDecodeError):
            pass

    def on_status(self, st: dict) -> None:
        was = self.start_blocked()
        self.job_status, self.job_seen = st, True
        self.pages[4].show_status(st)
        if self.start_blocked() != was:
            self.refresh()  # Start goes off when a run begins, and on again when it ends
        if st.get("state") in ("done", "stopped_early") and not self.results_dir:
            self.fetch_results()

    def cancel_run(self) -> None:
        if not self.job_id:
            return

        def done(_, err):
            if err:
                QMessageBox.warning(self, "Cancel run", "The run could not be cancelled, so it may still be going. "
                                    f"Try again in a few minutes.\n\nReason: {err}")
            self.poll()
        self.bg(lambda: self.job_computer().cancel(self.job_id), done)

    def fetch_results(self) -> None:
        job = self.job_id
        dest = RESULTS / (Path(self.alignment_path or "run").stem + f" {job}")

        def done(files, err):
            if err:
                return
            self.results_dir = str(dest)
            self.pages[5].show_results(self.results_dir)
            self.show_step(5)
        self.bg(lambda: self.job_computer().fetch_results(job, dest), done)

    def run_citation(self, as_html: bool = False) -> str:
        """Methods and references for the finished run, from the settings it really used."""
        s = self.settings
        used = Path(self.results_dir or "") / "settings.used.json"
        if self.results_dir and used.exists():
            s = AnalysisSettings.from_dict(json.loads(used.read_text()))
            s.burninfrac, s.contype = self.settings.burninfrac, self.settings.contype  # as summarised on this screen
        p = (self.job_status or {}).get("progress") or {}
        make = citation.citation_html if as_html else citation.citation_text
        nex = Path(self.results_dir or "") / "job.nex"
        if self.results_dir and nex.exists():
            beagle = citation.beagle_used(nex.read_text(errors="replace"))
        else:
            beagle = "gpu" if self.job_on_gpu else None
        return make(s, beagle, p.get("generation") or None, p.get("asdsf"))

    def show_citation(self) -> None:
        d = QDialog(self)
        d.setWindowTitle("Citation")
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
        h.addStretch()
        h.addWidget(close)
        v.addLayout(h)
        d.exec_()

    def resummarise(self) -> None:
        if not self.job_id:
            return
        s, job = self.settings, self.job_id
        self.results_dir = None
        self.bg(lambda: self.job_computer().resummarise(job, s), lambda r, e: e and QMessageBox.warning(self, "DILAS", str(e)) or self.fetch_results())

    def open_result(self, what: str) -> None:
        if not self.results_dir:
            return
        p = Path(self.results_dir)
        if what == "tree":
            tre = next(iter(sorted(p.glob("*.con.tre"))), None)
            if tre is None:
                QMessageBox.information(self, "DILAS", "This run has no summary tree (model comparison runs don't make one).")
                return
            self.tree_window = open_tree_file(str(tre), self, self.text_size)  # DILAS's own viewer
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def report_text(self) -> str:
        """The laptop's report: run state, the GPU computer's error and log tail, the app's own log. No sequences."""
        parts = [reports.where()]
        if self.job_id and (self.reachable or not self.job_on_gpu):
            try:
                parts.append(self.job_computer().error_report(self.job_id))
            except Exception as e:  # still send what the laptop knows
                parts.append(f"Couldn't read the run's report from the GPU computer: {e}")
        else:
            parts.append(f"Run state: {self.job_status.get('state', 'no run')}. GPU computer reachable: {self.reachable}.")
        applog = HOME / "app.log"
        if applog.exists():
            parts += ["", "Last lines of the app's log:", *applog.read_text(errors="replace").splitlines()[-60:]]
        return reports.scrub("\n".join(parts))

    def error_report(self) -> None:
        text = self.report_text()
        d = QDialog(self)
        d.setWindowTitle("Error report")
        v = QVBoxLayout(d)
        v.addWidget(label("This is exactly what will be sent: the error, the last lines of the logs and the app "
                          "version. It never contains your sequences. Add a note below if you like.", "help"))
        t = QPlainTextEdit(text, readOnly=True)
        v.addWidget(t)
        note = QPlainTextEdit()
        note.setPlaceholderText("Optional: what were you doing when it went wrong?")
        note.setMaximumHeight(80)
        v.addWidget(note)
        status = label("", "help")
        v.addWidget(status)
        h = QHBoxLayout()
        send = QPushButton("Send")
        send.setToolTip("Send the report to your private reports repository")
        send.setProperty("role", "primary")
        copy = QPushButton("Copy")
        copy.setToolTip("Copy the report instead, to paste into an email or message")
        copy.clicked.connect(lambda: (QApplication.clipboard().setText(text), copy.setText("Copied")))
        cfg = reports.ReportConfig.load()
        if not cfg.ready:
            send.setEnabled(False)
            status.setText("Sending isn't set up on this computer. Copy the report instead, and paste it into an "
                           "email or message.")

        def do_send():
            send.setEnabled(False)
            status.setText("Sending…")
            body = text + ("\n\nNote from the user:\n" + note.toPlainText() if note.toPlainText().strip() else "")

            def done(url, err):
                if err:
                    status.setText(str(err))
                    send.setEnabled(True)
                else:
                    status.setText("Sent. Thank you.")
                    send.setText("Sent")
            self.bg(lambda: reports.file_issue(f"DILAS: error report ({self.job_status.get('state', 'no run')})",
                                               body, ["dr-dila", "laptop"], cfg), done)
        send.clicked.connect(do_send)
        h.addWidget(copy)
        h.addStretch()
        h.addWidget(send)
        v.addLayout(h)
        resize_to_fit(d, 640, 480)
        d.exec_()


def _log_errors() -> None:
    """Keep the app open on an unexpected error, and keep it for the error report."""
    import traceback

    def hook(kind, value, tb):
        HOME.mkdir(parents=True, exist_ok=True)
        text = "".join(traceback.format_exception(kind, value, tb))
        with open(HOME / "app.log", "a") as f:
            f.write(text + "\n")
        QMessageBox.critical(None, "DILAS", f"Something went wrong: {value}\n\nUse Report on the Running screen to share the details.")
    sys.excepthook = hook


TOPBAR_STYLE = f"""
#topbar {{ background: {ACCENT}; border-radius: 8px; }}
#topbar QLabel {{ color: white; }}
#topbar QLabel#logo {{ background: white; border-radius: 8px; padding: 2px; }}
#topbar QPushButton#topbutton {{ background: white; color: {ACCENT}; font-weight: 600; border: none;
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
