"""The built-in tree viewer: reading MrBayes summary trees, rerooting, exporting."""
import os
import re

import pytest

from drdila import tree as T

# Same shape as MrBayes's conformat=figtree output (made-up taxa and values).
CON_TRE = """#NEXUS
begin taxa;
\tdimensions ntax=5;
\ttaxlabels A_one B_two C D E;
end;
begin trees;
\ttranslate
\t\t1\tA_one,
\t\t2\tB_two,
\t\t3\tC,
\t\t4\tD,
\t\t5\tE
\t\t;
   tree con_50_majrule = [&U] (1[&prob=1.0]:0.5[&length_mean=0.5],2[&prob=1.0]:0.3,((3[&prob=1.0]:0.1,4[&prob=1.0]:0.2)[&prob=9.5e-01,prob(percent)="95"]:0.05[&length_mean=0.05],5[&prob=1.0]:0.4)[&prob=6.0e-01]:0.1);
end;
"""


def test_reads_mrbayes_figtree_format():
    r = T.read_nexus_tree(CON_TRE)
    assert [l.name for l in r.leaves()] == ["A_one", "B_two", "C", "D", "E"]
    cd = r.children[2].children[0]
    assert cd.support == 0.95 and cd.length == 0.05 and r.children[2].support == 0.6


def test_reads_simple_newick_with_support_labels():
    r = T.parse_newick("(A:0.1,B:0.2,('C d':0.1,D:0.1)0.87:0.3);")
    assert r.children[2].support == 0.87 and r.children[2].children[0].name == "C d"


def test_reroot_keeps_tips_supports_and_total_length():
    r = T.read_nexus_tree(CON_TRE)
    total = sum(n.length or 0 for n in r.walk())
    e = [n for n in r.walk() if n.name == "E"][0]
    r2 = T.reroot(r, e)
    assert sorted(l.name for l in r2.leaves()) == ["A_one", "B_two", "C", "D", "E"]
    assert e in r2.children and len(r2.children) == 2
    assert abs(sum(n.length or 0 for n in r2.walk()) - total) < 1e-9
    cd = [n for n in r2.walk() if sorted(l.name for l in n.leaves()) == ["C", "D"]][0]
    assert cd.support == 0.95  # a clade's support moves with it
    assert T.to_newick(r2).count("(") == 4


def test_bad_tree():
    with pytest.raises(T.TreeError):
        T.read_nexus_tree("begin trees; end;")


def test_viewer_layouts_collapse_colour_and_export(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PyQt5.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841
    from drdila.app.treeview import TreeViewer
    f = tmp_path / "x.con.tre"
    f.write_text(CON_TRE)
    w = TreeViewer(T.read_nexus_tree(CON_TRE), "x")
    clade = w.root.children[2]
    w.select(clade)
    assert w.btn_collapse.isEnabled() and "60%" in w.hint.text()
    w.toggle_collapse()
    clade.colour = "#c0392b"
    for i in range(w.layout_box.count()):
        w.layout_box.setCurrentIndex(i)
    w.select([n for n in w.root.walk() if n.name == "E"][0])
    w.reroot_selected()
    for ext in ("png", "svg", "pdf"):
        out = tmp_path / f"tree.{ext}"
        w.render_to(str(out))
        assert out.stat().st_size > 500
    assert "<svg" in (tmp_path / "tree.svg").read_text()


def _viewer(root, **kw):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PyQt5.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841
    from drdila.app.treeview import TreeViewer
    w = TreeViewer(root, "x", **kw)
    w._app = app
    return w


def test_a_very_large_tree_is_exported_whole(tmp_path):
    root = T.Node()
    for i in range(900):
        root.add(T.Node(name=f"tip{i}", length=0.1))
    w = _viewer(root)
    w.draw()
    w.render_to(str(tmp_path / "t.png"))
    from PyQt5.QtGui import QImage
    img = QImage(str(tmp_path / "t.png"))
    assert max(img.width(), img.height()) <= 32000
    last = img.copy(0, int(img.height() * 0.9), img.width(), int(img.height() * 0.05))  # used to be blank
    assert any(last.pixelColor(x, y).value() < 200 for x in range(0, last.width(), 5) for y in range(0, last.height(), 3))
    w.render_to(str(tmp_path / "t.pdf"))
    box = re.search(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", (tmp_path / "t.pdf").read_bytes())
    assert max(float(box.group(1)), float(box.group(2))) <= 14400


def test_scale_bar_says_time_only_for_calibrated_trees(tmp_path):
    from drdila.app import treeview
    _viewer(T.read_nexus_tree(CON_TRE))
    for extra, want in (("", "expected changes per site"), ("[age_mean=1.0]", "time units")):
        f = tmp_path / "x.con.tre"
        f.write_text(CON_TRE + extra)
        w = treeview.open_tree_file(str(f))
        assert any(want in i.toPlainText() for i in w.scene.items() if hasattr(i, "toPlainText"))
        w.close()


def test_the_support_tick_box_keeps_the_spelling_of_sh_alrt():
    def words(**kw):
        return _viewer(T.parse_newick("((A:1,B:1)90/95:1,(C:1,D:1)80/99:2);"), **kw).show_support.text()
    assert words(percent=True, support_names=("SH-aLRT", "ultrafast bootstrap")) == "SH-aLRT and ultrafast bootstrap"
    assert words(percent=True, support_names=("ultrafast bootstrap",)) == "Ultrafast bootstrap"
    assert words() == "Support values"


@pytest.mark.parametrize("layout", ["phylogram", "cladogram", "circular"])
@pytest.mark.parametrize("tips", [2, 12, 89, 900])
def test_the_tree_uses_the_window_with_readable_names(tips, layout):
    from PyQt5.QtWidgets import QApplication
    root = T.Node()
    for i in range(tips // 2):
        pair = T.Node(length=0.1 + i % 5 / 10, support=0.9)
        for k in "ab":
            pair.add(T.Node(name=f"Species_number_{i}{k}", length=0.2))
        root.add(pair)
    w = _viewer(root)
    w.show()
    w.layout_box.setCurrentIndex(w.layout_box.findData(layout))
    for size in ((980, 760), (1900, 1000)):
        w.resize(*size)
        for _ in range(4):
            QApplication.processEvents()
        view, scene, drawn = w.view.maximumViewportSize(), w.scene.sceneRect(), w.scene.itemsBoundingRect()
        zoom = w.view.transform().m11()
        assert w.font_size.value() >= 7 and scene.contains(drawn)
        if layout == "circular":  # the whole circle is in sight, up to the window's edges
            assert max(scene.width() * zoom / view.width(), scene.height() * zoom / view.height()) <= 1
            assert drawn.height() * zoom > view.height() * 0.6 or drawn.width() * zoom > view.width() * 0.6
        else:  # full width at full size; only a long tree scrolls, and never sideways
            assert zoom == 1 and drawn.width() > view.width() * 0.9
            assert w.view.horizontalScrollBar().maximum() == 0
            assert w.view.verticalScrollBar().maximum() == 0 or tips > 50
    w.close()


def test_a_chosen_text_size_stays_until_fit(tmp_path):
    w = _viewer(T.read_nexus_tree(CON_TRE))
    w.show()
    auto = w.font_size.value()
    w.font_size.setValue(20)
    w.resize(1200, 800)
    w.layout_box.setCurrentIndex(1)
    assert w.font_size.value() == 20
    w.btn_fit.click()
    assert w.font_size.value() == auto and w.fitted
    w.close()
