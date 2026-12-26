"""The Home screen: every setting on one page, with Start at the foot.

The band at the top holds the three things a run really needs: the method, the sequence file
and the outgroup. Everything else is already set, and sits in columns below. While a run is
going the whole screen is locked and Start becomes "Running", which reopens the run window.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QPushButton, QScrollArea, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..settings import Calibration, Constraint, Partition, SiteModel
from .widgets import (Bound, Columns, Field, FlowLayout, Group, NoWheel, Tick, combo, label, message, no_wheel,
                      set_message)

DNA_ITEMS = [("GTR, estimated base frequencies", "GTR"), ("SYM, equal base frequencies", "SYM"),
             ("HKY, estimated base frequencies", "HKY"), ("K80 (K2P), equal base frequencies", "K80"),
             ("F81, estimated base frequencies", "F81"), ("JC, equal base frequencies", "JC")]
PROT_ITEMS = [("WAG", "wag"), ("JTT (Jones)", "jones"), ("LG", "lg"), ("Dayhoff", "dayhoff"),
              ("mtREV", "mtrev"), ("mtMAM", "mtmam"), ("rtREV", "rtrev"), ("cpREV", "cprev"),
              ("VT", "vt"), ("BLOSUM62", "blosum"), ("Poisson", "poisson"), ("Average over models", "mixed")]
RATE_ITEMS = [("Gamma + invariant sites", "invgamma"), ("Gamma", "gamma"),
              ("Invariant sites only", "propinv"), ("None", "equal")]
CLOCK_ITEMS = [("Strict", "strict"), ("Relaxed, independent gamma rates (IGR)", "igr"),
               ("Relaxed, independent lognormal (ILN)", "iln"), ("Relaxed, autocorrelated (TK02)", "tk02"),
               ("Relaxed, compound Poisson (CPP)", "cpp"), ("Relaxed, white noise (WN)", "wn"),
               ("Average over clock models", "mixed")]
METHODS = [("Bayesian (MrBayes)", "bayesian"), ("Maximum likelihood (IQ-TREE)", "ml")]
BOOTSTRAP = [("Ultrafast", "ultrafast"), ("Standard, slower", "standard"), ("None", "none")]
CHOOSE, NO_OUTGROUP, NO_FILE = "Choose…", "No outgroup", "Open a file first"
UNCHOSEN = ("", CHOOSE, NO_FILE)  # the Outgroup box has not been answered yet
CHOSEN = "Chosen for you"
PER_PART = "Set per part"
BAYES_SUPPORT = ("Support values will be probabilities, from 0 to 1. "
                 "Do not compare them with bootstrap percentages.")
ML_SUPPORT = ("Support values will be bootstrap percentages, from 0 to 100%. "
              "Do not compare them with Bayesian probabilities.")
FILE_TYPES = "Alignments (*.fasta *.fas *.fa *.nex *.nexus *.phy *.phylip);;All files (*)"


def spin(lo: int, hi: int, step: int = 1) -> QSpinBox:
    w = QSpinBox()
    w.setRange(lo, hi)
    w.setSingleStep(step)
    w.setGroupSeparatorShown(True)
    return w


class HomePage(QWidget):
    """Everything about the next run, and the button that starts it."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.binds: list[Bound] = []
        self.msgs: dict[str, QLabel] = {}
        self.only: dict[QWidget, str] = {}  # widget -> the method it belongs to
        self._kept: dict[QWidget, Any] = {}  # a greyed list's own choice, kept while it has no effect
        self.wheel_guard = NoWheel()  # the wheel scrolls the page, it doesn't change the control under it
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

        self.gpu_msg = message("note")
        self.gpu_msg.setWordWrap(True)
        box.addWidget(self.gpu_msg)
        self.gone_msg = message("warning")  # the last run is no longer on its computer
        self.gone_msg.setWordWrap(True)
        box.addWidget(self.gone_msg)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        self.scroll.setWidget(body)
        box.addWidget(self.scroll, 1)
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(10, 10, 10, 10)

        self._band()
        self.hint = label("Most runs only need the sequence file and the outgroup. Everything else is already set.",
                          "help")
        self.support_hint = label(BAYES_SUPPORT, "help")
        hints = QHBoxLayout()
        hints.addWidget(self.hint, 1)
        hints.addWidget(self.support_hint, 1)
        self.body.addLayout(hints)
        self._settings()
        self.body.addStretch(1)
        self._foot(box)
        for b in self.binds:
            for sig in ("toggled", "currentIndexChanged", "valueChanged", "textChanged"):
                if hasattr(b.w, sig):
                    getattr(b.w, sig).connect(lambda *_: self.app.refresh())
                    break

    # ------------------------------------------------------------------ the band
    def _band(self) -> None:
        band = QWidget()
        band.setObjectName("band")
        band.setAttribute(Qt.WA_StyledBackground, True)
        row = QGridLayout(band)
        row.setContentsMargins(12, 6, 12, 8)
        row.setHorizontalSpacing(18)
        self.band_grid = row

        self.method = combo(METHODS)
        self.method.setAccessibleName("Method")
        self.method.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLength)
        self.method.setMinimumContentsLength(10)
        self.binds.append(Bound(self.method, "method"))
        self.method_box = self._stack("Method", self.method, "")

        pick = QWidget()
        h = QHBoxLayout(pick)
        h.setContentsMargins(0, 0, 0, 0)
        self.path = QLineEdit(readOnly=True, placeholderText="No file yet")
        self.path.setAccessibleName("Sequence file")
        self.path.setMinimumWidth(80)
        open_ = QPushButton("Open…")
        open_.setToolTip("Choose your aligned sequences")
        open_.clicked.connect(self.choose_file)
        h.addWidget(self.path, 1)
        h.addWidget(open_)
        self.file_box = self._stack("Sequence file", pick, "FASTA, NEXUS or PHYLIP")

        self.og = QComboBox()
        self.og.setEditable(True)
        self.og.setAccessibleName("Outgroup")
        self.og.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLength)
        self.og.setMinimumContentsLength(8)  # a long sequence name must not widen the band
        b = Bound(self.og, "outgroup", get=lambda s: s.outgroup or "",
                  put=lambda s, v: setattr(s, "outgroup", v or None))
        b.value = lambda: ("" if not self.og_chosen() or self.og.currentText().strip() == NO_OUTGROUP  # type: ignore[method-assign]
                           else self.og.currentText().strip())
        b.set = lambda v: self.og.setCurrentText(v or "")  # type: ignore[method-assign]
        self.binds.append(b)
        self.og.currentTextChanged.connect(lambda *_: self.app.refresh())
        self.og_box = self._stack("Outgroup", self.og, "outgroup")

        self.gpu_slot = QWidget()  # the Connect GPU switch is put here by the main window
        gl = QHBoxLayout(self.gpu_slot)
        gl.setContentsMargins(0, 0, 0, 0)
        self.gpu_box = self._stack("Where it runs", self.gpu_slot, "")
        self._band_rows = 0
        self.fit_band(one_row=True)
        self.body.addWidget(band)

        self.file_msg = message("error")
        self.msgs["alignment"] = self.file_msg
        self.msgs["outgroup"] = self.file_msg
        self.body.addWidget(self.file_msg)

    BAND = property(lambda self: (self.method_box, self.file_box, self.og_box, self.gpu_box))

    def band_fits_one_row(self) -> bool:
        """Do the method, the file, the outgroup and the switch fit across? At a large text size
        they need more room, so this is measured rather than guessed from the window's width."""
        need = sum(b.minimumSizeHint().width() for b in self.BAND) + 18 * (len(self.BAND) - 1)
        return self.width() - self.MARGIN >= need

    def fit_band(self, one_row: bool) -> None:
        """Method, file, outgroup and where it runs side by side; on a narrow window the file goes underneath."""
        want = 1 if one_row else 2
        if want == self._band_rows:
            return
        self._band_rows = want
        g = self.band_grid
        for box in self.BAND:
            g.removeWidget(box)
        if one_row:
            g.addWidget(self.method_box, 0, 0)
            g.addWidget(self.file_box, 0, 1)
            g.addWidget(self.og_box, 0, 2)
            g.addWidget(self.gpu_box, 0, 3)
            for col, weight in ((0, 3), (1, 5), (2, 3), (3, 0)):
                g.setColumnStretch(col, weight)
        else:
            g.addWidget(self.method_box, 0, 0)
            g.addWidget(self.og_box, 0, 1)
            g.addWidget(self.file_box, 1, 0, 1, 4)
            g.addWidget(self.gpu_box, 2, 0, 1, 4)  # a third row, so a narrow window stays narrow
            for col, weight in ((0, 1), (1, 1), (2, 0), (3, 0)):
                g.setColumnStretch(col, weight)
        for box in self.BAND:
            box.setVisible(True)

    def put_controls(self, gpu_switch, *buttons) -> None:
        """The main window hands over the Connect GPU switch and the Commands and About buttons,
        so that the heading holds nothing but the DILAS logo."""
        self.gpu_slot.layout().addWidget(gpu_switch)
        self.extras.removeWidget(self.earlier)  # Results stays the last of them
        for b in buttons:
            self.extras.addWidget(b)
        self.extras.addWidget(self.earlier)

    def _stack(self, title: str, w: QWidget, cmd: str) -> QWidget:
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        head = QHBoxLayout()
        t = label(title, wrap=False)
        t.setStyleSheet("font-weight:700")
        t.setBuddy(w)
        head.addWidget(t)
        small = label(cmd, "cmd", wrap=False)
        head.addWidget(small, 1)
        v.addLayout(head)
        v.addWidget(w)
        if title == "Sequence file":
            self.file_info = small
        if title == "Outgroup":
            self.og_cmd = small
        return box

    # ------------------------------------------------------------------ the settings
    def _settings(self) -> None:
        groups = [self._sequences(), self._dated(), self._saved(), self._gpu(), self._model(),
                  self._support(), self._search(), self._start_point(), self._run()]
        self.columns = Columns(groups)
        self.body.addWidget(self.columns)

    def _field(self, group: Group, title: str, w: QWidget, cmd: str = "", help: str = "",
               field: str | None = None, bind: Bound | None = None, method: str | None = None) -> Field:
        if isinstance(w, (QComboBox, QSpinBox, QDoubleSpinBox)):
            no_wheel(w, self.wheel_guard)
        f = Field(title, w, cmd, help)
        group.add(f)
        if bind is not None:
            self.binds.append(bind)
            field = field or bind.field
        if field:
            self.msgs.setdefault(field, message("error"))
            group.add(self.msgs[field])
        if method:
            self.only[f] = method
        return f

    def _tick(self, group: Group, text: str, cmd: str, field: str, extra: QWidget | None = None,
              method: str | None = None) -> QCheckBox:
        t = Tick(text, cmd, extra)
        group.add(t)
        self.binds.append(Bound(t.box, field))
        if method:
            self.only[t] = method
        return t.box

    def _sequences(self) -> Group:
        g = Group("Sequences")
        self.dtype = combo([("DNA", "dna"), ("Protein (amino acids)", "protein"), ("Morphology", "standard")])
        self._field(g, "Data type", self.dtype, "format datatype", bind=Bound(self.dtype, "data_type"),
                    field="data_type")
        ex = QLineEdit(placeholderText="1-20 1801-1820")
        self._field(g, "Sites to leave out", ex, "exclude", bind=Bound(ex, "exclude_sites"), field="exclude_sites")
        de = QLineEdit(placeholderText="names, with spaces")
        self._field(g, "Sequences to leave out", de, "delete",
                    bind=Bound(de, "delete_taxa", get=lambda s: " ".join(s.delete_taxa),
                               put=lambda s, v: setattr(s, "delete_taxa", v.split())), field="delete_taxa")
        return g

    def _dated(self) -> Group:
        g = Group("Dated tree")
        self.only[g] = "bayesian"  # a dated tree is a MrBayes clock model; IQ-TREE has none here
        self.clock = self._tick(g, "Dated tree (molecular clock)", "prset brlenspr=clock", "clock",
                                method="bayesian")
        self.clock_box = QWidget()
        v = QVBoxLayout(self.clock_box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        inner = Group("")
        inner.v.setContentsMargins(0, 0, 0, 0)
        cm = combo(CLOCK_ITEMS)
        self._field(inner, "Clock type", cm, "prset clockvarpr", bind=Bound(cm, "clock_model"))
        tp = combo([("Uniform", "uniform"), ("Birth-death", "birthdeath")])
        self._field(inner, "Tree prior", tp, "prset brlenspr", bind=Bound(tp, "clock_tree_prior"))
        self.rate_type = combo([("Automatic", "auto"), ("Fixed", "fixed"), ("Normal", "normal"),
                                ("Lognormal", "lognormal"), ("Exponential", "exponential"), ("Gamma", "gamma")])
        self.rate_vals = QLineEdit(placeholderText="0.2, 0.02")
        kind = lambda s: s.clock_rate_prior.split("(")[0]  # noqa: E731
        args = lambda s: s.clock_rate_prior.partition("(")[2].rstrip(")")  # noqa: E731
        example = lambda k: "1.0" if k in ("fixed", "exponential") else "0.01, 0.005"  # noqa: E731

        def type_changed() -> None:
            k = self.rate_type.currentData()
            if k != "auto" and not self.rate_vals.text().strip():
                self.rate_vals.setText(example(k))
        self.rate_type.currentIndexChanged.connect(lambda *_: type_changed())
        self._field(inner, "Clock rate", self.rate_type, "prset clockratepr", field="clock_rate_prior",
                    bind=Bound(self.rate_type, "clock_rate_prior", get=kind,
                               put=lambda s, v: setattr(s, "clock_rate_prior", "auto" if v == "auto" else
                                                        f"{v}({args(s) or example(v).replace(' ', '')})")))
        self.rate_vals_field = self._field(inner, "Clock rate values", self.rate_vals, "",
                                           bind=Bound(self.rate_vals, "clock_rate_prior", get=args,
                                                      put=lambda s, v: kind(s) != "auto" and v.strip() != "" and
                                                      setattr(s, "clock_rate_prior", f"{kind(s)}({v.replace(' ', '')})")))
        self.cals = self._table(["Group or tip", "Age prior"],
                                lambda: Calibration("group1" if self.app.settings.constraints else "", "uniform(60,90)"))
        inner.add(self.cals.box)
        inner.add(label("calibrate, prset nodeagepr", "cmd"))
        self.msgs.setdefault("calibrations", message("error"))
        inner.add(self.msgs["calibrations"])
        v.addWidget(inner)
        g.add(self.clock_box)
        self.clock.toggled.connect(lambda on: (self.clock_box.setVisible(on), self.app.refresh()))
        return g

    def _saved(self) -> Group:
        g = Group("Saved settings")
        self.preset = QComboBox()
        self.preset.activated.connect(lambda _: self.app.load_preset(self.preset.currentData()))
        self._field(g, "Load", self.preset, "")
        save = QWidget()
        h = QHBoxLayout(save)
        h.setContentsMargins(0, 0, 0, 0)
        self.pname = QLineEdit(placeholderText="Name")
        b = QPushButton("Save")
        b.setProperty("role", "small")
        b.setToolTip("Save these settings to use again")
        b.clicked.connect(lambda: self.app.save_preset(self.pname.text()))
        h.addWidget(self.pname, 1)
        h.addWidget(b)
        self._field(g, "Save as", save, "")
        self.saved_msg = label("", "help")
        g.add(self.saved_msg)
        return g

    def _gpu(self) -> Group:
        g = Group("GPU, used when connected")
        self.only[g] = "bayesian"
        pr = combo([("Single (faster)", "single"), ("Double", "double")])
        self.precision = self._field(g, "Precision", pr, "beagleprecision", bind=Bound(pr, "beagle_precision"))
        sc = combo([("Dynamic (faster)", "dynamic"), ("Always", "always")])
        self.rescaling = self._field(g, "Rescaling", sc, "beaglescaling", bind=Bound(sc, "beagle_scaling"))
        return g

    def _model(self) -> Group:
        g = Group("Model")
        self.model = QComboBox()
        self.model.setAccessibleName("Model")
        self.model_field = self._field(g, "Model", self.model, "ModelFinder", field="model",
                                       bind=Bound(self.model, "model", get=self._model_value, put=self._set_model))
        self.rates = combo(RATE_ITEMS)
        self.rates_field = self._field(g, "Rates across sites", self.rates, "lset rates",
                                       bind=Bound(self.rates, "model", get=lambda s: s.model.rates,
                                                  put=lambda s, v: v in dict(RATE_ITEMS).values() and
                                                  setattr(s.model, "rates", v)))
        self.ngam = QComboBox()
        self.ngam.setAccessibleName("Gamma categories")
        for n in range(2, 20):
            self.ngam.addItem(str(n), n)
        self.ngam_field = self._field(g, "Gamma categories", self.ngam, "lset ngammacat",
                                      bind=Bound(self.ngam, "model", get=lambda s: s.model.ngammacat,
                                                 put=lambda s, v: isinstance(v, int) and
                                                 setattr(s.model, "ngammacat", v)))
        self.parts_on = self._tick(g, "Separate model for each gene or codon position",
                                   "charset, partition, unlink", "partitions_on")
        self.parts_cmd = self.parts_on.parent().findChildren(QLabel)[-1]
        self.binds.pop()  # partitions are stored by hand, from the table
        self.parts_box = QWidget()
        v = QVBoxLayout(self.parts_box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.parts = self._table(["Name", "Sites", "Model", "Rates"],
                                 lambda: Partition(f"part{self.parts.table.rowCount() + 1}", ""))
        v.addWidget(self.parts.box)
        v.addWidget(label("Sites use charset syntax: 1-660\\3 is every third site from 1 (first codon positions).",
                          "help"))
        self.part_rates = QCheckBox("Each part has its own overall rate")
        self.binds.append(Bound(self.part_rates, "partition_rates_vary"))
        v.addWidget(self.part_rates)
        v.addWidget(label("prset ratepr=variable", "cmd"))
        self.msgs.setdefault("partitions", message("error"))
        v.addWidget(self.msgs["partitions"])
        g.add(self.parts_box)
        self.parts_on.toggled.connect(self._parts_toggled)
        brl = combo([("Exponential, mean 0.1", "unconstrained:exp(10.0)"),
                     ("Gamma-Dirichlet", "unconstrained:gammadir(1,0.1,1,1)")])
        self._field(g, "Branch-length prior", brl, "prset brlenspr", bind=Bound(brl, "brlens_prior"),
                    method="bayesian")
        cons = QLineEdit(placeholderText="names, with spaces")
        self.cons_field = self._field(g, "Keep as one group", cons, "prset topologypr",
                    bind=Bound(cons, "constraints",
                               get=lambda s: " ".join(s.constraints[0].taxa) if s.constraints else "",
                               put=lambda s, v: setattr(s, "constraints",
                                                        [Constraint("group1", v.split())] if v.split() else [])),
                    field="constraints")
        self._tick(g, "Estimate the marginal likelihood", "ss, sumss", "stepping_stone", method="bayesian")
        self.msgs.setdefault("use_modelfinder", message("note"))
        g.add(self.msgs["use_modelfinder"])
        return g

    def _support(self) -> Group:
        g = Group("Support values")
        self.only[g] = "ml"
        self.bootstrap = combo(BOOTSTRAP)
        self._field(g, "Bootstrap", self.bootstrap, "-B / -b", bind=Bound(self.bootstrap, "ml_bootstrap"))
        self.reps = spin(100, 1_000_000, 100)
        self.reps_field = self._field(g, "Replicates", self.reps, "", bind=Bound(self.reps, "ml_replicates"))
        self._tick(g, "Also test each branch (SH-aLRT)", "--alrt 1000", "ml_alrt")
        return g

    def _search(self) -> Group:
        g = Group("Tree search")
        self.only[g] = "ml"
        runs = spin(1, 100)
        self._field(g, "Independent searches", runs, "--runs", bind=Bound(runs, "ml_runs"))
        nstop = spin(10, 10_000, 10)
        self._field(g, "Stop after rounds with no gain", nstop, "--nstop", bind=Bound(nstop, "ml_nstop"))
        return g

    def _start_point(self) -> Group:
        g = Group("Starting point")
        self.seed = QLineEdit(placeholderText="random")
        self._field(g, "Random seed", self.seed, "set seed",
                    bind=Bound(self.seed, "seed", get=lambda s: "" if s.seed is None else str(s.seed),
                               put=lambda s, v: setattr(s, "seed", int(v) if v.strip().isdigit() else None)))
        self.start_combo = combo([("Random", "random"), ("A tree I provide", "user")])
        self.start_field = self._field(g, "Starting tree", self.start_combo, "startvals",
                                       bind=Bound(self.start_combo, "start_tree"))
        self.tree_box = QWidget()
        v = QVBoxLayout(self.tree_box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        pick = QWidget()
        h = QHBoxLayout(pick)
        h.setContentsMargins(0, 0, 0, 0)
        self.tree_path = QLineEdit(readOnly=True, placeholderText="None")
        br = QPushButton("Browse…")
        br.setProperty("role", "small")
        br.setToolTip("Choose a start tree file (Newick)")
        br.clicked.connect(self._choose_tree)
        h.addWidget(self.tree_path, 1)
        h.addWidget(br)
        f = Field("Tree file", pick, "Newick")
        v.addWidget(f)
        self.msgs.setdefault("start_tree", message("error"))
        v.addWidget(self.msgs["start_tree"])
        self.nperts = spin(0, 1000)
        self.nperts_field = Field("Random changes", self.nperts, "nperts")
        self.binds.append(Bound(self.nperts, "nperts"))
        self.only[self.nperts_field] = "bayesian"
        v.addWidget(self.nperts_field)
        g.add(self.tree_box)
        self.start_combo.currentIndexChanged.connect(lambda *_: self.app.refresh())
        return g

    def _run(self) -> Group:
        g = Group("Run")
        self.only[g] = "bayesian"
        self.len = combo([("Standard: 1,000,000 steps", 1_000_000), ("Quick test: 100,000 steps", 100_000),
                          ("Custom", "c")])
        self.len.setAccessibleName("Run length")
        self._field(g, "Run length", self.len, "mcmc ngen", field="ngen")
        self.ngen = spin(1, 2_000_000_000, 100_000)
        self.ngen.setAccessibleName("Run length in steps")
        self.ngen_field = Field("Custom length", self.ngen, "mcmc ngen, in steps")
        self.binds.append(Bound(self.ngen, "ngen"))
        g.add(self.ngen_field)
        self.len.currentIndexChanged.connect(self._length_changed)
        self.sv = combo([("0.01", 0.01), ("0.05", 0.05)])
        self.sv.setAccessibleName("Agreement target")
        self.stop = self._tick(g, "Stop early when the runs agree, below", "stoprule, stopval", "stoprule",
                               extra=self.sv)
        self.binds.append(Bound(self.sv, "stopval"))
        self.msgs.setdefault("stoprule", message("error"))
        g.add(self.msgs["stoprule"])
        for title, field, lo, hi, cmd in (("Independent runs", "nruns", 1, 8, "nruns"),
                                          ("Chains per run", "nchains", 1, 16, "nchains")):
            w = spin(lo, hi)
            self._field(g, title, w, cmd, bind=Bound(w, field), field=field)
        temp = QDoubleSpinBox()
        temp.setRange(0.0, 5.0)
        temp.setSingleStep(0.05)
        temp.setDecimals(3)
        self._field(g, "Chain heating", temp, "temp", bind=Bound(temp, "temp"), field="temp")
        sf = combo([("1,000 steps", 1000), ("500 steps", 500), ("5,000 steps", 5000)])
        self._field(g, "Save a tree every", sf, "samplefreq", bind=Bound(sf, "samplefreq"))
        for title, field, cmd in (("Print every", "printfreq", "printfreq"),
                                  ("Check agreement every", "diagnfreq", "diagnfreq"),
                                  ("Save checkpoint every", "checkfreq", "checkfreq")):
            w = spin(1, 10 ** 8, 1000)
            self._field(g, title, w, cmd, bind=Bound(w, field), field=field)
        return g

    # ------------------------------------------------------------------ the foot
    def _foot(self, box: QVBoxLayout) -> None:
        foot = QWidget()
        foot.setObjectName("foot")
        foot.setAttribute(Qt.WA_StyledBackground, True)
        h = QHBoxLayout(foot)
        h.setContentsMargins(14, 8, 14, 8)
        h.setSpacing(12)
        self.start = QPushButton("▶  Start")
        self.start.setProperty("role", "primary")
        self.start.clicked.connect(self.app.start_run)
        h.addWidget(self.start)
        self.running = QPushButton("Running")
        self.running.setProperty("role", "primary")
        self.running.setToolTip("Show the run")
        self.running.clicked.connect(self.app.show_run_window)
        self.running.hide()
        h.addWidget(self.running)
        self.leave = QPushButton("New run")  # only while DILAS can't check the run it is following
        self.leave.setToolTip("Leave this run and set up a new one. The run is not stopped.")
        self.leave.clicked.connect(self.app.leave_run)
        self.leave.hide()
        h.addWidget(self.leave)
        self.ready = label("", "ok", wrap=False)
        h.addWidget(self.ready)
        self.where = label("", "help")  # wraps, so a long sentence can never push the foot wider
        h.addWidget(self.where, 1)
        right = QWidget()  # Commands, About and Results: they go onto a second line in a narrow window
        self.extras = FlowLayout(gap=8)
        self.extras.setContentsMargins(0, 0, 0, 0)
        right.setLayout(self.extras)
        self.earlier = QPushButton("Results")
        self.earlier.setToolTip("Opens the list of your earlier runs")
        self.earlier.clicked.connect(self.app.show_earlier_runs)
        self.extras.addWidget(self.earlier)
        h.addWidget(right)
        box.addWidget(foot)

    # ------------------------------------------------------------------ bits and pieces
    def _table(self, headers: list[str], make):
        """A small table with Add and Remove under it."""
        holder = QWidget()
        v = QVBoxLayout(holder)
        v.setContentsMargins(0, 0, 0, 0)
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        t.setMinimumHeight(110)
        t.itemChanged.connect(lambda *_: self.app.refresh())
        v.addWidget(t)
        h = QHBoxLayout()
        add, rem = QPushButton("Add"), QPushButton("Remove")
        add.setProperty("role", "small")
        rem.setProperty("role", "small")
        add.setToolTip(f"Add a row to {headers[0].lower()}")
        rem.setToolTip("Remove the row you chose")
        v.addLayout(h)
        h.addWidget(add)
        h.addWidget(rem)
        h.addStretch()

        class Table:
            pass
        out = Table()
        out.box, out.table = holder, t  # type: ignore[attr-defined]
        add.clicked.connect(lambda: (self._add_row(out, make()), self.app.refresh()))
        rem.clicked.connect(lambda: (t.removeRow(t.currentRow()), self.app.refresh()))
        return out

    def _add_row(self, table, item: Any) -> None:
        t = table.table
        t.blockSignals(True)
        r = t.rowCount()
        t.insertRow(r)
        if isinstance(item, Calibration):
            t.setItem(r, 0, QTableWidgetItem(item.target))
            t.setItem(r, 1, QTableWidgetItem(item.prior))
        else:
            prot = self.app.settings.data_type == "protein"
            t.setItem(r, 0, QTableWidgetItem(item.name))
            t.setItem(r, 1, QTableWidgetItem(item.sites))
            m = combo([(x.split(",")[0], d) for x, d in (PROT_ITEMS if prot else DNA_ITEMS)])
            m.setCurrentIndex(max(0, m.findData(item.model.protein_model if prot else item.model.dna_model)))
            rt = combo(RATE_ITEMS)
            rt.setCurrentIndex(max(0, rt.findData(item.model.rates)))
            for c in (m, rt):
                c.currentIndexChanged.connect(lambda *_: self.app.refresh())
            t.setCellWidget(r, 2, m)
            t.setCellWidget(r, 3, rt)
        t.blockSignals(False)

    def _parts_toggled(self, on: bool) -> None:
        self.parts_box.setVisible(on)
        if on and not self.parts.table.rowCount():
            # Start from the whole alignment, so the first row is usable rather than an empty one
            # with a red error under it. She then edits the sites or adds more parts.
            whole = f"1-{self.app.alignment.nchar}" if self.app.alignment else ""
            self._add_row(self.parts, Partition("part1", whole))
        self.app.refresh()

    def _length_changed(self) -> None:
        d = self.len.currentData()
        if d != "c":
            self.ngen.setValue(d)
        self.app.refresh()

    def _choose_tree(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Choose a start tree", "",
                                           "Trees (*.nwk *.tre *.tree *.treefile);;All files (*)")
        if f:
            self.app.set_start_tree(f)
            self.tree_path.setText(f)

    def choose_file(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Choose aligned sequences", "", FILE_TYPES)
        if f:
            self.app.set_alignment(f)

    # ------------------------------------------------------------------ the model list
    def _model_items(self) -> list[tuple[str, Any]]:
        prot = self.app.settings.data_type == "protein"
        return [("Choose the best model for me", "auto")] + (PROT_ITEMS if prot else DNA_ITEMS)

    def _model_value(self, s) -> Any:
        if s.use_modelfinder and not s.partitions:
            return "auto"
        return s.model.protein_model if s.data_type == "protein" else s.model.dna_model

    def _set_model(self, s, v: Any) -> None:
        s.use_modelfinder = v == "auto"
        if v and v != "auto":
            if s.data_type == "protein":
                s.model.protein_model = v
            else:
                s.model.dna_model = v

    def _fill_models(self) -> None:
        items = self._model_items()
        if [self.model.itemData(i) for i in range(self.model.count())] == [d for _, d in items]:
            return
        keep = self.model.currentData()
        self.model.blockSignals(True)
        self.model.clear()
        for text, data in items:
            self.model.addItem(text, data)
        i = self.model.findData(keep)
        self.model.setCurrentIndex(i if i >= 0 else 0)
        self.model.blockSignals(False)

    # ------------------------------------------------------------------ state
    def load(self, s) -> None:
        self._fill_models()
        for b in self.binds:
            b.load(s)
        self.parts.table.setRowCount(0)
        for p in s.partitions:
            self._add_row(self.parts, p)
        self.parts_on.setChecked(bool(s.partitions))
        self.parts_box.setVisible(bool(s.partitions))
        self.cals.table.setRowCount(0)
        for c in s.calibrations:
            self._add_row(self.cals, c)
        self.clock_box.setVisible(s.clock)
        i = self.len.findData(s.ngen)
        self.len.setCurrentIndex(i if i >= 0 else 2)
        self.ngen.setValue(s.ngen)

    def store(self, s) -> None:
        for b in self.binds:
            b.store(s)
        parts = []
        if self.parts_on.isChecked():
            t = self.parts.table
            prot = s.data_type == "protein"
            for r in range(t.rowCount()):
                if not t.cellWidget(r, 3):
                    continue
                name = (t.item(r, 0).text() if t.item(r, 0) else "").strip() or f"part{r + 1}"
                sites = t.item(r, 1).text() if t.item(r, 1) else ""
                m = SiteModel(rates=t.cellWidget(r, 3).currentData(), ngammacat=s.model.ngammacat)
                if prot:
                    m.protein_model = t.cellWidget(r, 2).currentData()
                else:
                    m.dna_model = t.cellWidget(r, 2).currentData()
                parts.append(Partition(name, sites, m))
        s.partitions = parts
        if parts:
            s.use_modelfinder = False
        t = self.cals.table
        s.calibrations = [Calibration(t.item(r, 0).text().strip(), t.item(r, 1).text().strip())
                          for r in range(t.rowCount()) if t.item(r, 0) and t.item(r, 1)]

    def show_alignment(self, path: str, aln, error: str | None) -> None:
        self.path.setText(Path(path).name if path else "")  # the name alone: the band stays narrow
        self.path.setToolTip(path)
        self.og.blockSignals(True)
        if error or aln is None:
            self.file_info.setText("FASTA, NEXUS or PHYLIP")
            self.og.clear()
            self.og.addItem(NO_FILE)
        else:
            self.file_info.setText(f"{len(aln.names):,} seqs, {aln.nchar:,} sites")
            names = [aln.renamed.get(x, x) for x in aln.names]
            cur = self.og.currentText()
            self.og.clear()
            self.og.addItems([CHOOSE, NO_OUTGROUP] + names)
            self.og.setCurrentText(cur if cur in names or cur == NO_OUTGROUP else CHOOSE)
        self.og.blockSignals(False)

    def og_chosen(self) -> bool:
        """True once she has picked something in the Outgroup box, "No outgroup" included."""
        return self.og.currentText().strip() not in UNCHOSEN

    def set_presets(self, names: list[str]) -> None:
        self.preset.blockSignals(True)
        self.preset.clear()
        self.preset.addItem("None, use defaults", None)
        for n in names:
            self.preset.addItem(n, n)
        self.preset.blockSignals(False)

    def show_issues(self, issues: list) -> None:
        for m in dict.fromkeys(self.msgs.values()):  # one label can carry two fields (file and outgroup)
            fields = [f for f, w in self.msgs.items() if w is m]
            mine = [i for i in issues if i.field in fields
                    and not (i.field == "alignment" and not self.app.alignment_path)]
            worst = next((i for i in mine if i.level == "error"), None) or (mine[0] if mine else None)
            set_message(m, "") if worst is None else set_message(m, worst.message, worst.level)

    def go_to(self, field: str) -> None:
        w = self.msgs.get(field)
        if w is not None:
            self.scroll.ensureWidgetVisible(w)

    # ------------------------------------------------------------------ what is shown now
    def refresh(self) -> None:
        s = self.app.settings
        ml = s.method == "ml"
        self._fill_models()
        for w, method in self.only.items():
            show = method == ("ml" if ml else "bayesian")
            w.setProperty("gone", not show)
            w.setVisible(show)
        self.columns.relayout()
        self.support_hint.setText(ML_SUPPORT if ml else BAYES_SUPPORT)
        self.og_cmd.setText("-o" if ml else "outgroup")
        has_file = bool(self.app.alignment)
        self.og.setEnabled(has_file)
        auto = s.use_modelfinder and not s.partitions
        parts = bool(s.partitions)
        self.model_field.set_enabled(not parts)
        self.model_field.cmd.setText(("-m MFP" if ml else "ModelFinder") if auto else
                                     "-m" if ml else "prset aamodelpr" if s.data_type == "protein" else "lset nst")
        self.rates_field.cmd.setText("-m, the +I +G part" if ml else "lset rates")
        self.ngam_field.cmd.setText("-m, the +G number" if ml else "lset ngammacat")
        self.cons_field.cmd.setText("-g, a constraint tree" if ml else "prset topologypr")
        self.start_field.cmd.setText("-t" if ml else "startvals")
        self.parts_cmd.setText("-p, a partition file" if ml else "charset, partition, unlink")
        for f, w in ((self.rates_field, self.rates), (self.ngam_field, self.ngam)):
            off = auto or parts
            f.set_enabled(not off)
            self._placeholder(w, PER_PART if parts else CHOSEN, off)
        gpu_on = self.app.use_gpu
        for f in (self.precision, self.rescaling):
            f.set_enabled(gpu_on and not ml)
        self.rate_vals_field.set_enabled(self.rate_type.currentData() != "auto")
        self.ngen_field.setVisible(self.len.currentData() == "c")
        self.sv.setEnabled(self.stop.isChecked())
        self.tree_box.setVisible(self.start_combo.currentData() == "user")
        self.reps_field.set_enabled(s.ml_bootstrap != "none")
        self.nperts_field.setVisible(not ml and self.start_combo.currentData() == "user")

    def _placeholder(self, w: QComboBox, text: str, on: bool) -> None:
        """Show "Chosen for you" in a list that has no effect, instead of taking it away."""
        if not isinstance(w, QComboBox):
            return
        spare = w.findData("__spare__")
        if on:
            if spare < 0:
                w.blockSignals(True)
                self._kept[w] = w.currentData()  # her own choice, put back when the list matters again
                w.addItem(text, "__spare__")
                w.setCurrentIndex(w.count() - 1)
                w.blockSignals(False)
            else:
                w.setItemText(spare, text)
                w.setCurrentIndex(spare)
        elif spare >= 0:
            w.blockSignals(True)
            w.removeItem(spare)
            back = w.findData(self._kept.pop(w, None))
            w.setCurrentIndex(max(back, 0))
            w.blockSignals(False)

    ROOMY = 900  # below this the foot drops its help sentences, so the buttons stay on one line

    MARGIN = 60  # the card's edges and the scroll bar, between the window and the columns

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit_foot()
        # From the whole screen's width, not the columns' own: the columns can only shrink once
        # they have been shared out again, so waiting for their resize would hold the window wide.
        self.columns.set_columns(self.columns.columns_for(self.width() - self.MARGIN))
        self.fit_band(one_row=self.band_fits_one_row())

    def _fit_foot(self) -> None:
        roomy = self.width() >= self.ROOMY
        self.where.setVisible(roomy)

    def lock(self, locked: bool, running: bool) -> None:
        """While a run is going the settings are read-only and Start becomes Running."""
        self.scroll.setEnabled(not locked)
        self.start.setVisible(not running)
        self.running.setVisible(running)
        self.earlier.setVisible(not running)
        self._fit_foot()
        self.hint.setText("Locked while the run is going." if locked else
                          "Most runs only need the sequence file and the outgroup. Everything else is already set.")
