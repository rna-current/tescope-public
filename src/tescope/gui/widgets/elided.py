"""One-line status label shared by the main window and the Loci tab.

Status messages can carry long file paths ("Figure written to …"). A
word-wrapped label grows by one line per wrap and, in a short window,
pushes the plot's x-axis title and scrollbar out of sight (Windows
LT-02, 2026-12-18). This label keeps one line: text that does not fit is
shown elided and the complete message is always the tooltip.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QLabel, QSizePolicy


class ElidedLabel(QLabel):
    """Status text that never widens the window or wraps onto more lines:
    shown elided when it does not fit, the full text in the tooltip."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setToolTip(text)

    def minimumSizeHint(self):  # noqa: N802 - Qt override
        return QSize(0, super().minimumSizeHint().height())

    def setText(self, text: str) -> None:  # noqa: N802 - Qt override
        super().setText(text)
        self.setToolTip(text)

    def paintEvent(self, event):  # noqa: N802 - Qt override
        p = QPainter(self)
        r = self.contentsRect()
        p.drawText(r, int(self.alignment()), self.fontMetrics().elidedText(
            self.text(), Qt.ElideRight, r.width()))
        p.end()
