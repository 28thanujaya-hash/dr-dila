"""The six DILAS screens: Data, Model, Run settings, Review, Running, Results.

Each setting shows the MrBayes or BEAGLE command it controls, in small blue
text, as in the mockup (mockup/index.html).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QRadioButton, QScrollArea, QSlider, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import settings as S
from ..settings import Calibration, Constraint, Partition, SiteModel
from .widgets import Bound, Collapsible, combo, label, message, set_message

if TYPE_CHECKING:
    from .main import MainWindow

DNA_ITEMS = [("GTR, estimated base frequencies", "GTR"), ("SYM, equal base frequencies", "SYM"),
             ("HKY, estimated base frequencies", "HKY"), ("K80 (K2P), equal base frequencies", "K80"),
             ("F81, estimated base frequencies", "F81"), ("JC, equal base frequencies", "JC")]
PROT_ITEMS = [("WAG", "wag"), ("JTT (Jones)", "jones"), ("LG", "lg"), ("Dayhoff", "dayhoff"),
              ("mtREV", "mtrev"), ("mtMAM", "mtmam"), ("rtREV", "rtrev"), ("cpREV", "cprev"),
              ("VT", "vt"), ("BLOSUM62", "blosum"), ("Poisson", "poisson"), ("Average over models", "mixed")]
RATE_ITEMS = [("Gamma + invariant sites", "invgamma"), ("Gamma", "gamma"),
              ("Invariant sites only", "propinv"), ("None", "equal")]
CODE_ITEMS = [("Standard (universal)", "universal"), ("Vertebrate mitochondrial", "vertmt"),
              ("Invertebrate mitochondrial", "invermt"), ("Other metazoan mitochondrial", "metmt"),
              ("Yeast", "yeast"), ("Mycoplasma", "mycoplasma"), ("Ciliate", "ciliate"),
              ("Echinoderm", "echinoderm"), ("Euplotid", "euplotid")]
CLOCK_ITEMS = [("Strict", "strict"), ("Relaxed, independent gamma rates (IGR)", "igr"),
               ("Relaxed, independent lognormal (ILN)", "iln"), ("Relaxed, autocorrelated (TK02)", "tk02"),
               ("Relaxed, compound Poisson (CPP)", "cpp"), ("Relaxed, white noise (WN)", "wn"),
               ("Average over clock models", "mixed")]


def spin(lo: int, hi: int, step: int = 1) -> QSpinBox:
    w = QSpinBox()
    w.setRange(lo, hi)
    w.setSingleStep(step)
    w.setGroupSeparatorShown(True)
    return w


class Page(QWidget):
    title = ""
    lead = ""
    step = 0

    def __init__(self, app: "MainWindow"):
        super().__init__()
        self.app = app
        self.binds: list[Bound] = []
        self.msgs: dict[str, QLabel] = {}  # settings field -> inline message
        self.focus: dict[str, QWidget] = {}  # settings field -> widget for "Go to setting"
        self.groups: list[tuple[Collapsible, list[Bound]]] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(18, 12, 18, 18)
        self.lay.addWidget(label(f"Step {self.step} of 6", "help"))
        self.lay.addWidget(label(self.title, "title"))
        self.lay.addWidget(label(self.lead, "lead"))
        self.cur = self.lay  # where row() adds; Advanced groups switch it

    # ---- layout helpers ----
    def h3(self, text: str) -> QLabel:
        w = label(text, "h3")
        self.cur.addWidget(w)
        return w

    def row(self, title: str | None, w: QWidget, *, help: str = "", cmd: str = "", field: str | None = None,
            bind: Bound | None = None) -> QWidget:
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 4, 0, 4)
        if title:
            t = label(title)
            t.setStyleSheet("font-weight:600")
            t.setBuddy(w)
            v.addWidget(t)
        v.addWidget(w)
        if help:
            v.addWidget(label(help, "help"))
        if cmd:
            v.addWidget(label(cmd, "cmd"))
        if bind:
            self.binds.append(bind)
            if bind.marker:
                v.addWidget(bind.marker)
            field = field or bind.field
        if field:
            m = message("error")
            v.addWidget(m)
            self.msgs.setdefault(field, m)
            self.focus.setdefault(field, w)
        self.cur.addWidget(box)
        return box

    def bind(self, w: QWidget, field: str, **kw: Any) -> Bound:
        b = Bound(w, field, changed=self.app.refresh, **kw)
        return b

    def advanced(self, title: str) -> Collapsible:
        c = Collapsible(title)
        self.lay.addWidget(c)
        self.groups.append((c, []))
        self.cur = c.inner
        return c

    def end_advanced(self) -> None:
        self.cur = self.lay

    def finish(self) -> None:
        self.lay.addStretch()
        for c, lst in self.groups:
            lst.extend(b for b in self.binds if b.default is not None and _inside(b.w, c))
        for b in self.binds:
            for sig in ("toggled", "currentIndexChanged", "valueChanged", "textChanged"):
                if hasattr(b.w, sig):
                    getattr(b.w, sig).connect(lambda *_: self.app.refresh())
                    break

    # ---- state ----
    def load(self, s: S.AnalysisSettings) -> None:
        for b in self.binds:
            b.load(s)

    def store(self, s: S.AnalysisSettings) -> None:
        for b in self.binds:
            b.store(s)

    def refresh(self) -> None:
        for b in self.binds:
            b.refresh_marker()
        for c, lst in self.groups:
            c.set_changed(sum(b.is_changed() for b in lst))

    def show_issues(self, issues: list) -> None:
        for f, m in self.msgs.items():
            mine = [i for i in issues if i.field == f and i.step == self.step and i.level != "note"]
            if mine:
                set_message(m, mine[0].message, mine[0].level)
            else:
                set_message(m, "")

    def go_to(self, field: str) -> None:
        w = self.focus.get(field)
        if not w:
            return
        for c, _ in self.groups:
            if _inside(w, c):
                c.set_open(True)
        w.setFocus()


def _inside(w: QWidget, parent: QWidget) -> bool:
    p = w
    while p is not None:
        if p is parent:
            return True
        p = p.parentWidget()
    return False


# ---------------------------------------------------------------- 1. Data
class DataPage(Page):
    title, lead, step = "Load your data", "Choose the aligned sequences and the outgroup.", 1

    def __init__(self, app):
        super().__init__(app)
        self.preset = QComboBox()
        self.preset.activated.connect(lambda _: self.app.load_preset(self.preset.currentData()))
        self.row("Start from saved settings", self.preset, help="Saved on the Review step. Loading one fills in steps 2 and 3.")
        self.h3("Sequences")
        pick = QWidget()
        h = QHBoxLayout(pick)
        h.setContentsMargins(0, 0, 0, 0)
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setPlaceholderText("No file chosen")
        b = QPushButton("Open…")
        b.setToolTip("Choose your alignment file")
        b.clicked.connect(self.choose)
        h.addWidget(self.path)
        h.addWidget(b)
        self.info = message("note")
        box = self.row("Sequence file (FASTA or NEXUS, already aligned)", pick, field="alignment")
        box.layout().insertWidget(2, self.info)
        self.dtype = combo([("DNA", "dna"), ("Protein (amino acids)", "protein"), ("Morphology", "standard")])
        self.row("Data type", self.dtype, help="Detected from the file. Change it only if detection is wrong.",
                 cmd="MrBayes: format datatype=dna / protein / standard", bind=self.bind(self.dtype, "data_type"))
        self.code = combo(CODE_ITEMS)
        self.row("Genetic code", self.code, help="Used for protein-coding genes.", cmd="MrBayes: lset code",
                 bind=self.bind(self.code, "genetic_code"))
        self.h3("Rooting")
        self.og = QComboBox()
        self.og.setEditable(True)
        self.row("Outgroup", self.og, help="The tree is drawn rooted on this sequence.", cmd="MrBayes: outgroup",
                 bind=Bound(self.og, "outgroup", get=lambda s: s.outgroup or "",
                            put=lambda s, v: setattr(s, "outgroup", v or None)))
        self.og_bind = self.binds[-1]
        self.og_bind.value = lambda: self.og.currentText().strip()  # type: ignore[method-assign]
        self.og_bind.set = lambda v: self.og.setCurrentText(v or "")  # type: ignore[method-assign]
        self.advanced("Advanced: leave out data")
        ex = QLineEdit(placeholderText="for example 1-20 1801-1820")
        self.row("Sites to leave out", ex, cmd="MrBayes: exclude, include", bind=self.bind(ex, "exclude_sites", default=""))
        de = QLineEdit(placeholderText="names separated by spaces")
        self.row("Sequences to leave out", de, cmd="MrBayes: delete, restore",
                 bind=self.bind(de, "delete_taxa", default="", get=lambda s: " ".join(s.delete_taxa),
                                put=lambda s, v: setattr(s, "delete_taxa", v.split())))
        self.end_advanced()
        self.finish()

    def choose(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Choose aligned sequences", "", "Alignments (*.fasta *.fas *.fa *.nex *.nexus);;All files (*)")
        if f:
            self.app.set_alignment(f)

    def show_alignment(self, path: str, aln, error: str | None) -> None:
        self.path.setText(path)
        if error:
            set_message(self.info, "")  # the reason is shown once, under the file box
            return
        n = len(aln.names)
        set_message(self.info, f"✓ {n:,} sequences · {aln.nchar:,} sites · aligned", "note")
        names = [aln.renamed.get(x, x) for x in aln.names]
        cur = self.og.currentText()
        self.og.clear()
        self.og.addItems(names)
        self.og.setCurrentText(cur if cur in names else names[-1])

    def set_presets(self, names: list[str]) -> None:
        self.preset.clear()
        self.preset.addItem("None, use defaults", None)
        for n in names:
            self.preset.addItem(n, n)


# ---------------------------------------------------------------- 2. Model
class ModelPage(Page):
    title, lead, step = "Choose the model", "How the sequences are assumed to change over time.", 2

    def __init__(self, app):
        super().__init__(app)
        self.h3("Substitution model")
        self.mf = QRadioButton("Choose the best model for me")
        self.own = QRadioButton("Set it myself")
        rb = QWidget()
        v = QVBoxLayout(rb)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.mf)
        v.addWidget(self.own)
        b = self.bind(self.mf, "use_modelfinder")
        self.row(None, rb, bind=b)
        self.mf.toggled.connect(lambda *_: self.app.refresh())
        self.cur.addWidget(label("Choose the best model: IQ-TREE ModelFinder, -m MF -mset mrbayes", "cmd"))
        self.dna = combo(DNA_ITEMS)
        self.dna_box = self.row("Substitution model", self.dna, cmd="MrBayes: lset nst + prset statefreqpr", field="model",
                                bind=self.bind(self.dna, "model", get=lambda s: s.model.dna_model if s.model.dna_model != "MIXED" else "GTR",
                                               put=lambda s, v: setattr(s.model, "dna_model", v)))
        self.prot = combo(PROT_ITEMS)
        self.prot_box = self.row("Protein model", self.prot, cmd="MrBayes: prset aamodelpr",
                                 bind=self.bind(self.prot, "model", get=lambda s: s.model.protein_model,
                                                put=lambda s, v: setattr(s.model, "protein_model", v)))
        self.rates = combo(RATE_ITEMS)
        self.row("Rate variation across sites", self.rates, help="Lets some sites change faster than others.",
                 cmd="MrBayes: lset rates", bind=self.bind(self.rates, "model", get=lambda s: s.model.rates,
                                                          put=lambda s, v: setattr(s.model, "rates", v)))
        self.h3("Partitions")
        self.parts_on = QCheckBox("Separate model for each gene or codon position")
        self.row(None, self.parts_on, cmd="MrBayes: charset, partition, set partition, unlink", field="partitions")
        self.parts = QTableWidget(0, 4)
        self.parts.setHorizontalHeaderLabels(["Name", "Sites", "Model", "Rates"])
        self.parts.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.parts.setMinimumHeight(140)
        pb = QWidget()
        pv = QVBoxLayout(pb)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.addWidget(self.parts)
        bh = QHBoxLayout()
        add, rem = QPushButton("Add"), QPushButton("Remove")
        add.setToolTip("Add a partition")
        rem.setToolTip("Remove the selected partition")
        add.clicked.connect(lambda: (self._add_part(Partition(f"part{self.parts.rowCount() + 1}", "")), self.app.refresh()))
        rem.clicked.connect(lambda: (self.parts.removeRow(self.parts.currentRow()), self.app.refresh()))
        bh.addWidget(add)
        bh.addWidget(rem)
        bh.addStretch()
        pv.addLayout(bh)
        self.rv = QCheckBox("Let each partition evolve at its own overall rate")
        pv.addWidget(self.rv)
        pv.addWidget(label("Sites use charset syntax, for example 1-1540\\3 for every third site. "
                           "Choosing the best model automatically isn't available with partitions: choose each partition's model here.", "help"))
        pv.addWidget(label("MrBayes: lset applyto=(n), prset applyto=(n), unlink, prset ratepr=variable", "cmd"))
        self.parts_box = pb
        self.cur.addWidget(pb)
        self.binds.append(Bound(self.rv, "partition_rates_vary"))
        self.parts.itemChanged.connect(lambda *_: self.app.refresh())
        self.parts_on.toggled.connect(lambda on: (self.parts_box.setVisible(on), on and not self.parts.rowCount() and self._add_part(Partition("part1", "")), self.app.refresh()))

        self.advanced("Advanced: priors and constraints")
        self.mixed = QCheckBox("Average over all substitution models instead of picking one")
        self.row(None, self.mixed, cmd="MrBayes: lset nst=mixed",
                 bind=self.bind(self.mixed, "model", default=False, get=lambda s: s.model.dna_model == "MIXED",
                                put=lambda s, v: v and setattr(s.model, "dna_model", "MIXED")))
        self.ngam = spin(2, 19)
        self.row("Gamma categories", self.ngam, cmd="MrBayes: lset ngammacat (default 4, allowed 2 to 19)",
                 bind=self.bind(self.ngam, "model", default=4, get=lambda s: s.model.ngammacat,
                                put=lambda s, v: setattr(s.model, "ngammacat", v)))
        self.brl = combo([("Exponential, mean 0.1 (default)", "unconstrained:exp(10.0)"),
                          ("Gamma-Dirichlet", "unconstrained:gammadir(1,0.1,1,1)")])
        self.row("Branch-length prior", self.brl, cmd="MrBayes: prset brlenspr",
                 bind=self.bind(self.brl, "brlens_prior", default="unconstrained:exp(10.0)"))
        self.cons = QLineEdit(placeholderText="names separated by spaces")
        self.row("Keep these sequences together as one group", self.cons,
                 cmd="MrBayes: constraint, prset topologypr=constraints(...)",
                 bind=self.bind(self.cons, "constraints", default="",
                                get=lambda s: " ".join(s.constraints[0].taxa) if s.constraints else "",
                                put=lambda s, v: setattr(s, "constraints", [Constraint("group1", v.split())] if v.split() else [])))
        self.end_advanced()

        self.advanced("Advanced: dated tree")
        self.clock = QCheckBox("Dated tree (molecular clock)")
        self.row(None, self.clock, cmd="MrBayes: prset brlenspr=clock:uniform / clock:birthdeath",
                 bind=self.bind(self.clock, "clock", default=False))
        self.cmodel = combo(CLOCK_ITEMS)
        self.row("Clock type", self.cmodel, cmd="MrBayes: prset clockvarpr", bind=self.bind(self.cmodel, "clock_model", default="strict"))
        self.tprior = combo([("Uniform", "uniform"), ("Birth-death", "birthdeath")])
        self.row("Tree prior", self.tprior, cmd="MrBayes: prset brlenspr=clock:…",
                 bind=self.bind(self.tprior, "clock_tree_prior", default="uniform"))
        rate_type = combo([("Automatic, from your data and calibrations", "auto"), ("Fixed rate", "fixed"),
                           ("Normal (mean, sd)", "normal"),
                           ("Lognormal (mean, sd on log scale)", "lognormal"), ("Exponential (rate)", "exponential"),
                           ("Gamma (shape, rate)", "gamma")])
        rate_vals = QLineEdit(placeholderText="for example 0.2, 0.02")
        rw = QWidget()
        rh = QHBoxLayout(rw)
        rh.setContentsMargins(0, 0, 0, 0)
        rh.addWidget(rate_type, 2)
        rh.addWidget(rate_vals, 1)
        kind = lambda s: s.clock_rate_prior.split("(")[0]  # noqa: E731
        args = lambda s: s.clock_rate_prior.partition("(")[2].rstrip(")")  # noqa: E731
        example = lambda k: "1.0" if k in ("fixed", "exponential") else "0.01, 0.005"  # noqa: E731

        def type_changed() -> None:
            k = rate_type.currentData()
            rate_vals.setEnabled(k != "auto")
            if k != "auto" and not rate_vals.text().strip():
                rate_vals.setText(example(k))
        rate_type.currentIndexChanged.connect(lambda *_: type_changed())
        type_bind = self.bind(rate_type, "clock_rate_prior", default="auto", get=kind,
                              put=lambda s, v: setattr(s, "clock_rate_prior", "auto" if v == "auto" else
                                                       f"{v}({args(s) or example(v).replace(' ', '')})"))
        self.row("Clock rate", rw, help="Substitutions per site per million years (or whatever unit your calibrations use). "
                 "Automatic centres a broad lognormal prior on a rough rate from your sequences and oldest calibration, so "
                 "ages come out in your calibrations' units. Choose another option if you know your rate, for example "
                 "Normal 0.2, 0.02.", cmd="MrBayes: prset clockratepr (MrBayes's own default is fixed(1.0))",
                 bind=type_bind, field="clock_rate_prior")
        # After the type, so a typed value is stored into the chosen kind.
        self.binds.append(self.bind(rate_vals, "clock_rate_prior", get=args,
                                    put=lambda s, v: kind(s) != "auto" and v.strip() != "" and
                                    setattr(s, "clock_rate_prior", f"{kind(s)}({v.replace(' ', '')})")))
        rate_vals.setEnabled(False)
        self.rate_vals = rate_vals
        self.cals = QTableWidget(0, 2)
        self.cals.setHorizontalHeaderLabels(["Group or tip", "Age prior"])
        self.cals.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.cals.setMinimumHeight(110)
        self.cals.itemChanged.connect(lambda *_: self.app.refresh())
        cw = QWidget()
        cv = QVBoxLayout(cw)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.addWidget(self.cals)
        ch = QHBoxLayout()
        ca, cr = QPushButton("Add"), QPushButton("Remove")
        ca.setToolTip("Add a calibration")
        cr.setToolTip("Remove the selected calibration")
        ca.clicked.connect(lambda: (self._add_cal(Calibration("group1" if self.app.settings.constraints else "",
                                                                "uniform(60,90)")), self.app.refresh()))
        cr.clicked.connect(lambda: (self.cals.removeRow(self.cals.currentRow()), self.app.refresh()))
        ch.addWidget(ca)
        ch.addWidget(cr)
        ch.addStretch()
        cv.addLayout(ch)
        self.row("Calibrations", cw, help="For example offsetexponential(55,60) or uniform(60,90), in millions of years.",
                 cmd="MrBayes: calibrate, prset nodeagepr=calibrated", field="calibrations")
        self.end_advanced()

        self.advanced("Advanced: compare models")
        ss = QCheckBox("Estimate the marginal likelihood (stepping-stone) to compare models")
        self.row(None, ss, cmd="MrBayes: ss, sumss", bind=self.bind(ss, "stepping_stone", default=False))
        self.end_advanced()
        self.finish()

    def _add_part(self, p: Partition) -> None:
        self.parts.blockSignals(True)
        r = self.parts.rowCount()
        self.parts.insertRow(r)
        self.parts.setItem(r, 0, QTableWidgetItem(p.name))
        self.parts.setItem(r, 1, QTableWidgetItem(p.sites))
        m = combo([(t.split(",")[0], d) for t, d in DNA_ITEMS] if self.app.settings.data_type != "protein" else PROT_ITEMS)
        m.setCurrentIndex(max(0, m.findData(p.model.dna_model if self.app.settings.data_type != "protein" else p.model.protein_model)))
        rt = combo(RATE_ITEMS)
        rt.setCurrentIndex(max(0, rt.findData(p.model.rates)))
        for c in (m, rt):
            c.currentIndexChanged.connect(lambda *_: self.app.refresh())
        self.parts.setCellWidget(r, 2, m)
        self.parts.setCellWidget(r, 3, rt)
        self.parts.blockSignals(False)

    def _add_cal(self, c: Calibration) -> None:
        self.cals.blockSignals(True)
        r = self.cals.rowCount()
        self.cals.insertRow(r)
        self.cals.setItem(r, 0, QTableWidgetItem(c.target))
        self.cals.setItem(r, 1, QTableWidgetItem(c.prior))
        self.cals.blockSignals(False)

    def load(self, s):
        super().load(s)
        self.own.setChecked(not s.use_modelfinder)
        self.parts.setRowCount(0)
        for p in s.partitions:
            self._add_part(p)
        self.parts_on.setChecked(bool(s.partitions))
        self.parts_box.setVisible(bool(s.partitions))
        self.cals.setRowCount(0)
        for c in s.calibrations:
            self._add_cal(c)

    def store(self, s):
        super().store(s)
        prot = s.data_type == "protein"
        parts = []
        if self.parts_on.isChecked():
            for r in range(self.parts.rowCount()):
                if not self.parts.cellWidget(r, 3):
                    continue
                name = (self.parts.item(r, 0).text() if self.parts.item(r, 0) else "").strip() or f"part{r + 1}"
                sites = self.parts.item(r, 1).text() if self.parts.item(r, 1) else ""
                m = SiteModel(rates=self.parts.cellWidget(r, 3).currentData(), ngammacat=s.model.ngammacat)
                if prot:
                    m.protein_model = self.parts.cellWidget(r, 2).currentData()
                else:
                    m.dna_model = self.parts.cellWidget(r, 2).currentData()
                parts.append(Partition(name, sites, m))
        s.partitions = parts
        s.calibrations = [Calibration(self.cals.item(r, 0).text().strip(), self.cals.item(r, 1).text().strip())
                          for r in range(self.cals.rowCount()) if self.cals.item(r, 0) and self.cals.item(r, 1)]

    def refresh(self):
        super().refresh()
        prot = self.app.settings.data_type == "protein"
        own = self.own.isChecked() or self.parts_on.isChecked()
        self.dna_box.setVisible(not prot)
        self.prot_box.setVisible(prot)
        self.dna.setEnabled(own and not self.mixed.isChecked())
        self.prot.setEnabled(own)
        self.mf.setEnabled(not self.parts_on.isChecked())


# ---------------------------------------------------------------- 3. Run settings
class RunPage(Page):
    title, lead, step = "Run settings", "How long the analysis samples, and when it stops.", 3

    def __init__(self, app):
        super().__init__(app)
        self.h3("Length and stopping")
        self.len = combo([("Standard: 1,000,000 steps", 1_000_000), ("Quick test: 100,000 steps", 100_000), ("Custom", "c")])
        self.ngen = spin(1, 2_000_000_000, 1_000_000)
        w = QWidget()
        h = QVBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.len)
        h.addWidget(self.ngen)
        self.len.currentIndexChanged.connect(self._len)
        self.len.setAccessibleName("Run length")
        self.ngen.setAccessibleName("Run length in steps")
        self.row("Run length", w, cmd="MrBayes: mcmc ngen", field="ngen")
        self.focus["ngen"] = self.ngen
        self.binds.append(Bound(self.ngen, "ngen"))
        self.sr = QCheckBox("Stop early when the runs agree")
        self.row(None, self.sr, bind=Bound(self.sr, "stoprule"))
        self.sv = combo([("0.01 (strict)", 0.01), ("0.05 (looser)", 0.05)])
        self.row("Agreement target", self.sv, help="Measured as the average standard deviation of split frequencies between "
                 "the independent runs. Lower means the runs found more similar trees.",
                 cmd="MrBayes: mcmc stoprule=yes stopval", bind=Bound(self.sv, "stopval"))
        self.h3("Runs and sampling")
        self.nr, self.nc = spin(1, 8), spin(1, 16)
        self.row("Independent runs", self.nr, cmd="MrBayes: nruns (default 2)", bind=Bound(self.nr, "nruns"))
        self.row("Chains per run", self.nc, help="One chain per run samples normally. The others are heated to help it move "
                 "between very different trees.", cmd="MrBayes: nchains (default 4)", bind=Bound(self.nc, "nchains"))
        self.sf = combo([("1,000 steps", 1000), ("500 steps", 500), ("5,000 steps", 5000)])
        self.row("Save a tree every", self.sf, cmd="MrBayes: samplefreq", bind=Bound(self.sf, "samplefreq"))
        # Shown only while Connect GPU is on: running on this computer is simply the default.
        self.gpu_head = self.h3("GPU computer")
        self.runs_on = label("")
        self.runs_on_cmd = label("", "cmd")
        self.runs_on_box = self.row("Runs on", self.runs_on, help="Turn off Connect GPU at the top right to run on this computer.")
        self.runs_on_box.layout().addWidget(self.runs_on_cmd)
        self.gpu_note = label("Options that would stop the GPU being used are not offered: morphology data, per-site "
                              "reports (ancestral states, site rates, positive selection), the covarion model and Gibbs "
                              "sampling of gamma rates.", "note")
        self.cur.addWidget(self.gpu_note)

        self.advanced("Advanced: sampler and GPU")
        tp = QDoubleSpinBox()
        tp.setRange(0.0, 5.0)
        tp.setSingleStep(0.05)
        tp.setDecimals(3)
        self.row("Chain heating", tp, help="Lower it if the swap rate on the Running screen is very low.",
                 cmd="MrBayes: mcmc temp (default 0.1)", bind=self.bind(tp, "temp", default=0.1))
        st = combo([("Random (default)", "random"), ("A tree I provide", "user")])
        self.row("Starting tree", st, cmd="MrBayes: startvals tau= V=, then mcmc starttree=current nperts",
                 bind=self.bind(st, "start_tree", default="random"))
        self.start_combo = st
        tw = QWidget()
        th = QHBoxLayout(tw)
        th.setContentsMargins(0, 0, 0, 0)
        self.tree_path = QLineEdit(readOnly=True, placeholderText="No tree file chosen (Newick)")
        tb = QPushButton("Browse…")
        tb.setToolTip("Choose a start tree file (Newick)")
        tb.clicked.connect(self._tree)
        th.addWidget(self.tree_path)
        th.addWidget(tb)
        self.row("Start tree file", tw, field="start_tree")
        np_ = spin(0, 1000)
        self.row("Random changes to the start tree", np_, cmd="MrBayes: nperts (default 0)", bind=self.bind(np_, "nperts", default=0))
        for f, t, d, hi in (("printfreq", "Print every", 1000, 10**7), ("diagnfreq", "Check agreement every", 5000, 10**8),
                            ("checkfreq", "Save checkpoint every", 1000, 10**8)):
            sp = spin(1, hi, 1000)
            self.row(t, sp, cmd=f"MrBayes: {f} (default {d:,})", bind=self.bind(sp, f, default=d))
        seed = QLineEdit(placeholderText="random")
        self.row("Random seed", seed, help="Set a number to repeat a run exactly. Leave empty for a random seed; "
                 "MrBayes records it in the results.", cmd="MrBayes: set seed",
                 bind=self.bind(seed, "seed", default="", get=lambda s: "" if s.seed is None else str(s.seed),
                                put=lambda s, v: setattr(s, "seed", int(v) if v.strip().isdigit() else None)))
        pr = combo([("Single (faster, default)", "single"), ("Double", "double")])
        self.row("GPU precision", pr, help="Used only when Connect GPU is on.", cmd="BEAGLE: set beagleprecision",
                 bind=self.bind(pr, "beagle_precision", default="single"))
        sc = combo([("Dynamic (faster)", "dynamic"), ("Always", "always")])
        self.row("Rescaling", sc, help="Used only when Connect GPU is on.", cmd="BEAGLE: set beaglescaling",
                 bind=self.bind(sc, "beagle_scaling", default="dynamic"))
        self.gpu_only = [pr, sc]
        self.end_advanced()
        self.finish()

    def _len(self) -> None:
        d = self.len.currentData()
        self.ngen.setVisible(d == "c")
        if d != "c":
            self.ngen.setValue(d)
        self.app.refresh()

    def _tree(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Choose a start tree", "", "Trees (*.nwk *.tre *.tree *.treefile);;All files (*)")
        if f:
            self.app.set_start_tree(f)
            self.tree_path.setText(f)

    def load(self, s):
        super().load(s)
        i = self.len.findData(s.ngen)
        self.len.setCurrentIndex(i if i >= 0 else 2)
        self.ngen.setVisible(i < 0)
        self.ngen.setValue(s.ngen)

    def refresh(self):
        super().refresh()
        self.sv.setEnabled(self.sr.isChecked())
        gpu = self.app.use_gpu
        self.runs_on.setText("The GPU computer, using its graphics card" if gpu else
                             "This computer, using its processor")
        self.runs_on_cmd.setText("BEAGLE: set usebeagle=yes beagledevice=gpu" if gpu else
                                 "MrBayes's own calculations, without BEAGLE")
        for w in (self.gpu_head, self.runs_on_box, self.gpu_note):
            w.setVisible(gpu)
        for w in self.gpu_only:
            w.setEnabled(gpu)


# ---------------------------------------------------------------- 4. Review
class ReviewPage(Page):
    title, lead, step = "Review and check", "Check the summary and fix any problems before the run starts.", 4

    def __init__(self, app):
        super().__init__(app)
        self.h3("Checks")
        self.iss = QVBoxLayout()
        self.lay.addLayout(self.iss)
        self.lay.addWidget(label("These checks catch settings that would be rejected or that look unintended. "
                                 "Passing them doesn't mean the model is the right one for your data.", "help"))
        self.h3("Summary")
        self.sum = QFormLayout()
        self.lay.addLayout(self.sum)
        self.h3("Save these settings")
        h = QHBoxLayout()
        self.pname = QLineEdit(placeholderText="for example COI, 2 runs, strict")
        b = QPushButton("Save")
        b.setToolTip("Save these settings to use again")
        b.clicked.connect(lambda: self.app.save_preset(self.pname.text()))
        h.addWidget(self.pname)
        h.addWidget(b)
        self.lay.addLayout(h)
        self.saved = label("Saved settings can be loaded on step 1. They hold the choices, not the data or results.", "help")
        self.lay.addWidget(self.saved)
        c = Collapsible("Commands that will be sent")
        self.cmds = QPlainTextEdit(readOnly=True)
        self.cmds.setMinimumHeight(220)
        c.inner.addWidget(self.cmds)
        cp = QPushButton("Copy")
        cp.setToolTip("Copy the commands that will be sent")
        cp.clicked.connect(lambda: QApplication.clipboard().setText(self.cmds.toPlainText()))
        c.inner.addWidget(cp)
        self.lay.addWidget(c)
        self.start_msg = message("error")
        self.lay.addWidget(self.start_msg)
        self.start = QPushButton("▶  Start")
        self.start.setProperty("role", "primary")
        self.start.clicked.connect(self.app.start_run)
        self.lay.addWidget(self.start)
        self.finish()

    def show_review(self, issues, summary: list[tuple[str, str, int]], commands: str, reachable: bool,
                    on_gpu: bool = True) -> None:
        self.start.setToolTip("Start the run on the GPU computer" if on_gpu else "Start the run on this computer")
        while self.iss.count():
            w = self.iss.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        names = {"error": "Must fix", "warning": "Check", "note": "Note"}
        for i in issues:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 2, 0, 2)
            m = label(f"{names[i.level]}: {i.message}", i.level)
            h.addWidget(m, 1)
            g = QPushButton("Fix")
            g.setToolTip("Go to this setting")
            g.clicked.connect(lambda _, x=i: self.app.go_to(x.step, x.field))
            h.addWidget(g)
            self.iss.addWidget(row)
        if not issues:
            self.iss.addWidget(label("No problems found.", "note"))
        while self.sum.rowCount():
            self.sum.removeRow(0)
        for k, v, step in summary:
            r = QWidget()
            h = QHBoxLayout(r)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(label(v), 1)
            e = QPushButton("Edit")
            e.clicked.connect(lambda _, s=step: self.app.show_step(s))
            h.addWidget(e)
            self.sum.addRow(label(k), r)
        self.cmds.setPlainText(commands)
        errors = any(i.level == "error" for i in issues)
        self.start.setEnabled(not errors and reachable)
        set_message(self.start_msg, "The GPU computer can't be reached, so the run can't start. Turn off Connect GPU to run on this computer." if not reachable else
                    "Fix the problems marked \"Must fix\" to start the run." if errors else "", "error")


# ---------------------------------------------------------------- 5. Running
class RunningPage(Page):
    title, lead, step = "Running", "You can close this app; the run carries on.", 5

    def __init__(self, app):
        super().__init__(app)
        self.state = label("No run started yet.")
        self.lay.addWidget(self.state)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.lay.addWidget(self.bar)
        self.gen, self.left = label(""), label("", "help")
        self.lay.addWidget(self.gen)
        self.lay.addWidget(self.left)
        self.h3("Agreement between runs")
        self.agree = label("Not measured yet")
        self.lay.addWidget(self.agree)
        self.lay.addWidget(label("Stops by itself when it reaches the target set on step 3.", "help"))
        self.err = message("error")
        self.lay.addWidget(self.err)
        self.note = message("warning")  # e.g. an earlier attempt that had to be started again
        self.lay.addWidget(self.note)
        h = QHBoxLayout()
        self.cancel = QPushButton("Cancel")
        self.cancel.setToolTip("Cancel the run")
        self.cancel.clicked.connect(self._cancel)
        self.cancel.setEnabled(False)  # nothing to cancel until a run starts
        h.addWidget(self.cancel)
        h.addStretch()
        self.lay.addLayout(h)
        self.lay.addWidget(label("MrBayes saves a checkpoint (checkpoint=yes). If the computer running it is switched off, "
                                 "the run continues from it (mcmc append=yes) when it is on again and DILAS is opened.", "cmd"))
        self.h3("Something went wrong?")
        rep = QPushButton("Report…")
        rep.setToolTip("Send an error report")
        rep.clicked.connect(self.app.error_report)
        self.lay.addWidget(rep, 0, Qt.AlignLeft)
        self.finish()

    def cancel_text(self) -> str:
        """What cancelling costs, in plain words. Every line must be true: nothing is deleted when a run is cancelled."""
        st = self.app.job_status
        if st.get("state") in ("queued", "modelfinder"):
            return ("No trees have been saved yet. If you stop now, you will have to start the run again from "
                    "the beginning.")
        p = st.get("progress") or {}
        g, t = p.get("generation"), p.get("total")
        done = f"It has done {g:,} of {t:,} steps.\n\n" if g and t else ""
        where = "the GPU computer" if self.app.job_on_gpu else "this computer"
        return (f"{done}If you stop now, there will be no final tree. DILAS has no button to continue a cancelled "
                "run, so you would have to start again from the beginning, or get help to continue it.\n\n"
                f"The trees saved so far are kept on {where}. Nothing is deleted.")

    def confirm_cancel(self) -> bool:
        """True only if Yes is pressed. Enter, Escape and closing the window all keep the run going."""
        box = QMessageBox(QMessageBox.Warning, "Cancel run", "Are you sure you want to stop this run?",
                          QMessageBox.Yes | QMessageBox.No, self)
        box.setInformativeText(self.cancel_text())
        box.setDefaultButton(QMessageBox.No)
        box.setEscapeButton(QMessageBox.No)
        return box.exec_() == QMessageBox.Yes

    def _cancel(self) -> None:
        # The run may have finished while the question was open; then there is nothing left to cancel.
        if self.confirm_cancel() and self.cancel.isEnabled():
            self.app.cancel_run()

    def show_status(self, st: dict) -> None:
        state = st.get("state", "queued")
        where = "the GPU computer" if self.app.job_on_gpu else "this computer"
        words = {"queued": f"Waiting to start on {where}", "modelfinder": "Choosing the best model",
                 "running": "Running", "done": "Finished", "stopped_early": "Finished: the runs agreed, so it stopped early",
                 "cancelled": "Cancelled", "failed": "The run stopped with an error"}
        txt = words.get(state, state)
        if st.get("modelfinder_model"):
            txt += f" · model chosen: {st['modelfinder_model']}"
        if state == "running" and not self.app.job_on_gpu:
            txt += " on this computer"
        if state == "running" and self.app.job_on_gpu:
            share = {"full": "full speed (nobody is using the GPU computer)",
                     "half": "half speed, because someone is using the GPU computer",
                     "shared": "slower, because someone is using the GPU computer"}.get(st.get("gpu_share") or "")
            if share:
                txt += f" · {share}"
        self.state.setText(txt)
        p = st.get("progress") or {}
        g, t = p.get("generation", 0), p.get("total")
        self.bar.setValue(int(1000 * g / t) if t else 0)
        self.gen.setText(f"Step {g:,} of {t:,}" if t else "")
        s = p.get("seconds_left")
        self.left.setText(f"Estimated time left: about {s // 3600} h {s % 3600 // 60} min" if s and state == "running" else "")
        a = p.get("asdsf")
        self.agree.setText(f"{a:.4f} (target below {self.app.settings.stopval})" if a is not None else "Not measured yet")
        set_message(self.err, st.get("error", "") if state == "failed" else "", "error")
        set_message(self.note, st.get("note") or "", "warning")
        self.cancel.setEnabled(bool(self.app.job_id) and state in ("queued", "modelfinder", "running"))


# ---------------------------------------------------------------- 6. Results
class ResultsPage(Page):
    title, lead, step = "Results", "The summary tree and checks that the run sampled well.", 6

    def __init__(self, app):
        super().__init__(app)
        self.where = label("Results appear here when a run finishes.")
        self.lay.addWidget(self.where)
        h = QHBoxLayout()
        self.open_tree = QPushButton("Tree")
        self.open_dir = QPushButton("Results")
        self.open_tree.setToolTip("Show the summary tree in DILAS's tree viewer")
        self.open_dir.setToolTip("Open the results folder")
        self.cite = QPushButton("Citation")
        self.cite.setToolTip("A methods paragraph and the references for this run, ready to paste")
        self.cite.clicked.connect(self.app.show_citation)
        self.open_tree.clicked.connect(lambda: self.app.open_result("tree"))
        self.open_dir.clicked.connect(lambda: self.app.open_result("folder"))
        h.addWidget(self.open_tree)
        h.addWidget(self.open_dir)
        h.addWidget(self.cite)
        h.addStretch()
        self.lay.addLayout(h)
        self.burn = QSlider(Qt.Horizontal)
        self.burn.setRange(1, 50)
        self.burn_lab = label("")
        self.burn.valueChanged.connect(lambda v: self.burn_lab.setText(f"Burn-in: discard the first {v}% of samples"))
        self.lay.addWidget(self.burn_lab)
        self.lay.addWidget(self.burn)
        self.lay.addWidget(label("Early samples, taken before the runs settled, are discarded.", "help"))
        self.lay.addWidget(label("MrBayes: sump and sumt burninfrac", "cmd"))
        self.binds.append(Bound(self.burn, "burninfrac", get=lambda s: round(s.burninfrac * 100),
                                put=lambda s, v: setattr(s, "burninfrac", v / 100)))
        self.binds[-1].value = lambda: self.burn.value()  # type: ignore[method-assign]
        self.binds[-1].set = lambda v: self.burn.setValue(int(v))  # type: ignore[method-assign]
        self.msgs["burninfrac"] = message("error")
        self.lay.addWidget(self.msgs["burninfrac"])
        cf = combo([("With support values (FigTree format)", "figtree"), ("Simple Newick", "simple")])
        self.row("Tree file format", cf, cmd="MrBayes: sumt conformat", bind=Bound(cf, "conformat"))
        self.advanced("Advanced: consensus")
        ct = combo([("Majority rule (50%)", "halfcompat"), ("All compatible groups", "allcompat")])
        self.row("Consensus type", ct, cmd="MrBayes: sumt contype", bind=self.bind(ct, "contype", default="halfcompat"))
        tp = QCheckBox("List the most probable trees (credible set)")
        self.row(None, tp, cmd="MrBayes: sumt calctreeprobs=yes", bind=self.bind(tp, "calctreeprobs", default=False))
        self.end_advanced()
        self.resum = QPushButton("Re-summarise")
        self.resum.setToolTip("Summarise again with these settings")
        self.resum.clicked.connect(self.app.resummarise)
        self.lay.addWidget(self.resum, 0, Qt.AlignLeft)
        self.lay.addWidget(label("Saved with the results: the settings, the exact commands and the random seeds, "
                                 "so the run can be repeated.", "note"))
        self.finish()
        self.show_results(None)

    def show_results(self, folder: str | None) -> None:
        self.where.setText(f"Results saved in {folder}" if folder else "Results appear here when a run finishes.")
        for b in (self.open_tree, self.cite, self.open_dir, self.resum):
            b.setEnabled(bool(folder))
