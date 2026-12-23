"""Reflowing control rows (RC5-02 / RC5-LINUX-UI-01).

The Profile and Loci control rows were single ``QHBoxLayout`` rows. Their
widths added up to the main window's minimum width (1348 logical px with
the Linux offscreen font, wider with larger desktop fonts). At 150 %
display scaling on a 1920x1080 screen only 1280 logical px are available:

* Windows maximized the window to the work area anyway, giving the
  layout less than its minimum, so buttons were squeezed and their labels
  clipped ("Export figure", "Export data", "independent");
* the Linux window manager honoured the minimum, so the window stayed
  wider than the screen and Run / export controls lay outside it.

``FlowRow`` places its child widgets left to right and continues on the
next line when the width runs out. Every child keeps its own size hint
(labels are never truncated); the row's minimum width is its widest
child, not the sum. It positions plain child widgets itself rather than
subclassing ``QLayout`` from Python: a Python ``QLayout`` hands its
``QLayoutItem`` objects back and forth between Qt and Python ownership
(``takeAt``), which crashed a py3.10 test run when windows were torn down.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, QSize
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget


class FlowRow(QWidget):
    def __init__(self, items=(), spacing: int = 8, vspacing: int = 6,
                 parent=None):
        super().__init__(parent)
        self._h = spacing
        self._v = vspacing
        self._items: list[QWidget] = []
        # the wrapped height is applied as the minimum height (_relayout),
        # not reported as height-for-width: Qt's box layouts squeeze
        # height-for-width items before stretchable ones such as the plot
        self.setSizePolicy(QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed))
        for w in items:
            self.add(w)

    def add(self, w: QWidget) -> None:
        w.setParent(self)
        self._items.append(w)
        w.show()
        self.updateGeometry()

    # -- geometry ---------------------------------------------------------
    def _visible(self) -> list:
        return [w for w in self._items if not w.isHidden()]

    def _place(self, width: int, apply: bool) -> int:
        x = y = line_h = 0
        for w in self._visible():
            hint = w.sizeHint().expandedTo(w.minimumSizeHint())
            if x > 0 and x + hint.width() > width:  # wrap
                x = 0
                y += line_h + self._v
                line_h = 0
            if apply:
                w.setGeometry(QRect(x, y, min(hint.width(), max(width, 1)),
                                    hint.height()))
            x += hint.width() + self._h
            line_h = max(line_h, hint.height())
        return y + line_h

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt override
        return self._place(width, apply=False)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        """Width: one line (nothing wraps). Height: the lines needed at the
        current width."""
        w = h = 0
        for c in self._visible():
            s = c.sizeHint().expandedTo(c.minimumSizeHint())
            w += s.width() + (self._h if w else 0)
            h = max(h, s.height())
        if self.width() > 0:
            h = max(h, self._place(self.width(), apply=False))
        return QSize(w, h)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        """The widest single child: narrower than that nothing fits."""
        size = QSize(0, 0)
        for c in self._visible():
            size = size.expandedTo(c.sizeHint().expandedTo(c.minimumSizeHint()))
        return size

    def _relayout(self) -> None:
        need = self._place(self.width(), apply=True)
        # the wrapped height is a hard minimum at this width, so the
        # window's own minimum height includes it (Qt does not derive a
        # window minimum from height-for-width)
        if self.minimumHeight() != need:
            self.setMinimumHeight(need)
        self.updateGeometry()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._relayout()

    def event(self, e) -> bool:
        if e.type() == QEvent.LayoutRequest:  # a child's size hint changed
            self._relayout()
        return super().event(e)


class WrappedLabel(QLabel):
    """Word-wrapped label whose wrapped height at its current width is its
    minimum height, so a narrow window never squeezes it into what follows
    (Qt does not derive a window minimum from height-for-width)."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setWordWrap(True)
        sp = self.sizePolicy()
        sp.setHeightForWidth(False)  # minimum height instead (see _fit)
        self.setSizePolicy(sp)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt override
        return False

    def _fit(self) -> None:
        need = self.heightForWidth(self.width()) if self.width() > 0 else -1
        if need > 0 and self.minimumHeight() != need:
            self.setMinimumHeight(need)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._fit()

    def setText(self, text: str) -> None:  # noqa: N802 - Qt override
        super().setText(text)
        self._fit()


def flow_row(*items, spacing: int = 8) -> FlowRow:
    """A row whose children reflow onto further lines when narrow."""
    return FlowRow(items, spacing=spacing)


def group(*widgets, spacing: int = 6) -> QWidget:
    """Keep a label with its control (they wrap together, never apart)."""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for x in widgets:
        lay.addWidget(x)
    return w


__all__ = ["FlowRow", "WrappedLabel", "flow_row", "group"]
