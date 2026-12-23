"""MAC-02: plot navigation toolbar icons must contrast with the theme.

Root cause: the theme stylesheet gave ``QToolBar`` a transparent
background. matplotlib's Qt toolbar chooses black or white icons from
``palette(backgroundRole).value() < 128``; transparent black reads as 0,
so the icons were drawn white on the light theme (invisible), on every
platform. matplotlib < 3.11 additionally fixed the icon colour at
construction, so a live theme switch also needs an icon refresh.

Offscreen checks of the rendered pixels; they do not replace observing
the toolbar on a real macOS/Windows display.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from matplotlib.figure import Figure  # noqa: E402
from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolButton  # noqa: E402

from tescope.gui.theme import apply_theme  # noqa: E402
from tescope.gui.widgets.results import _CanvasHolder, _ProvenanceToolbar  # noqa: E402

ICON_ACTIONS = ("Home", "Back", "Forward", "Pan", "Zoom", "Subplots", "Save")


@pytest.fixture(scope="module", autouse=True)
def _dispose_leftover_windows():
    """apply_theme() re-polishes every live widget in the process. Windows
    left alive by earlier GUI test modules (each with a Loci table) made a
    single theme switch take tens of seconds in the full suite; measured
    the same with and without the toolbar icon refresh, so it is a test
    isolation cost, not a product regression. Dispose of them first."""
    from PySide6.QtCore import QCoreApplication, QEvent

    app = QApplication.instance() or QApplication([])
    for w in app.topLevelWidgets():
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
    yield


@pytest.fixture()
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app
    apply_theme(app, "light")  # leave the app as other tests expect


def _holder(app) -> _CanvasHolder:
    holder = _CanvasHolder()
    fig = Figure(figsize=(3, 2))
    fig.add_subplot().plot([0, 1], [0, 1])
    holder.set_figure(fig)
    holder.resize(600, 400)
    holder.show()
    app.processEvents()
    return holder


def _icon_value(action) -> float:
    """Mean HSV value of the opaque pixels of an action's icon (0..255)."""
    img = action.icon().pixmap(QSize(24, 24)).toImage()
    vals = [img.pixelColor(x, y).value()
            for x in range(img.width()) for y in range(img.height())
            if img.pixelColor(x, y).alpha() > 200]
    assert vals, f"{action.text()} icon has no opaque pixels"
    return sum(vals) / len(vals)


def _contrast(app, theme: str, toolbar) -> list[tuple[str, float, float]]:
    """(action, icon value, toolbar background value) per icon action."""
    bg = toolbar.palette().color(toolbar.backgroundRole())
    assert bg.alpha() == 255, f"{theme}: toolbar background is not opaque"
    actions = {a.text(): a for a in toolbar.actions()}
    return [(name, _icon_value(actions[name]), bg.value())
            for name in ICON_ACTIONS if name in actions]


def _assert_visible(app, theme: str, toolbar) -> None:
    rows = _contrast(app, theme, toolbar)
    assert len(rows) >= 5
    for name, icon_v, bg_v in rows:
        assert abs(icon_v - bg_v) >= 128, (
            f"{theme}: {name} icon value {icon_v:.0f} vs toolbar "
            f"background {bg_v}: icon would be invisible")


@pytest.mark.parametrize("theme", ["light", "dark", "system"])
def test_icons_contrast_on_initial_theme(qapp, theme):
    apply_theme(qapp, theme)
    holder = _holder(qapp)
    assert isinstance(holder.toolbar, _ProvenanceToolbar)
    _assert_visible(qapp, theme, holder.toolbar)


def test_icons_follow_live_theme_switch(qapp):
    apply_theme(qapp, "light")
    holder = _holder(qapp)
    tb = holder.toolbar
    for theme in ("dark", "light", "dark", "system"):
        apply_theme(qapp, theme)
        qapp.processEvents()
        assert holder.toolbar is tb  # same toolbar, not a rebuilt one
        _assert_visible(qapp, theme, tb)


def test_rendered_buttons_show_dark_ink_on_light(qapp):
    """The painted QToolButton (not only the QIcon) carries visible ink."""
    apply_theme(qapp, "light")
    holder = _holder(qapp)
    pan = next(b for b in holder.toolbar.findChildren(QToolButton)
               if b.defaultAction() is not None
               and b.defaultAction().text() == "Pan")
    # grab the card (holder) so the real backgrounds are composited
    from PySide6.QtCore import QPoint, QRect
    top_left = pan.mapTo(holder, QPoint(0, 0))
    img = holder.grab(QRect(top_left, pan.size())).toImage()
    dark = sum(1 for x in range(img.width()) for y in range(img.height())
               if img.pixelColor(x, y).value() < 100)
    light = sum(1 for x in range(img.width()) for y in range(img.height())
                if img.pixelColor(x, y).value() > 200)
    assert light > dark, "light theme card should dominate the button area"
    assert dark >= 30, f"Pan button shows only {dark} dark pixels on light"


def test_tooltips_and_disabled_state_preserved(qapp):
    apply_theme(qapp, "light")
    holder = _holder(qapp)
    tb = holder.toolbar
    actions = {a.text(): a for a in tb.actions()}
    for name in ICON_ACTIONS:
        if name in actions:
            assert actions[name].toolTip(), f"{name} lost its tooltip"
    # empty navigation history: matplotlib disables Back/Forward
    assert not actions["Back"].isEnabled()
    assert not actions["Forward"].isEnabled()
    apply_theme(qapp, "dark")
    qapp.processEvents()
    assert not actions["Back"].isEnabled()
    assert actions["Pan"].isCheckable()


def test_loci_comparison_uses_the_same_toolbar(qapp):
    """Profile, Heatmap and Loci all build their toolbar via _CanvasHolder."""
    import inspect

    from tescope.gui.widgets import loci

    assert "_CanvasHolder" in inspect.getsource(loci)
