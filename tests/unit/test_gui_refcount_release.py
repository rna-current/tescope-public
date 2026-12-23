"""rc6 build: Qt objects added for the screen-fit work must be released by
reference counting alone, as in rc5.

A Python reference cycle (the dialog's ScreenTracker kept the dialog in a
Python attribute) left a closed Style dialog to the cycle collector. The
collector runs in whichever thread allocates; on CI it ran on the analysis
worker thread and destroyed the dialog there while the GUI thread was in
one of its queued re-fits -> segmentation fault in an unrelated test
(``test_figure_typography``, ubuntu py3.12). Destroying Qt widgets outside
the GUI thread is never safe, so these objects must not need the collector.
"""

from __future__ import annotations

import gc
import weakref

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

from tescope.gui.widgets.flow import WrappedLabel, flow_row, group  # noqa: E402
from tescope.gui.widgets.style_dialog import PlotStyleDialog  # noqa: E402
from tescope.plotting.plotstyle import PlotStyleConfig  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _released_without_collector(app, make) -> bool:
    gc.collect()
    was = gc.isenabled()
    gc.disable()
    try:
        w = make()
        w.show()
        for _ in range(5):
            app.processEvents()
        ref = weakref.ref(w)
        w.close()
        del w
        for _ in range(3):
            app.processEvents()
        return ref() is None
    finally:
        if was:
            gc.enable()


def test_style_dialog_released_without_cycle_collector(app):
    long_name = "TEscopeMissingTypefaceWithAVeryLongUnbrokenName_0123456789_abcdefghij"
    assert _released_without_collector(
        app, lambda: PlotStyleDialog(PlotStyleConfig(font_family=long_name), ["sig_a"]))


def test_flow_row_and_wrapped_label_released_without_cycle_collector(app):
    def make():
        row = flow_row(group(QLabel("Y axis"), QPushButton("Export figure")),
                       group(QPushButton("Export data")))
        row.layout() if row.layout() else None
        return row

    assert _released_without_collector(app, make)
    assert _released_without_collector(app, lambda: WrappedLabel("a long status text " * 8))
