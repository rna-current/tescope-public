"""Feature strip in the live Qt views (offscreen; not desktop acceptance).

Synthetic SYNTH_* features on the golden TST1 model only.
"""

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication
from test_feature_strip import cfg_for, write_feature_file

from tescope.core.analysis import run_analysis
from tescope.gui.widgets.loci import _CANVAS_MIN_VIEW_H, _CANVAS_STRIP_H, LociTab
from tescope.gui.widgets.results import _CanvasHolder
from tescope.gui.widgets.style_dialog import PlotStyleDialog
from tescope.plotting.plotstyle import PlotStyleConfig
from tescope.plotting.profiles import build_figure, series_labels


@pytest.fixture()
def res(golden_dir, golden_store, tmp_path):
    f = write_feature_file(tmp_path / "synth.tescope-features.tsv")
    return run_analysis(cfg_for(golden_dir, f), store=golden_store)


def settle(app, n=4):
    for _ in range(n):
        app.processEvents()


def test_style_dialog_round_trips_strip_options(res):
    app = QApplication.instance() or QApplication([])
    style = PlotStyleConfig(feature_colors="lane", feature_caption=False)
    applied = []
    dlg = PlotStyleDialog(style, series_labels(res),
                          on_apply=lambda: applied.append(1))
    assert dlg.feature_colors_combo.currentText() == "lane"
    assert not dlg.feature_caption_check.isChecked()
    dlg.feature_colors_combo.setCurrentText("feature")
    dlg.feature_caption_check.setChecked(True)
    dlg._apply()
    settle(app)
    assert applied
    assert (style.feature_colors, style.feature_caption) == ("feature", True)
    dlg.close()


@pytest.mark.parametrize("width", [360, 1400])
def test_live_canvas_lays_out_labels_without_overlap(res, width):
    app = QApplication.instance() or QApplication([])
    holder = _CanvasHolder()
    holder.resize(width, 500)
    fig = build_figure(res)
    holder.set_figure(fig)
    holder.show()
    settle(app)
    holder.canvas.draw()
    strip = fig.axes[0]
    labels = strip._tescope_feature_labels
    r = holder.canvas.get_renderer()
    boxes = [t.get_window_extent(r)
             for t, p in zip(labels.texts, labels.placement) if p != "omitted"]
    assert boxes
    assert all(a.x0 >= strip.bbox.x0 - 0.5 and a.x1 <= strip.bbox.x1 + 0.5
               for a in boxes)
    assert not any(a.overlaps(b) for i, a in enumerate(boxes)
                   for b in boxes[i + 1:])
    holder.set_figure(None, "cleared")
    holder.close()


def test_loci_subset_view_shows_strip_and_budgets_height(res):
    app = QApplication.instance() or QApplication([])
    tab = LociTab()
    tab.resize(1000, 800)
    res.config.loci.selected = res.locus_table()["locus_id"].tolist()[:2]
    res.config.loci.subset_applied = True
    tab.set_result(res)  # restores and applies the persisted subset
    tab.show()
    settle(app)
    fig = tab.canvas.canvas.figure
    assert hasattr(fig.axes[0], "_tescope_feature_labels")
    # the strip enlarges the preferred plot share, never the minimum
    # (a larger minimum would push the main window off small screens;
    # the minimum is the fixed scrollable viewport, Windows LT-01)
    assert tab.canvas.minimumHeight() == _CANVAS_MIN_VIEW_H
    assert tab._split.sizes()[1] >= 140 + 125 + _CANVAS_STRIP_H
    tab.close()
