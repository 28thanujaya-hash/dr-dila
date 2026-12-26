"""DILAS's own tree viewer.

Shows a run's tree with its support values, and lets the user reroot, collapse and colour clades,
switch layouts, and export PNG, SVG or PDF. A Bayesian run's support values are posterior
probabilities (0 to 1); a maximum likelihood run's are percentages, and there can be two on one
node (SH-aLRT and bootstrap), so the viewer says which it is showing.
"""

from __future__ import annotations

import math
from pathlib import Path

from PyQt5.QtCore import QMarginsF, QPointF, QRectF, QSizeF, Qt
from PyQt5.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPdfWriter, QPen, QPageSize
from PyQt5.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QFileDialog, QGraphicsEllipseItem, QGraphicsScene, QGraphicsView,
    QLabel, QMainWindow, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from .. import tree as T
from .display import TextSize, resize_to_fit
from .widgets import STYLE, FlowLayout

ROW = 22  # pixels between tips
WIDTH = 640  # pixels for the deepest tip
PNG_MAX = 32000  # Qt draws nothing beyond pixel 32,767, so a long tree is exported a little smaller
PDF_MAX = 14400  # points; the largest page the PDF format allows
SELECT = QColor("#1f6a8a")


class _View(QGraphicsView):
    def __init__(self, viewer: "TreeViewer"):
        super().__init__()
        self.viewer = viewer
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)

    def mousePressEvent(self, e):
        item = self.itemAt(e.pos())
        node = item.data(0) if item is not None else None
        self.viewer.select(node if isinstance(node, T.Node) else None)
        super().mousePressEvent(e)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.scale(f, f)
            self.viewer.fitted = False
        else:
            super().wheelEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.viewer.fitted:  # keep the whole tree in sight, unless the user zoomed
            self.viewer.fit()


class TreeViewer(QMainWindow):
    def __init__(self, root: T.Node, title: str = "Tree", parent=None, text_size: TextSize | None = None,
                 dated: bool = False, percent: bool = False, support_names: tuple[str, ...] = (),
                 folder: Path | None = None):
        """dated: the branch lengths are time, in the units of the calibrations.
        percent: the support values came in percent (IQ-TREE), so they are shown that way.
        support_names: what the numbers are, in the order they are written on a node.
        folder: where the tree was opened from, so that saving starts there and not in her home folder."""
        super().__init__(parent)
        self.folder = folder or Path.home()
        self.root = root
        self.dated = dated
        self.percent = percent
        self.support_names = support_names
        self.fitted = True  # the view shows the whole tree; zooming turns this off
        self.selected: T.Node | None = None
        self.setWindowTitle(f"DILAS tree viewer: {title}")
        if text_size:
            text_size.attach(self)
        else:
            self.setStyleSheet(STYLE)
        resize_to_fit(self, 980, 760)

        self.setMinimumSize(560, 420)  # room for the tree under the buttons, also with large text

        bar = FlowLayout()  # goes on to a second line in a narrow window, so no button is hidden
        self.layout_box = QComboBox()
        for text, key in (("Rectangular, branch lengths", "phylogram"), ("Rectangular, tips aligned", "cladogram"),
                          ("Circular", "circular")):
            self.layout_box.addItem(text, key)
        self.layout_box.setAccessibleName("Layout")
        self.layout_box.currentIndexChanged.connect(lambda *_: (self.draw(), self.fit()))
        bar.addWidget(QLabel("Layout"))
        bar.addWidget(self.layout_box)
        names = " and ".join(support_names) or "support values"
        self.show_support = QCheckBox(names[0].upper() + names[1:])  # capitalize() would write "Sh-alrt"
        self.show_support.setChecked(True)
        self.show_support.toggled.connect(self.draw)
        bar.addWidget(self.show_support)
        self.min_support = QSpinBox()
        self.min_support.setRange(0, 100)
        self.min_support.setValue(0)
        self.min_support.setSuffix("% and above")
        self.min_support.setToolTip("Hide support values below this. "
                                    + ("A group is well supported from about 95% for the ultrafast bootstrap, "
                                       "or 80% for SH-aLRT." if percent else
                                       "A posterior probability of 0.95 and above is usually called well supported."))
        self.min_support.setAccessibleName("Show support values from")
        self.min_support.valueChanged.connect(self.draw)
        bar.addWidget(self.min_support)
        self.font_size = QSpinBox()
        self.font_size.setRange(6, 24)
        self.font_size.setValue(10)
        self.font_size.setPrefix("Text ")
        self.font_size.valueChanged.connect(self.draw)
        bar.addWidget(self.font_size)
        for text, fn in (("Export…", self.export), ("Newick…", self.save_newick)):
            b = QPushButton(text)
            b.setToolTip("Export as a picture (PNG, PDF or SVG)" if fn == self.export else "Save the tree as it is now as a Newick file")
            b.setProperty("role", "small")
            b.clicked.connect(fn)
            bar.addWidget(b)

        central = QWidget()
        v = QVBoxLayout(central)
        v.addLayout(bar)
        self.view = _View(self)
        self.scene = QGraphicsScene()
        self.view.setScene(self.scene)
        v.addWidget(self.view, 1)
        self.hint = QLabel("Click a branch point or a name to choose a clade.")
        self.hint.setWordWrap(True)
        v.addWidget(self.hint)
        h = FlowLayout()
        self.btn_reroot = QPushButton("Root")
        self.btn_collapse = QPushButton("Collapse")
        self.btn_colour = QPushButton("Colour…")
        self.btn_clear = QPushButton("Clear colours")
        self.btn_ladder = QPushButton("Ladderize")
        self.btn_reroot.setToolTip("Root the tree here")
        self.btn_clear.setToolTip("Clear all colours")
        self.btn_reroot.clicked.connect(self.reroot_selected)
        self.btn_collapse.clicked.connect(self.toggle_collapse)
        self.btn_colour.clicked.connect(self.colour_selected)
        self.btn_clear.clicked.connect(self.clear_colours)
        self.btn_ladder.clicked.connect(lambda: (T.ladderize(self.root), self.draw()))
        for b in (self.btn_reroot, self.btn_collapse, self.btn_colour, self.btn_clear, self.btn_ladder):
            b.setProperty("role", "small")
            h.addWidget(b)
        v.addLayout(h)
        self.setCentralWidget(central)
        self.select(None)

    def fit(self) -> None:
        """Show the whole tree, without enlarging small trees too much."""
        self.fitted = True
        self.view.resetTransform()
        r = self.scene.sceneRect()
        vp = self.view.viewport().rect()
        if r.width() > 0 and r.height() > 0:
            f = min(vp.width() / r.width(), vp.height() / r.height(), 1.3) * 0.98  # a little less, so no scroll bars
            self.view.scale(f, f)
        self.view.centerOn(r.center())

    def showEvent(self, e):
        super().showEvent(e)
        self.fit()

    # ---------------------------------------------------------------- actions
    def select(self, node: T.Node | None) -> None:
        self.selected = node
        has = node is not None
        self.btn_reroot.setEnabled(has and node is not self.root)
        self.btn_collapse.setEnabled(has and not node.is_leaf)
        self.btn_colour.setEnabled(has)
        if node is None:
            self.hint.setText("Click a branch point or a name to choose a clade.")
        else:
            n = len(node.leaves())
            sup = f", {self._support_words(node)}" if node.support is not None and not node.is_leaf else ""
            self.hint.setText(f"Chosen: {node.name or 'clade'} ({n} tip{'s' if n != 1 else ''}{sup})")
            self.btn_collapse.setText("Expand" if node.collapsed else "Collapse")
        self.draw()

    def reroot_selected(self) -> None:
        if self.selected is not None:
            self.root = T.reroot(self.root, self.selected)
            self.select(None)
            self.fit()

    def toggle_collapse(self) -> None:
        if self.selected is not None and not self.selected.is_leaf:
            self.selected.collapsed = not self.selected.collapsed
            self.select(self.selected)

    def colour_selected(self) -> None:
        if self.selected is None:
            return
        c = QColorDialog.getColor(QColor(self.selected.colour or "#c0392b"), self, "Clade colour")
        if c.isValid():
            self.selected.colour = c.name()
            self.draw()

    def clear_colours(self) -> None:
        for n in self.root.walk():
            n.colour = None
        self.draw()

    # ---------------------------------------------------------------- drawing
    def _visible_tips(self, n: T.Node) -> list[T.Node]:
        if n.is_leaf or n.collapsed:
            return [n]
        return [t for c in n.children for t in self._visible_tips(c)]

    def _colour(self, n: T.Node) -> QColor:
        while n is not None:
            if n.colour:
                return QColor(n.colour)
            n = n.parent
        return QColor("#222222")

    def draw(self, *_):
        self.scene.clear()
        mode = self.layout_box.currentData()
        tips = self._visible_tips(self.root)
        font = QFont()
        font.setPointSize(self.font_size.value())
        lengths = [T.depth(n) for n in self.root.walk() if not n.children or n.collapsed]
        use_len = mode != "cladogram" and any(n.length for n in self.root.walk())
        maxd = max(lengths) if use_len and lengths and max(lengths) > 0 else 1.0
        x: dict[int, float] = {}
        y: dict[int, float] = {}
        height = {}

        def h(n):  # height above the tips, for the aligned layout
            height[id(n)] = 0 if n.is_leaf or n.collapsed else 1 + max(h(c) for c in n.children)
            return height[id(n)]
        top = h(self.root) or 1
        for i, t in enumerate(tips):
            y[id(t)] = i * ROW

        def place(n, d):
            x[id(n)] = (d / maxd * WIDTH) if use_len else (top - height[id(n)]) / top * WIDTH
            if n.is_leaf or n.collapsed:
                return y[id(n)]
            ys = []
            for c in n.children:
                ys.append(place(c, d + (c.length or 0.0) if use_len else 0))
            y[id(n)] = (min(ys) + max(ys)) / 2
            return y[id(n)]
        place(self.root, 0.0)
        if mode == "circular":
            self._draw_circular(tips, x, y, font)
        else:
            self._draw_rect(x, y, font)
        if use_len and mode != "circular":
            self._scale_bar(maxd, len(tips) * ROW + 10, font)
        self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-20, -20, 20, 20))

    def _pen(self, n: T.Node) -> QPen:
        p = QPen(self._colour(n), 3 if n is self.selected else 1.6)
        p.setCapStyle(Qt.FlatCap)
        return p

    def _dot(self, n: T.Node, px: float, py: float) -> None:
        r = 4 if n is self.selected else 3
        dot = QGraphicsEllipseItem(px - r, py - r, 2 * r, 2 * r)
        dot.setBrush(QBrush(SELECT if n is self.selected else QColor("#888888")))
        dot.setPen(QPen(Qt.NoPen))
        dot.setData(0, n)
        dot.setToolTip("Click to choose this clade")
        self.scene.addItem(dot)

    def _values(self, n: T.Node) -> list[float]:
        """The node's support values as they are written: SH-aLRT first, then the bootstrap."""
        return [v for v in (n.alrt, n.support) if v is not None]

    def _support_text(self, n: T.Node) -> str | None:
        if not self.show_support.isChecked() or n.is_leaf or n.support is None or n is self.root:
            return None
        if n.support * 100 < self.min_support.value():
            return None
        if not self.percent:
            return f"{n.support:.2f}"
        return "/".join(f"{v * 100:.4g}" for v in self._values(n))

    def _support_words(self, n: T.Node) -> str:
        """The chosen clade's support in words, for the line under the buttons."""
        vals = self._values(n)
        if not self.percent:
            return f"support {n.support * 100:.0f}%"
        names = self.support_names if len(self.support_names) == len(vals) else ()
        if names:
            return ", ".join(f"{name} {v * 100:.4g}%" for name, v in zip(names, vals))
        return "support " + "/".join(f"{v * 100:.4g}" for v in vals) + "%"

    def _tip_label(self, n: T.Node, px: float, py: float, font: QFont, angle: float = 0.0) -> None:
        text = n.name.replace("_", " ") if n.is_leaf else f"{n.name or 'clade'} ({len(n.leaves())} tips)"
        t = self.scene.addText(text, font)
        t.setDefaultTextColor(self._colour(n) if n.colour or n.parent else QColor("#222222"))
        t.setData(0, n)
        br = t.boundingRect()
        if angle and 90 < angle % 360 < 270:  # left side of a circle: keep text upright
            t.setPos(px - br.width() - 6, py - br.height() / 2)
            t.setTransformOriginPoint(br.width() + 6, br.height() / 2)
            t.setRotation(angle - 180)
        else:
            t.setPos(px + 6, py - br.height() / 2)
            if angle:
                t.setTransformOriginPoint(-6, br.height() / 2)
                t.setRotation(angle)
        if n is self.selected:
            t.setDefaultTextColor(SELECT)

    def _draw_rect(self, x, y, font) -> None:
        def go(n):
            px, py = x[id(n)], y[id(n)]
            if n.collapsed and not n.is_leaf:
                far = max(x[id(n)] + 60, x[id(n)] + 40)
                path = QPainterPath(QPointF(px, py))
                path.lineTo(far, py - ROW * 0.4)
                path.lineTo(far, py + ROW * 0.4)
                path.closeSubpath()
                tri = self.scene.addPath(path, self._pen(n), QBrush(self._colour(n).lighter(170)))
                tri.setData(0, n)
                self._tip_label(n, far, py, font)
            elif n.is_leaf:
                self._tip_label(n, px, py, font)
            else:
                ys = [y[id(c)] for c in n.children]
                self.scene.addLine(px, min(ys), px, max(ys), self._pen(n))
                for c in n.children:
                    self.scene.addLine(px, y[id(c)], x[id(c)], y[id(c)], self._pen(c))
                    go(c)
                s = self._support_text(n)
                if s:
                    t = self.scene.addText(s, QFont(font.family(), max(6, font.pointSize() - 2)))
                    t.setDefaultTextColor(QColor("#555555"))
                    br = t.boundingRect()
                    t.setPos(px - br.width() - 2, py - br.height())
            self._dot(n, px, py)
        go(self.root)

    def _draw_circular(self, tips, x, y, font) -> None:
        n_tips = max(len(tips), 1)
        span = 2 * math.pi * (n_tips - 1) / n_tips if n_tips > 1 else 1

        def ang(yy):
            return (yy / max((n_tips - 1) * ROW, 1)) * span

        def pt(r, a):
            return QPointF(r * math.cos(a), r * math.sin(a))

        def go(n):
            r, a = x[id(n)], ang(y[id(n)])
            p = pt(r, a)
            if n.is_leaf or n.collapsed:
                self._tip_label(n, p.x(), p.y(), font, math.degrees(a) or 0.001)
            else:
                angs = [ang(y[id(c)]) for c in n.children]
                path = QPainterPath()
                path.arcMoveTo(QRectF(-r, -r, 2 * r, 2 * r), -math.degrees(min(angs)))
                path.arcTo(QRectF(-r, -r, 2 * r, 2 * r), -math.degrees(min(angs)), -math.degrees(max(angs) - min(angs)))
                self.scene.addPath(path, self._pen(n))
                for c in n.children:
                    ca = ang(y[id(c)])
                    a1, a2 = pt(r, ca), pt(x[id(c)], ca)
                    self.scene.addLine(a1.x(), a1.y(), a2.x(), a2.y(), self._pen(c))
                    go(c)
                s = self._support_text(n)
                if s:
                    t = self.scene.addText(s, QFont(font.family(), max(6, font.pointSize() - 2)))
                    t.setDefaultTextColor(QColor("#555555"))
                    t.setPos(p.x() + 2, p.y())
            self._dot(n, p.x(), p.y())
        go(self.root)

    def _scale_bar(self, maxd: float, ypos: float, font: QFont) -> None:
        raw = maxd / 5
        mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
        val = min((m * mag for m in (1, 2, 5, 10)), key=lambda v: abs(v - raw))
        w = val / maxd * WIDTH
        pen = QPen(QColor("#222222"), 1.5)
        self.scene.addLine(0, ypos, w, ypos, pen)
        self.scene.addLine(0, ypos - 4, 0, ypos + 4, pen)
        self.scene.addLine(w, ypos - 4, w, ypos + 4, pen)
        t = self.scene.addText(f"{val:g} time units" if self.dated else f"{val:g} expected changes per site", font)
        t.setPos(0, ypos + 4)

    # ---------------------------------------------------------------- export
    def render_to(self, path: str) -> None:
        sel, self.selected = self.selected, None  # no highlight in the exported picture
        self.draw()
        rect = self.scene.sceneRect()
        ext = Path(path).suffix.lower()
        try:
            if ext == ".svg":
                from PyQt5.QtSvg import QSvgGenerator
                gen = QSvgGenerator()
                gen.setFileName(path)
                gen.setSize(rect.size().toSize())
                gen.setViewBox(QRectF(0, 0, rect.width(), rect.height()))
                gen.setTitle("DILAS tree")
                p = QPainter(gen)
                self.scene.render(p, QRectF(0, 0, rect.width(), rect.height()), rect)
                p.end()
            elif ext == ".pdf":
                pdf = QPdfWriter(path)
                f = min(0.75, PDF_MAX / max(rect.width(), rect.height()))
                pdf.setPageSize(QPageSize(QSizeF(rect.width() * f, rect.height() * f), QPageSize.Point))
                pdf.setPageMargins(QMarginsF(0, 0, 0, 0))
                pdf.setResolution(96)
                p = QPainter(pdf)
                self.scene.render(p, QRectF(0, 0, pdf.width(), pdf.height()), rect)
                p.end()
            else:
                f = min(3.0, PNG_MAX / max(rect.width(), rect.height()))  # 3x for print quality
                img = QImage((rect.size() * f).toSize(), QImage.Format_ARGB32)
                img.fill(Qt.white)
                p = QPainter(img)
                p.setRenderHint(QPainter.Antialiasing)
                self.scene.render(p, QRectF(img.rect()), rect)
                p.end()
                img.save(path)
        finally:
            self.selected = sel
            self.draw()

    def export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export tree", str(self.folder / "tree.pdf"),
                                              "PDF (*.pdf);;SVG (*.svg);;PNG picture (*.png)")
        if path:
            self.render_to(path)

    def save_newick(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save tree", str(self.folder / "tree.nwk"),
                                              "Newick (*.nwk *.tre)")
        if path:
            Path(path).write_text(T.to_newick(self.root, percent=self.percent) + "\n")


def open_tree_file(path: str, parent=None, text_size: TextSize | None = None,
                   support_names: tuple[str, ...] = ()) -> TreeViewer | None:
    """support_names: what a maximum likelihood run's numbers are (see iqtree_block.support_labels)."""
    try:
        text = Path(path).read_text(errors="replace")
        root = T.read_nexus_tree(text)
    except (OSError, T.TreeError) as e:
        QMessageBox.warning(parent, "DILAS", f"The tree could not be opened: {e}")
        return None
    # MrBayes gives ages only with calibrations. Saving starts in the run's own folder.
    percent = T.percent_support(text)
    w = TreeViewer(root, Path(path).name, parent, text_size, dated="age_mean=" in text,
                   percent=percent, support_names=support_names if percent else (), folder=Path(path).parent)
    w.draw()
    w.show()
    return w
