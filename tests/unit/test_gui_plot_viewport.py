"""Rendering/layout regression; offscreen evidence, not desktop acceptance."""

import pytest

pytest.importorskip("PySide6")
from matplotlib.figure import Figure
from PySide6.QtWidgets import QApplication

from tescope.gui.widgets.results import _CanvasHolder


@pytest.mark.parametrize("width,height", [(340, 60), (340, 200), (900, 700)])
def test_small_viewport_keeps_figure_readable(width, height):
    app = QApplication.instance() or QApplication([])
    fig = Figure(figsize=(8, 6), constrained_layout=True)
    axes = fig.subplots(4, 1)
    for ax in axes:
        ax.plot([0, 1], [0, 1])
        ax.set_ylabel("signal bigWig")
    axes[0].set_title("signal bigWig — per-copy signal (rows sorted by cons_start)")
    holder = _CanvasHolder()
    holder.resize(width, height)
    holder.set_figure(fig)
    holder.show()
    for _ in range(4):
        app.processEvents()
    holder.canvas.draw()
    assert holder.canvas.height() >= 600
    assert holder.canvas.width() >= 800
    for ax in axes:
        assert ax.get_window_extent().height > 60
    title = axes[0].title.get_window_extent(holder.canvas.get_renderer())
    assert title.x0 >= 0 and title.x1 <= fig.bbox.width
    holder.set_figure(None, "cleared")
    app.processEvents()
    holder.close()


def test_scrollbars_reach_full_plot_and_do_not_raise_window_minimum():
    app = QApplication.instance() or QApplication([])
    holder = _CanvasHolder()
    holder.resize(350, 200)
    holder.set_figure(Figure(figsize=(8, 6)))
    holder.show()
    for _ in range(4):
        app.processEvents()
    assert holder.width() <= 350 and holder.height() <= 200
    scroll = holder._scroll
    assert scroll.verticalScrollBar().maximum() > 0
    assert scroll.horizontalScrollBar().maximum() > 0
    for bar in (scroll.verticalScrollBar(), scroll.horizontalScrollBar()):
        bar.setValue(bar.maximum())
        assert bar.value() == bar.maximum()
    holder.set_figure(None, "invalidated")
    app.processEvents()
    assert not scroll.isVisible()
    assert holder.placeholder_text() == "invalidated"
    holder.close()


def test_restored_window_is_refitted_but_move_events_are_not(monkeypatch):
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QWidget

    from tescope.gui.screen_fit import ScreenTracker

    app = QApplication.instance() or QApplication([])
    widget = QWidget()
    tracker = ScreenTracker(widget)
    calls = []
    monkeypatch.setattr(tracker, "place_later", calls.append)
    app.sendEvent(widget, QEvent(QEvent.WindowStateChange))
    assert calls == [150]
    app.sendEvent(widget, QEvent(QEvent.Move))
    assert calls == [150]
    widget.close()
