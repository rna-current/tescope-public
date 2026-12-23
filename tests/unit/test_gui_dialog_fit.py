"""rc7 Linux check (1366x768 at 125 %, Xfce panel without strut): the
How to cite / License / Help / Third-party notices viewer opened at a fixed
760x560 logical px placed by the window manager, with its title bar under
the top panel; the Locus Inspector's fixed 560x640 is taller than that
screen. Both now go through ``screen_fit.fit_on_first_show`` like the main
window and the Style dialog.

Offscreen layout-rule check (Qt's offscreen screen: 800x800 logical, no
window decorations, so the frame allowance applies); not desktop
acceptance. Where the offscreen platform has no real font metrics
(Windows hosts), the width rule is reported as skipped with the measured
numbers; height, placement and shrink-to-minimum are still asserted. The
Locus Inspector on a real Windows/macOS desktop is observed in G13.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from tescope.gui.screen_fit import _FRAME, available_rect


def _settle(app, n=6):
    for _ in range(n):
        app.processEvents()


def _font_metrics_are_real(w) -> tuple[bool, str]:
    """Qt's offscreen platform on a Windows host (XVAL Windows run,
    2026-12-22; also rc CI) finds no usable font: every glyph is an em-wide
    box ('iiii' and 'MMMM' both 48 px at 9 pt), so text is roughly twice
    as wide as on a desktop. The Locus Inspector's minimum width then
    exceeds the 800 px offscreen screen (854 px measured on Windows; 746 px
    on Linux with 12 px monospace glyphs, against 438 px with real fonts).
    Same diagnosis as test_gui_screen_fit."""
    from PySide6.QtGui import QFontInfo, QFontMetrics

    fm = QFontMetrics(w.font())
    i4, m4 = fm.horizontalAdvance("iiii"), fm.horizontalAdvance("MMMM")
    return i4 != m4, (f"offscreen platform has no real font metrics here (resolved "
                      f"{QFontInfo(w.font()).family()!r}: 'iiii' and 'MMMM' both {i4} px)")


def _assert_fits(w):
    """Returns a skip reason when the width part could not be checked."""
    avail = available_rect(w)
    g = w.frameGeometry()
    # room left for the native title bar and borders
    assert w.height() + _FRAME.height() <= avail.height(), (w.size(), avail)
    assert avail.top() <= g.top() and g.bottom() <= avail.bottom(), (g, avail)
    assert g.left() >= avail.left(), (g, avail)
    real, why = _font_metrics_are_real(w)
    if not real:
        # width: only that the fit shrank the window as far as Qt allows
        # (its layout minimum); whether that minimum fits is a font question
        assert w.width() <= max(w.minimumSizeHint().width(),
                                avail.width() - _FRAME.width()), (w.size(), avail)
        return f"width not checked: {why}; minimum width {w.minimumSizeHint().width()} px"
    assert avail.contains(g), (g, avail)
    assert w.width() + _FRAME.width() <= avail.width(), (w.size(), avail)
    return None


@pytest.fixture
def app():
    a = QApplication.instance() or QApplication([])
    if QApplication.platformName() != "offscreen":
        pytest.skip("layout rule checked on Qt's offscreen platform only")
    return a


def test_document_viewer_fits_the_screen(app, tmp_path):
    from tescope.gui.widgets.about_dialog import DocumentViewer

    doc = tmp_path / "CITATION.cff"
    doc.write_text("cff-version: 1.2.0\n" * 200, encoding="utf-8")
    v = DocumentViewer("How to cite", doc)
    v.move(0, -300)  # where a window manager could have put it
    v.show()
    _settle(app)
    skipped = _assert_fits(v)
    v.close()
    if skipped:
        pytest.skip(skipped)


def test_locus_inspector_fits_the_screen_on_every_show(app):
    from tescope.gui.widgets.inspector import LocusInspector

    insp = LocusInspector()
    insp.show()
    _settle(app)
    first = _assert_fits(insp)
    insp.hide()
    insp.move(500, 400)  # partly off screen
    insp.show()
    _settle(app)
    again = _assert_fits(insp)
    insp.close()
    if first or again:
        pytest.skip(first or again)
